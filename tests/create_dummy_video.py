import cv2
import numpy as np

def create_synthetic_video(output_path="tests/dummy_video.mp4", num_frames=30, fps=10):
    width, height = 640, 480
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))
    
    for i in range(num_frames):
        # Create a blank white image
        frame = np.ones((height, width, 3), dtype=np.uint8) * 255
        
        # Vehicle (moving rectangle)
        # It moves from x=0 to x=300
        x1 = i * 10
        y1 = 200
        x2 = x1 + 200
        y2 = y1 + 100
        
        # Draw vehicle
        cv2.rectangle(frame, (x1, y1), (x2, y2), (200, 0, 0), -1)
        
        # Draw "plate"
        px1 = x1 + 50
        py1 = y1 + 40
        px2 = px1 + 100
        py2 = py1 + 40
        cv2.rectangle(frame, (px1, py1), (px2, py2), (0, 0, 0), -1)
        
        # Draw text (license plate)
        # To simulate sharpness, we blur it based on the frame index
        # Middle frames (10-20) are sharp, outer are blurry
        dist_from_center = abs(15 - i)
        blur_amount = dist_from_center * 2 + 1
        
        plate_frame = np.ones((40, 100, 3), dtype=np.uint8) * 255
        cv2.putText(plate_frame, "MH12DE1433", (5, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 2)
        
        if blur_amount > 1:
            plate_frame = cv2.GaussianBlur(plate_frame, (blur_amount, blur_amount), 0)
            
        frame[py1:py2, px1:px2] = plate_frame
        
        out.write(frame)
        
    out.release()
    print(f"Saved {output_path}")

if __name__ == "__main__":
    create_synthetic_video()
