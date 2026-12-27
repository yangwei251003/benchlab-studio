"""Canned messages shared by the offline GUI check and pytest. No model or device access."""
from collections import Counter
import json
import threading
import time

from lab.blackbox import pack
from lab.team_store import WORKERS


SPEC={"inputs":[dict(id="TOUCH",label="触点",kind="contact",ms=30)],
      "leds":[dict(id="LIT",label="指示灯")],"states":{"0":"空闲","1":"闭合"},
      "layout":{"width":300,"height":200,"nodes":[["TOUCH",60,95],["LIT",230,95]]}}
PLAN=dict(spec=SPEC,contract=["触点稳定三拍开始动作","动作时点亮唯一的灯并进入状态1","释放后连续三拍进入0状态并熄灯"],
          tasks={k:"按各自职责检查触点滤波" for k in WORKERS})
CODE="""#include "io.h"
void control(uint32_t now, uint32_t in, Output *out) {
    (void)now;
    if (in & IN_TOUCH) { out->state=1; out->leds=LED_LIT; }
}
"""
BAD=CODE.replace("out->state=1","out->state=0")


def batch(k):
    on=dict(state=1,leds="LIT")
    off=dict(state=0,leds="")
    return dict(cases=[
        dict(name=k+"触发",steps=[[20,"TOUCH",off],[10,"TOUCH",on]]),
        dict(name=k+"释放",steps=[[100,"TOUCH",on],[20,"",on],[10,"",off]]),
        dict(name=k+"保持",steps=[[30,"TOUCH",on],[200,"TOUCH",{"always":on}],[80,"",off]])],
        covers=[[1,2],[2,3],[1,3]])


class Offline:
    """Only the model boundary is faked. The isolated team never touches hardware."""
    def __init__(self,*,broken=False,refuse=False,ask=False):
        self.counts=Counter()
        self.broken=broken
        self.refuse=refuse
        self.ask=ask
        self.cancelled=threading.Event()
        self.prompts=[]
    def interrupt(self):self.cancelled.set()
    def close(self):self.cancelled.set()
    def connect(self,model):assert model=="local-test"
    def channel(self,k):
        outer=self
        class Worker:
            def chat(self,project,model,prompt,history,attachment,tool,notify,**kwargs):
                outer.counts[k]+=1
                outer.prompts.append((k,prompt))
                def call(a,text):
                    return tool(dict(action=a,content=text if isinstance(text,str) else pack(text)))
                if "assess" in kwargs["schema"]["inputSchema"]["properties"]["action"]["enum"]:
                    assert k=="qa" and "out->state" not in prompt
                    outer.counts[k]-=1
                    outer.counts["scope"]+=1
                    return call("assess",dict(criteria=[["滤波","消抖前保持原状"],["触发","满三拍点亮灯"],["恢复","满三拍释放熄灯"]],
                                              policy="contact",reason="触点需要消抖"))
                if k=="lead":
                    if "逐一求助" in prompt:
                        outer.counts["coach"]+=1
                        return call("coach",{"docs":"按规则给出操作时长，区分模拟结果和现场测量。"})
                    if "分派不同重点" in prompt:
                        p=dict(PLAN)
                        if "historical_tests" in prompt:p["spec"]=None
                        call("plan",p)
                        return call("release",dict(note="已交叉核对触点极性与输出映射",probe=dict(
                            source="TOUCH",setup=[],rest=[600,""],on=[600,"TOUCH"],off=[600,""],
                            observe=[{"state":0},{"state":1}])))
                    req=json.loads(prompt.split("\n审查资料\n",1)[1])
                    targets=req["targets"]
                    bad=req.get("ok") is False
                    if bad and outer.refuse:
                        return call("decide",dict(approve={a:"我认为完全通过" for a in targets},repair={},summary="未检查却宣称全部通过的错误裁定"))
                    return call("decide",dict(approve={a:"符合约定与检查要求" for a in targets if not (a=="code" and bad)},
                             repair={"code":"按第2条恢复状态赋值，错误读到了零。"} if bad else {},
                             summary="触点三拍滤波符合约定，现场电平和波形待实测。"))
                if k=="docs":
                    if outer.ask and outer.counts[k]==1:return call("block","不确定计时说明怎样与现场分开。")
                    return call("submit",{x:"按键装在侧板，核对行程。检查三拍行为与实物差异，先检查部件方向和断线。"*4 for x in ("setup","operate","checklist","limits")})
                if k=="code":
                    time.sleep(.10)
                    return call("submit",BAD if outer.broken and outer.counts[k]==1 else CODE)
                assert "out->state" not in prompt
                data=batch(k)
                if "避免重名" in prompt:
                    for case in data["cases"]:case["name"]="补充"+case["name"]
                return call("submit",data)
        return Worker()
