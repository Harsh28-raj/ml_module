import asyncio
import os
import sys

# Add current directory to path
sys.path.insert(0, os.path.abspath('.'))

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from app.database.database import get_db, async_session_maker
from app.database.models import Alert
from app.api.v1.alerts import format_alert

async def test_db():
    try:
        async with async_session_maker() as db:
            result = await db.execute(select(Alert).order_by(Alert.created_at.desc()).offset(0).limit(50))
            alerts = result.scalars().all()
            formatted = [format_alert(a) for a in alerts]
            print(f"Success! Found {len(formatted)} alerts.")
            if formatted:
                print(formatted[0])
    except Exception as e:
        import traceback
        traceback.print_exc()

asyncio.run(test_db())
