from io import BytesIO

from fastapi import HTTPException,UploadFile
import pytest


@pytest.mark.asyncio
async def test_upload_quota_rejects_and_removes_its_partial_file(monkeypatch,tmp_path):
    import app.main as main
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main,'ml_pipeline',object())
    monkeypatch.setattr(main.settings,'MAX_UPLOAD_STORAGE_BYTES',1)
    monkeypatch.setattr(main.settings,'MIN_FREE_DISK_BYTES',0)
    upload=UploadFile(filename='quota-fixture.mp4',file=BytesIO(b'test'))
    with pytest.raises(HTTPException) as rejected:
        await main.process_video_endpoint(file=upload,camera_id='TEST',process_every_frame=True,max_frames=0,source='demo')
    assert rejected.value.status_code==507
    assert list((tmp_path/'state'/'uploads').iterdir())==[]
