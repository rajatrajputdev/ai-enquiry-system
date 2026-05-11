from fastapi import APIRouter, HTTPException
from models.schemas import (
    StartSessionRequest, StartSessionResponse,
    ReplyRequest, ReplyResponse, UserInfo
)
from services.session import create_session, handle_reply

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/start", response_model=StartSessionResponse)
async def start_session(body: StartSessionRequest):
    try:
        user = UserInfo(name=body.name, email=body.email, phone=body.phone)
        session_id, first_question = await create_session(user)
        return StartSessionResponse(session_id=session_id, first_question=first_question)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/reply", response_model=ReplyResponse)
async def reply(body: ReplyRequest):
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    try:
        result = await handle_reply(body.session_id, body.message.strip())
        return ReplyResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
