"""Local progress and project files must survive Windows sharing conflicts."""
import os
import threading

import pytest
from lab import workspace, fsops


@pytest.mark.parametrize("code,blocked,success,calls",[(5,2,True,3),(32,5,True,6),(33,6,False,6),(112,1,False,1)])
def test_only_retry_bounded_access_conflicts(tmp_path,monkeypatch,code,blocked,success,calls):
    path=tmp_path/"workflow.json"
    workspace.save_json(path,{"before":True})
    replace=os.replace
    attempts=[]
    def contend(src,dest):
        if dest!=path:return replace(src,dest)
        attempts.append(src)
        assert workspace.read_json(path)=={"before":True}
        if len(attempts)<=blocked:
            exc=OSError("busy" if code!=112 else "disk full")
            exc.winerror=code
            raise exc
        return replace(src,dest)
    monkeypatch.setattr(fsops.os,"replace",contend)
    monkeypatch.setattr(fsops.time,"sleep",lambda seconds:None)
    if success:workspace.save_json(path,{"after":True})
    else:
        with pytest.raises(OSError,match="写入权限" if code==33 else "disk full"):
            workspace.save_json(path,{"after":True})
    assert len(attempts)==calls
    assert workspace.read_json(path)==({"after":True} if success else {"before":True})
    assert not list(tmp_path.glob("*.temp-*"))


@pytest.mark.skipif(os.name!="nt",reason="Windows file sharing")
def test_real_short_lived_reader(tmp_path):
    path=tmp_path/"workflow.json"
    workspace.save_json(path,{"stage":1})
    reader=path.open("rb")
    release=threading.Timer(.09,reader.close)
    try:
        release.start()
        workspace.save_json(path,{"stage":2})
    finally:
        release.join()
        reader.close()
    assert workspace.read_json(path)=={"stage":2}
    assert not list(tmp_path.glob("*.temp-*"))


@pytest.mark.parametrize('competing_writer',[True,False])
def test_folder_move_waits_for_release_but_never_clobbers(tmp_path,monkeypatch,competing_writer):
    source=tmp_path/"unpublished"
    source.mkdir()
    (source/"ours").write_bytes(b"pass")
    dest=tmp_path/"007"
    original=fsops.Path.rename
    attempts=[]
    def deny_once(self,target):
        attempts.append(self.name)
        if len(attempts)==1:
            err=PermissionError("sharing")
            err.winerror=5
            raise err
        return original(self,target)
    def pause(seconds):
        if competing_writer:
            dest.mkdir()
            (dest/"theirs").write_bytes(b"original")
    monkeypatch.setattr(fsops.Path,"rename",deny_once)
    monkeypatch.setattr(fsops.time,"sleep",pause)
    if competing_writer:
        with pytest.raises(FileExistsError,match='已变化'):
            fsops.move_new(source,dest)
        assert (dest/"theirs").read_bytes()==b"original"
        assert (source/"ours").read_bytes()==b"pass"
        assert len(attempts)==1
    else:
        fsops.move_new(source,dest)
        assert (dest/"ours").read_bytes()==b"pass" and not source.exists()
        assert len(attempts)==2
