from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from app.api.v1 import cameras


def test_probe_releases_capture_on_success_and_failure(monkeypatch):
    instances = []

    class Capture:
        def __init__(self, *args):
            self.released = False
            instances.append(self)

        def isOpened(self):
            return True

        def read(self):
            return True, np.zeros((2, 2, 3), dtype=np.uint8)

        def release(self):
            self.released = True

    monkeypatch.setattr(cv2, 'VideoCapture', Capture)
    assert cameras.probe_stream('rtsp://example.test/stream') is True
    assert instances[-1].released
    monkeypatch.setattr(Capture, 'read', lambda self: (_ for _ in ()).throw(RuntimeError('failure')))
    assert cameras.probe_stream('rtsp://example.test/stream') is False
    assert instances[-1].released


@pytest.mark.asyncio
async def test_probe_requires_allowed_host_and_never_returns_url(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, 'STREAM_HOSTS', ['allowed.test'])
    current = SimpleNamespace(stream_url=None)
    async def get_camera(*args):
        return current
    async def probe(url):
        return True
    monkeypatch.setattr(cameras, 'get_camera', get_camera)
    monkeypatch.setattr(cameras, 'limited_probe', probe)
    assert (await cameras.probe_camera('cam', None))['status'] == 'not_configured'
    current.stream_url = 'rtsp://blocked.test/stream'
    assert (await cameras.probe_camera('cam', None))['status'] == 'host_not_allowed'
    current.stream_url = 'rtsp://user:private@allowed.test/stream'
    result = await cameras.probe_camera('cam', None)
    assert result['status'] == 'reachable'
    assert 'private' not in str(result)
    assert not cameras.allowed_stream_url('http://[broken')
