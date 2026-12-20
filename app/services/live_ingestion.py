"""Opt-in primitives for bounded live ingestion; no application integration.

Sources must be asynchronous, cancellation-safe adapters with read() and an
idempotent close() that returns only after cleanup has actually completed.
A source returning None has disconnected. This module does not make blocking
native capture safe: isolate that work in a separately managed process first.
"""
import asyncio
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4


@dataclass(frozen=True)
class LiveFrame:
    session_id: str
    generation: int
    sequence: int
    captured_at: datetime
    data: bytes


class LiveSession:
    def __init__(self, source_factory, consume, max_frame_bytes, retry_initial, retry_max):
        self.id = uuid4().hex
        self._factory = source_factory
        self._consume = consume
        self._max_frame_bytes = max_frame_bytes
        self._retry_initial = retry_initial
        self._retry_max = retry_max
        self._stop = asyncio.Event()
        self._queue = asyncio.Queue(maxsize=1)
        self._task = None
        self._state = 'starting'
        self._generation = 0
        self._sequence = 0
        self._dropped = 0

    def snapshot(self):
        return {'session_id': self.id, 'state': self._state,
                'generation': self._generation, 'frames_received': self._sequence,
                'frames_dropped': self._dropped}

    def request_stop(self):
        self._stop.set()
        if self._state not in ('stopped', 'failed'):
            self._state = 'stopping'

    async def wait(self, timeout):
        """Return False on timeout; work and its capacity slot remain owned."""
        try:
            await asyncio.wait_for(asyncio.shield(self._task), timeout)
            return True
        except TimeoutError:
            return False

    async def _capture(self):
        delay = self._retry_initial
        while not self._stop.is_set():
            source = None
            received = False
            try:
                self._state = 'connecting'
                source = await self._factory()
                if self._stop.is_set():
                    break
                self._generation += 1
                self._state = 'streaming'
                while not self._stop.is_set():
                    data = await source.read()
                    if data is None:
                        break
                    if not isinstance(data, bytes) or not data or len(data) > self._max_frame_bytes:
                        raise ValueError('invalid frame')
                    if self._stop.is_set():
                        break
                    received = True
                    self._sequence += 1
                    frame = LiveFrame(self.id, self._generation, self._sequence,
                                      datetime.now(timezone.utc), data)
                    if self._queue.full():
                        self._queue.get_nowait()
                        self._dropped += 1
                    self._queue.put_nowait(frame)
                    # A source may return buffered frames without yielding.
                    await asyncio.sleep(0)
            except Exception:
                # Source errors may include credentials; do not expose or log them.
                pass
            finally:
                # Discard a pending frame when its connection ends.
                if not self._queue.empty():
                    self._queue.get_nowait()
                    self._dropped += 1
                if source is not None:
                    # A failed close is not proof that the source exited. Keep
                    # owning the slot and retry, including during shutdown.
                    cleanup_delay = self._retry_initial
                    while True:
                        try:
                            await source.close()
                            break
                        except Exception:
                            if not self._stop.is_set():
                                self._state = 'cleanup'
                            await asyncio.sleep(cleanup_delay)
                            cleanup_delay = min(cleanup_delay * 2, self._retry_max)
            if self._stop.is_set():
                break
            self._state = 'retrying'
            if received:
                delay = self._retry_initial
            try:
                await asyncio.wait_for(self._stop.wait(), delay)
            except TimeoutError:
                pass
            delay = min(delay * 2, self._retry_max)

    async def _run(self):
        capture = asyncio.create_task(self._capture())
        try:
            while not self._stop.is_set():
                pending = asyncio.create_task(self._queue.get())
                stopping = asyncio.create_task(self._stop.wait())
                done, _ = await asyncio.wait((pending, stopping, capture), return_when=asyncio.FIRST_COMPLETED)
                for task in (pending, stopping):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(pending, stopping, return_exceptions=True)
                if pending in done and not self._stop.is_set():
                    frame = pending.result()
                    if self._state == 'streaming' and frame.generation == self._generation:
                        await self._consume(frame)
                    else:
                        self._dropped += 1
                if capture in done:
                    await capture
                    break
        except Exception:
            self._state = 'failed'
            self._stop.set()
        finally:
            self._stop.set()
            await capture
            if self._state != 'failed':
                self._state = 'stopped'


class LiveIngestionManager:
    """Process-local admission only; callers own auth and source validation."""
    def __init__(self, capacity, max_frame_bytes, retry_initial=1.0, retry_max=8.0):
        if (not isinstance(capacity, int) or isinstance(capacity, bool) or capacity < 1
                or not isinstance(max_frame_bytes, int) or isinstance(max_frame_bytes, bool)
                or max_frame_bytes < 1 or not math.isfinite(retry_initial)
                or not math.isfinite(retry_max) or not 0 < retry_initial <= retry_max):
            raise ValueError('invalid live ingestion limits')
        self._capacity = capacity
        self._max_frame_bytes = max_frame_bytes
        self._retry_initial = retry_initial
        self._retry_max = retry_max
        self._sessions = {}
        self._closed = False

    def start(self, source_factory, consume):
        if self._closed:
            raise RuntimeError('manager is closed')
        if len(self._sessions) >= self._capacity:
            return None
        session = LiveSession(source_factory, consume, self._max_frame_bytes,
                              self._retry_initial, self._retry_max)
        self._sessions[session.id] = session
        session._task = asyncio.create_task(session._run())
        session._task.add_done_callback(lambda _: self._sessions.pop(session.id, None))
        return session

    async def shutdown(self, timeout):
        self._closed = True
        sessions = tuple(self._sessions.values())
        for session in sessions:
            session.request_stop()
        if not sessions:
            return True
        results = await asyncio.gather(*(session.wait(timeout) for session in sessions))
        return all(results)
