"""Export one job's recorded crossing events to a new local CSV file."""
import argparse
import asyncio
import csv
from pathlib import Path


async def export(job_id: str, clip: str, output: Path):
    from sqlalchemy import select
    from app.database.database import async_session_maker
    from app.database.models import LineCrossing

    async with async_session_maker() as db:
        events = (await db.execute(select(LineCrossing.line_id, LineCrossing.direction,
                                          LineCrossing.video_time)
                  .where(LineCrossing.job_id == job_id)
                  .order_by(LineCrossing.video_time, LineCrossing.id))).all()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8', newline='') as target:
        writer = csv.writer(target)
        writer.writerow(['clip', 'line', 'direction', 'time_seconds'])
        writer.writerows((clip, event.line_id, event.direction, event.video_time) for event in events)
    return len(events)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job-id', required=True)
    parser.add_argument('--clip', required=True, help='Ground-truth clip identifier for this job')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not args.job_id.strip() or not args.clip.strip():
        parser.error('Job ID and clip identifier cannot be empty')
    try:
        count = asyncio.run(export(args.job_id, args.clip, args.output))
    except FileExistsError:
        parser.error('Output already exists; choose a new file')
    print(f'Exported {count} crossing events. Confirm the job and clip before evaluation.')


if __name__ == '__main__':
    main()
