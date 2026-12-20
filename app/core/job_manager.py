import asyncio
import concurrent.futures
from typing import Dict, Any, Callable
import uuid
import logging
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)


class JobCancelled(Exception):
    """Cooperative cancellation after in-flight inference has safely returned."""


def utcnow():
    return datetime.now(timezone.utc).isoformat()

class JobManager:
    def __init__(self, max_workers: int = 2, max_queue_size: int = 10, storage_dir=None,
                 upload_root=None, retry_retention_hours=24):
        self.storage_dir = Path(storage_dir) if storage_dir else None
        self.metadata = {}
        self.recover = None
        self.upload_root = Path(upload_root).resolve() if upload_root else None
        self.retry_retention_seconds = max(0, retry_retention_hours * 3600)
        self.max_workers = max_workers
        self.max_queue_size = max_queue_size
        self.queue = asyncio.Queue(maxsize=max_queue_size)
        self.jobs: Dict[str, Dict[str, Any]] = {}
        # Bounded thread pool for CPU-bound inference operations
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
        self.workers = []
        self._running = False
        self._cleanup_task = None

    async def start(self):
        if self._running:
            return
        self._running = True
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers)
        for i in range(self.max_workers):
            task = asyncio.create_task(self._worker_loop(i))
            self.workers.append(task)
        logger.info(f"JobManager started with {self.max_workers} workers.")
        if self.storage_dir:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            for path in self.storage_dir.glob('*.json'):
                record = json.loads(path.read_text())
                job_id = path.stem
                self.jobs[job_id] = record['job']
                self.metadata[job_id] = record.get('metadata')
                if self.jobs[job_id]['status'] in ('queued', 'processing'):
                    if not self.recover or not self.metadata[job_id]:
                        self.jobs[job_id].update(status='failed', error='Recovery metadata unavailable')
                        self._save(job_id)
                    else:
                        self.jobs[job_id]['status'] = 'queued'
                        await self.queue.put((job_id, self.recover, (job_id, self.metadata[job_id]), {}))
        self.prune_expired_inputs()
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())

    async def _cleanup_loop(self):
        while self._running:
            await asyncio.sleep(300)
            try:
                self.prune_expired_inputs()
            except OSError:
                logger.exception('Could not prune expired failed-job inputs')

    def _save(self, job_id):
        if not self.storage_dir:
            return
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        path = self.storage_dir / (job_id + '.json')
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps({'job': self.jobs[job_id], 'metadata': self.metadata.get(job_id)}))
        os.replace(temporary, path)

    async def stop(self):
        if not self._running:
            return
        self._running = False
        if self._cleanup_task:
            self._cleanup_task.cancel()
            await asyncio.gather(self._cleanup_task, return_exceptions=True)
            self._cleanup_task = None
        for _ in range(self.max_workers):
            await self.queue.put(None) # Sentinel to shutdown
        if self.workers:
            await asyncio.gather(*self.workers, return_exceptions=True)
        self.executor.shutdown(wait=True)
        self.workers = []
        logger.info("JobManager stopped.")

    async def submit_job(self, job_id: str, func: Callable, *args, recovery_metadata=None, **kwargs) -> str:
        if not self._running:
            raise RuntimeError("Job manager is not running")
        if job_id in self.jobs:
            raise ValueError('Job ID already exists')
        self.prune_expired_inputs()
        self.jobs[job_id] = {
            "status": "queued",
            "progress": 0.0,
            "result": None,
            "error": None,
            "created_at": utcnow(), "started_at": None, "finished_at": None,
            "cancel_requested": False, "phase": "queued",
            "attempt": 1, "attempt_history": [],
        }
        self.metadata[job_id] = recovery_metadata
        self._save(job_id)
        try:
            self.queue.put_nowait((job_id, func, args, kwargs))
            return job_id
        except asyncio.QueueFull:
            self.jobs[job_id]["status"] = "failed"
            self.jobs[job_id]["error"] = "Queue is full"
            self._save(job_id)
            raise

    def request_cancel(self, job_id):
        job = self.jobs[job_id]
        if job['status'] not in ('queued', 'processing'):
            raise ValueError('Only queued or processing jobs can be cancelled')
        job['cancel_requested'] = True
        job['phase'] = 'cancelling'
        self._save(job_id)

    def check_cancelled(self, job_id):
        if job_id and self.jobs.get(job_id, {}).get('cancel_requested'):
            raise JobCancelled('Cancelled by operator')

    def update_progress(self, job_id, progress, phase):
        if job_id and job_id in self.jobs:
            self.jobs[job_id]['progress'] = max(0.0, min(float(progress), 0.99))
            self.jobs[job_id]['phase'] = phase
            # Progress is transient; terminal state is always saved by the worker.

    def input_path(self, job_id):
        path = (self.metadata.get(job_id) or {}).get('path')
        if not path:
            return None
        resolved = Path(path).resolve()
        if self.upload_root and not resolved.is_relative_to(self.upload_root):
            return None
        return resolved if resolved.is_file() else None

    def retry_available(self, job_id):
        path = self.input_path(job_id)
        return bool(self.jobs[job_id]['status'] == 'failed' and path and
                    time.time() - path.stat().st_mtime < self.retry_retention_seconds)

    def discard_input(self, job_id):
        if self.jobs[job_id]['status'] != 'failed':
            raise ValueError('Only a failed job input can be discarded')
        path = self.input_path(job_id)
        if path is None:
            raise ValueError('No retained input is available')
        path.unlink()
        self.jobs[job_id]['input_discarded_at'] = utcnow()
        self._save(job_id)

    def prune_expired_inputs(self):
        removed = 0
        for job_id, job in self.jobs.items():
            if job['status'] != 'failed':
                continue
            path = self.input_path(job_id)
            if path and time.time() - path.stat().st_mtime >= self.retry_retention_seconds:
                path.unlink()
                job['input_expired_at'] = utcnow()
                self._save(job_id)
                removed += 1
        return removed

    async def retry_job(self, job_id, func, *args):
        if not self._running:
            raise RuntimeError('Job manager is not running')
        if not self.retry_available(job_id):
            raise ValueError('Retry input is unavailable or expired; upload the video again')
        if self.queue.full():
            raise asyncio.QueueFull()
        job = self.jobs[job_id]
        history = job.get('attempt_history', [])
        history.append({'attempt': job.get('attempt', 1), 'error': job.get('error'),
                        'finished_at': job.get('finished_at')})
        job.update(status='queued', phase='queued', progress=0.0, result=None, error=None,
                   started_at=None, finished_at=None, cancel_requested=False,
                   attempt=job.get('attempt', 1) + 1, attempt_history=history[-10:])
        self._save(job_id)
        self.queue.put_nowait((job_id, func, args, {}))

    async def _worker_loop(self, worker_id: int):
        while True:
            try:
                item = await self.queue.get()
                if item is None:
                    self.queue.task_done()
                    break
                    
                job_id, func, args, kwargs = item
                self.jobs[job_id]["status"] = "processing"
                self.jobs[job_id]['started_at'] = utcnow()
                self.jobs[job_id]['phase'] = 'processing'
                self._save(job_id)
                
                try:
                    self.check_cancelled(job_id)
                    # Execute the async video processing function
                    # The function itself should use job_manager.run_in_executor for heavy CPU tasks
                    result = await func(*args, **kwargs)
                    self.check_cancelled(job_id)
                    self.jobs[job_id]["status"] = "completed"
                    self.jobs[job_id]["result"] = result
                    self.jobs[job_id]["progress"] = 1.0
                    self.jobs[job_id]['phase'] = 'completed'
                except JobCancelled:
                    self.jobs[job_id]['status'] = 'cancelled'
                    self.jobs[job_id]['phase'] = 'cancelled'
                    self.jobs[job_id]['error'] = 'Cancelled by operator; earlier finalized observations may already be stored'
                except Exception as e:
                    logger.error(f"Worker {worker_id} failed job {job_id}: {str(e)}")
                    self.jobs[job_id]["status"] = "failed"
                    self.jobs[job_id]["error"] = str(e)
                    self.jobs[job_id]['phase'] = 'failed'
                finally:
                    self.jobs[job_id]['finished_at'] = utcnow()
                    self._save(job_id)
                    try:
                        upload = self.input_path(job_id)
                        if upload and self.jobs[job_id]['status'] != 'failed':
                            upload.unlink()
                    except OSError:
                        logger.exception('Could not clean up input for job %s', job_id)
                    finally:
                        self.queue.task_done()
            except Exception as e:
                logger.error(f"Worker {worker_id} encountered an error: {str(e)}")

    async def run_in_executor(self, func, *args):
        """Run a CPU-bound function in the thread pool to avoid blocking the event loop."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(self.executor, func, *args)

# Global singleton
job_manager = JobManager(storage_dir='state/jobs', upload_root='state/uploads')
