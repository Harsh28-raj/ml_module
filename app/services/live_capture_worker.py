"""A single isolated OpenCV capture worker, controlled over standard streams.

Private protocol: one JSON configuration line, then one byte per frame request;
responses are a big-endian length followed by JPEG bytes (zero means failure).
"""
import json
import struct
import sys


def main():
    # Never print exceptions: they may contain a credential-bearing source URL.
    capture = None
    try:
        config = json.loads(sys.stdin.buffer.readline(65537))
        import cv2
        capture = cv2.VideoCapture(config['url'], cv2.CAP_FFMPEG,
            [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000])
        if not capture.isOpened():
            return
        while sys.stdin.buffer.read(1) == b'R':
            ok, frame = capture.read()
            if not ok or frame is None or not frame.size:
                break
            ok, encoded = cv2.imencode('.jpg', frame)
            if not ok or encoded.size == 0 or encoded.size > config['max_frame_bytes']:
                break
            data = encoded.tobytes()
            sys.stdout.buffer.write(struct.pack('!I', len(data)))
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
    except Exception:
        pass
    finally:
        if capture is not None:
            try:
                capture.release()
            except Exception:
                pass


if __name__ == '__main__':
    main()
