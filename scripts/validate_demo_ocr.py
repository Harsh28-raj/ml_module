"""Run actual detection/tracking/OCR on local clips without creating database records.

Usage: python -m scripts.validate_demo_ocr [--videos PATH] [--expected PLATE]
Re-ID is disabled: this is an OCR regression check, not a complete system benchmark.
"""
import argparse
import asyncio
import json
from pathlib import Path


async def evaluate(args):
    from app.config import settings
    from app.ml.pipeline import MLPipeline
    from app.ml.video_processor import VideoProcessor

    videos = sorted(args.videos.glob('*.mp4'))
    if not videos:
        raise ValueError(f'No MP4 files in {args.videos}')
    pipeline = MLPipeline({'device': settings.DEVICE, 'yolo_model_path': settings.YOLO_MODEL_PATH,
                           'tracking_enabled': True, 'ocr_enabled': True, 'reid_enabled': False})
    report = {'scope': 'local video detection, tracking and OCR; no Re-ID or database writes',
              'expected': args.expected, 'videos': []}
    for index, path in enumerate(videos, 1):
        processor = VideoProcessor(pipeline.for_video(), process_every_frame=True,
                                   max_frames=0, source='demo')
        result = await processor.process_video(str(path), f'CAM_{index:02d}')
        row = {'file': path.name, 'result': result}
        if args.expected:
            row['exact_match'] = result['best_plate'] == args.expected
        report['videos'].append(row)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps({'file': path.name, 'plate': result['best_plate'],
                          'frames': result['frames_processed'], 'ocr_attempts': result['ocr_attempts'],
                          'seconds': round(result['total_processing_ms'] / 1000, 1),
                          'tracks': [{k: t['plate'].get(k) for k in
                                      ['text', 'candidate_text', 'status', 'support', 'agreement']}
                                     for t in result['tracks']]}), flush=True)
    print(f'Report: {args.output}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--videos', type=Path, default=Path('../frontend/src/assets/demo'))
    parser.add_argument('--output', type=Path, default=Path('outputs/ocr_review/video_results.json'))
    parser.add_argument('--expected', help='Verified ground truth; never used by recognition')
    asyncio.run(evaluate(parser.parse_args()))
