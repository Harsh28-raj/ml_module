import asyncio
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from app.api.v1 import cameras
from app.services import camera_preview as preview


def wait_for(predicate, timeout=4):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.01)
    pytest.fail('timed out waiting for preview worker')


def test_reconnect_and_release_in_worker(monkeypatch):
    instances = []
    thread_ids = []

    class Capture:
        def __init__(self, *args):
            self.index = len(instances)
            self.released = False
            self.reads = 0
            instances.append(self)
            thread_ids.append(threading.get_ident())

        def isOpened(self):
            return True

        def read(self):
            thread_ids.append(threading.get_ident())
            self.reads += 1
            if self.index == 0 or self.reads > 1:
                return False, None
            return True, np.zeros((4, 4, 3), dtype=np.uint8)

        def release(self):
            thread_ids.append(threading.get_ident())
            self.released = True

    monkeypatch.setattr(preview.cv2, 'VideoCapture', Capture)
    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(preview, '_PREVIEW_SLOTS', slots)
    session = preview.PreviewSession.start('local simulated source')
    try:
        wait_for(lambda: session.latest()[0] == 1)
        assert len(instances) >= 2
        assert instances[0].released
        assert len(set(thread_ids)) == 1
        assert preview.PreviewSession.start('another source') is None
    finally:
        session.stop()
    wait_for(lambda: all(c.released for c in instances))
    wait_for(lambda: slots.acquire(blocking=False))
    slots.release()


def test_stop_during_blocked_read_keeps_slot_and_defers_release(monkeypatch):
    entered = threading.Event()
    unblock = threading.Event()
    released = threading.Event()

    class Capture:
        def __init__(self, *args): pass
        def isOpened(self): return True
        def read(self):
            entered.set()
            unblock.wait(3)
            return False, None
        def release(self): released.set()

    monkeypatch.setattr(preview.cv2, 'VideoCapture', Capture)
    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(preview, '_PREVIEW_SLOTS', slots)
    session = preview.PreviewSession.start('local simulated source')
    try:
        assert entered.wait(2)
        session.stop()
        assert not released.is_set()
        assert preview.PreviewSession.start('another source') is None
    finally:
        unblock.set()
    assert released.wait(2)
    wait_for(lambda: slots.acquire(blocking=False))
    slots.release()


@pytest.mark.asyncio
async def test_response_stops_session_when_disconnected():
    stopped = threading.Event()
    session = SimpleNamespace(latest=lambda: (0, None), stop=stopped.set)
    response = preview.PreviewResponse(session)
    async def receive():
        return {'type': 'http.disconnect'}
    async def send(message):
        pass
    await asyncio.wait_for(response({'type': 'http', 'asgi': {'spec_version': '2.0'}}, receive, send), 2)
    assert stopped.is_set()


@pytest.mark.asyncio
async def test_preview_rejects_disallowed_and_busy(monkeypatch):
    async def get_camera(*args):
        return SimpleNamespace(stream_url='simulated')
    monkeypatch.setattr(cameras, 'get_camera', get_camera)
    monkeypatch.setattr(cameras, 'allowed_stream_url', lambda _: False)
    with pytest.raises(cameras.HTTPException) as exc:
        await cameras.stream_camera('camera', None)
    assert exc.value.status_code == 400
    monkeypatch.setattr(cameras, 'allowed_stream_url', lambda _: True)
    monkeypatch.setattr(preview.PreviewSession, 'start', lambda _: None)
    with pytest.raises(cameras.HTTPException) as exc:
        await cameras.stream_camera('camera', None)
    assert exc.value.status_code == 429
