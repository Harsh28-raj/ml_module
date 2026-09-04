import os
import shutil
import random
from pathlib import Path

# Set random seed for reproducibility
random.seed(42)

def main():
    base_dir = Path(__file__).resolve().parent.parent
    secondary_dir = base_dir / 'datasets' / 'indian_plates_secondary'
    yolo_dir = base_dir / 'datasets' / 'yolo_ready'
    
    # 1. Gather unique PNG files from secondary dataset
    # We use file names to filter out duplicates since 'in/in' and 'Indian Plates/positive' might have overlaps.
    all_pngs = {}
    for p in secondary_dir.rglob('*.png'):
        if p.name not in all_pngs:
            all_pngs[p.name] = p
            
    unique_pngs = list(all_pngs.values())
    print(f"Found {len(unique_pngs)} unique images in secondary dataset.")
    
    if not unique_pngs:
        return
        
    # 2. Shuffle and split 80/10/10
    random.shuffle(unique_pngs)
    total = len(unique_pngs)
    train_end = int(total * 0.8)
    val_end = int(total * 0.9)
    
    splits_data = {
        'train': unique_pngs[:train_end],
        'val': unique_pngs[train_end:val_end],
        'test': unique_pngs[val_end:]
    }
    
    # 3. Merge into YOLO dataset
    for split, paths in splits_data.items():
        print(f"Merging {len(paths)} files into {split} split...")
        img_dir = yolo_dir / split / 'images'
        lbl_dir = yolo_dir / split / 'labels'
        
        # Ensure directories exist
        img_dir.mkdir(parents=True, exist_ok=True)
        lbl_dir.mkdir(parents=True, exist_ok=True)
        
        for p in paths:
            # Prefix filename to ensure NO overwriting of primary dataset
            new_stem = f"sec_{p.stem}"
            dest_img = img_dir / f"{new_stem}{p.suffix}"
            dest_lbl = lbl_dir / f"{new_stem}.txt"
            
            # If for some reason it exists, just skip or append something else, but 'sec_' should be safe
            if not dest_img.exists():
                shutil.copy(p, dest_img)
                
            # The secondary dataset images are all cropped license plates.
            # So the bounding box is the entire image.
            # YOLO format: class x_center y_center width height
            label_content = "0 0.500000 0.500000 1.000000 1.000000\n"
            
            with open(dest_lbl, 'w') as f:
                f.write(label_content)
                
    # 4. Print summary of total images per split
    print("\n--- Summary After Merge ---")
    for split in ['train', 'val', 'test']:
        img_dir = yolo_dir / split / 'images'
        if img_dir.exists():
            count = len(list(img_dir.glob('*.*')))
            print(f"Total images in '{split}': {count}")
        else:
            print(f"Total images in '{split}': 0")

if __name__ == '__main__':
    main()
