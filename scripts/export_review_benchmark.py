"""Export reviewed source plate crops for local OCR evaluation.

python -m scripts.export_review_benchmark --output outputs/review_dataset
Only verified labels with saved source images are exported. This is an evaluation
collection, not an independent held-out accuracy claim. Keep vehicles/clips out
of both training and evaluation when building a real benchmark split.
"""
import argparse
import asyncio
import base64
import hashlib
import json
from pathlib import Path


async def export(destination: Path):
    # A fresh directory protects all existing images and manifests.
    destination.mkdir(parents=True, exist_ok=False)
    from sqlalchemy import select
    from app.database.database import async_session_maker
    from app.database.models import Detection
    cases, hashes = [], set()
    skipped = duplicates = 0
    async with async_session_maker() as db:
        rows = await db.scalars(select(Detection).where(Detection.review_status == 'verified',
                                                       Detection.verified_plate.is_not(None))
                                .order_by(Detection.id))
        for row in rows:
            image = (row.plate_evidence or {}).get('crop_image', '')
            if not image.startswith('data:image/jpeg;base64,'):
                skipped += 1
                continue
            content = base64.b64decode(image.split(',', 1)[1], validate=True)
            digest = hashlib.sha256(content).hexdigest()
            duplicate = digest in hashes
            duplicates += int(duplicate)
            hashes.add(digest)
            # Use only a content hash in paths; database input cannot select a path.
            filename = digest + '.jpg'
            if not duplicate:
                with (destination / filename).open('xb') as output:
                    output.write(content)
            cases.append({'file': filename, 'plate': row.verified_plate, 'sha256': digest,
                          'detection_id': row.id, 'camera_id': row.camera_id,
                          'group': row.vehicle_id or None,
                          'review_version': row.review_version})
    manifest = {'stage': 'OCR on reviewed source plate crops', 'images': cases,
                'skipped_missing_image': skipped, 'duplicate_image_reviews': duplicates,
                'warning': 'Resolve duplicate or conflicting reviews and assign independently checked vehicle/clip groups before splitting. Vehicle IDs may not link the same vehicle across cameras. Not an independent held-out test set.'}
    (destination / 'labels.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(f'Exported {len(cases)} reviewed crops; missing images {skipped}; duplicate image reviews {duplicates}. Labels: {destination / "labels.json"}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('outputs/review_dataset'))
    asyncio.run(export(parser.parse_args().output))
