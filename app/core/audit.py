"""Bounded local access audit; never record bodies, query strings, cookies or raw IDs."""
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

AUDIT_PATH = Path('state/access-audit.jsonl')
_logger = None


def write_access(actor, method, route, status, elapsed_ms, completed):
    global _logger
    try:
        if _logger is None:
            AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
            _logger = logging.getLogger('anpr.access_audit')
            _logger.setLevel(logging.INFO)
            _logger.propagate = False
            handler = RotatingFileHandler(AUDIT_PATH, maxBytes=2*1024*1024, backupCount=5, encoding='utf-8')
            handler.setFormatter(logging.Formatter('%(message)s'))
            _logger.addHandler(handler)
        _logger.info(json.dumps({'timestamp':datetime.now(timezone.utc).isoformat(),
            'username':actor['username'], 'role':actor['role'], 'method':method[:12],
            'route':route, 'status':status, 'elapsed_ms':round(elapsed_ms, 1), 'completed':completed}))
    except OSError:
        logging.getLogger(__name__).exception('Access audit unavailable')


def read_access(skip=0, limit=50):
    rows=[]
    for path in [AUDIT_PATH, *[Path(str(AUDIT_PATH)+f'.{index}') for index in range(1,6)]]:
        try:
            lines=path.read_text(encoding='utf-8').splitlines()
        except FileNotFoundError:
            continue
        for line in reversed(lines):
            try:
                value=json.loads(line)
            except ValueError:
                continue
            if not isinstance(value,dict):
                continue
            # Return a fixed schema even if a local file was edited or corrupted.
            rows.append({key:value.get(key) for key in ('timestamp','username','role','method','route','status','elapsed_ms','completed')})
            if len(rows)>skip+limit:
                return {'items':rows[skip:skip+limit], 'more':True}
    return {'items':rows[skip:skip+limit], 'more':False}
