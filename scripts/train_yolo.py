import argparse
import json
from datetime import datetime
import os
import shutil
from pathlib import Path
from ultralytics import YOLO
import cv2

def main():
    base_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Train a candidate plate detector; never replace deployed weights automatically")
    parser.add_argument('--data', type=Path, default=base_dir / 'datasets/yolo_ready/data.yaml')
    parser.add_argument('--epochs', type=int, default=50)
    parser.add_argument('--device', default='cpu')
    parser.add_argument('--batch', type=int, default=8)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch < 1:
        parser.error('epochs and batch must be positive')
    data_yaml = args.data.resolve()
    run_name = 'plate_' + datetime.now().strftime('%Y%m%d_%H%M%S')
    models_dir = base_dir / 'models'
    outputs_dir = base_dir / 'outputs'
    sample_preds_dir = outputs_dir / 'sample_predictions'

    # Ensure directories exist
    models_dir.mkdir(parents=True, exist_ok=False)
    sample_preds_dir.mkdir(parents=True, exist_ok=False)

    if not data_yaml.exists():
        parser.error(f"Dataset configuration not found: {data_yaml}")

    # 1. Load a pretrained YOLOv8 model
    print("Loading YOLOv8n model...")
    model = YOLO('yolov8n.pt')

    # 2 & 3. Fine-tune on the dataset
    print(f"Starting training on {data_yaml}...")
    # Ultralytics uses batch=-1 for AutoBatch
    results = model.train(
        data=str(data_yaml),
        epochs=args.epochs,
        batch=args.batch,
        device=args.device,
        seed=args.seed,
        imgsz=640,
        project=str(outputs_dir),
        name=run_name,
        exist_ok=False
    )

    best_weights = outputs_dir / run_name / 'weights' / 'best.pt'

    # 4. Save best weights
    dest_weights = outputs_dir / run_name / 'candidate.pt'
    if best_weights.exists():
        shutil.copy(best_weights, dest_weights)
        print(f"Best weights successfully saved to {dest_weights}")
    else:
        print("Warning: best.pt not found, training may have failed or interrupted.")

    # 5. Run validation
    print("\n--- Running Validation ---")
    metrics = YOLO(str(best_weights)).val(data=str(data_yaml))

    # Extract validation metrics
    map50 = metrics.box.map50
    precision = metrics.box.mp  # Mean Precision
    recall = metrics.box.mr     # Mean Recall

    print(f"mAP@50:    {map50:.4f}")
    print(f"Precision: {precision:.4f}")
    print(f"Recall:    {recall:.4f}")
    print("--------------------------\n")

    (outputs_dir / run_name / 'metrics.json').write_text(json.dumps({
        'dataset': str(data_yaml), 'seed': args.seed, 'epochs': args.epochs,
        'map50': float(map50), 'precision': float(precision), 'recall': float(recall),
        'scope': 'plate detection only; not OCR exact-match accuracy'
    }, indent=2))

    # 6. Generate 10 sample predictions
    print("Generating sample predictions...")
    test_images_dir = base_dir / 'datasets' / 'yolo_ready' / 'test' / 'images'

    if test_images_dir.exists():
        test_images = list(test_images_dir.glob('*.*'))
        # Grab up to 10 images
        sample_images = test_images[:10]

        for img_path in sample_images:
            res = model.predict(source=str(img_path), save=False)
            for r in res:
                # plot() returns a numpy array of the image with annotations
                annotated_img = r.plot()
                save_path = sample_preds_dir / img_path.name
                cv2.imwrite(str(save_path), annotated_img)

        print(f"Saved {len(sample_images)} sample predictions to {sample_preds_dir}")
    else:
        print(f"Warning: Test images directory not found at {test_images_dir}")

if __name__ == '__main__':
    main()
