"""Small authenticated local read-load smoke test, not a capacity certification."""
from concurrent.futures import ThreadPoolExecutor
import statistics
import time
import requests
from scripts.validation_auth import credentials


def main():
    client = requests.Session()
    client.headers['X-Requested-With'] = 'anpr-ui'
    client.post('http://127.0.0.1:8000/api/v1/auth/login', json=credentials(), timeout=30).raise_for_status()
    cookies = client.cookies.get_dict()
    def read(_):
        start = time.perf_counter()
        response = requests.get('http://127.0.0.1:8000/api/v1/vehicles', cookies=cookies, timeout=30)
        response.raise_for_status()
        return time.perf_counter() - start
    with ThreadPoolExecutor(max_workers=5) as pool:
        times = list(pool.map(read, range(50)))
    print(f'50 authenticated reads, concurrency 5: median={statistics.median(times):.3f}s max={max(times):.3f}s')


if __name__ == '__main__':
    main()
