"""Supervised, demand-driven capture for the standalone live-session core.

This adapter is not an authorization or URL validation boundary. Callers must
validate configured targets at each connection and restrict access themselves.
"""
import asyncio
import json
import math
import struct
import sys


class CaptureUnavailable(Exception):
    """A sanitized capture or worker failure."""


class ProcessCapture:
    def __init__(self, process, max_frame_bytes, read_timeout, terminate_timeout):
        self._process = process
        self._max_frame_bytes = max_frame_bytes
        self._read_timeout = read_timeout
        self._terminate_timeout = terminate_timeout
        self._lock = asyncio.Lock()
        self._closed = False

    @classmethod
    async def open(cls, url, max_frame_bytes, read_timeout, terminate_timeout, *, _command=None):
        if (not isinstance(url, str) or not url or len(url.encode('utf-8')) > 60000
                or not isinstance(max_frame_bytes, int) or isinstance(max_frame_bytes, bool)
                or not 0 < max_frame_bytes <= 0xffffffff
                or not math.isfinite(read_timeout) or read_timeout <= 0
                or not math.isfinite(terminate_timeout) or terminate_timeout <= 0):
            raise ValueError('invalid capture parameters')
        message = json.dumps({'url': url, 'max_frame_bytes': max_frame_bytes}).encode('utf-8') + b'\n'
        if len(message) > 65536:
            raise ValueError('invalid capture parameters')
        command = _command or (sys.executable, '-m', 'app.services.live_capture_worker')
        process = await asyncio.create_subprocess_exec(*command, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            limit=min(max_frame_bytes + 4, 65536))
        capture = cls(process, max_frame_bytes, read_timeout, terminate_timeout)
        try:
            # Credentials travel via the pipe, never in process arguments.
            process.stdin.write(message)
            await asyncio.wait_for(process.stdin.drain(), read_timeout)
            return capture
        except asyncio.CancelledError:
            await capture._close_until_confirmed()
            raise
        except Exception:
            await capture._close_until_confirmed()
            raise CaptureUnavailable('capture worker could not start') from None

    async def _close_until_confirmed(self):
        # During startup failure the caller never receives this object, so it
        # cannot retry cleanup itself. Keep ownership until exit is confirmed.
        while True:
            try:
                await self.close()
                return
            except Exception:
                await asyncio.sleep(min(self._terminate_timeout, 1.0))

    async def read(self):
        async with self._lock:
            if self._closed:
                return None
            try:
                return await asyncio.wait_for(self._receive(), self._read_timeout)
            except asyncio.CancelledError:
                await self._close_locked()
                raise
            except Exception:
                # Cleanup is part of the operation: a slot must remain occupied
                # until the child has actually exited.
                await self._close_locked()
                return None

    async def _receive(self):
        self._process.stdin.write(b'R')
        await self._process.stdin.drain()
        header = await self._process.stdout.readexactly(4)
        length = struct.unpack('!I', header)[0]
        if not 0 < length <= self._max_frame_bytes:
            raise CaptureUnavailable('invalid frame')
        return await self._process.stdout.readexactly(length)

    async def close(self):
        async with self._lock:
            await self._close_locked()

    async def _close_locked(self):
        if self._closed:
            return
        self._process.stdin.close()
        # Drain a full pipe while waiting for exit, otherwise asyncio may wait
        # indefinitely for EOF on a paused stdout transport.
        async def drain_stdout():
            while await self._process.stdout.read(65536):
                pass
        drain = asyncio.create_task(drain_stdout())
        try:
            if self._process.returncode is None:
                try:
                    self._process.terminate()
                except ProcessLookupError:
                    pass
                try:
                    await asyncio.wait_for(self._process.wait(), self._terminate_timeout)
                except TimeoutError:
                    try:
                        self._process.kill()
                    except ProcessLookupError:
                        pass
            # Do not report cleanup or release capacity before the child exits.
            await self._process.wait()
            await drain
            self._closed = True
        finally:
            if not drain.done():
                drain.cancel()
                await asyncio.gather(drain, return_exceptions=True)
