import os
from datetime import datetime
from fastapi import APIRouter, HTTPException, Depends
from bson import ObjectId

from models.schemas import AdminLoginRequest, AdminLoginResponse, QuestionUpdate
from models.database import questions_col
from utils.auth import create_token, verify_admin

router = APIRouter(prefix="/admin", tags=["admin"])


def _serialize(doc: dict) -> dict:
    doc["id"] = str(doc.pop("_id"))
    return doc


# ── AUTH ─────────────────────────────────────────────────────────────────────

@router.post("/login", response_model=AdminLoginResponse)
async def login(body: AdminLoginRequest):
    if (
        body.username != os.getenv("ADMIN_USERNAME") or
        body.password != os.getenv("ADMIN_PASSWORD")
    ):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return AdminLoginResponse(access_token=create_token())


# ── QUESTIONS ─────────────────────────────────────────────────────────────────

@router.get("/questions", dependencies=[Depends(verify_admin)])
async def get_questions():
    cursor = questions_col().find({}, sort=[("slot", 1)])
    docs   = await cursor.to_list(length=10)
    return [_serialize(d) for d in docs]


@router.patch("/questions/{slot}", dependencies=[Depends(verify_admin)])
async def update_question(slot: int, body: QuestionUpdate):
    if slot < 1 or slot > 7:
        raise HTTPException(status_code=400, detail="Slot must be between 1 and 7.")

    update_data = {}
    if body.text is not None:
        if not body.text.strip():
            raise HTTPException(status_code=400, detail="Question text cannot be empty.")
        update_data["text"] = body.text.strip()
    if body.enabled is not None:
        update_data["enabled"] = body.enabled

    if not update_data:
        raise HTTPException(status_code=400, detail="Nothing to update.")

    update_data["updated_at"] = datetime.utcnow()

    result = await questions_col().update_one(
        {"slot": slot},
        {"$set": update_data}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Question slot not found.")

    updated = await questions_col().find_one({"slot": slot})
    return _serialize(updated)


# ── SESSIONS (read-only view for admin) ───────────────────────────────────────

@router.get("/sessions", dependencies=[Depends(verify_admin)])
async def get_sessions(status: str = None, limit: int = 50):
    from models.database import sessions_col
    query = {}
    if status:
        query["status"] = status
    cursor = sessions_col().find(query, sort=[("started_at", -1)]).limit(limit)
    docs   = await cursor.to_list(length=limit)
    for d in docs:
        d["id"] = str(d.pop("_id"))
    return docs


@router.get("/sessions/{session_id}", dependencies=[Depends(verify_admin)])
async def get_session(session_id: str):
    from models.database import sessions_col
    doc = await sessions_col().find_one({"_id": ObjectId(session_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="Session not found.")
    doc["id"] = str(doc.pop("_id"))
    return doc
