import asyncio
from collections import defaultdict
from typing import Callable, Any, Dict, List

class EventBus:
    def __init__(self):
        self._subscribers: Dict[str, List[Callable]] = defaultdict(list)
        
    def subscribe(self, event_type: str, handler: Callable):
        """Subscribe an async handler to a specific event type."""
        self._subscribers[event_type].append(handler)
        
    async def publish(self, event_type: str, event_data: Any):
        """Publish an event to all subscribed handlers asynchronously."""
        if event_type in self._subscribers:
            tasks = [
                asyncio.create_task(handler(event_data)) 
                for handler in self._subscribers[event_type]
            ]
            if tasks:
                # Await every handler, then propagate failures so a video job cannot
                # report success when its observations failed to persist.
                results = await asyncio.gather(*tasks, return_exceptions=True)
                for result in results:
                    if isinstance(result, BaseException):
                        raise result

# Global event bus instance for the application
event_bus = EventBus()
