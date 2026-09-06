import asyncio
import concurrent.futures
from typing import Dict, Any, Callable
import uuid
import logging

logger = logging.getLogger(__name__)

class JobManager:
    def __init__(self, max_workers: int = 2, max_queue_size: int = 10):
        self.max_workers = max_workers
        self.max_queue_size = max_queue_size
        self.queue = asyncio.Queue(maxsize=max_queue_size)
        self.jobs: Dict[str, Dict[str, Any]] = {}
        # Bounded thread pool for CPU-bound inference operations
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
        self.workers = []
        self._running = False

    async def start(self):
        if self._running:
            return
        self._running = True
        for i in range(self.max_workers):
            task = asyncio.create_task(self._worker_loop(i))
            self.workers.append(task)
        logger.info(f"JobManager started with {self.max_workers} workers.")

    async def stop(self):
        self._running = False
        for _ in range(self.max_workers):
            await self.queue.put(None) # Sentinel to shutdown
        if self.workers:
            await asyncio.gather(*self.workers, return_exceptions=True)
        self.executor.shutdown(wait=True)
        self.workers = []
        logger.info("JobManager stopped.")

    async def submit_job(self, job_id: str, func: Callable, *args, **kwargs) -> str:
        self.jobs[job_id] = {
            "status": "queued",
            "progress": 0.0,
            "result": None,
            "error": None
        }
        try:
            await self.queue.put((job_id, func, args, kwargs))
            return job_id
        except asyncio.QueueFull:
            self.jobs[job_id]["status"] = "failed"
            self.jobs[job_id]["error"] = "Queue is full"
            raise

    async def _worker_loop(self, worker_id: int):
        while self._running:
            try:
                item = await self.queue.get()
                if item is None:
                    self.queue.task_done()
                    break
                    
                job_id, func, args, kwargs = item
                self.jobs[job_id]["status"] = "processing"
                
                try:
                    # Execute the async video processing function
                    # The function itself should use job_manager.run_in_executor for heavy CPU tasks
                    result = await func(*args, **kwargs)
                    self.jobs[job_id]["status"] = "completed"
                    self.jobs[job_id]["result"] = result
                    self.jobs[job_id]["progress"] = 1.0
                except Exception as e:
                    logger.error(f"Worker {worker_id} failed job {job_id}: {str(e)}")
                    self.jobs[job_id]["status"] = "failed"
                    self.jobs[job_id]["error"] = str(e)
                finally:
                    self.queue.task_done()
            except Exception as e:
                logger.error(f"Worker {worker_id} encountered an error: {str(e)}")

    async def run_in_executor(self, func, *args):
        """Run a CPU-bound function in the thread pool to avoid blocking the event loop."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self.executor, func, *args)

# Global singleton
job_manager = JobManager()
