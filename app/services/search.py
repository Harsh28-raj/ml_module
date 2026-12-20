import re
from typing import Dict, Any, List, Set
from datetime import datetime, timezone
import logging
import time

logger = logging.getLogger(__name__)

class ActiveSearchManager:
    def __init__(self):
        # Store active searches. In a multi-worker setup, use Redis. 
        # Here we use in-memory dict for the bounded setup.
        # Key: normalized plate -> Value: Set of subscriber/job IDs
        self.active_targets: Dict[str, Set[str]] = {}
        self.expires_at = {}
        
    def normalize_plate(self, plate: str) -> str:
        """Normalize plate by removing spaces, special chars and converting to uppercase."""
        if not plate:
            return ""
        return re.sub(r'[^A-Z0-9]', '', plate.upper())
        
    def add_target(self, plate: str, subscriber_id: str = "global"):
        self._expire()
        norm = self.normalize_plate(plate)
        if not norm:
            return
        if norm not in self.active_targets:
            self.active_targets[norm] = set()
        self.active_targets[norm].add(subscriber_id)
        self.expires_at[(norm, subscriber_id)] = time.monotonic() + 600
        logger.info(f"Added active search target: {norm} (subscriber: {subscriber_id})")
        
    def remove_target(self, plate: str, subscriber_id: str = "global"):
        norm = self.normalize_plate(plate)
        self.expires_at.pop((norm, subscriber_id), None)
        if norm in self.active_targets:
            self.active_targets[norm].discard(subscriber_id)
            if not self.active_targets[norm]:
                del self.active_targets[norm]
        logger.info(f"Removed active search target: {norm} (subscriber: {subscriber_id})")
        
    def is_target(self, plate: str) -> bool:
        self._expire()
        if not plate:
            return False
        return self.normalize_plate(plate) in self.active_targets

    def _expire(self):
        now = time.monotonic()
        for (plate, subscriber), expiry in list(self.expires_at.items()):
            if expiry <= now:
                self.remove_target(plate, subscriber)

search_manager = ActiveSearchManager()
