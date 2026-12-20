import asyncio
import json

import pytest

from app.core.job_manager import JobManager, JobCancelled


@pytest.mark.asyncio
async def test_queued_cancellation_skips_work_and_survives_restart(tmp_path):
    manager = JobManager(max_workers=1, storage_dir=tmp_path)
    await manager.start()
    calls = []
    async def work():
        calls.append(True)
    await manager.submit_job('cancel_queued', work)
    manager.request_cancel('cancel_queued')
    await manager.stop()
    assert calls == []
    assert manager.jobs['cancel_queued']['status'] == 'cancelled'
    assert manager.jobs['cancel_queued']['finished_at']
    assert json.loads((tmp_path / 'cancel_queued.json').read_text())['job']['status'] == 'cancelled'
    with pytest.raises(ValueError):
        manager.request_cancel('cancel_queued')


@pytest.mark.asyncio
async def test_running_job_checks_cancel_cooperatively_and_worker_continues():
    manager = JobManager(max_workers=1)
    await manager.start()
    started = asyncio.Event()
    release = asyncio.Event()
    async def work():
        started.set()
        await release.wait()
        manager.check_cancelled('running')
        raise AssertionError('Must not continue after a cancellation checkpoint')
    async def next_work():
        return 'next done'
    await manager.submit_job('running', work)
    await started.wait()
    manager.request_cancel('running')
    assert manager.jobs['running']['status'] == 'processing'
    release.set()
    await manager.submit_job('following', next_work)
    await manager.stop()
    assert manager.jobs['running']['status'] == 'cancelled'
    assert manager.jobs['following']['result'] == 'next done'


@pytest.mark.asyncio
async def test_duplicate_submission_is_rejected_and_progress_is_bounded():
    manager = JobManager(max_workers=1)
    await manager.start()
    async def work():
        return 1
    await manager.submit_job('same', work)
    with pytest.raises(ValueError):
        await manager.submit_job('same', work)
    manager.update_progress('same', 2, 'recognizing')
    assert manager.jobs['same']['progress'] == .99
    manager.update_progress('same', -1, 'detecting')
    assert manager.jobs['same']['progress'] == 0
    manager.check_cancelled(None)
    await manager.stop()
    assert manager.jobs['same']['progress'] == 1


@pytest.mark.asyncio
async def test_failed_input_can_retry_same_job_id_then_is_removed_on_success(tmp_path):
    upload = tmp_path / 'input.mp4'; upload.write_bytes(b'fixture')
    manager = JobManager(max_workers=1, upload_root=tmp_path)
    await manager.start()
    async def fail():
        raise RuntimeError('temporary failure')
    await manager.submit_job('retry', fail, recovery_metadata={'path': str(upload)})
    await manager.queue.join()
    assert upload.exists() and manager.retry_available('retry')
    async def success():
        return 'recovered'
    await manager.retry_job('retry', success)
    with pytest.raises(ValueError):
        await manager.retry_job('retry', success)
    await manager.stop()
    assert not upload.exists()
    assert manager.jobs['retry']['attempt'] == 2
    assert manager.jobs['retry']['result'] == 'recovered'
    assert manager.jobs['retry']['attempt_history'][0]['error'] == 'temporary failure'


def test_expired_failed_inputs_prune_only_inside_upload_root(tmp_path):
    import os
    import time
    root = tmp_path / 'uploads'; root.mkdir()
    expired = root / 'expired.mp4'; expired.write_bytes(b'x')
    outside = tmp_path / 'outside.mp4'; outside.write_bytes(b'x')
    old = time.time() - 26 * 3600
    os.utime(expired, (old, old)); os.utime(outside, (old, old))
    manager = JobManager(upload_root=root)
    for key, path in [('expired', expired), ('outside', outside)]:
        manager.jobs[key] = {'status': 'failed'}
        manager.metadata[key] = {'path': str(path)}
    assert not manager.retry_available('expired')
    assert not manager.retry_available('outside')
    assert manager.prune_expired_inputs() == 1
    assert not expired.exists() and outside.exists()
    manager.executor.shutdown()


def test_failed_input_can_be_discarded_without_removing_job_audit(tmp_path):
    upload = tmp_path / 'retained.mp4'; upload.write_bytes(b'fixture')
    manager = JobManager(upload_root=tmp_path)
    manager.jobs['failed'] = {'status': 'failed', 'error': 'failure'}
    manager.metadata['failed'] = {'path': str(upload)}
    manager.discard_input('failed')
    assert not upload.exists()
    assert manager.jobs['failed']['error'] == 'failure'
    assert manager.jobs['failed']['input_discarded_at']
    assert not manager.retry_available('failed')
    manager.executor.shutdown()
