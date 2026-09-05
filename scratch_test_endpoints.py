import urllib.request, json

BASE_URL = 'http://127.0.0.1:8000'

endpoints = [
    ('GET', '/health', None),
    ('GET', '/ready', None),
    ('POST', '/api/v1/auth/register', {'username': 'admin', 'password': 'password', 'email': 'admin@test.com'}),
    ('POST', '/api/v1/auth/login', {'username': 'admin', 'password': 'password'}),
    ('GET', '/api/v1/auth/me', None),
    ('GET', '/api/v1/cameras', None),
    ('GET', '/api/v1/vehicles', None),
    ('GET', '/api/v1/alerts', None)
]

for method, path, data in endpoints:
    print(f'Testing {method} {path} ...')
    req = urllib.request.Request(BASE_URL + path, method=method)
    if data:
        req.add_header('Content-Type', 'application/json')
        req.data = json.dumps(data).encode('utf-8')
    try:
        with urllib.request.urlopen(req) as response:
            print(f'Status: {response.status}')
            print(f'Response: {response.read().decode("utf-8")}')
    except Exception as e:
        print(f'Error: {e}')
        if hasattr(e, 'read'):
            print(f'Error Body: {e.read().decode("utf-8")}')
    print('-'*40)
