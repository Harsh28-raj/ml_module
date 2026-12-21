"""Normalise PostgreSQL connection strings for SQLAlchemy + asyncpg.

Hosting dashboards (Neon, Render, Heroku) hand out libpq-style URLs such as
``postgres://u:p@host/db?sslmode=require&channel_binding=require``. The app
only ships the asyncpg driver, which needs the ``postgresql+asyncpg`` scheme
and an ``ssl=`` parameter, and rejects libpq-only options with a TypeError at
connect time. Converting here lets either form be pasted into DATABASE_URL.
"""
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

ASYNC_SCHEME = 'postgresql+asyncpg'
_SCHEMES = {'postgres', 'postgresql', 'postgresql+asyncpg', 'postgresql+psycopg',
            'postgresql+psycopg2', 'postgres+asyncpg'}
# libpq options asyncpg does not accept as connect() keywords.
_DROP = {'channel_binding', 'gssencmode', 'target_session_attrs', 'application_name',
         'sslrootcert', 'sslcert', 'sslkey', 'sslcrl', 'sslcompression', 'options'}


def normalize_database_url(url: str) -> str:
    """Return ``url`` rewritten for SQLAlchemy's asyncpg dialect.

    Non-PostgreSQL URLs are returned unchanged (apart from surrounding
    whitespace/quotes), so tests can still use other dialects.
    """
    url = (url or '').strip()
    # Neon's dashboard offers ``psql 'postgresql://...'``; accept a paste of it.
    if url.startswith('psql '):
        url = url[5:].strip()
    url = url.strip('\'"')
    parts = urlsplit(url)
    if parts.scheme.lower() not in _SCHEMES:
        return url
    params = []
    has_ssl = False
    sslmode = None
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        lowered = key.lower()
        if lowered == 'sslmode':
            sslmode = value
        elif lowered in _DROP:
            continue
        elif lowered == 'connect_timeout':
            params.append(('timeout', value))
        else:
            has_ssl = has_ssl or lowered == 'ssl'
            params.append((key, value))
    if sslmode and not has_ssl:
        # asyncpg accepts the libpq sslmode names as ``ssl`` values.
        params.append(('ssl', sslmode))
    return urlunsplit((ASYNC_SCHEME, parts.netloc, parts.path, urlencode(params), parts.fragment))


def describe_database_url(url: str) -> str:
    """Host/port/database for log lines; never includes the password."""
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        port = None
    return f"{parts.hostname or '?'}:{port or 5432}/{parts.path.lstrip('/') or '?'}"
