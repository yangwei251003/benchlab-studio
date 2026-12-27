"""Exercise exactly the same background PDF process launched by the desktop."""
import pytest
from lab import systems,coupling,pipeline
from lab.intake import catalogue


def test_pdf_sections_links_and_next_group(tmp_path,monkeypatch):
    pymupdf=pytest.importorskip("pymupdf")
    monkeypatch.setenv("BENCHLAB_EDA","off")
    names=["loaded","filter","divider","lowfilter","fanout"]
    members=[]
    for i,key in enumerate(names):
        folder=pipeline.materialise(dict(title=f"模块 {i+1}",goal="检查总图册"),catalogue(key),tmp_path)
        members.append(dict(id=folder.name,role="断电核对端子",variant="bb"))
    record=systems.save(tmp_path,"从分压到低通","仅作台架建模，核对实际供电。",members)
    assert all(e["status"]=="verified" for e in systems.verify(tmp_path,record))
    coupling.save(tmp_path,record,coupling.simulate(tmp_path,record,"003.OUT","004"))
    path=systems.render_atlas(tmp_path,record)
    with pymupdf.open(path) as doc:
        assert len(doc.get_toc())==len(doc)
        assert "1.375" in doc[2].get_text()
        assert doc[0].get_links()[0]["page"]==1
        assert doc[1].get_links()[0]["page"]==0
        chapters=[a["page"] for i in (0,1) for a in doc[i].get_links()[2:]]
        assert len(chapters)==10 and chapters==sorted(set(chapters))
        for i,start in enumerate(chapters):
            stop=chapters[i+1] if i+1<len(chapters) else len(doc)
            assert "装配图册" in doc[start].get_text()
            for j in range(start,stop):
                links=doc[j].get_links()
                assert links[0]["page"]==i//8 and links[1]["page"]==chapters[i^1]
                assert all(start<=a["page"]<stop for a in links[2:])
        assert all(a["kind"]==1 and 0<=a["page"]<len(doc) for page in doc for a in page.get_links())


def test_multiple_pages_with_an_unfinished_project(tmp_path,monkeypatch):
    pymupdf=pytest.importorskip("pymupdf")
    monkeypatch.setenv("BENCHLAB_EDA","off")
    folder=pipeline.materialise(dict(title="单独分压",goal="制作图册"),catalogue("divider"),tmp_path)
    members=[dict(id=k,role="测试接口",variant="pcb") for k in ("099",folder.name)]
    rec=systems.save(tmp_path,"未完工项目","保留接口说明。"*360,members)
    path=systems.render_atlas(tmp_path,rec)
    with pymupdf.open(path) as doc:
        assert "待补齐" in doc[0].get_text()
        assert "没有附可复现" in doc[1].get_text()
        assert len(doc[0].get_links())==3
        first=doc[0].get_links()[1]["page"]
        assert first>=4 and "装配图册" in doc[first].get_text()
