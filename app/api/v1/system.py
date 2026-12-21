import shutil
from pathlib import Path
import threading
import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request
import psutil

from app.core.auth import COOKIE, current_user
from app.core.audit import read_access

router=APIRouter(prefix='/api/v1',tags=['operations'])
_process=psutil.Process()
_lock=threading.Lock()
_cached=None
_sample_time=0
_primed=False


@router.get('/system/metrics')
def system_metrics():
    global _cached,_sample_time,_primed
    with _lock:
        now=time.monotonic()
        if _cached is not None and now-_sample_time<2:
            return _cached
        memory=psutil.virtual_memory()
        cpu=_process.cpu_percent(interval=None)
        state_dir=Path('state').resolve()
        state_dir.mkdir(parents=True,exist_ok=True)  # fresh disks (Render) start without it
        disk=shutil.disk_usage(state_dir)
        _cached={'timestamp':datetime.now(timezone.utc).isoformat(),
                 'process_rss_bytes':_process.memory_info().rss,
                 'host_total_memory_bytes':memory.total,'host_available_memory_bytes':memory.available,
                 'process_cpu_percent':min(cpu/max(psutil.cpu_count() or 1,1),100) if _primed else None,
                 'logical_cpus':psutil.cpu_count(), 'disk_free_bytes':disk.free,'disk_total_bytes':disk.total,
                 'basis':'Local API process and host snapshot; CPU normalized across logical CPUs.'}
        _primed=True;_sample_time=now
        return _cached


@router.get('/audit')
def access_audit(request:Request,skip:int=Query(0,ge=0,le=10000),limit:int=Query(50,ge=1,le=200)):
    user=current_user(request.cookies.get(COOKIE,''))
    if not user or user['role']!='admin':
        raise HTTPException(403,'Administrator permission required')
    return read_access(skip,limit)
