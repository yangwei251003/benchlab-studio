"""Explicit opt-in. Synthetic prompts only, no hardware, private workspace or uploads."""
import argparse
import os
import sys
import tempfile
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))


def run(root):
    os.environ["BENCHLAB_HOME"]=str(root)
    from lab.assistant import Codex
    from lab.intake import Conversation
    from lab.pipeline import materialise,run_pipeline
    from lab.evidence import check
    from lab.workspace import Workspace
    bot=Codex()
    events=[]
    def notify(kind,detail):
        if kind=="tool":
            action=detail.split()[0]
            events.append(action)
            print("tool",action,flush=True)
    try:
        model=bot.connect()[0]
        print("ChatGPT connected, native app-server, model available",flush=True)
        q=Conversation()
        q.receive("请用 calculate 实际计算 RC 低通，10 kΩ，100 nF 的截止频率。只回答结果。","quick")
        answer=q.ask_ai(bot,model,notify)
        assert "calculate" in events and "159" in answer and not list((root/"projects").iterdir())
        print("PASS quick / 159 Hz / no project",flush=True)
        project=Conversation()
        project.receive("我要制作带按键请求的桌面交通灯，已有 STM32F103C8 和 ST-Link，预算 120 元，进阶。请用 propose 提交两个方向，分别使用 crossing、timed。不要代我选择。回复限六十字。","project")
        project.ask_ai(bot,model,notify)
        assert "propose" in events and len(project.data["choices"])==2 and not list((root/"projects").iterdir())
        print("PASS compare / 2 options / no automatic choice",flush=True)
        choice=next(x for x in project.data["choices"] if x.get("recipe")=="crossing")
        folder=materialise(dict(project.data["brief"],title="Software fixture"),choice)
        work=Workspace(folder)
        allowed={"list","read","write","wiring","verify","build","simulate"}
        def restricted(args):
            if args["action"] not in allowed:raise ValueError("Test cannot access physical tools")
            if args["action"]=="write" and args.get("name")!="firmware/qa.c":
                raise ValueError("Only firmware/qa.c is allowed")
            return work.tool(args)
        bot.chat(folder,model,"在当前隔离的交通灯工程，先用 read 看 firmware/pins.h，用 wiring 查 OUT1。只新增 firmware/qa.c，引入 bench.h 和 pins.h，使用 C11 _Static_assert 检查 CHANNELS == 3。必须用 verify 做一次真实软件验证。不要访问任何硬件、手册或联网检索。回复限八十字。","",None,restricted,notify)
        assert {"read","write","wiring","verify"}.issubset(events)
        assert "_Static_assert" in (folder/"firmware/qa.c").read_text(encoding="utf8")
        passed,summary=check(folder)
        assert passed,summary
        print("PASS project",summary,flush=True)
    finally:bot.close()


if __name__=="__main__":
    flags=argparse.ArgumentParser()
    flags.add_argument("--use-account",action="store_true",required=True,help="Uses ChatGPT plan for three synthetic turns")
    flags.parse_args()
    with tempfile.TemporaryDirectory(prefix="BenchLab-AI-") as tmp:
        run(Path(tmp))
