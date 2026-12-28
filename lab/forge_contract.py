"""Submission validators for new hardware. No generated build flags, commands or paths."""
from __future__ import annotations

import json
import re
import unicodedata

from . import forge_firmware as fw
from . import forge_wiring as wires


def compact(data):
    return json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False)


def text(value,low,high,what="字段"):
    if (not isinstance(value,str) or not low<=len(value.strip())<=high or
            re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069]",value)):
        size=f"实际 {len(value.strip())} 字。" if isinstance(value,str) else ""
        raise ValueError(f"{what} 应为 {low}–{high} 字的文本。"+size)
    return value.strip()


def unique(rows):
    result={}
    for key,value in rows:
        if key in result:
            raise ValueError("JSON 不能重复提供 "+key)
        result[key]=value
    return result


def decode(payload):
    def forbidden(x):
        raise ValueError("拒绝数值 "+x)
    v=json.loads(payload,object_pairs_hook=unique,parse_constant=forbidden)
    if not isinstance(v,dict):
        raise ValueError("请提交 JSON 对象")
    compact(v)
    return v


def strings(v,n=2,cap=22,limit=700):
    if not isinstance(v,list) or not n<=len(v)<=cap:
        raise ValueError(f"该项应包含 {n} 至 {cap} 个不同的字符串")
    r=[text(s,2,limit) for s in v]
    if len(set(r))!=len(r):
        raise ValueError("请去掉重复项")
    return r


def fingerprint(value):
    return re.sub(r"[^a-z0-9]","",unicodedata.normalize("NFKC",value).lower())


def ref_code(s):
    return re.fullmatch("[0-9a-f]{24}",str(s)) is not None


def part_id(name):
    s=text(name,2,48,"公开型号")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 +_.()/\-]*",s) or ".." in s or len(fingerprint(s))<2:
        raise ValueError("型号请写可检索的厂商公开料号，不带说明。")
    return s


ROUTE = """用 choose 提交 JSON 对象。只选动态目录 discover 明确返回且支持的 Arduino ARM 或经典 AVR 目标，完整复制 fqbn。给待开发的总线外设分配 U2… 编号，板卡 U1 不放 devices。通用板载存储、串口、按钮、LED 等不需要定制驱动的无需拆出，若用户只需新板卡或板载功能则 devices 填空数组并声明对应 features。
{"title":"中文工程名","fqbn":"从索引选择","board":"从索引抄录实际板名，英文数字，可省 Arduino","features":["i2c","usb"],"period":5,
 "devices":[{"id":"U2","part":"厂商型号","links":["i2c"],"task":"设备职责和关键要求","reuse":""}],
 "comparison":["可实现方案和取舍","另一种满足需求的设计取舍"],"decision":"选择依据与风险","budget":null}
budget 仅限明确的人民币补购上限或 null。part 只写可检索英文型号（短料号最佳，勿写模块描述），links 为该驱动使用的总线子集，必须包含在 features 内。features 可选 i2c,spi,uart(Serial1),usb(Serial),sd(官方 SD 库),gpio,adc,pwm。只声明实际在应用或驱动中直接调用、能按正常业务产生有效事务的端口。编译依赖不单列。sd 自带 SPI，只有另外直接驱动 SPI 设备并使用 B::transfer 才会同时选 spi 和 sd，给独立器件定义驱动，包含板载直连芯片，并填写 spi 链接。周期 period 1–1000 毫秒，注意带宽和服务时间。
若资料库有精确兼容的驱动，填 reuse 卡号并保持 part。多颗同型号共用驱动。没有预设的完整项目需从原厂资料写驱动，不能减成灯、旋钮或假数据。"""


def check_direct_ports(spec):
    """A build dependency is not evidence that a second device was requested."""
    if {"sd","spi"}<=set(spec["features"]) and not any("spi" in p["links"] for p in spec["devices"]):
        raise ValueError("sd 已包含卡内部的 SPI。请移除重复的 spi 声明。若另有直连 SPI 器件，请按器件列出驱动并声明 spi 链接。")


def reviewed_ports(spec, submission):
    """After research, resolve a nested library dependency before building.

    Required peripherals, new libraries, the board, and the app period stay
    locked. A correction must be explicit; never infer it from failing tests.
    """
    if "internal_only" not in submission:
        return spec
    note=text(submission["internal_only"],12,300,"说明底层总线仅用于存储的资料依据")
    if (not {"sd","spi"}<=set(spec["features"])
        or any("spi" in p["links"] for p in spec["devices"])):
        raise ValueError("禁止撤销独立 SPI 设备的驱动、构建与验收。")
    wiring=submission.get("wiring",{})
    if not isinstance(wiring,dict) or any(n.get("type")=="spi" for n in wiring.get("nets",[]) if isinstance(n,dict)):
        raise ValueError("存在独立 SPI 接线，请保留直接通信测试并核对用途。")
    return dict(spec,features=[f for f in spec["features"] if f!="spi"],
                decision=text(spec["decision"]+"。存储内部总线复核 · "+note,3,900,"选型与内部总线说明，若超长请精简 internal_only"))


def route(data, boards, reusable):
    f,_=fw.config(data)
    fqbn=text(data.get("fqbn"),5,100,"完整 FQBN")
    if fqbn not in boards or not re.fullmatch(r"arduino:[A-Za-z0-9_]+:[A-Za-z0-9_-]+",fqbn):
        raise ValueError("先用 discover 查询准确的 Arduino 板卡标识，不能自行拼接。")
    board=boards[fqbn]
    chosen=part_id(data.get("board"))
    official=fingerprint(board["name"]).removeprefix("arduino")
    if fingerprint(chosen).removeprefix("arduino")!=official:
        raise ValueError("board 须对应所选 FQBN，请复制正式型号 "+board["name"]+"，特殊标点可省去。")
    devices=data.get("devices")
    if not isinstance(devices,list) or not 0<=len(devices)<=8:
        raise ValueError("devices 是 0–8 种需编写或复用驱动的外设列表。")
    parts=[]
    for i,d in enumerate(devices,2):
        if not isinstance(d,dict) or d.get("id")!="U"+str(i):
            raise ValueError("外设请依次从 U2 开始。")
        links=strings(d.get("links"),1,8,6)
        if not set(links)<=set(f):
            raise ValueError("外设接口缺少声明。")
        part=part_id(d.get("part"))
        if any(fingerprint(p["part"])==fingerprint(part) for p in parts):
            raise ValueError("相同型号应安排为一个驱动，可管理多个实例。")
        selected=d.get("reuse") or ""
        if selected:
            if (selected not in reusable or reusable[selected].get("kind")!="driver"
                    or fingerprint(reusable[selected]["part"])!=fingerprint(part)
                    or sorted(reusable[selected]["links"])!=sorted(links)):
                raise ValueError("复用型号、接口和当前资料库记录不一致。")
        parts.append(dict(id=d["id"],part=part,links=links,task=text(d.get("task"),4,500),reuse=selected))
    price=data.get("budget")
    if price is not None and (type(price) not in (float,int) or not 0<price<=1e8):
        raise ValueError("预算只能为正数或 null。")
    return dict(title=text(data.get("title"),3,72),fqbn=fqbn,features=f,period=data["period"],
                board=chosen,version=text(board.get("version"),1,60,"平台版本"),
                official_name=text(board.get("name"),1,200),devices=parts,budget=price,
                comparison=strings(data.get("comparison"),2,4),decision=text(data.get("decision"),10,900))


STUDY = """核实后提交 evidence 对象 {"facts":[{"id":"文档 ID","page":1,"anchor":"连续原文锚点","fact":"中文技术结论，注明单位与条件"}],"summary":"适配边界、版本、风险与不能从资料推断的事项"}。
facts 3–14 项，多文档可组合。每项证据须先真正 read 原厂文档，引用的页码取返回值 page。anchor 用该页 text 内短小独特原文（连续 4–76 字符，大小写和空白不敏感，勿拼接换写），仅用于定位。不能只凭型号或元数据。先找到正确型号和版本，再查电平、端子、地址、时序、编码、错误检查和初始化等实现要点。模块与裸芯片要区分。无证据时继续查官方链接，实在无法确认才 block，不能编造。"""


def normal(value):
    return "".join(unicodedata.normalize("NFKC",value).casefold().split())


def evidence(data, readings):
    rows=data.get("facts")
    if not isinstance(rows,list) or not 3<=len(rows)<=14:
        raise ValueError("每个型号至少提供三项真实定位的技术事实，最多十四项。")
    facts=[]
    for i,row in enumerate(rows,1):
        if not isinstance(row,dict) or not ref_code(row.get("id")) or type(row.get("page"))!=int:
            raise ValueError(f"第 {i} 条须填写实际文档 id 和整数页码")
        anchor=text(row.get("anchor"),4,76,"anchor")
        read=readings.get((row["id"],row["page"]),[])
        if not any(normal(anchor) in normal(view["text"]) for view in read):
            raise ValueError(f"第 {i} 条 {anchor!r} 在已读的指定页 text 内未找到，请重新 read 并照录。")
        if any(normal(anchor)==normal(f["anchor"]) and row["id"]==f["id"] for f in facts):
            raise ValueError(f"第 {i} 条重复锚点，请分别定位依据。")
        facts.append(dict(id=row["id"],page=row["page"],anchor=anchor,fact=text(row.get("fact"),6,480,"fact")))
    return dict(facts=facts,summary=text(data.get("summary"),8,850))


PLAN = """提交 design 对象
{"design":"整机架构与操作、资源/时间/功耗约束","interfaces":[{"id":"U2","api":"namespace 名、数据结构、完整 C++ 函数签名、参数、单位、错误语义、初始化/调用次序、有效范围"}],
"behavior":"50 至 16000 字的端到端可测契约，包括输入/输出协议、精确字段、单位和示例字节、边界与重试时序、故障和恢复。必须一致，不能留给两个工位各自猜测","requirements":["验收条目一","条目二","条目三"],
"jobs":{"code":"驱动与应用分工","qa":"功能验证任务","stress":"独立故障任务","docs":"装配和操作任务"},
"wiring":{...}}
接口表按 devices 逐个列出，驱动与应用共用 API，命名空间唯一。复用驱动保持原 API。验收预期先于实现。U1 是主控，U2 等为外设，wiring 中每个模块 name 包含原始 board 或 part 的完整英文型号，source 用对应的真实事实来源 ID。声明预算时填相同上限；两种方案都要核价，有缺口如实报出。板载资源不用另造排线。""" + wires.GUIDE


def plan(data, route, notes):
    ids=[d["id"] for d in route["devices"]]
    apis=data.get("interfaces")
    if not isinstance(apis,list) or [v.get("id") if isinstance(v,dict) else "" for v in apis]!=ids:
        raise ValueError("请按硬件清单填写接口 "+",".join(ids))
    apis=[dict(id=r["id"],api=text(r.get("api"),14,2200,"api")) for r in apis]
    jobs=data.get("jobs")
    if not isinstance(jobs,dict):
        raise ValueError("请分派各工位的任务")
    jobs={k:text(jobs.get(k),5,750,k) for k in ("code","docs","qa","stress")}
    w=wires.validate(data["wiring"])
    mods={m["id"]:m for m in w["modules"]}
    if w["board"]!="U1" or not set(["U1",*ids])<=mods.keys():
        raise ValueError("缺少原器件编号或主控板。")
    expected={"U1":route["board"],**{d["id"]:d["part"] for d in route["devices"]}}
    for m,decl in mods.items():
        if m in expected and fingerprint(expected[m]) not in fingerprint(decl["name"]):
            raise ValueError(f"图中 {m} 的 name 必须写全选定型号 {expected[m]}。")
        if m in notes and decl["source"] not in {r["id"] for r in notes[m]["facts"]}:
            raise ValueError(f"{m} 的来源必须来自它自己的资料记录。")
    allowed={f["id"] for item in notes.values() for f in item["facts"]}
    if not set(wires.source_refs(w))<=allowed:
        raise ValueError("请引用已核实的资料 ID，额外辅料可放 extras。")
    if route.get("budget") is not None and w.get("budget")!=route["budget"]:
        raise ValueError("预算与用户原始约束不一致")
    by_device={}
    for d in route["devices"]:
        types={r["type"] for r in w["nets"] if any(p.startswith(d["id"]+".") for p in [r["from"],*r["to"]])}
        missing=set(d["links"]).intersection({"i2c","spi","uart"})-types
        if missing and not mods[d["id"]].get("builtin"):
            raise ValueError(d["part"]+" 未画出 "+"/".join(sorted(missing)))
        by_device[d["id"]]=sorted(types)
    cost=wires.summary(w)
    return dict(design=text(data.get("design"),20,3200,"design"),interfaces=apis,
                behavior=text(data.get("behavior"),50,16000,"behavior"),
                requirements=strings(data.get("requirements"),3,28),jobs=jobs,wiring=w,
                pricing=cost,connections=by_device)
