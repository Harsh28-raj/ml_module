from typing import Dict, Tuple

# Mock dictionary for demonstration of SIH requirements. 
# In production, this would be queried from PostgreSQL camera registry.

CAMERA_REGISTRY: Dict[str, Dict[str, float]] = {
    "CAM_01": {"lat": 28.7041, "lng": 77.1025},
    "CAM_02": {"lat": 28.7052, "lng": 77.1035},
    "CAM_03": {"lat": 28.7063, "lng": 77.1045},
    "CAM_04": {"lat": 28.7074, "lng": 77.1055},
    "CAM_05": {"lat": 28.7085, "lng": 77.1065},
    "CAM_BENCHMARK": {"lat": 28.7041, "lng": 77.1025}
}

def get_camera_coordinates(camera_id: str) -> Dict[str, float]:
    """Retrieve GPS coordinates for a camera."""
    return CAMERA_REGISTRY.get(camera_id, {"lat": 0.0, "lng": 0.0})
