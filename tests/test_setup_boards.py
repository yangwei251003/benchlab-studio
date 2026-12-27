"""Offline checks of the optional package installer. No global tools or network."""
import hashlib
from pathlib import Path
import stat
import tarfile
import zipfile

import pytest

from tools import setup_boards as setup


def archive(path, payload=b"self-test"):
    with zipfile.ZipFile(path,"w") as z:z.writestr("tool-1/bin/test",payload)
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def env(tmp_path,monkeypatch):
    managed=tmp_path/"managed";managed.mkdir()
    downloads=tmp_path/"archives";downloads.mkdir()
    monkeypatch.setattr(setup,"MANAGED",managed)
    monkeypatch.setenv("BENCHLAB_ARCHIVES",str(downloads))
    def offline(*a,**kw):raise AssertionError("network attempted")
    monkeypatch.setattr(setup.urllib.request,"urlopen",offline)
    return managed,downloads


def test_bad_checksum_then_recover_without_clobber(env,monkeypatch):
    managed,downloads=env
    raw=downloads/"tool"
    sha=archive(raw)
    name=downloads/(sha+".archive")
    name.write_bytes(b"incorrect")
    monkeypatch.setitem(setup.PACKAGES,"sample",("https://example.invalid/tool.zip",sha,True,"bin/test"))
    with pytest.raises(ValueError,match="校验失败"):setup.install_zip("sample")
    assert not list(managed.iterdir())
    name.write_bytes(raw.read_bytes())
    setup.install_zip("sample")
    marker=managed/"sample/bin/test"
    assert marker.read_bytes()==b"self-test"
    name.unlink()
    setup.install_zip("sample")  # complete package, no second fetch
    marker.unlink()
    keep=managed/"sample/keep"
    keep.write_bytes(b"preserve")
    with pytest.raises(ValueError,match="不完整"):setup.install_zip("sample")
    assert keep.read_bytes()==b"preserve"


def test_512_and_malformed_layout(env,monkeypatch):
    managed,downloads=env
    raw=downloads/"asset"
    archive(raw)
    sha=hashlib.sha512(raw.read_bytes()).hexdigest()
    raw.rename(downloads/(sha+".archive"))
    monkeypatch.setitem(setup.PACKAGES,"sample",("https://example.invalid/a",sha,False,"bin/test"))
    with pytest.raises(ValueError,match="缺少"):setup.install_zip("sample")
    assert not list(managed.iterdir())


@pytest.mark.parametrize("bad",["../escape","/root","dir/../escape",r"test\bad","C:/else","foo./bar","row /bad","a:fork","a/NUL","con.exe","AUX.log","foo/lpt4.txt"])
def test_bad_package_member(tmp_path,bad):
    file=tmp_path/"malformed"
    with zipfile.ZipFile(file,"w") as z:z.writestr(bad,b"test")
    if "\\" in bad:
        # zipfile converts backslash to slash at creation on Windows. Supply
        # the original directory record too, without changing the file payload.
        file.write_bytes(file.read_bytes().replace(bad.replace("\\","/").encode(),bad.encode()))
    with pytest.raises(ValueError,match="路径"):setup.unpack(file,tmp_path/"out")
    assert not (tmp_path/"out").exists()


def test_no_links_or_escape(env):
    managed,downloads=env
    for name in ("..","a/../b",str(downloads),str(managed),"."):
        with pytest.raises(ValueError):setup.destination(name)
    asset=downloads/"example"
    with zipfile.ZipFile(asset,"w") as z:
        f=zipfile.ZipInfo("inside");f.create_system=3;f.external_attr=stat.S_IFLNK<<16
        z.writestr(f,b"somewhere")
    with pytest.raises(ValueError,match="链接"):setup.unpack(asset,managed)
    with tarfile.open(asset,"w:gz") as t:
        f=tarfile.TarInfo("inside");f.type=tarfile.SYMTYPE;f.linkname="elsewhere"
        t.addfile(f)
    with pytest.raises(ValueError,match="链接"):setup.unpack(asset,managed,tgz=True)
    assert not list(managed.iterdir())


def test_only_documented_archive_types():
    for url,digest,single,marker in setup.PACKAGES.values():
        assert url.startswith("https://")
        assert len(bytes.fromhex(digest)) in (32,64)
        assert not Path(marker).is_absolute() and type(single)==bool
        setup.check_name(marker)
