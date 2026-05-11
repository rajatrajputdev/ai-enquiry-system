import os
import asyncio
from typing import Optional
from google import genai

_client: genai.Client = None

def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    return _client


FOLLOWUP_PROMPT = """\
You are an AI assistant helping collect enquiry information from a user.

The user was asked this question:
QUESTION: {question}

The user replied:
REPLY: {reply}

Analyse the reply carefully and respond with EXACTLY one of these three options:

1. If the reply is a clear, complete, and relevant answer → respond with only the word: PROCEED

2. If the reply is gibberish, random characters, completely off-topic, or makes no sense as an answer to the question → respond with only the word: NONSENSE

3. If the reply is on-topic but vague, incomplete, or missing important detail → respond with a single concise follow-up question to get the missing information.

IMPORTANT RULES:
- Your entire response must be either "PROCEED", "NONSENSE", or a single follow-up question.
- Do NOT include any explanation, preamble, or punctuation after PROCEED or NONSENSE.
- Do NOT repeat the original question.
- A very short but clear answer (e.g. "yes", "no", "not sure", "around 50k") counts as PROCEED.
- Only ask for ONE piece of missing information per follow-up.
"""

NONSENSE_CLARITY_PROMPT = """\
You are an enquiry assistant. The user was asked:
"{question}"

They gave an irrelevant response. Write one short, polite sentence asking them to please answer the question.
Do not repeat the question word for word. Keep it under 20 words.
"""

SUMMARY_PROMPT = """\
You are a professional assistant. Below is a completed enquiry session transcript.
Write a clean, professional plain-text summary suitable for an email body.
Use clear headings for each topic. Be concise but complete.

Transcript:
{transcript}
"""


def _sync_call(prompt: str, max_tokens: int = 256) -> Optional[str]:
    """Synchronous Gemini call using google-genai SDK."""
    try:
        client = _get_client()
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        return response.text.strip()
    except Exception as e:
        print(f"[GEMINI ERROR] {type(e).__name__}: {e}")
        return None


async def _call_gemini(prompt: str, timeout: int = 20) -> Optional[str]:
    """Async wrapper - runs sync SDK call in executor."""
    loop = asyncio.get_event_loop()
    try:
        result = await asyncio.wait_for(
            loop.run_in_executor(None, lambda: _sync_call(prompt)),
            timeout=timeout
        )
        return result
    except asyncio.TimeoutError:
        print("[GEMINI ERROR] Timeout")
        return None
    except Exception as e:
        print(f"[GEMINI ERROR] {type(e).__name__}: {e}")
        return None


def _parse_action(result: str) -> str:
    clean = result.strip().upper().rstrip(".!,")
    if clean == "PROCEED":
        return "proceed"
    if clean == "NONSENSE":
        return "nonsense"
    return "followup"


async def get_bot_response(
    question: str,
    user_reply: str,
    followup_count: int,
    nonsense_warned: bool
) -> dict:
    prompt = FOLLOWUP_PROMPT.format(question=question, reply=user_reply)
    result = await _call_gemini(prompt)

    if result is None:
        print("[GEMINI] First call failed, retrying...")
        result = await _call_gemini(prompt)

    if result is None:
        print("[GEMINI] Both calls failed, using error_skip")
        return {"action": "error_skip", "message": None}

    print(f"[GEMINI RAW] {repr(result)}")
    action = _parse_action(result)

    if action == "proceed":
        return {"action": "proceed", "message": None}

    if action == "nonsense":
        if nonsense_warned:
            return {"action": "nonsense_skip", "message": None}
        warn_prompt = NONSENSE_CLARITY_PROMPT.format(question=question)
        warn_msg = await _call_gemini(warn_prompt) or "Could you please answer the question above?"
        return {"action": "nonsense_warn", "message": warn_msg}

    if followup_count >= 3:
        return {"action": "proceed", "message": None}

    return {"action": "followup", "message": result}


async def generate_summary(transcript: str) -> str:
    prompt = SUMMARY_PROMPT.format(transcript=transcript)
    result = await _call_gemini(prompt, timeout=30)
    return result or transcript