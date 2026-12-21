"""Local account authentication for a single-server deployment."""
import base64
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from app.config import settings

router = APIRouter(prefix='/api/v1/auth', tags=['authentication'])
COOKIE = 'anpr_session'
ACCOUNT_FILE = Path('state/accounts.json')
SECRET_FILE = Path('state/session.key')
_attempts = {}


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600000).hex()


def accounts():
    if settings.AUTH_ACCOUNTS_JSON:
        return json.loads(settings.AUTH_ACCOUNTS_JSON)
    return json.loads(ACCOUNT_FILE.read_text()) if ACCOUNT_FILE.exists() else {}


def secret():
    if settings.SESSION_SECRET:
        return settings.SESSION_SECRET.encode()
    SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not SECRET_FILE.exists():
        try:
            with SECRET_FILE.open('x') as output:
                output.write(secrets.token_hex(32))
        except FileExistsError:
            pass
    return SECRET_FILE.read_text().encode()


def current_user(token):
    try:
        payload, signature = token.rsplit('.', 1)
        expected = hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        claims = json.loads(base64.urlsafe_b64decode(payload))
        account = accounts().get(claims['username'])
        if claims['expires'] < time.time() or not account or claims['version'] != account['version']:
            return None
        return {'username': claims['username'], 'role': account['role']}
    except (ValueError, KeyError, TypeError):
        return None


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


@router.post('/login')
async def login(credentials: Credentials, request: Request, response: Response):
    ip = request.client.host if request.client else 'unknown'
    now = time.monotonic()
    for key in list(_attempts):
        _attempts[key] = [t for t in _attempts[key] if now - t < 60]
        if not _attempts[key]:
            del _attempts[key]
    attempts = _attempts.setdefault(ip, [])
    if len(attempts) >= 10:
        raise HTTPException(429, 'Too many login attempts; wait one minute')
    attempts.append(now)
    account = accounts().get(credentials.username)
    # Perform the same expensive hash for unknown names.
    # 600k PBKDF2 rounds take seconds on a shared 0.1 CPU host; hash in a
    # worker thread so the event loop keeps answering health checks meanwhile.
    hashed = await run_in_threadpool(password_hash, credentials.password,
                                     account['salt'] if account else '00' * 16)
    if not account or not hmac.compare_digest(hashed, account['hash']):
        raise HTTPException(401, 'Incorrect username or password')
    payload = base64.urlsafe_b64encode(json.dumps({
        'username': credentials.username, 'expires': time.time() + 28800,
        'version': account['version']}).encode()).decode()
    signature = hmac.new(secret(), payload.encode(), hashlib.sha256).hexdigest()
    samesite = settings.COOKIE_SAMESITE.lower()
    response.set_cookie(COOKIE, payload + '.' + signature, httponly=True,
                        secure=settings.APP_ENV == 'production' or samesite == 'none',
                        samesite=samesite, max_age=28800)
    return {'username': credentials.username, 'role': account['role']}


@router.get('/me')
async def me(request: Request):
    user = current_user(request.cookies.get(COOKIE, ''))
    if not user:
        raise HTTPException(401, 'Sign in required')
    return user


@router.post('/logout')
async def logout(response: Response):
    samesite = settings.COOKIE_SAMESITE.lower()
    response.delete_cookie(COOKIE, secure=settings.APP_ENV == 'production' or samesite == 'none',
                           httponly=True, samesite=samesite)
    return {'status': 'signed_out'}


class AccessMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] not in ('http', 'websocket'):
            return await self.app(scope, receive, send)
        path = scope.get('path', '')
        if not (path.startswith('/api/') or path == '/ws'):
            return await self.app(scope, receive, send)
        if scope['type'] == 'websocket':
            from starlette.requests import HTTPConnection
            connection = HTTPConnection(scope)
            if not current_user(connection.cookies.get(COOKIE, '')) or connection.headers.get('origin') not in settings.CORS_ORIGINS:
                await send({'type': 'websocket.close', 'code': 1008})
                return
            return await self.app(scope, receive, send)
        request = Request(scope)
        if request.method == 'OPTIONS':
            return await self.app(scope, receive, send)
        if request.method not in ('GET', 'HEAD'):
            origin = request.headers.get('origin')
            if request.headers.get('x-requested-with') != 'anpr-ui' or (origin and origin not in settings.CORS_ORIGINS):
                return await JSONResponse({'detail': 'Invalid request origin'}, status_code=403)(scope, receive, send)
        if path == '/api/v1/auth/login':
            return await self.app(scope, receive, send)
        user = current_user(request.cookies.get(COOKIE, ''))
        if not user:
            return await JSONResponse({'detail': 'Sign in required'}, status_code=401)(scope, receive, send)
        write = request.method not in ('GET', 'HEAD') and path != '/api/v1/auth/logout'
        operator_action = path.startswith(('/api/v1/ml/', '/api/v1/reviews/')) or (path.startswith('/api/v1/alerts/') and path.endswith(('/resolve', '/acknowledge')))
        if write and (user['role'] == 'viewer' or (user['role'] == 'operator' and not operator_action)):
            from app.core.audit import write_access
            write_access(user,request.method,'/api/* (permission denied)',403,0,True)
            return await JSONResponse({'detail': 'Insufficient permissions'}, status_code=403)(scope, receive, send)
        started=time.monotonic();status=500;completed=False
        async def audited_send(message):
            nonlocal status,completed
            if message['type']=='http.response.start': status=message['status']
            if message['type']=='http.response.body' and not message.get('more_body',False): completed=True
            await send(message)
        try:
            return await self.app(scope, receive, audited_send)
        finally:
            from app.core.audit import write_access
            matched=scope.get('route')
            write_access(user,request.method,getattr(matched,'path','/api/* (unmatched)'),
                         status,(time.monotonic()-started)*1000,completed)
