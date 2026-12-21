"""Post-deploy smoke test for the hosted site (stdlib only).

Goes through the frontend's Vercel proxy by default, exactly like the browser:

    https://traffic-monitor-frontend.vercel.app/api/*  ->  Render backend

Usage (from the backend folder):

    set SMOKE_USERNAME=<account name>
    set SMOKE_PASSWORD=<password>          # never passed on the command line
    python scripts/smoke_live.py
    python scripts/smoke_live.py --base-url https://traffic-monitor-api-gkbj.onrender.com
    python scripts/smoke_live.py --list    # show the checks, send nothing

Exit codes: 0 all checks passed, 1 a check failed, 2 the site never became
healthy within --wait seconds, 3 credentials missing (public checks still run).
The password is only ever sent in the login request body; it is never printed.
"""
import argparse
import http.cookiejar
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE = 'https://traffic-monitor-frontend.vercel.app'
COOKIE = 'anpr_session'
UI_HEADER = {'X-Requested-With': 'anpr-ui'}  # required by AccessMiddleware for writes


# ---- shape validators: return '' when fine, otherwise a short reason -------------------------

def is_list(body):
    return '' if isinstance(body, list) else f'expected JSON list, got {type(body).__name__}'


def has_keys(*keys):
    def check(body):
        if not isinstance(body, dict):
            return f'expected JSON object, got {type(body).__name__}'
        missing = [key for key in keys if key not in body]
        return f'missing keys {missing}' if missing else ''
    return check


def page(*extra):
    """Paged {'items': [...], 'total': n, ...} responses."""
    def check(body):
        reason = has_keys('items', 'total', *extra)(body)
        if reason:
            return reason
        return '' if isinstance(body['items'], list) else 'items is not a list'
    return check


def any_json(body):
    return ''


# (name, path, validator, accepted statuses). Paths and parameters mirror frontend/src.
PUBLIC_CHECKS = [
    ('health', '/health', has_keys('status'), (200,)),
    ('auth required (no cookie)', '/api/v1/cameras', has_keys('detail'), (401,)),
]
AUTH_CHECKS = [
    ('auth/me', '/api/v1/auth/me', has_keys('username', 'role'), (200,)),
    ('dashboard: vehicles', '/api/v1/vehicles', is_list, (200,)),
    ('dashboard: analytics/traffic', '/api/v1/analytics/traffic', has_keys('total_vehicles'), (200,)),
    ('dashboard: analytics/cameras', '/api/v1/analytics/cameras', has_keys('cameras'), (200,)),
    ('cameras', '/api/v1/cameras', is_list, (200,)),
    ('camera map', '/api/v1/cameras/map?south=-90&north=90&west=-180&east=180',
     page('missing_coordinates', 'limited'), (200,)),
    ('alerts', '/api/v1/alerts?skip=0&limit=50', is_list, (200,)),
    ('evidence search', '/api/v1/evidence?skip=0&limit=20', page('skip', 'limit'), (200,)),
    ('ocr review queue', '/api/v1/reviews?status=pending&skip=0&limit=30', page(), (200,)),
    ('watchlist', '/api/v1/watchlist?skip=0&limit=30', page(), (200,)),
    ('reports/evidence', '/api/v1/reports/evidence?limit=200', page('generated_at', 'limited'), (200,)),
    ('line crossings', '/api/v1/analytics/line-crossings', has_keys('items', 'limited'), (200,)),
    ('system metrics', '/api/v1/system/metrics', has_keys('process_rss_bytes'), (200,)),
    # Admin-only; 403 is the correct answer for operator/viewer accounts.
    ('audit (admin only)', '/api/v1/audit?skip=0&limit=50', any_json, (200, 403)),
]
# /ready touches the database; it is checked after login so a cold start has warmed up.
READY_CHECK = ('ready (database)', '/ready', has_keys('status'), (200,))


class Smoke:
    def __init__(self, base, timeout, origin):
        self.base = base.rstrip('/')
        self.timeout = timeout
        self.origin = origin
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.bare = urllib.request.build_opener()  # never sends cookies
        self.results = []

    def call(self, method, path, body=None, cookies=True):
        """Return (status, headers, parsed_json_or_None, text_snippet, error)."""
        data = json.dumps(body).encode() if body is not None else None
        headers = {'Accept': 'application/json', **UI_HEADER}
        if data is not None:
            headers['Content-Type'] = 'application/json'
        if method != 'GET':
            headers['Origin'] = self.origin  # browsers send Origin on POST; backend checks CORS_ORIGINS
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        opener = self.opener if cookies else self.bare
        try:
            response = opener.open(request, timeout=self.timeout)
            status, raw, response_headers = response.status, response.read(), response.headers
        except urllib.error.HTTPError as error:
            status, raw, response_headers = error.code, error.read(), error.headers
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
            reason = getattr(error, 'reason', error)
            return None, None, None, '', f'{type(error).__name__}: {reason}'
        text = raw.decode('utf-8', 'replace')
        content_type = response_headers.get('Content-Type', '')
        parsed = None
        if 'json' in content_type:
            try:
                parsed = json.loads(text)
            except ValueError:
                pass
        return status, response_headers, parsed, text[:120].replace('\n', ' '), ''

    def record(self, name, ok, detail, elapsed=None):
        self.results.append((name, 'PASS' if ok is True else ('SKIP' if ok is None else 'FAIL'),
                             detail, elapsed))

    def check(self, name, path, validator, statuses, cookies=True):
        started = time.monotonic()
        status, headers, parsed, snippet, error = self.call('GET', path, cookies=cookies)
        elapsed = time.monotonic() - started
        if error:
            return self.record(name, False, error, elapsed)
        if status not in statuses:
            return self.record(name, False, f'HTTP {status} (wanted {statuses}): {snippet}', elapsed)
        if parsed is None:
            # Most likely the SPA fallback rewrite served index.html instead of proxying.
            kind = headers.get('Content-Type', '?') if headers else '?'
            return self.record(name, False, f'HTTP {status} but not JSON ({kind}): {snippet}', elapsed)
        reason = validator(parsed) if status == 200 else ''
        if reason:
            return self.record(name, False, f'HTTP {status} shape: {reason}', elapsed)
        size = f'{len(parsed)} rows' if isinstance(parsed, list) else (
            f"total={parsed['total']}" if isinstance(parsed, dict) and 'total' in parsed else 'ok')
        self.record(name, True, f'HTTP {status} {size}', elapsed)

    def wait_healthy(self, wait):
        deadline = time.monotonic() + wait
        attempt = 0
        last = ''
        while True:
            attempt += 1
            started = time.monotonic()
            status, _, parsed, snippet, error = self.call('GET', '/health', cookies=False)
            if status == 200 and isinstance(parsed, dict) and parsed.get('status') == 'ok':
                self.record('health', True, f'HTTP 200 after {attempt} attempt(s)',
                            time.monotonic() - started)
                return True
            last = error or f'HTTP {status}: {snippet}'
            remaining = deadline - time.monotonic()
            print(f'  waiting for /health (attempt {attempt}): {last}', flush=True)
            if remaining <= 0:
                self.record('health', False, f'not healthy after {wait}s; last: {last}')
                return False
            time.sleep(min(5, remaining))

    def login(self, username, password):
        started = time.monotonic()
        status, headers, parsed, snippet, error = self.call(
            'POST', '/api/v1/auth/login', {'username': username, 'password': password})
        elapsed = time.monotonic() - started
        if error or status != 200:
            hint = {401: 'wrong username/password or AUTH_ACCOUNTS_JSON not set',
                    403: 'Origin not in CORS_ORIGINS (or X-Requested-With stripped)',
                    429: 'rate limited; wait a minute'}.get(status, '')
            self.record('login', False, error or f'HTTP {status} {hint}: {snippet}', elapsed)
            return False
        if not isinstance(parsed, dict) or 'role' not in parsed:
            self.record('login', False, f'unexpected body: {snippet}', elapsed)
            return False
        self.record('login', True, f"HTTP 200 role={parsed['role']}", elapsed)
        self.check_cookie(headers)
        return True

    def check_cookie(self, headers):
        raw = [value for value in headers.get_all('Set-Cookie') or [] if value.startswith(COOKIE + '=')]
        if not raw:
            return self.record('session cookie', False, f'no {COOKIE} Set-Cookie header reached the client')
        attributes = {part.strip().split('=', 1)[0].lower(): (part.strip().split('=', 1) + [''])[1]
                      for part in raw[0].split(';')[1:]}
        https = self.base.startswith('https://')
        problems = []
        if 'httponly' not in attributes:
            problems.append('HttpOnly missing')
        if https and 'secure' not in attributes:
            problems.append('Secure missing')
        samesite = attributes.get('samesite', '(unset)')
        if samesite.lower() == 'none' and 'secure' not in attributes:
            problems.append('SameSite=None without Secure is rejected by browsers')
        domain = attributes.get('domain', '')
        host = urllib.parse.urlsplit(self.base).hostname or ''
        if domain and not host.endswith(domain.lstrip('.')):
            problems.append(f'Domain={domain} does not match {host} (cookie would be dropped)')
        stored = any(cookie.name == COOKIE for cookie in self.jar)
        if not stored:
            problems.append('cookie was not stored by the client')
        summary = (f"SameSite={samesite}, Secure={'secure' in attributes}, "
                   f"HttpOnly={'httponly' in attributes}, Domain={domain or 'host-only'}")
        self.record('session cookie', not problems, '; '.join(problems + [summary]) if problems else summary)

    def logout(self):
        status, _, _, _, error = self.call('POST', '/api/v1/auth/logout', {})
        self.record('logout', status == 200 and not error, error or f'HTTP {status}')
        # The client keeps the old cookie only if the server failed to clear it.
        status, _, _, _, error = self.call('GET', '/api/v1/auth/me')
        self.record('auth/me after logout', status == 401, error or f'HTTP {status} (wanted 401)')

    def print_table(self):
        width = max(len(name) for name, *_ in self.results) + 2
        print()
        print(f"{'CHECK'.ljust(width)}RESULT  TIME    DETAIL")
        print('-' * (width + 60))
        for name, outcome, detail, elapsed in self.results:
            seconds = f'{elapsed:5.1f}s' if elapsed is not None else '     -'
            print(f'{name.ljust(width)}{outcome:<8}{seconds}  {detail}')
        counts = {key: sum(1 for r in self.results if r[1] == key) for key in ('PASS', 'FAIL', 'SKIP')}
        print('-' * (width + 60))
        print(f"{counts['PASS']} passed, {counts['FAIL']} failed, {counts['SKIP']} skipped  [{self.base}]")
        return counts


def list_checks(base):
    print(f'Base URL: {base}\n')
    print('1. GET  /health                       retried until healthy (Render cold start)')
    print('2. GET  /api/v1/cameras (no cookie)   expects 401')
    print('3. POST /api/v1/auth/login            SMOKE_USERNAME / SMOKE_PASSWORD, X-Requested-With: anpr-ui')
    print(f'   + inspect {COOKIE} Set-Cookie attributes (Secure, HttpOnly, SameSite, Domain)')
    print(f'4. GET  {READY_CHECK[1]:<30}expects 200 (database reachable, migrations applied)')
    for name, path, _, statuses in AUTH_CHECKS:
        print(f"   GET  {path:<62} {'/'.join(map(str, statuses))}  {name}")
    print('5. POST /api/v1/auth/logout, then /api/v1/auth/me expects 401')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     epilog='Credentials come from SMOKE_USERNAME and SMOKE_PASSWORD.')
    parser.add_argument('--base-url', default=os.getenv('SMOKE_BASE_URL', DEFAULT_BASE),
                        help=f'site to test (default {DEFAULT_BASE}, or SMOKE_BASE_URL)')
    parser.add_argument('--origin', help='Origin header for POSTs (default: the base URL origin)')
    parser.add_argument('--wait', type=int, default=120, help='seconds to wait for /health (default 120)')
    parser.add_argument('--timeout', type=int, default=30, help='per-request timeout seconds (default 30)')
    parser.add_argument('--list', '--dry-run', dest='dry_run', action='store_true',
                        help='print the checks without sending any request')
    args = parser.parse_args()

    base = args.base_url.rstrip('/')
    parts = urllib.parse.urlsplit(base)
    if parts.scheme not in ('http', 'https') or not parts.netloc:
        parser.error(f'invalid --base-url {base!r}')
    if args.dry_run:
        list_checks(base)
        return 0

    smoke = Smoke(base, args.timeout, args.origin or f'{parts.scheme}://{parts.netloc}')
    print(f'Smoke test against {base} (waiting up to {args.wait}s for /health)', flush=True)
    if not smoke.wait_healthy(args.wait):
        smoke.print_table()
        print('\nSite never answered /health. On Render check the service logs: start command, '
              'DATABASE_URL (postgresql+asyncpg://...?ssl=require), alembic migration errors.')
        return 2
    for name, path, validator, statuses in PUBLIC_CHECKS[1:]:
        smoke.check(name, path, validator, statuses, cookies=False)

    username, password = os.getenv('SMOKE_USERNAME', ''), os.getenv('SMOKE_PASSWORD', '')
    if not username or not password:
        smoke.check(*READY_CHECK)
        for name, *_ in AUTH_CHECKS:
            smoke.record(name, None, 'set SMOKE_USERNAME and SMOKE_PASSWORD')
        smoke.print_table()
        return 3

    if smoke.login(username, password):
        smoke.check(*READY_CHECK)
        for check in AUTH_CHECKS:
            smoke.check(*check)
        smoke.logout()
    else:
        for name, *_ in AUTH_CHECKS:
            smoke.record(name, None, 'login failed')
    counts = smoke.print_table()
    return 1 if counts['FAIL'] else 0


if __name__ == '__main__':
    sys.exit(main())
