import cv2
import numpy as np

TARGET_HEIGHT = 70
MAX_PROCESSED_PIXELS = 2_000_000


def rectify_plate(crop: np.ndarray) -> np.ndarray | None:
    """Unwarp a clearly visible, convex single-line plate border.

    Return None when geometry is uncertain. Text contours, partial borders and
    already straight crops are deliberately left alone. This is an additional
    OCR view; callers must retain the original source crop as evidence.
    """
    if crop is None or crop.size == 0 or crop.ndim not in (2, 3):
        return None
    if crop.dtype != np.uint8 or (crop.ndim == 3 and crop.shape[2] != 3):
        return None
    height, width = crop.shape[:2]
    if min(height, width) < 15:
        return None
    scale = min(1.0, 1024.0 / max(height, width))
    image = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else crop
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 40, 120)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    # Resizing can soften a border until Canny leaves disconnected segments.
    # A bright plate silhouette supplies a second contour source without
    # inventing a rectangle when only character fragments are visible.
    _, silhouette = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    silhouettes, _ = cv2.findContours(silhouette, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = list(contours) + list(silhouettes)
    image_area = gray.shape[0] * gray.shape[1]
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:12]:
        area = cv2.contourArea(contour)
        if area < image_area * 0.45:
            continue
        polygon = cv2.approxPolyDP(contour, 0.025 * cv2.arcLength(contour, True), True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        points = polygon.reshape(4, 2).astype(np.float32)
        center = points.mean(axis=0)
        points = points[np.argsort(np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0]))]
        points = np.roll(points, -int(np.argmin(points.sum(axis=1))), axis=0)
        tl, tr, br, bl = points
        top, bottom = np.linalg.norm(tr - tl), np.linalg.norm(br - bl)
        left, right = np.linalg.norm(bl - tl), np.linalg.norm(br - tr)
        output_w, output_h = max(top, bottom), max(left, right)
        if min(top, bottom, left, right) < 10 or not 1.8 <= output_w / output_h <= 7.5:
            continue
        # Large internal edges are not sufficient: the quad must fill its box.
        if area / max(output_w * output_h, 1) < 0.65:
            continue
        tilt = abs(float(np.degrees(np.arctan2(tr[1] - tl[1], tr[0] - tl[0]))))
        distortion = max(top / bottom, bottom / top, left / right, right / left)
        if tilt < 3.0 and distortion < 1.08:
            continue
        out_w, out_h = max(1, int(round(output_w / scale))), max(1, int(round(output_h / scale)))
        bounded_scale = min(1.0, 1024.0 / max(out_w, out_h))
        out_w, out_h = max(1, int(out_w * bounded_scale)), max(1, int(out_h * bounded_scale))
        destination = np.float32([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]])
        matrix = cv2.getPerspectiveTransform(points / scale, destination)
        warped = cv2.warpPerspective(crop, matrix, (out_w, out_h), flags=cv2.INTER_CUBIC,
                                     borderMode=cv2.BORDER_REPLICATE)
        return cv2.copyMakeBorder(warped, 2, 2, 2, 2, cv2.BORDER_REPLICATE)
    return None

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
    if crop.shape[0] * crop.shape[1] > MAX_PROCESSED_PIXELS:
        scale = (MAX_PROCESSED_PIXELS / float(crop.shape[0] * crop.shape[1])) ** 0.5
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

