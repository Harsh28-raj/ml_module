import cv2
import numpy as np

TARGET_HEIGHT = 70
MAX_PROCESSED_PIXELS = 2_000_000

def preprocess_crop(crop: np.ndarray) -> np.ndarray:
    """
    Upscale, grayscale, contrast-equalise (CLAHE), bilateral filter and sharpen a plate crop.
    Preserves crisp character strokes for high OCR accuracy on Indian plates.
    """
    if crop is None or crop.size == 0:
        return crop

    height, width = crop.shape[:2]
    if height == 0 or width == 0:
        return crop

    # Ensure minimum height for character legibility
    if height < TARGET_HEIGHT:
        scale = TARGET_HEIGHT / float(height)
        new_w = max(1, int(width * scale))
        crop = cv2.resize(crop, (new_w, TARGET_HEIGHT), interpolation=cv2.INTER_CUBIC)
    elif width * height > MAX_PROCESSED_PIXELS:
        scale = (MAX_PROCESSED_PIXELS / float(width * height)) ** 0.5
        crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    if len(crop.shape) == 3:
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    else:
        gray = crop

    # CLAHE for dynamic local contrast enhancement
    clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    equalised = clahe.apply(gray)

    # Bilateral filter removes noise while keeping high-gradient character edges sharp
    filtered = cv2.bilateralFilter(equalised, 9, 75, 75)

    # Slight unsharp mask / sharpening to accentuate character strokes
    kernel = np.array([[0, -0.5, 0], [-0.5, 3.0, -0.5], [0, -0.5, 0]], dtype=np.float32)
    sharpened = cv2.filter2D(filtered, -1, kernel)

    return sharpened

