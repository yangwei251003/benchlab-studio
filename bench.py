"""Headless, software-only CLI. UTF-8 JSON for other local tools."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from lab.config import HOME, BASE
from lab.targets import BOARDS, board


def parser():
    cli=argparse.ArgumentParser(prog="bench.py",description="BenchLab Studio · 软件实验与复现，命令行不访问实物")
    cmd=cli.add_subparsers(dest="command",required=True)
    cmd.add_parser("doctor",help="检查依赖").add_argument("--check",action="store_true",help="实际导入扩展并查询工具链版本")
    cmd.add_parser("calc",help="直接解题").add_argument("text")
    cmd.add_parser("catalog",help="内置方向")
    boards=cmd.add_parser("boards",help="按需求比较主控和工具，或用临时工程实测构建及回放")
    select=boards.add_mutually_exclusive_group()
    select.add_argument("--needs",type=Path,help="选型条件 JSON")
    select.add_argument("--test",choices=BOARDS,help="实际编译与回放指定板卡，不读取设备")
    hardware=cmd.add_parser("hardware",help="查官方板卡目录或在临时目录自检，默认离线")
    h=hardware.add_mutually_exclusive_group(required=True)
    h.add_argument("--discover",metavar="QUERY",help="板名、架构名、芯片名或 all")
    h.add_argument("--test",metavar="FQBN",help="从查询结果复制准确的板型标识，执行编译及回放")
    h.add_argument("--library",action="store_true",help="列出本机核准的主控及驱动版本")
    hardware.add_argument("--online",action="store_true",help="允许更新索引和按需安装官方工具")
    cmd.add_parser("schema",help="电路定义格式")
    cmd.add_parser("projects",help="列出当前工作区的项目")
    cmd.add_parser("examples",help="首次添加两个内置示例，保留已有目录")
    cmd.add_parser("import-system",help="按系统清单导入独立子工程，不自动执行").add_argument("file",type=Path)
    cmd.add_parser("systems",help="列出系统与本机模块编号")
    cmd.add_parser("atlas",help="导出带内部链接的系统总图册").add_argument("id",help="systems 返回的系统编号")
    for name in ("validate","import"):
        q=cmd.add_parser(name,help="检查电路定义" if name=="validate" else "导入可信本地交接包为新工程")
        q.add_argument("file",type=Path)
    for name in ("compare","new"):
        q=cmd.add_parser(name,help="比较方向" if name=="compare" else "创建已明确选择的方案，默认不编译")
        if name=="new":
            group=q.add_mutually_exclusive_group(required=True)
            group.add_argument("--recipe",help="catalog 中的方案键")
            group.add_argument("--circuit",type=Path,help="自定义电路 JSON")
            group.add_argument("--target",choices=["study",*BOARDS],help="独立研究或主控工程")
            q.add_argument("--title",required=True)
            q.add_argument("--verify",action="store_true",help="创建后接着执行软件验证")
        q.add_argument("--goal",required=True)
        q.add_argument("--equipment",required=True)
        q.add_argument("--budget",required=True)
        q.add_argument("--level",choices=["入门","进阶","挑战"],required=True)
    cmd.add_parser("io-schema",help="开放式 I/O 定义和仿真约定").add_argument("--target",choices=BOARDS,default="f103")
    for name,help_ in (("status","阶段与证据"),("verify","重跑软件验证"),("export","导出交接包"),("firmware","导出板卡固件包或与当前工程核对"),
                       ("io-plan","检查或应用开放 I/O 配置"),("report","导出已验证 I/O 工程的离线 HTML")):
        q=cmd.add_parser(name,help=help_)
        q.add_argument("id",help="项目编号，如 003")
        if name=="verify":
            q.add_argument("--online",action="store_true",help="开放硬件复测时按原版本从官方补齐工具")
        if name=="io-plan":
            q.add_argument("file",type=Path,help="开放式 I/O JSON")
            q.add_argument("--apply",action="store_true",help="写入并保留旧版本，默认只试算")
        if name=="firmware":
            q.add_argument("--check",type=Path,help="核对已保存固件包，不解压、不写入设备")
        if name=="export":
            q.add_argument("--note",action="append",default=[],help="额外附带已复核的根目录 Markdown 文件，可重复指定")
    return cli


def by_id(key):
    if not re.fullmatch(r"\d{3,8}",key,re.ASCII):raise ValueError("请输入 3–8 位项目编号。")
    p=HOME/"projects"/key
    if p.resolve()!=p or not (p/"project.json").is_file():raise ValueError("找不到该工程。用 projects 查看可用编号。")
    return p


def load_spec(path):
    from lab.spec import parse
    if path.stat().st_size>60000:raise ValueError("请使用小于 60 KB 的电路定义文件。")
    return parse(path.read_text(encoding="utf-8-sig"))


def execute(a):
    action=a.command
    if action=="hardware":
        from contextlib import redirect_stdout
        from lab import forge_store as store,forge_sdk as sdk
        from lab.forge_probe import exercise
        with redirect_stdout(sys.stderr):
            if a.library:
                entries,issues=store.inventory(HOME)
                return dict(rows=[{k:v[k] for k in ("id","kind","part","project","links","fqbn","version")}
                                  for v in entries.values()],issues=issues)
            if a.test is not None:
                return exercise(a.test,online=a.online,notify=print)
            return sdk.discover(a.discover,online=a.online)
    if action=="boards":
        if a.test:
            from lab.target_check import exercise
            return exercise(board(a.test))
        from lab.selection import compare
        if a.needs and a.needs.stat().st_size>8192:raise ValueError("选型条件过长。")
        return compare(json.loads(a.needs.read_text(encoding="utf-8-sig")) if a.needs else {})
    if action=="doctor":
        from lab.diagnostics import inspect_runtime
        rows=inspect_runtime(a.check)
        return {"ready":all(not x["required"] or x["status"]=="ready" for x in rows),"checks":rows}
    if action=="calc":
        from lab.lesson import solve
        answer=solve(a.text)
        if not answer:raise ValueError("暂时无法用内置公式求解，请明确题型、参数和单位。")
        return {k:v for k,v in answer.data().items() if k!="curve"}
    if action=="io-schema":
        from lab.io_plan import helper,DETAIL
        return dict(type="io",target=a.target,guide=helper(board(a.target)),layout=DETAIL)
    if action in ("validate","schema"):
        from lab.spec import SCHEMA
        if action=="schema":return SCHEMA
        from lab.circuit import Circuit
        from lab.board import layout
        c=Circuit(load_spec(a.file))
        pads,tracks,nets=layout(c.board)
        return dict(type=c.spec["type"],pins=c.pins,pads=len(pads),nets=len(nets),modules=len(c.modules))
    from lab.intake import LIBRARY,local_options,check_brief,catalogue,estimates
    if action=="catalog":return LIBRARY
    if action in ("projects","examples"):
        if action=="examples":
            from lab.config import seed
            seed()
        from lab.workspace import files,read_json
        return [dict(id=f.parent.name,**{k:read_json(f).get(k,"") for k in ("name","target","kind")}) for f in files()]
    from lab import pipeline, review
    if action in ("systems","atlas"):
        from lab.systems import list_all
        found=list_all(HOME)
        if action=="systems":return found
        record=next((item for item in found if item["id"]==a.id),None)
        if record is None:raise ValueError("系统编号不存在。请用 systems 核对。")
        from PySide6.QtWidgets import QApplication
        from lab.atlas import make_atlas
        # Native Windows fonts are absent from Qt's generic offscreen plugin.
        # The renderer creates no visible window even with the Windows platform.
        args=["BenchLab","-platform","windows"] if sys.platform=="win32" else ["BenchLab"]
        app=QApplication.instance() or QApplication(args)
        path=make_atlas(HOME,record)
        return dict(id=record["id"],file=str(path),projects=len(record["members"]))
    if action=="import-system":
        from lab.system_transfer import import_group
        rec=import_group(HOME,a.file)
        return dict(id=rec["id"],mapping=rec["imported_ids"],verified=False,
                    message="先审查各子项目来源和代码，再在系统集成中逐项复测。")
    if action=="import":
        from lab.exchange import restore
        return dict(id=restore(a.file).name,verified=False,message="导入成功，先审查来源与代码，再运行 verify")
    if action in ("new","compare"):
        brief={k:getattr(a,k) for k in ("goal","equipment","budget","level")}
        check_brief(brief)
        if action=="compare":return local_options(brief)
        if a.recipe:chosen=catalogue(a.recipe)
        elif a.circuit:chosen=dict(name="自定义电路",spec=load_spec(a.circuit))
        else:chosen=dict(name="独立工程",target=a.target)
        choice=estimates(chosen,brief)
        p=pipeline.materialise(dict(brief,title=a.title),choice)
        if not a.verify:return dict(id=p.name,verification="pending")
        print("已保留项目 "+p.name+"，可用 verify "+p.name+" 再次运行。",file=sys.stderr)
        action="verify"
    else:p=by_id(a.id)
    if (p/"forge.json").is_file():
        from contextlib import redirect_stdout
        from lab.forge_exchange import command
        with redirect_stdout(sys.stderr):
            return command(p,a)
    if action=="verify":
        result=pipeline.run_pipeline(p)
        return dict(id=p.name,status=result["status"],summary=result["summary"],steps=result["steps"],physical=False)
    if action=="io-plan":
        from lab.io_plan import apply, normalize
        if a.file.stat().st_size>60000:raise ValueError("I/O 配置限 60 KB。")
        from lab.targets import bind,project_board
        spec=normalize(bind(json.loads(a.file.read_text(encoding="utf-8-sig")),project_board(p)))
        note=apply(p,spec,dry=not a.apply)
        return dict(id=p.name,written=a.apply,summary=note,channels=spec["inputs"]+spec["leds"]+([spec["servo"]] if spec["servo"] else []))
    if action=="firmware":
        from lab.target_kit import package
        return package(p,a.check)
    if action=="report":
        from PySide6.QtWidgets import QApplication
        from lab.io_report import export_report
        app=QApplication.instance() or QApplication(["BenchLab"])
        return dict(id=p.name,file=str(export_report(p)),physical=False)
    if action=="export":return dict(id=p.name,file=str(review.export(p,getattr(a,"note",()))))
    status=review.overview(p)
    return {k:v for k,v in status.items() if k not in ("model","work","decision")}


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        data=execute(a)
        print(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False))
        if isinstance(data,dict) and (data.get("status")=="partial" or data.get("ready") is False):return 3
    except Exception as error:
        from lab.diagnostics import explain
        print(json.dumps(dict(error=str(error),recovery=explain(error)),ensure_ascii=False),file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit(main())
