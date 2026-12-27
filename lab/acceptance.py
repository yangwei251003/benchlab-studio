"""Translate a reviewed input/output relation into unseen, deterministic bench stimuli.

No application names, state conventions or sample thresholds are built in. Each
test starts at reset, proves its baseline, then varies just the input under test.
"""
from __future__ import annotations
from copy import deepcopy
from .io_fixture import bits, validate
from .io_trial import case_for
from .io_plan import _integer
from .team_contract import decode, keys, prose


SCOPE="""你是独立验收员。在任何人看见实现前，从用户原话与选择中找出3–6个可观测验收条件。用 assess 的 content 提交 JSON
{"criteria":{"需求短语一":"可见的正反对照","需求短语二":"边界与预期","需求短语三":"异常时的预期"},"policy":"none","reason":"是否需要抗扰动复测及其对象"}。criteria 为 3–6 个互异的需求短语到验收方法的映射。
policy 为 sample、contact 或 none。模拟量跨阈值控制且需抗误触、抗抖动、稳定报警或去噪时选 sample，要针对测量信号本身；数字电平或按键要求忽略毛刺时选 contact。其他目标或不应容忍短脉冲的保护用 none。优先级 sample 高于 contact。避免杜撰数值和自行改变目标。只提交判据，不代替选型或编写代码。"""

DESIGN="""独立验收员正在从原始需求提出判据。阈值控制若需抗干扰，规则必须同时处理单拍异常、临界波动和持续越界。键的消抖不能代替传感器抗扰。按物理输入定义保持时间、回差和恢复。平均值单点过线不能直接触发。输入时间戳以软件时钟计，F103 仿真固定步进，支持 skips 的平台可测整拍丢失和时钟回绕，均不证明真实响应时间。实际采样存在抖动，禁止把两次读数恰好相差100ms作为可用前提，允许合理偏差并定义丢样。保持新样本与旧值的区别。若有机械复核，明确变化和稳定判定的顺序。
调用 plan 后会返回独立验收条件和放行格式。逐项复核，不一致就重交修订后的 plan。不要遗漏核心功能。"""

RELATION="""本次必须给出软件台架的抗扰动复测参数。release 的 content 为 JSON
{"note":"核对依据","probe":{"source":"被测通道ID","setup":[起始标定等步骤],"rest":[持续毫秒,"激活ID",原码],"on":[持续毫秒,"激活ID",原码],"off":[持续毫秒,"激活ID",原码],"observe":[{"state":正常状态号},{"state":触发状态号}],"edge":临界原码,"swing":噪声幅度原码}}。
步骤均为 [持续毫秒,"全部激活ID",原码]，仅在同时没有全桥和旋钮时省去原码。setup 是自复位进入工作态所需序列，允许 []，合计≤30秒。rest/on/off 是单步，各500–8000ms，时长取100的倍数。先保持 rest 能稳定就绪，再保持 on 必须真的触发，若应自动恢复，再保持 off 应能恢复，否则 off 写 null。observe 两个对象必须用同一个能区分正常和触发的单一输出键如 state（优先）、leds（仅常亮）、servo 或 value（仅离散）。抗扰期间应保持第一项。分别提供真实工作区、正例、恢复，无需编写压力序列。"""

ANALOG="""采样抗扰。全桥 source 写 CELL，旋钮写 POT。setup 结束对齐100 ms。edge 是本次标定下阈值的原码，swing 为典型小扰动半幅，建议约满量程原码 0.1%，不小于两个显示单位。rest 取阈值安全侧附近、距阈值至少两倍 swing，on 在另一侧且能触发，保证开关等配合输入正确。临界交替和单样本扰动由台架生成，其他输入维持 rest。"""
DIGITAL="""数字抗扰。source 写实际输入 ID。rest 与 on 只改变被测数字通道的激活位。省略 edge 与 swing。"""


def scope_of(text):
    obj=decode(text)
    keys(obj,["criteria","policy","reason"])
    if obj["policy"] not in ("none","sample","contact"):raise ValueError("请选择 sample、contact 或 none。")
    prose(obj["reason"],4,360)
    rows=obj["criteria"]
    if isinstance(rows,dict):rows=obj["criteria"]=[[k,v] for k,v in rows.items()]
    if not isinstance(rows,list) or not 3<=len(rows)<=6:raise ValueError("需3–6项独立验收条件。")
    for row in rows:
        if not isinstance(row,list) or len(row)!=2:raise ValueError("每个判据为[原始需求要点,可观测对照]。")
        prose(row[0],2,180);prose(row[1],4,320)
    return obj


def release_prompt(scope):
    kind=scope["policy"]
    if kind=="none":return "若已覆盖独立判据，release 的 content 填核对说明文字。"
    return RELATION+"\n"+(ANALOG if kind=="sample" else DIGITAL)


def release_of(text,p):
    policy=p.get("scope",{}).get("policy","none")
    if policy=="none":return prose(text,6,600),None
    data=decode(text)
    keys(data,["note","probe"])
    relation=data["probe"]
    if not isinstance(relation,dict):raise ValueError("需给出抗扰动参数。")
    generate(p["spec"],policy,relation)
    return prose(data["note"],6,600),relation


def generate(d,policy,r):
    """Hold the expectations fixed, perturb only the input, and retain a real positive control."""
    analog=policy=="sample"
    keys(r,["source","setup","rest","on","off","observe"]+(["edge","swing"] if analog else []))
    setup=r["setup"]
    if not isinstance(setup,list):raise ValueError("setup 须为起始步骤数组。")
    obs=r["observe"]
    if (not isinstance(obs,list) or len(obs)!=2 or not all(isinstance(a,dict) and len(a)==1 for a in obs)
            or set(obs[0])!=set(obs[1]) or not set(obs[0])<={"state","leds","servo","value"} or obs[0]==obs[1]):
        raise ValueError("observe 用两个不同的可验证结果，键必须相同且仅一个。")
    if "state" in obs[0] and any(str(o["state"]) not in d.get("states",{}) for o in obs):
        raise ValueError("请从已声明的状态选择观测量。")
    rest,on,off=r["rest"],r["on"],r["off"]
    rows=setup+[rest,on]+([off] if off is not None else [])
    case_for(d,rows,False)
    elapsed=sum(x[0] for x in setup)
    if elapsed>30000 or (analog and elapsed%100):raise ValueError("setup 合计≤30秒，采样抗扰需对齐整百毫秒。")
    for row in rows[len(setup):]:
        if not 500<=row[0]<=8000 or row[0]%100:raise ValueError("rest、on、off 各500–8000毫秒，100的倍数。")
    if analog:
        if d.get("pot"):
            from .targets import profile
            if r["source"]!="POT":raise ValueError("旋钮采样抗扰使用 POT。")
            if set(rest[1].split())!=set(on[1].split()):raise ValueError("旋钮抗扰正例只能改变旋钮原码。")
            lo,hi,width=0,profile(d).adc_max,10
        elif d.get("hx711") and r["source"]=="CELL":
            lo,hi,width=-8388608,8388607,100
        else:raise ValueError("采样抗扰需选对应的全桥 CELL 或旋钮 POT。")
        if any(v[2] is None for v in rows[len(setup):]):raise ValueError("请给出有效工作区原码。")
        edge=_integer(r["edge"],lo,hi,"临界值")
        swing=_integer(r["swing"],1,4194303,"扰动半幅")
        sign=1 if rest[2]<edge else -1
        if (edge-rest[2])*sign<2*swing or (on[2]-edge)*sign<swing:
            raise ValueError("稳态应距阈值至少两倍噪声幅度，正例在另一侧且至少越过一倍幅度。")
        impulse=[width,rest[1],on[2]]
        low=[width,rest[1],edge-sign*swing]
        high=[width,rest[1],edge+sign*swing]
    else:
        target=next((x for x in d["inputs"] if x["id"]==r["source"]),None)
        if not target:raise ValueError("source 须为已有数字输入。")
        if (bits(d["inputs"],rest[1])^bits(d["inputs"],on[1])!=bits(d["inputs"],target["id"])
                or rest[2:]!=on[2:]):
            raise ValueError("数字抗扰只改变 source，一个输入的受控对照。")
        width=max(10,target["ms"]-10)
        impulse=[width,*on[1:]]
        low,high=[10,*rest[1:]],[10,*on[1:]]
    def step(v,expect=None):
        return [v[0],v[1],deepcopy(expect or {}),*v[2:]]
    base=[step(x) for x in setup]+[step(rest,obs[0])]
    hold=dict(always=obs[0])
    result=[]
    def case(title,steps):
        result.append(dict(name="独立抗扰 · "+title,steps=deepcopy(base+steps)))
    positive=[step(on,obs[1])]
    if off is not None:positive.append(step(off,obs[0]))
    case("持续有效输入"+("与恢复" if off is not None else ""),positive)
    wait=[max(1200,rest[0]),*rest[1:]]
    case("孤立脉冲与延迟响应",[step(x,hold) for x in (impulse,wait,impulse,wait)]+positive)
    case("临界波动与持续触发",[step(x,hold) for pair in [(high,low)]*12 for x in pair]+[step(wait,hold)]+positive)
    validate(d,result,full=False)
    return result


def probes(plan):
    if not plan.get("probe"):return []
    return generate(plan["spec"],plan["scope"]["policy"],plan["probe"])
