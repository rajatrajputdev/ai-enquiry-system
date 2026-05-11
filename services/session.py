from datetime import datetime, timedelta
from bson import ObjectId
from typing import Optional, List

from models.database import sessions_col, questions_col
from models.schemas import SessionStatus, Message, UserInfo
from services.gemini import get_bot_response, generate_summary
from services.mailer  import send_session_summary

INACTIVITY_MINUTES = 15
MAX_SESSION_HOURS  = 2
MAX_FOLLOWUPS      = 3
TOTAL_SLOTS        = 7


# ── HELPERS ─────────────────────────────────────────────────────────────────

def _sid(session_id: str) -> ObjectId:
    return ObjectId(session_id)


async def _get_enabled_questions() -> List[dict]:
    """Return enabled question slots sorted by slot number."""
    cursor = questions_col().find({"enabled": True}, sort=[("slot", 1)])
    return await cursor.to_list(length=TOTAL_SLOTS)


async def _get_session(session_id: str) -> Optional[dict]:
    return await sessions_col().find_one({"_id": _sid(session_id)})


def _build_transcript(messages: List[dict]) -> str:
    lines = []
    for m in messages:
        role = "Bot" if m["role"] == "bot" else "User"
        lines.append(f"{role}: {m['text']}")
    return "\n".join(lines)


async def _finish_session(session_id: str, session: dict, status: SessionStatus):
    """Mark session complete/abandoned, generate summary, send email."""
    now = datetime.utcnow()
    await sessions_col().update_one(
        {"_id": _sid(session_id)},
        {"$set": {"status": status, "completed_at": now}}
    )

    if status == SessionStatus.completed and not session.get("email_sent"):
        transcript = _build_transcript(session.get("messages", []))
        summary    = await generate_summary(transcript)
        user       = session["user"]
        sent       = send_session_summary(
            user_email=user["email"],
            user_name=user["name"],
            summary=summary,
            session_id=session_id
        )
        if sent:
            await sessions_col().update_one(
                {"_id": _sid(session_id)},
                {"$set": {"email_sent": True}}
            )


# ── PUBLIC API ───────────────────────────────────────────────────────────────

async def create_session(user: UserInfo) -> tuple[str, str]:
    """Create a new session and return (session_id, first_question_text)."""
    questions = await _get_enabled_questions()
    if not questions:
        raise ValueError("No questions configured.")

    now = datetime.utcnow()
    first_q = questions[0]["text"]

    first_bot_msg = {
        "role":       "bot",
        "text":       first_q,
        "timestamp":  now,
        "slot":       1,
        "is_followup": False
    }

    doc = {
        "user":            user.dict(),
        "status":          SessionStatus.active,
        "messages":        [first_bot_msg],
        "current_slot":    1,
        "followup_count":  0,
        "nonsense_warned": False,
        "started_at":      now,
        "last_active":     now,
        "completed_at":    None,
        "email_sent":      False
    }

    result = await sessions_col().insert_one(doc)
    return str(result.inserted_id), first_q


async def handle_reply(session_id: str, user_message: str) -> dict:
    """
    Process a user reply. Returns:
      { bot_message, session_status, current_slot, completed }
    """
    session = await _get_session(session_id)
    if not session:
        raise ValueError("Session not found.")

    # ── Check if already closed ──
    if session["status"] != SessionStatus.active:
        return {
            "bot_message":      "This session has ended.",
            "session_status":   session["status"],
            "current_slot":     session["current_slot"],
            "completed":        True
        }

    now = datetime.utcnow()

    # ── Check timeouts ──
    inactive_for = (now - session["last_active"]).total_seconds() / 60
    running_for  = (now - session["started_at"]).total_seconds() / 3600

    if inactive_for >= INACTIVITY_MINUTES:
        await _finish_session(session_id, session, SessionStatus.abandoned)
        return {
            "bot_message":    "Your session timed out due to inactivity. Please start a new enquiry.",
            "session_status": SessionStatus.abandoned,
            "current_slot":   session["current_slot"],
            "completed":      True
        }

    if running_for >= MAX_SESSION_HOURS:
        await _finish_session(session_id, session, SessionStatus.completed)
        return {
            "bot_message":    "Your session has reached the maximum duration and has been saved. Thank you!",
            "session_status": SessionStatus.completed,
            "current_slot":   session["current_slot"],
            "completed":      True
        }

    # ── Get enabled questions ──
    questions = await _get_enabled_questions()
    slot_index = session["current_slot"] - 1   # 0-based index into questions list

    # Guard: slot_index out of range means we're past last question
    if slot_index >= len(questions):
        await _finish_session(session_id, session, SessionStatus.completed)
        return {
            "bot_message":    "Thank you! Your enquiry has been recorded. We'll get back to you soon.",
            "session_status": SessionStatus.completed,
            "current_slot":   session["current_slot"],
            "completed":      True
        }

    current_question = questions[slot_index]["text"]

    # ── Save user message ──
    user_msg_doc = {
        "role":        "user",
        "text":        user_message,
        "timestamp":   now,
        "slot":        session["current_slot"],
        "is_followup": session["followup_count"] > 0
    }

    # ── Ask Gemini what to do ──
    gemini_result = await get_bot_response(
        question        = current_question,
        user_reply      = user_message,
        followup_count  = session["followup_count"],
        nonsense_warned = session["nonsense_warned"]
    )

    action   = gemini_result["action"]
    ai_reply = gemini_result["message"]

    # ── Decide next state ──
    next_slot          = session["current_slot"]
    next_followup_cnt  = session["followup_count"]
    next_nonsense_warn = session["nonsense_warned"]
    bot_text           = ""
    is_done            = False

    if action == "followup":
        next_followup_cnt += 1
        bot_text = ai_reply

    elif action == "nonsense_warn":
        next_nonsense_warn = True
        bot_text = ai_reply

    elif action in ("proceed", "nonsense_skip", "error_skip"):
        # Move to next slot
        next_slot         += 1
        next_followup_cnt  = 0
        next_nonsense_warn = False

        if next_slot - 1 >= len(questions):
            # All done
            bot_text = "Thank you for completing the enquiry! We'll review your responses and get back to you shortly."
            is_done  = True
        else:
            next_q   = questions[next_slot - 1]["text"]
            bot_text = next_q

    # ── Build bot message doc ──
    bot_msg_doc = {
        "role":        "bot",
        "text":        bot_text,
        "timestamp":   datetime.utcnow(),
        "slot":        next_slot,
        "is_followup": action == "followup"
    }

    # ── Persist to MongoDB ──
    update = {
        "$push": {"messages": {"$each": [user_msg_doc, bot_msg_doc]}},
        "$set":  {
            "current_slot":    next_slot,
            "followup_count":  next_followup_cnt,
            "nonsense_warned": next_nonsense_warn,
            "last_active":     now,
            "status":          SessionStatus.completed if is_done else SessionStatus.active
        }
    }
    await sessions_col().update_one({"_id": _sid(session_id)}, update)

    if is_done:
        # Re-fetch to get full message list for email
        updated = await _get_session(session_id)
        await _finish_session(session_id, updated, SessionStatus.completed)

    return {
        "bot_message":    bot_text,
        "session_status": SessionStatus.completed if is_done else SessionStatus.active,
        "current_slot":   next_slot,
        "completed":      is_done
    }


async def check_and_expire_sessions():
    """Called periodically to mark stale sessions as abandoned."""
    now             = datetime.utcnow()
    inactive_cutoff = now - timedelta(minutes=INACTIVITY_MINUTES)
    hard_cutoff     = now - timedelta(hours=MAX_SESSION_HOURS)

    # Abandoned due to inactivity
    await sessions_col().update_many(
        {
            "status":      SessionStatus.active,
            "last_active": {"$lt": inactive_cutoff}
        },
        {"$set": {"status": SessionStatus.abandoned, "completed_at": now}}
    )

    # Force-complete due to hard cap
    await sessions_col().update_many(
        {
            "status":     SessionStatus.active,
            "started_at": {"$lt": hard_cutoff}
        },
        {"$set": {"status": SessionStatus.completed, "completed_at": now}}
    )
