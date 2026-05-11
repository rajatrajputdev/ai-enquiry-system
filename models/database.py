from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import ASCENDING
import os

_client: AsyncIOMotorClient = None


def get_client() -> AsyncIOMotorClient:
    global _client
    if _client is None:
        _client = AsyncIOMotorClient(os.getenv("MONGO_URI"))
    return _client


def get_db():
    return get_client()[os.getenv("MONGO_DB_NAME", "enquiry_system")]


def sessions_col():
    return get_db()["sessions"]


def questions_col():
    return get_db()["questions"]


async def init_db():
    """Create indexes and seed default questions if the collection is empty."""
    db = get_db()

    # Indexes
    await db["sessions"].create_index([("last_active", ASCENDING)])
    await db["sessions"].create_index([("status", ASCENDING)])
    await db["questions"].create_index([("slot", ASCENDING)], unique=True)

    # Seed 7 default question slots if not already present
    count = await db["questions"].count_documents({})
    if count == 0:
        defaults = [
            {"slot": 1, "text": "What is your name and the company you represent?", "enabled": True},
            {"slot": 2, "text": "What product or service are you enquiring about?", "enabled": True},
            {"slot": 3, "text": "What is the primary goal or problem you want to solve?", "enabled": True},
            {"slot": 4, "text": "What is your expected timeline for this project?", "enabled": True},
            {"slot": 5, "text": "What is your approximate budget range?", "enabled": True},
            {"slot": 6, "text": "Have you worked with a similar service provider before?", "enabled": True},
            {"slot": 7, "text": "Is there anything else you would like us to know?", "enabled": True},
        ]
        from datetime import datetime
        for q in defaults:
            q["updated_at"] = datetime.utcnow()
        await db["questions"].insert_many(defaults)
