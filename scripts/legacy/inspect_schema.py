import asyncio
from app.database.database import async_session_maker
from sqlalchemy import text

async def check():
    async with async_session_maker() as session:
        res = await session.execute(text("""
            SELECT column_name, is_nullable, data_type 
            FROM information_schema.columns 
            WHERE table_name = 'vehicles'
        """))
        for row in res.fetchall():
            print(f"Column: {row[0]:<20} | Nullable: {row[1]:<5} | Type: {row[2]}")

if __name__ == '__main__':
    asyncio.run(check())
