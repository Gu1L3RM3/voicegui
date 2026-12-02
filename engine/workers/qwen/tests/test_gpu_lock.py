import fcntl
import os

import pytest

from qwen_worker.errors import WorkerError
from qwen_worker.gpu_lock import GpuLock


def locked_by_someone_else(path) -> bool:
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


def test_missing_file_means_no_lock_and_nothing_is_created(tmp_path):
    path = tmp_path / "x" / "heavy.lock"
    lock = GpuLock(path)
    lock.acquire()
    lock.release()
    assert not path.parent.exists()


def test_holds_the_lock_until_released(tmp_path):
    path = tmp_path / "heavy.lock"
    path.touch()
    lock = GpuLock(path)
    lock.acquire()
    assert locked_by_someone_else(path)
    lock.release()
    assert not locked_by_someone_else(path)


def test_acquire_and_release_are_idempotent(tmp_path):
    path = tmp_path / "heavy.lock"
    path.touch()
    lock = GpuLock(path)
    lock.acquire()
    lock.acquire()
    lock.release()
    lock.release()
    assert not locked_by_someone_else(path)


def test_reports_gpu_busy_when_another_process_holds_it(tmp_path):
    path = tmp_path / "heavy.lock"
    path.touch()
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(WorkerError) as error:
            GpuLock(path).acquire()
        assert error.value.code == "gpu_busy"
    finally:
        os.close(fd)


def test_does_not_change_the_file(tmp_path):
    path = tmp_path / "heavy.lock"
    path.write_text("content")
    before = path.stat().st_mtime_ns
    lock = GpuLock(path)
    lock.acquire()
    lock.release()
    assert path.read_text() == "content" and path.stat().st_mtime_ns == before
