from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime
from enum import Enum


# ── ENUMS ──────────────────────────────────────────────────────────────────

class SessionStatus(str, Enum):
    active    = "active"
    abandoned = "abandoned"
    completed = "completed"


# ── QUESTION SCHEMAS ────────────────────────────────────────────────────────

class QuestionDoc(BaseModel):
    """Stored in MongoDB 'questions' collection."""
    slot: int                      # 1–7, fixed
    text: str                      # The pre-set question text
    enabled: bool = True           # Admin can disable a slot
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class QuestionUpdate(BaseModel):
    text: Optional[str] = None
    enabled: Optional[bool] = None


# ── MESSAGE SCHEMAS ─────────────────────────────────────────────────────────

class Message(BaseModel):
    role: str                      # "bot" | "user"
    text: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    slot: int                      # which pre-set question slot this belongs to
    is_followup: bool = False      # True if this is an AI-generated follow-up


# ── SESSION SCHEMAS ─────────────────────────────────────────────────────────

class UserInfo(BaseModel):
    name: str
    email: EmailStr
    phone: Optional[str] = None


class SessionDoc(BaseModel):
    """Stored in MongoDB 'sessions' collection."""
    user: UserInfo
    status: SessionStatus = SessionStatus.active
    messages: List[Message] = []

    current_slot: int = 1          # which pre-set question we're on (1–7)
    followup_count: int = 0        # follow-ups asked for current slot (max 3)
    nonsense_warned: bool = False  # whether we already asked for clarity once

    started_at: datetime  = Field(default_factory=datetime.utcnow)
    last_active: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None

    email_sent: bool = False       # guard so we don't double-send


# ── REQUEST / RESPONSE BODIES ───────────────────────────────────────────────

class StartSessionRequest(BaseModel):
    name: str
    email: EmailStr
    phone: Optional[str] = None


class StartSessionResponse(BaseModel):
    session_id: str
    first_question: str


class ReplyRequest(BaseModel):
    session_id: str
    message: str


class ReplyResponse(BaseModel):
    bot_message: str
    session_status: SessionStatus
    current_slot: int
    completed: bool = False


# ── ADMIN SCHEMAS ───────────────────────────────────────────────────────────

class AdminLoginRequest(BaseModel):
    username: str
    password: str


class AdminLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
