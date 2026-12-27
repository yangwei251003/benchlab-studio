"""A bounded, project-local development team. No device operations or arbitrary commands."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
import contextlib
import threading
import time

from . import team_contract as c
from . import acceptance, blackbox
from .blackbox import pack
from .target_tools import require
from .targets import project_board, limits
from .io_firmware import header
from .io_plan import RESERVED
from .team_project import wiring_notes, Project, contract_text
from .team_link import Link, clean
from .team_store import Journal, WORKERS, ROLES, SECTIONS, exclusive, strict

ASSIGN={"code":c.CODE,"qa":c.TEST+c.QA,"stress":c.TEST+c.STRESS,"docs":c.DOCS}
PHASE={"code":"实现与交叉编译","qa":"从零推演正常行为","stress":"构造极限输入与故障","docs":"编写装配和排错指南"}
CAP=4


class Blocked(RuntimeError):pass


class Question(Blocked):
    """A worker needs clarification of an existing rule, not another privilege."""

    def __init__(self,role,reason):
        super().__init__(ROLES[role]+"提出限制。"+reason)
        self.role=role


class Director:
    """One main Codex conversation, four blind workers, one deterministic bench."""
    def __init__(self,folder,model,*,resume=False,link=None,parallel=4):
        self.folder=strict(folder)
        self.model=model
        self.resume=resume
        self.link=link or Link()
        self.parallel=max(1,min(int(parallel),4))
        self.cancel=threading.Event()
        self.done=threading.Event()
        self.start=time.monotonic()
        self.error=""
        self.j=None
        self.project=None
        self.runner=None
        self.coached=set()

    def snapshot(self):
        if self.j:return self.j.snapshot()
        return dict(title=self.folder.name,elapsed=int((time.monotonic()-self.start)*1000),
                    status="blocked" if self.error else "starting",events=[],roles={},cards={},reason=self.error)

    def begin(self):
        if self.runner:raise RuntimeError("本轮已经开始。")
        self.runner=threading.Thread(target=self.run,daemon=True,name="BenchLab-Team")
        self.runner.start()

    def interrupt(self):
        self.cancel.set()
        threading.Thread(target=self.link.interrupt,daemon=True).start()

    def guard(self):
        if self.cancel.is_set():raise InterruptedError("已暂停。已审核的成果与未决任务保留，可继续。")

    def run(self):
        try:
            with exclusive(self.folder):
                self.j=Journal(self.folder,self.model,self.resume)
                j=self.j
                try:
                    self.guard()
                    j.fence()
                    self.board=project_board(self.folder)
                    require(self.board)
                    j.event("lead","working",self.board.name+" · "+self.board.tool+" · 已检查所需依赖")
                    self.project=Project(j)
                    j.event("lead","connecting","连接本机 Codex · 复用同一服务，隔离各工位上下文")
                    self.link.connect(self.model)
                    self.guard()
                    self.plan()
                    self.develop()
                except Exception as exc:
                    stopped=self.cancel.is_set() or isinstance(exc,InterruptedError)
                    self.error=clean(exc,self.folder)
                    j.finish("paused" if stopped else "blocked","已暂停，审核成果与断点保留。" if stopped else self.error)
                finally:
                    self.link.close()
        except Exception as exc:
            self.error=clean(exc,self.folder)
        finally:self.done.set()
        return self.snapshot()

    def request(self,role,prompt,actions,receive,*,effort="low"):
        """Callbacks validate immediately. A prose-only response can never release a file."""
        self.guard()
        channel=self.link.channel(role)
        start=self.j.elapsed()
        result=[]
        blocked=[]
        errors=[]
        def deliver(a):
            self.guard()
            if result or blocked:return "已结束，请停止工具调用。"
            if len(errors)>=5:raise Blocked("提交未能满足检查，请结束本轮。")
            try:
                action=a.get("action")
                if action not in actions:raise ValueError("这个工位不能执行该操作。")
                text=c.prose(a.get("content"),1,96000)
                if action=="block":
                    blocked.append(text[:500])
                else:
                    final,answer=receive(action,text)
                    if final:result.append(answer)
                    else:return answer
                return "已接收。请立即结束本轮。"
            except InterruptedError:raise
            except Exception as e:
                message=clean(e,self.folder)[:1150]
                errors.append(message)
                self.j.event(role,"repairing",message,kind="correction")
                raise ValueError(message) from None

        for i in range(2):
            self.guard()
            try:
                channel.chat(self.folder,self.model,prompt if not i else
                    "未收到可验收的工具提交。请依据上条任务用 bench 提交并修复问题。"+(errors[-1] if errors else ""),
                    "",None,deliver,lambda *a:None,schema=c.schema(("plan","release","decide","coach","block") if role=="lead"
                                                                 else actions),instructions=c.RULES,
                    effort=effort,timeout=540)
            except (TimeoutError,RuntimeError,OSError) as exc:
                self.guard()
                if result:break
                raise Blocked(f"{ROLES[role]}连接异常。{clean(exc,self.folder)[:220]} 请检查网络、登录或额度后继续。") from exc
            if result or blocked or len(errors)>=5:break
        self.guard()
        self.j.event(role,"idle","本轮工具交付结束",kind="turn",duration=self.j.elapsed()-start)
        if blocked:raise Question(role,blocked[0])
        if not result and errors:raise Question(role,"提交未通过。"+errors[-1])
        if not result:raise Blocked(ROLES[role]+"未交付有效成果。"+(errors[-1] if errors else "未收到有效工具调用，请检查模型后继续。"))
        return result[0]

    def plan(self):
        j,x=self.j,self.project
        if j.data["cards"].get("plan",{}).get("approved"):
            approved=j.get("plan")
            x.prepare(approved)
            j.event("lead","working","复核接口版本，恢复已放行的工作")
            return
        j.event("lead","working","阅读需求，定义接口、判定条件与各工位任务")
        j.event("lead","working","先从原始需求独立提炼正反对照和抗扰目标",kind="dispatch",to="qa")
        def audit():
            if "scope" in j.data:return j.data["scope"]
            j.event("qa","working","独立阅读用户需求，查找容易漏测的边界")
            def assess(action,text):
                scope=acceptance.scope_of(text)
                with j.lock:
                    j.data["scope"]=scope
                    j.event("qa","submitted",scope["reason"],kind="message",to="lead")
                return True,scope
            return self.request("qa",acceptance.SCOPE+"\n用户需求\n"+pack(x.brief),("assess","block"),assess)

        def plan_tool(action,text):
            self.guard()
            if action=="plan":
                x.plan=None
                p=c.plan_of(text,x.existing,target=self.board)
                j.event("rig","checking","试装两种载板，核对器件、电流、成本与网表")
                feedback=x.prepare(p)
                scope=survey.result()
                x.plan["scope"]=scope
                j.event("rig","accepted","两版接线与设计已读回，等待主理人放行",kind="message",to="lead")
                return False,feedback+"\n独立验收意见 "+pack(scope)+"\n"+acceptance.release_prompt(scope)
            if not x.plan or "scope" not in x.plan:raise ValueError("先提交完整 plan 并读取独立判据。")
            note,probe=acceptance.release_of(text,x.plan)
            if probe:x.plan["probe"]=probe
            x.release(note)
            return True,note
        with ThreadPoolExecutor(max_workers=1,thread_name_prefix="BenchLab-Scope") as pool:
            survey=pool.submit(audit)
            self.request("lead",c.design_prompt(self.board)+"\n"+acceptance.DESIGN+"\n"+c.CLOCK+
                "\nID 不得使用引脚名或这些保留名 "+" ".join(sorted(RESERVED))+
                "\n本次用户选定的资料\n"+pack(x.plan_context()),("plan","release","block"),plan_tool,effort="medium")

    def worker(self,k,note):
        self.guard()
        j,x=self.j,self.project
        p=x.plan
        d=p["spec"]
        j.event(k,"repairing" if note else "working",note or PHASE[k])
        task=c.code_prompt(self.board) if k=="code" else ASSIGN[k]
        prompt=(f"你是{ROLES[k]}。主理人分派 {p['tasks'][k]}\n"+task+"\n"+c.CLOCK+"\n"+limits(self.board)+
                ("\n"+c.BRIDGE_GUIDE if d.get("hx711") else "")+
                ("\n"+c.pot_guide(self.board) if d.get("pot") else "")+
                "\n用户方向 "+pack(x.brief)+"\n接口 "+pack(d)+"\n锁定约定\n"+contract_text(p))
        if "scope" in p:prompt+="\n独立验收目标 "+pack(p["scope"])
        if k=="code":
            prompt+="\n实际 io.h\n"+header(d)
            if x.existing and x.original_code:
                prompt+="\n复审已有源码，保留已有行为，确实无误可只交 KEEP，否则交完整修订源码。\n"+x.original_code
        if k=="docs":prompt+="\n下列段落将由台架另行写入指南，交付编辑不要重复或修改。\n"+wiring_notes(p)
        if k in ("qa","stress") and x.original:
            prompt+="\n避免重名，勿复用这些原场景标题 "+pack([f["name"] for f in x.original])
        if note:
            prompt+="\n返工意见\n"+note
            if k in j.data["cards"]:
                prior=j.get(k,pending=True)
                prompt+="\n上一版\n"+(prior["source"] if k=="code" else pack(prior))
                if k in ("qa","stress"):prompt+="\n"+c.REVISE
        prompt+="\n用 submit 提交。"
        def submit(action,text):
            self.guard()
            if k=="code":j.event(k,"checking","检查应用层边界，使用 "+self.board.tool+" 构建 "+self.board.short+" 固件")
            # Only the two test authors share a title namespace. Keep compile and I/O parallel.
            with (j.lock if k in ("qa","stress") else contextlib.nullcontext()):
                payload,caption=x.submission(k,text)
                self.guard()
                j.stage(k,k,payload,caption)
            with j.lock:j.data.get("advice",{}).pop(k,None)
            return True,k
        return self.request(k,prompt,("submit","block"),submit,effort="medium" if k=="code" else "low")

    def evaluate(self):
        self.guard()
        j,x=self.j,self.project
        j.event("rig","checking","从复位执行独立用例，注入压力与异常输入")
        def progress(key,i,n):
            labels={"qa":"功能回放","stress":"反例回放","original":"原始回归","guard":"抗扰动对照","auto":"自动施压"}
            j.event("rig","checking",f"{labels[key]}  {i} / {n}",kind="run",batch=key,index=i,count=n)
        result=blackbox.evaluate(x.work,x.suites(),True,cancel=self.cancel,progress=progress)
        self.guard()
        if result["sha256"]!=j.get("code",pending=True)["build"]["sha256"]:
            raise ValueError("台架二进制与提交版本不一致。请重新验证。")
        groups=result["groups"]
        n=sum(len(r) for r in groups.values())
        status=(f"{n} 个场景 · {result['ticks']} 帧 · {result['assertions']} 项断言"
                if result["ok"] else f"发现 {len(result['failures'])} 个异常场景")
        j.stage("rig","rig",result,status)
        if not result["ok"]:
            j.event("rig","failed",result["failures"][0]["reason"],kind="failure",to="lead")
        return result

    def review(self,targets,rig=None):
        j,x=self.j,self.project
        self.guard()
        final=rig is not None
        j.event("lead","checking","核对台架证据并审签" if final else
                "提前审查 · "+"、".join(SECTIONS[k] for k in targets))
        pending={k:j.get(k,pending=True) for k in targets}
        plan=x.plan
        req=dict(targets=targets,rules=plan["contract"],spec=plan["spec"],request=x.brief,
                 submissions={k:(v["source"] if k=="code" else v) for k,v in pending.items()})
        if "scope" in plan:req["independent"]=plan["scope"]
        if "docs" in pending:req["guide_policy"]="wiring 由台架依端子图自动生成。编辑仅交付其他四项，不要求其重复供电、端子或价格。"
        if final:
            qa=pending["qa"];stress=pending["stress"]
            missing=set(range(1,len(plan["contract"])+1))-{i for m in (qa,stress) for r in m["covers"] for i in r}
            req.update(failures=rig["failures"],ok=rig["ok"],ticks=rig["ticks"],assertions=rig["assertions"],
                       missing_rules=sorted(missing),states=rig["states"],leds=rig["lit"],repeat=rig.get("repeat"),
                       auto=[s["name"] for s in rig["groups"].get("auto",[])],
                       control=plan.get("probe"),controlled=rig["groups"].get("guard",[]))
            if rig["failures"]:
                req["failing_cases"]=[x.suites()[v["group"]][v["index"]-1] for v in rig["failures"][:5]
                                      if v["group"] in ("original","guard")]
        prompt=(c.LEAD_REVIEW+"\n测试员可在用例末尾追加步骤、修正有明确依据的预期、另增用例或变体。不能删除检查或改变旧刺激。若逐帧预期在某步内变化，需指示 split 保留原时长和每个逐帧检查，明确变化时刻和各段预期，不可降级为步末断言。请明确场景号和步骤号。勿要求用变体覆盖原例。"+
                "\n"+c.CLOCK+("\n"+c.BRIDGE_GUIDE if plan["spec"].get("hx711") else "")+
                ("\n"+c.pot_guide(self.board) if plan["spec"].get("pot") else "")+
                ("\n这是最终审查。核对未覆盖规则、失效与复测结果。台架未通过必须定向返工。" if final else
                 "\n这是提前审查，只审本批内容，按约定检查即可，台架和其它工位仍在进行。")+
                "\n审查资料\n"+pack(req))
        def decide(action,text):
            data=c.verdict(text,targets,final)
            fixes=data["repair"]
            if final:
                if not rig["ok"] and not set(fixes)&{"code","qa","stress"}:
                    raise ValueError("仍有台架失败。必须明确退回相关固件或测试，禁止直接通过。")
                if missing and not set(fixes)&{"qa","stress"}:
                    raise ValueError("这些规则缺少验收映射 "+str(sorted(missing))+"。请退给测试员补充。")
                if any(a["group"] in ("auto","original","guard") for a in rig["failures"]) and "code" not in fixes:
                    raise ValueError("原有场景、抗扰对照或自动守卫失败，只能修订程序，不能改写基准。")
            return True,data
        data=self.request("lead",prompt,("decide","block"),decide,effort="medium" if final else "low")
        for k,note in data["approve"].items():
            if not j.data["cards"][k]["approved"]:j.approve(k,note)
        for k,note in data["repair"].items():
            with j.lock:
                j.data["cards"][k].update(approved=False,returned=note)
                j.event("lead","checking","退回"+SECTIONS[k]+" · "+note,kind="return",to=k,section=k)
                j.event(k,"repairing","待修订 · "+note)
        return data

    def consult(self,requests):
        """One bounded escalation per worker. Never alter checks, budgets or device scope."""
        j=self.j
        for k in requests:
            if k in self.coached:raise Blocked(requests[k]+" 主理人已协助一次，请查看交接记录后继续。")
        self.coached.update(requests)
        self.guard()
        j.event("lead","checking","复核工位疑问，检查能否在原约定下解决")
        def coach(action,text):
            replies=c.decode(text)
            c.keys(replies,requests)
            return True,{k:c.prose(note,10,1200) for k,note in replies.items()}
        summary={k:{"question":q,"assigned":self.project.plan["tasks"][k],
                    "review":j.data["cards"].get(k,{}).get("returned","")} for k,q in requests.items()}
        prompt=("工位遇到了无法自行解决的矛盾。请作为主理人援助，保持原设计、判据和全部既有检查。"
                "若单纯交付格式、时序或规则理解有误，用 coach 提交 JSON 对象，键为逐一求助的工位ID，值给出短而具体的操作建议。"
                "不得透露其他工位的源码或测试答案。不得通过更改范围、删减检查、接触设备、登录、追加预算或其他授权解决。"
                "若确实需要改目标、改器件、外部授权或无法完成，用 block 说明具体缺口。"
                "\n测试修订能力\n"+c.REVISE+"\n约定\n"+contract_text(self.project.plan)+"\n问题\n"+pack(summary))
        responses=self.request("lead",prompt,("coach","block"),coach,effort="medium")
        with j.lock:
            for k,reply in responses.items():
                j.data.setdefault("advice",{})[k]=reply
                j.event("lead","working",reply,kind="message",to=k)

    def dispatch(self,tasks,early):
        """Start the bench at submission time. Don't wait on prose or the manual."""
        j=self.j
        cards=j.data["cards"]
        inputs=("code","qa","stress")
        with ThreadPoolExecutor(max_workers=self.parallel,thread_name_prefix="BenchLab") as pool, \
             ThreadPoolExecutor(max_workers=2,thread_name_prefix="BenchLab-Review") as checks:
            pending=set()
            for k,note in tasks.items():
                j.event("lead","working",note or self.project.plan["tasks"][k],kind="dispatch",to=k,section=k)
                pending.add(pool.submit(self.worker,k,note))
            j.event("lead","waiting","监督任务，等待成果")
            first=rig=None
            questions={}
            reviewed=set()
            while pending:
                done,pending=wait(pending,timeout=.20,return_when=FIRST_COMPLETED)
                self.guard()
                for f in done:
                    try:f.result()
                    except Question as e:
                        questions[e.role]=str(e)
                        j.event(e.role,"waiting",str(e),kind="message",to="lead")
                with j.lock:
                    can_test=all(k in cards and not cards[k].get("returned") for k in inputs)
                    ordered=[k for k in WORKERS if k in tasks and k in cards and not cards[k].get("returned")]
                if can_test and rig is None:rig=checks.submit(self.checked_rig)
                if first is not None and first.done():
                    first.result()
                    first=None
                    if pending:j.event("lead","waiting","阶段审查已完成，等待其余工位")
                batch=[k for k in ordered if k not in reviewed]
                if early and first is None and batch and len(ordered)<len(tasks) and pending:
                    reviewed.update(batch)
                    first=checks.submit(self.review,batch)
            if first is not None:first.result()
            if rig is not None:rig.result()
        if questions:self.consult(questions)

    def checked_rig(self):
        j=self.j
        with j.lock:
            cards=j.data["cards"]
            from .challenge import engine
            signature=[cards[k]["sha"] for k in ("plan","code","qa","stress")]+[engine()]
            if cards.get("rig",{}).get("for_inputs")==signature:return j.get("rig",pending=True)
        result=self.evaluate()
        with j.lock:cards["rig"]["for_inputs"]=signature
        return result

    def develop(self):
        j,x=self.j,self.project
        cards=j.data["cards"]
        if "code" in cards and not cards["code"].get("returned"):
            x.compile(j.get("code",pending=True)["source"])
            if x.compiled["sha256"]!=j.get("code",pending=True)["build"]["sha256"]:
                raise Blocked("恢复时编译结果已变。请从工程另建复审副本。")
        for cycle in range(CAP+1):
            self.guard()
            j.fence()
            tasks={k:"\n".join(filter(None,[cards.get(k,{}).get("returned",""),j.data.get("advice",{}).get(k,"")])) for k in WORKERS
                   if k not in cards or cards[k].get("returned")}
            if tasks:self.dispatch(tasks,cycle==0 and len(tasks)>1)
            if any(k not in cards or cards[k].get("returned") for k in WORKERS):continue
            self.guard()
            rig=self.checked_rig()
            decision=self.review(list(WORKERS),rig)
            if decision["repair"]:
                if set(decision["repair"])-{"docs"}:
                    with j.lock:cards["rig"]["approved"]=False
                continue
            self.guard()
            j.approve("rig","主理人已核对功能、压力及自动守卫的实跑记录。")
            j.event("lead","checking","正式交付前，独立重编译并核对固件摘要")
            def update(message):
                self.guard()
                j.event("rig","checking",message)
            proof=x.ship(decision["summary"],rig,update)
            j.event("rig","accepted",proof["receipt"])
            j.stage("lead","final",proof,"软件验证完成 · 现场待验")
            j.approve("final",decision["summary"])
            j.finish("completed",proof["receipt"]+"。未连接实物。")
            return
        raise Blocked(f"已达到本轮 {CAP} 轮定向返工上限。原始失败和意见都已保留，可检查后继续。")
