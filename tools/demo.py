"""Prepare a local teaching workspace. Explicitly opt in. Never reads attached hardware."""
from pathlib import Path
import argparse
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from lab.config import HOME,ensure_home,seed
from lab import systems,coupling
from lab.spec import parse
from lab.intake import catalogue,estimates
from lab.pipeline import materialise,run_pipeline
from lab.workspace import read_json,save_json
from lab.review import overview

LESSONS=[
    ("loaded","带载分压实验","用节点法与戴维南等效复核 3 V 到 1.875 V 的变化。"),
    ("filter","一阶低通实验板","测量 1 ms 时间常数，并对比理想信号源和带载分压输出。"),
    ("night","光控夜灯","比较两个阈值之间的回差和 ADC 超时保护。"),
    ("crossing","按键请求交通灯","核对按键去抖、清场、通行与松手时序。"),
    ("four-stage","工序进度指示器","使用四路 GPIO 和五个状态，验证非顺序跳转。"),
    ("fanout","温湿度与显示转接板","只设计无源转接板，验证 12 个端点及断线、短接覆盖。")
]


def create(home):
    ensure_home(home)
    if list((home/"projects").iterdir()) or (home/"data/examples-v3").exists() or list((home/"systems").glob("*.json")):
        raise ValueError("该工作区已有内容。请在程序中继续已有工程，或选择空的 BENCHLAB_HOME 演练。")
    seed(home)
    paths={k:home/"projects"/k for k in ("001","002")}
    for key,title,goal in LESSONS:
        choice=(catalogue(key) if key!="four-stage" else dict(name="四路五状态",level="进阶",
                       spec=parse((ROOT/"examples/four-stage.json").read_text(encoding="utf8"))))
        brief=dict(title=title,goal=goal,equipment="教学示例，未预扣库存",budget="不限",level=choice["level"])
        paths[key]=materialise(brief,dict(estimates(choice,brief),origin="teaching"),home)
    members=[dict(id=paths[k].name,role=role,variant=v) for k,role,v in [
        ("loaded","用戴维南等效模型提供 1.875 V 阶跃。","bb"),
        ("filter","RC 低通作为接收模块。读取串入源阻抗后的变化。","pcb"),
        ("crossing","可切换为此模块 PB12 的 ARM 时序作独立输入。","bb")]]
    spec=systems.save(home,"低压接口与瞬态响应",
              "两种仿真源任选其一，禁止并接。仅在软件里预演输出与低通的关系。实物联调前需复核驱动能力、电平、接地和负载。",members)
    save_json(home/"data/teaching.json",dict(ids={k:v.name for k,v in paths.items()},system=spec["id"]))
    return paths,spec


def verify(home,paths,spec):
    errors=[]
    for key,path in paths.items():
        try:
            outcome=run_pipeline(path)
            status=overview(path)
            if not status["valid"] or status["verified"]!=5:raise RuntimeError("软件阶段未全部完成")
            print(path.name,key,status["price"],outcome["summary"],"5/6",flush=True)
        except Exception as exc:
            errors.append(path.name)
            print("待处理",path.name,str(exc)[:380],flush=True)
    try:
        data=coupling.simulate(home,spec,paths["loaded"].name+".OUT",paths["filter"].name)
        coupling.save(home,spec,data)
        print("联动仿真",data["summary"],flush=True)
    except ValueError as exc:print("未保存联动配置",exc)
    if errors:raise ValueError("已保留所有项目。请在进度页修复并重跑 "+"、".join(errors))
    print("PASS 8 teaching projects / 1 system / software only",flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--create",action="store_true",required=True,help="仅在空白用户目录创建")
    cli.add_argument("--verify",action="store_true",help="逐个进行软件验证，需要 full 依赖和 ARM 工具链")
    args=cli.parse_args()
    try:
        paths,system=create(HOME)
        print("教学工程已生成",", ".join(p.name for p in paths.values()),flush=True)
        if args.verify:verify(HOME,paths,system)
    except (ValueError,OSError) as error:sys.exit(str(error))
