"""Bounded retry at the Windows file-commit boundary, never rerun a build or device action."""
from __future__ import annotations
import os
from pathlib import Path
import time


def _identity(path):
    try:
        st=path.lstat()
    except FileNotFoundError:
        return None
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns


def _commit(src,dest,*,exclusive):
    src,dest=Path(src),Path(dest)
    initial=_identity(dest)
    if exclusive and initial is not None:
        raise FileExistsError("目标已存在，请重新选择名称或项目编号。")
    for pause in (.02,.05,.10,.20,.40,None):
        try:
            if exclusive:src.rename(dest)
            else:os.replace(src,dest)
            return
        except OSError as error:
            if getattr(error,"winerror",None) not in (5,32,33):raise
            if pause is None:
                raise PermissionError(f"未能保存 {dest.name}。检查写入权限并关闭占用文件的程序，在原工程重试。") from error
            time.sleep(pause)
            if _identity(dest)!=initial:
                raise FileExistsError(f"保存期间 {dest.name} 已变化。请重新打开并核对版本。") from error


def replace_file(src,dest):
    """Commit a staged file to its owned destination. Never truncate the last good file."""
    _commit(src,dest,exclusive=False)


def move_new(src,dest):
    """Install a new project or export without joining or overwriting another project."""
    _commit(src,dest,exclusive=True)
