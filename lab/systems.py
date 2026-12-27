"""Group independent projects without conflating subsystem checks with integration."""
from __future__ import annotations

import json
from pathlib import Path
from .fsops import move_new
import os
import re
import tempfile
import uuid

from .assembly import TYPES, cost
from .hardware import stamp,digest
from .workspace import read_json, save_json
from .review import overview, export
from .pipeline import run_pipeline


def reference(home,key):
    if not isinstance(key,str) or not re.fullmatch("[0-9]{3,8}",key):raise ValueError("项目编号无效。")
    path=home/"projects"/key
    if path.resolve()!=path:raise ValueError("不接受链接目录。")
    return path


def validate(home,record):
    if not re.fullmatch("[0-9a-f]{32}",record.get("id","")):raise ValueError("系统编号无效。")
    if not isinstance(record.get("name"),str) or not 1<=len(record["name"].strip())<=80:raise ValueError("请填写系统名称。")
    if not isinstance(record.get("integration"),str) or not 3<=len(record["integration"].strip())<=4000:
        raise ValueError("请说明各模块之间的接口、联调条件或待核对事项。")
    members=record.get("members")
    if not isinstance(members,list) or not 2<=len(members)<=50:raise ValueError("每个系统可加入 2–50 个独立项目。")
    seen=set()
    for item in members:
        reference(home,item["id"])
        if item["id"] in seen:raise ValueError("同一工程请勿重复加入。")
        seen.add(item["id"])
        if item.get("variant") not in TYPES:raise ValueError("装配版型无效。")
        if not isinstance(item.get("role"),str) or len(item["role"])>165:raise ValueError("请简要说明各模块职责。")
    return record


def save(home,name,integration,members,key=None):
    record=validate(home,dict(id=key or uuid.uuid4().hex,name=name.strip(),integration=integration.strip(),
                              members=members,updated=stamp()))
    path=home/"systems"/(record["id"]+".json")
    if path.exists():
        prev=read_json(path)
        if prev.get("imported_ids"):
            keep={m["id"] for m in members}
            record["imported_ids"]={a:b for a,b in prev["imported_ids"].items() if b in keep}
            if "suggested" in prev and {prev["suggested"]["source"].split(".")[0],prev["suggested"]["sink"]}<=keep:
                record["suggested"]=prev["suggested"]
        save_json(home/"systems/revisions"/(record["id"]+"-"+stamp()+".json"),prev)
    save_json(path,record)
    return record


def list_all(home):
    result=[]
    for path in (home/"systems").glob("*.json"):
        try:result.append(validate(home,read_json(path)))
        except (OSError,ValueError,TypeError,AttributeError,KeyError):continue
    return sorted(result,key=lambda x:x["updated"],reverse=True)


def inspect(home,record):
    validate(home,record)
    rows=[]
    total=[0.,0.];known=0
    for item in record["members"]:
        path=reference(home,item["id"])
        ok=False;money=None;units=None;physical=False;steps=0
        name="未找到项目"
        try:
            if not (path/"project.json").is_file():raise ValueError("项目已移动，请重新选择成员。")
            state=overview(path)
            name=state["info"]["name"]
            ok=state["valid"]
            status=state["summary"] if ok else state["error"] or state["next"]
            physical=state["phases"][-1][1]
            model=state["model"]
            if model:
                units=len(model.modules)
                steps=len(model.active(item["variant"]))
                if model.budget.prices:
                    money=model.budget.total(item["variant"])
                    known+=1
                    for j,n in enumerate(money):total[j]+=n
        except (OSError,TypeError,AttributeError,ValueError,KeyError,IndexError) as e:
            status=str(e)
        rows.append(dict(item,name=name,money=money,units=units,steps=steps,ok=ok,field=physical,detail=status))
    return dict(rows=rows,known=known,total=tuple(round(v,2) for v in total),passed=sum(x["ok"] for x in rows))


def verify(home,record,progress=lambda msg:None):
    validate(home,record)
    events=[]
    for i,item in enumerate(record["members"],1):
        path=reference(home,item["id"])
        prefix=f"{i}/{len(record['members'])}   {item['id']}   "
        try:
            if not (path/"project.json").is_file():raise ValueError("项目已移动。")
            result=run_pipeline(path,lambda msg:progress(prefix+msg))
            events.append(dict(id=item["id"],status=result["status"],summary=result["summary"]))
        except Exception as err:
            events.append(dict(id=item["id"],status="failed",summary=str(err)[:500]))
    save_json(home/"systems/runs"/(record["id"]+"-"+stamp()+".json"),events)
    return events


def summary(home,record):
    state=inspect(home,record)
    text=["# "+record["name"],"",record["integration"],"","## 子项目与接口","","以下结果逐个模块计算。接口电平、时序、共享资源、系统供电和联合运行仍需单独核对。",""]
    for i in state["rows"]:
        text.extend(["### "+i["id"]+" "+i["name"]+" · "+TYPES[i["variant"]],"",
                  "职责　"+(i["role"] or "待分配"),"","软件　"+("通过" if i["ok"] else "待核验")+"　"+i["detail"][:220],
                  "","本模块补购　"+(cost(i["money"]) if i["money"] else "未核价"),""])
    from .coupling import latest
    result,note=latest(home,record)
    if note:
        text+=["## 联动仿真","",note,""]
        if result:text+=[result["detail"],""]
    text+=["## 预算边界","",f"已核价 {state['known']} / {len(state['rows'])} 个模块，分别购置简单合计 {cost(state['total'])}。"
           "请另核对复用件、合单运费和未报价材料。","",
           "## 联调记录","","- 断电核对接口方向、电平、隔离和电源预算。","- 对照本版固件及图纸，分段验证输入、输出和异常状态。",
           "- 记录集成时的仪器、测量条件、现象、偏差与结论。子项目通过不能代替整机验收。"]
    return "\n".join(text)+"\n"


def pack(home,record):
    validate(home,record)
    output=home/"exports";output.mkdir(exist_ok=True)
    target=output/("系统交接-"+stamp())
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        folder=Path(tmp)/"delivery";folder.mkdir()
        (folder/"系统与联调.md").write_text(summary(home,record),encoding="utf-8")
        from .system_transfer import INDEX,blueprint,SUMMARY
        from .coupling import latest,export_to
        data,_=latest(home,record)
        save_json(folder/INDEX,blueprint(record,data))
        packages={name:digest((folder/name).read_bytes()) for name in (INDEX,SUMMARY)}
        if data:
            f=export_to(folder,record,data)
            packages[f.name]=digest(f.read_bytes())
        for i in record["members"]:
            source=reference(home,i["id"])
            if not (source/"project.json").is_file():raise ValueError("项目 "+i["id"]+" 已移动。请在系统中更新后导出。")
            archive=export(source)
            filename=i["id"]+".zip"
            data=archive.read_bytes()
            (folder/filename).write_bytes(data)
            packages[filename]=digest(data)
        (folder/"SHA256.json").write_text(json.dumps(packages,indent=2),encoding="utf8")
        if any(digest((folder/k).read_bytes())!=v for k,v in packages.items()):raise ValueError("系统交接文件不完整。")
        move_new(folder,target)
    return target


def render_atlas(home,record):
    """Run the Qt PDF renderer in a separate UI process so navigation stays responsive."""
    import subprocess
    from .config import BASE,PYTHON
    from .assistant import FLAGS
    validate(home,record)
    env=dict(os.environ,BENCHLAB_HOME=str(home),PYTHONUTF8="1")
    env.pop("PYTHONPATH",None)
    result=subprocess.run([str(PYTHON),"-X","utf8",str(BASE/"bench.py"),"atlas",record["id"]],
                          env=env,cwd=BASE,capture_output=True,creationflags=FLAGS,timeout=1200)
    if result.returncode:
        raise ValueError("图册生成中断。"+result.stderr.decode("utf-8","replace")[-350:])
    data=json.loads(result.stdout)
    path=Path(data["file"])
    if (data["id"]!=record["id"] or path.resolve().parent!=(home/"exports").resolve() or
            path.suffix.lower()!=".pdf" or not path.is_file()):
        raise ValueError("图册输出异常，请在系统详情页重新导出。")
    return path
