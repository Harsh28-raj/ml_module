import os
import xml.etree.ElementTree as ET
import random
import shutil
import yaml
from pathlib import Path

# Set random seed for reproducibility
random.seed(42)

def convert_voc_to_yolo(xml_file):
    """Converts Pascal VOC XML annotations to YOLO format."""
    try:
        tree = ET.parse(xml_file)
        root = tree.getroot()
    except Exception as e:
        print(f"Error parsing {xml_file}: {e}")
        return []
    
    size_elem = root.find('size')
    if size_elem is None:
        return []
        
    w = float(size_elem.find('width').text)
    h = float(size_elem.find('height').text)
    
    if w == 0 or h == 0:
        return []
        
    yolo_labels = []
    
    for obj in root.findall('object'):
        cls_id = 0 # Only one class: license_plate
        
        xmlbox = obj.find('bndbox')
        if xmlbox is None:
            continue
            
        xmin = float(xmlbox.find('xmin').text)
        xmax = float(xmlbox.find('xmax').text)
        ymin = float(xmlbox.find('ymin').text)
        ymax = float(xmlbox.find('ymax').text)
        
        # YOLO format requires normalized center x, center y, width, and height
        x_center = (xmin + xmax) / 2.0 / w
        y_center = (ymin + ymax) / 2.0 / h
        width = (xmax - xmin) / w
        height = (ymax - ymin) / h
        
        # Ensure values are strictly between 0 and 1
        x_center = max(0.0, min(1.0, x_center))
        y_center = max(0.0, min(1.0, y_center))
        width = max(0.0, min(1.0, width))
        height = max(0.0, min(1.0, height))
        
        yolo_labels.append(f"{cls_id} {x_center:.6f} {y_center:.6f} {width:.6f} {height:.6f}")
        
    return yolo_labels

def main():
    base_dir = Path(__file__).resolve().parent.parent
    primary_dir = base_dir / 'datasets' / 'indian_plates_primary'
    yolo_dir = base_dir / 'datasets' / 'yolo_ready'
    
    if yolo_dir.exists():
        shutil.rmtree(yolo_dir)
        
    splits = ['train', 'val', 'test']
    for split in splits:
        (yolo_dir / split / 'images').mkdir(parents=True, exist_ok=True)
        (yolo_dir / split / 'labels').mkdir(parents=True, exist_ok=True)
        
    # Find all images and xmls recursively (since dataset structure is a bit messy)
    image_paths = {p.stem: p for p in primary_dir.rglob('*.jpg')}
    xml_paths = {p.stem: p for p in primary_dir.rglob('*.xml')}
    
    # Match them by base name
    valid_pairs = []
    for stem, xml_path in xml_paths.items():
        if stem in image_paths:
            valid_pairs.append((xml_path, image_paths[stem]))
            
    print(f"Found {len(valid_pairs)} valid image-annotation pairs.")
    if not valid_pairs:
        print("No valid pairs found. Please check the dataset directory structure.")
        return
        
    # Shuffle and split (80/10/10)
    random.shuffle(valid_pairs)
    total = len(valid_pairs)
    train_end = int(total * 0.8)
    val_end = int(total * 0.9)
    
    splits_data = {
        'train': valid_pairs[:train_end],
        'val': valid_pairs[train_end:val_end],
        'test': valid_pairs[val_end:]
    }
    
    for split, pairs in splits_data.items():
        print(f"Processing {split}: {len(pairs)} files")
        for xml_path, img_path in pairs:
            # Copy image
            dest_img = yolo_dir / split / 'images' / img_path.name
            shutil.copy(img_path, dest_img)
            
            # Process label
            labels = convert_voc_to_yolo(xml_path)
            
            dest_label = yolo_dir / split / 'labels' / f"{img_path.stem}.txt"
            with open(dest_label, 'w') as f:
                f.write('\n'.join(labels))
                
    # Create data.yaml
    yaml_content = {
        'path': str(yolo_dir.absolute()).replace('\\', '/'), # Use forward slashes for cross-platform compatibility
        'train': 'train/images',
        'val': 'val/images',
        'test': 'test/images',
        'nc': 1,
        'names': ['license_plate']
    }
    
    with open(yolo_dir / 'data.yaml', 'w') as f:
        yaml.dump(yaml_content, f, default_flow_style=False, sort_keys=False)
        
    print(f"Dataset preparation complete! YOLO-ready data saved to {yolo_dir}")

if __name__ == '__main__':
    main()
