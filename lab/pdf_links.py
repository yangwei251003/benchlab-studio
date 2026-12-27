"""Add an outline and internal PDF links in the coordinate system used by Qt."""
from __future__ import annotations
import io
from pathlib import Path
from .fsops import replace_file
import uuid

from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import Fit


def add_navigation(path, toc, links):
    """Rectangles and destinations are in points from the top left. Page numbers in toc start at 1."""
    path=Path(path)
    pdf=PdfReader(io.BytesIO(path.read_bytes()))
    result=PdfWriter(clone_from=pdf)
    if len(result.pages)!=len(toc):
        raise ValueError("PDF 页数与目录条数不匹配。")
    parent=None
    for level,title,page in toc:
        if level==1:
            parent=result.add_outline_item(title,page-1,is_open=False)
        elif level==2 and parent is not None:
            result.add_outline_item(title,page-1,parent=parent)
        else:raise ValueError("PDF 目录层级无效。")
    boxes=[(float(p.mediabox.width),float(p.mediabox.height)) for p in result.pages]
    for src,rect,dst,y in links:
        if src==dst:continue
        width,height=boxes[src]
        x0,t,x1,b=rect
        x0=max(0,x0);x1=min(width,x1)
        y0=max(0,height-b);y1=min(height,height-t)
        if x1<=x0 or y1<=y0:continue
        top=min(boxes[dst][1],max(0,boxes[dst][1]-y))
        annotation=Link(rect=(x0,y0,x1,y1),target_page_index=dst,fit=Fit.xyz(0,top,0))
        result.add_annotation(src,annotation)
    dest=path.with_suffix("."+uuid.uuid4().hex+".tmp")
    try:
        with dest.open("xb") as f:result.write(f)
        with dest.open("rb") as f:
            check=PdfReader(f)
            def items(seq):
                return sum(items(item) if isinstance(item,list) else 1 for item in seq)
            if len(check.pages)!=len(toc) or items(check.outline)!=len(toc):
                raise ValueError("PDF 导航回读失败。")
            for page in check.pages:
                fonts=page["/Resources"].get("/Font")
                if not fonts or not fonts.get_object():
                    raise ValueError("PDF 缺少文字字体。请检查系统中文字体和 Qt 平台配置后重新导出。")
        replace_file(dest,path)
    finally:
        dest.unlink(missing_ok=True)
        result.close()
        pdf.close()
