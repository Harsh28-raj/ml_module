import asyncio
import sys

import pytest

from app.services.live_capture import ProcessCapture
from app.services.live_ingestion import LiveIngestionManager


def command(body):
    # These child processes are synthetic and never use OpenCV, files or network.
    return (sys.executable, '-c', 'import sys, struct, time\n'
            'sys.stdin.buffer.readline()\n' + body)


def test_process_capture_reads_only_requested_frames_and_closes():
    async def run():
        worker = command("\nwhile sys.stdin.buffer.read(1) == b'R':\n"
                         " sys.stdout.buffer.write(struct.pack('!I', 3) + b'abc'); sys.stdout.buffer.flush()\n")
        source = await ProcessCapture.open('synthetic-secret', 16, 2, 1, _command=worker)
        assert await source.read() == b'abc'
        assert await source.read() == b'abc'
        await source.close()
        assert source._process.returncode is not None
        assert await source.read() is None
        await source.close()
    asyncio.run(run())


def test_blocked_worker_is_terminated_before_session_releases_capacity():
    async def run():
        worker = command("sys.stdin.buffer.read(1)\ntime.sleep(30)\n")
        source = await ProcessCapture.open('synthetic', 16, .2, .5, _command=worker)
        manager = LiveIngestionManager(1, 16, .01, .02)
        session = manager.start(lambda: asyncio.sleep(0, result=source), lambda frame: None)
        await asyncio.sleep(.05)
        session.request_stop()
        assert await session.wait(2)
        assert source._process.returncode is not None
        assert session.snapshot()['state'] == 'stopped'
        assert await manager.shutdown(1)
    asyncio.run(run())


def test_oversize_header_and_full_stdout_are_drained_on_shutdown():
    async def run():
        worker = command("sys.stdin.buffer.read(1)\n"
                         "sys.stdout.buffer.write(struct.pack('!I', 999999) + b'x' * 200000); sys.stdout.buffer.flush()\n"
                         "time.sleep(30)\n")
        source = await ProcessCapture.open('synthetic', 16, 2, .5, _command=worker)
        assert await asyncio.wait_for(source.read(), 3) is None
        assert source._process.returncode is not None
    asyncio.run(run())


def test_worker_failure_is_sanitized_and_limits_are_checked():
    async def run():
        worker = command("sys.stderr.write('synthetic-secret')\nsys.exit(1)\n")
        source = await ProcessCapture.open('synthetic-secret', 16, 2, .5, _command=worker)
        assert await source.read() is None
        assert source._process.returncode is not None
        with pytest.raises(ValueError):
            await ProcessCapture.open('x', 0, 1, 1, _command=worker)
        with pytest.raises(ValueError):
            await ProcessCapture.open('x', 10, float('nan'), 1, _command=worker)
    asyncio.run(run())


def test_actual_worker_protocol_with_simulated_opencv():
    async def run():
        script = '''
import sys, types, runpy
class Frame:
    size = 4
class Encoded:
    size = 3
    def tobytes(self): return b"jpg"
class Capture:
    def __init__(self, *args): self.reads = 0
    def isOpened(self): return True
    def read(self):
        self.reads += 1
        return (True, Frame()) if self.reads == 1 else (False, None)
    def release(self): pass
cv2 = types.ModuleType("cv2")
cv2.VideoCapture = Capture
cv2.CAP_FFMPEG = 1
cv2.CAP_PROP_OPEN_TIMEOUT_MSEC = 2
cv2.CAP_PROP_READ_TIMEOUT_MSEC = 3
cv2.imencode = lambda *args: (True, Encoded())
sys.modules["cv2"] = cv2
runpy.run_module("app.services.live_capture_worker", run_name="__main__")
'''
        source = await ProcessCapture.open('synthetic', 16, 2, .5,
                                           _command=(sys.executable, '-c', script))
        assert await source.read() == b'jpg'
        assert await source.read() is None
        assert source._process.returncode is not None
    asyncio.run(run())


def test_cancelled_read_cleans_up_and_propagates_cancellation():
    async def run():
        worker = command("sys.stdin.buffer.read(1)\ntime.sleep(30)\n")
        source = await ProcessCapture.open('synthetic', 16, 2, .5, _command=worker)
        read = asyncio.create_task(source.read())
        await asyncio.sleep(.05)
        read.cancel()
        with pytest.raises(asyncio.CancelledError):
            await read
        assert source._process.returncode is not None
    asyncio.run(run())


def test_startup_cleanup_retries_before_confirming_exit():
    async def run():
        worker = command("time.sleep(30)\n")
        source = await ProcessCapture.open('synthetic', 16, 2, .01, _command=worker)
        close = source.close
        attempts = 0

        async def fail_once():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise OSError('synthetic failure')
            await close()

        source.close = fail_once
        await asyncio.wait_for(source._close_until_confirmed(), 2)
        assert attempts == 2
        assert source._process.returncode is not None
    asyncio.run(run())
