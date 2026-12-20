"""Bounded, reconnecting camera previews. No inference or persistent health state."""
import asyncio
import threading

import cv2
from starlette.responses import StreamingResponse


_PREVIEW_SLOTS = threading.BoundedSemaphore(2)


class PreviewSession:
    def __init__(self, url, slots):
        self._url = url
        self._slots = slots
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._latest = None
        self._sequence = 0

    @classmethod
    def start(cls, url):
        if not _PREVIEW_SLOTS.acquire(blocking=False):
            return None
        session = cls(url, _PREVIEW_SLOTS)
        try:
            threading.Thread(target=session._run, daemon=True, name='camera-preview').start()
        except BaseException:
            _PREVIEW_SLOTS.release()
            raise
        return session

    def stop(self):
        self._stop.set()

    def latest(self):
        with self._lock:
            return self._sequence, self._latest

    def _run(self):
        delay = 1.0
        try:
            while not self._stop.is_set():
                cap = None
                received_frame = False
                try:
                    cap = cv2.VideoCapture(self._url, cv2.CAP_FFMPEG,
                        [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                         cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
                    if cap.isOpened():
                        while not self._stop.is_set():
                            ok, frame = cap.read()
                            if not ok or frame is None or not frame.size:
                                break
                            ok, encoded = cv2.imencode('.jpg', frame)
                            if not ok:
                                break
                            received_frame = True
                            with self._lock:
                                self._latest = encoded.tobytes()
                                self._sequence += 1
                            if self._stop.wait(0.1):
                                break
                except Exception:
                    # Capture exceptions may contain the URL or credentials.
                    pass
                finally:
                    if cap is not None:
                        try:
                            cap.release()
                        except Exception:
                            pass
                    # Never keep serving a stale frame during a disconnect.
                    with self._lock:
                        self._latest = None
                if self._stop.is_set():
                    break
                if received_frame:
                    delay = 1.0
                if self._stop.wait(delay):
                    break
                delay = min(delay * 2, 8.0)
        finally:
            self._slots.release()


class PreviewResponse(StreamingResponse):
    def __init__(self, session):
        self.session = session
        super().__init__(self._frames(), media_type='multipart/x-mixed-replace; boundary=frame',
                         headers={'Cache-Control': 'no-store'})

    async def _frames(self):
        last_sequence = 0
        while True:
            sequence, frame = self.session.latest()
            if frame is not None and sequence != last_sequence:
                last_sequence = sequence
                yield b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + frame + b'\r\n'
            await asyncio.sleep(0.1)

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.session.stop()
