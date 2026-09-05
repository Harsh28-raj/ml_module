import cv2

UPSCALE_FACTOR = 3
MAX_PROCESSED_PIXELS = 2_000_000

def preprocess_crop(crop):
    """Upscale, grayscale, contrast-equalise and denoise a plate crop."""
    height, width = crop.shape[:2]

    scale = min(UPSCALE_FACTOR, (MAX_PROCESSED_PIXELS / (width * height)) ** 0.5)
    if scale != 1:
        crop = cv2.resize(crop, None, fx=scale, fy=scale,
                          interpolation=cv2.INTER_CUBIC)

    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    equalised = clahe.apply(gray)

    return cv2.fastNlMeansDenoising(equalised, None, 10, 7, 21)
