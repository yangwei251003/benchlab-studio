"""Native project-system pages. All operations remain local and software-only."""
from __future__ import annotations
from PySide6.QtWidgets import QCheckBox,QComboBox,QLineEdit,QPlainTextEdit,QApplication,QProgressBar,QFileDialog
from .style import label,button,row,box,open_path
from .assembly import TYPES,cost
from .workspace import files,read_json
from . import systems


class SystemPages:
    def systems_page(self):
        if self.working:return
        l=self.page("systems","实验空间    /    系统集成")
        self.import_group_btn=button("导入整组",self.receive_group,"plain","box")
        l.addLayout(row(label("系统集成","pageHeading"),None,self.import_group_btn,button("组织子项目",lambda:self.edit_system(None),"primary","plus")))
        l.addWidget(label("大型工程可以分别管理电源、控制、传感与执行模块，在这里记录接口、汇总预算和逐项复测。","deck",True))
        entries=systems.list_all(self.home)
        if not entries:
            card,c=box("card",21,17)
            c.addWidget(label("先让单个模块工作，再做系统联调","h2"))
            for k,detail in [("01","在项目库建立独立子项目，例如采集板、状态指示和主控。"),
                   ("02","把相关项目加入同一系统，标明分工和接口。核对板型、供电、信号方向和共享资源。"),
                   ("03","逐个复测后整组交接。独立仿真无法确认组合后的电气兼容性，联调仍需另行验证。")]:
                c.addLayout(row(label(k,"number"),label(detail,"deskText",True)))
            c.addLayout(row(button("打开项目库",self.projects,"plain","folder"),None))
            l.addWidget(card)
        for rec in entries:
            box_,q=box("card",16,10)
            q.addLayout(row(label(rec["name"],"h2",True),None,label(str(len(rec["members"]))+" 个模块","quiet"),
                        button("查看系统",lambda r=rec:self.system_detail(r),"","arrow")))
            q.addWidget(label(rec["integration"][:260],"muted",True))
            head="整组导入" if rec.get("imported_ids") else "本机创建"
            q.addWidget(label(head+"    /    "+ "  ·  ".join(m["id"] for m in rec["members"]),"small",True))
            l.addWidget(box_)
        l.addStretch()

    def receive_group(self):
        if self.working:return
        from .system_transfer import import_group
        path,_=QFileDialog.getOpenFileName(self,"选择可信交接目录中的系统清单.json","","系统清单 (系统清单.json)")
        if not path:return
        def ready(record):
            self.system_detail(record)
            self.banner_message("已按新编号导入独立副本。先审阅来源、图纸与代码，再点逐项复测。旧的库存、仿真和现场记录不会沿用。",True)
        self.run("核对清单与子工程…",lambda:import_group(self.home,path,self.progress),ready)

    def edit_system(self,record):
        if self.working:return
        data=record or {}
        l=self.page("systems","系统集成    /    组织子项目")
        self.system_title=QLineEdit(data.get("name",""))
        self.system_title.setMaxLength(80);self.system_title.setPlaceholderText("系统名，例如 室内采样与提示终端")
        self.system_notes=QPlainTextEdit(data.get("integration",""))
        self.system_notes.setFixedHeight(105)
        self.system_notes.setPlaceholderText("目标、接口和联调条件。例如先分别测试输入与提示模块，再核对电平、采样频率与共地条件。")
        l.addLayout(row(label("组织子项目","pageHeading"),None,button("返回",self.systems_page,"plain"),button("保存系统",lambda:self.save_system(data.get("id")),"primary","check")))
        l.addWidget(self.system_title);l.addWidget(self.system_notes)
        l.addWidget(label("选至少两个独立项目。不会合并源码、自动连线或向设备写入。","muted",True))
        members={m["id"]:m for m in data.get("members",[])}
        self.system_inputs={}
        for path in files():
            item=read_json(path);key=path.parent.name
            m=members.get(key,{})
            panel,c=box("card",14,9)
            sel=QCheckBox(key+"    "+item["name"][:29])
            sel.setChecked(bool(m))
            version=QComboBox()
            for typ,name in TYPES.items():version.addItem(name,typ)
            version.setCurrentIndex(1 if m.get("variant")=="pcb" else 0)
            c.addLayout(row(sel,None,label(item.get("target",""),"quiet"),version))
            role=QLineEdit(m.get("role",""))
            role.setMaxLength(165);role.setPlaceholderText("此模块的职责、输入与输出、待确认问题")
            role.setVisible(bool(m));sel.toggled.connect(role.setVisible)
            c.addWidget(role);l.addWidget(panel)
            self.system_inputs[key]=(sel,version,role)
        l.addLayout(row(button("保存并查看",lambda:self.save_system(data.get("id")),"primary","check"),None))
        l.addStretch()

    def save_system(self,key):
        try:
            members=[dict(id=k,variant=v.currentData(),role=text.text().strip()) for k,(cb,v,text) in self.system_inputs.items() if cb.isChecked()]
            rec=systems.save(self.home,self.system_title.text(),self.system_notes.toPlainText(),members,key)
            self.system_detail(rec)
        except Exception as err:self.interrupted(err)

    def system_detail(self,record):
        if self.working:return
        try:result=systems.inspect(self.home,record)
        except Exception as err:return self.interrupted(err)
        l=self.page("systems","系统集成    /    联调与交接")
        self.active_system=record
        l.addLayout(row(label(record["name"],"pageHeading",True),None,button("修改分工",lambda:self.edit_system(record),"plain","code"),
                        button("所有系统",self.systems_page,"","folder")))
        l.addWidget(label(record["integration"],"deck",True))
        if record.get("imported_ids"):
            detail="    ·    ".join(a+" → "+b for a,b in record["imported_ids"].items())
            l.addWidget(label("交接编号 → 本机编号      "+detail,"muted",True))
        size=len(result["rows"])
        card,c=box("card",17,13)
        c.addLayout(row(label(f"软件验证    {result['passed']} / {size} 个子项目","h2"),None,
                   label("整机联调另行核对","warn")))
        progress=QProgressBar();progress.setRange(0,size);progress.setValue(result["passed"])
        progress.setTextVisible(False);progress.setFixedHeight(7)
        c.addWidget(progress)
        c.addWidget(label(f"独立补购合计   {cost(result['total'])}    ·    {result['known']} / {size} 个模块已核价","h3",True))
        c.addWidget(label("按每个项目的库存和当前版型相加。共用工具、重复材料和合单运费需另行核对。","muted",True))
        def again():
            def finish(events):
                self.system_detail(record)
                bad=[i["id"] for i in events if i["status"]!="verified"]
                self.banner_message(("请继续处理模块 "+"、".join(bad)) if bad else "子项目软件复测通过。请另行核实联调条件。",not bad)
            self.run("准备逐项软件复测…",lambda:systems.verify(self.home,record,self.progress),finish)
        def bundle():
            def finish(path):
                self.banner_message("已导出系统说明和独立交接包，外发前请检查资料与许可。",True)
                open_path(path)
            self.run("正在整理系统交接文件…",lambda:systems.pack(self.home,record),finish)
        def copy():
            QApplication.clipboard().setText(systems.summary(self.home,record))
            self.banner_message("已复制接口与检查摘要。核对内容后可粘贴到工程对话，请 Codex 检查联调条件。",True)
        self.repeat_system=button("逐项复测",again,"primary","play")
        def link():
            from .coupling_ui import JointExperiment
            trial=JointExperiment(self,self.home,record)
            if trial.exec():
                self.system_detail(record)
                self.banner_message("已保存联动配置，整组交接会重新计算并导出有效曲线。",True)
            trial.deleteLater()
        def book():
            def ready(path):
                self.banner_message("系统图册已导出。点预算进入接线，页眉可切换版型并返回总览。外发前请核对价格与许可。",True)
                open_path(path)
            self.run("生成两版装配图与联动记录，项目较多时请稍候…",lambda:systems.render_atlas(self.home,record),ready)
        self.export_atlas=button("系统图册",book,"plain","log")
        self.joint=button("联动仿真",link,"","wave")
        c.addLayout(row(self.repeat_system,self.joint,button("复制联调摘要",copy,"","log"),self.export_atlas,button("导出整组",bundle,"plain","folder"),None))
        from .coupling import latest
        data,note=latest(self.home,record)
        if not note and record.get("suggested"):
            pair=record["suggested"]
            note=f"原方案建议 {pair['source']} → {pair['sink']}.IN，尚未在本机验证。复测通过后请打开联动仿真。"
        c.addWidget(label(note or "已验证的控制器或分压板可作为信号源，驱动另一块 RC 低通板的模型。","ok" if data else "muted",True))
        l.addWidget(card)
        for i,item in enumerate(result["rows"],1):
            path=systems.reference(self.home,item["id"])
            card,c=box("card",16,10)
            action=button("查看工程",lambda folder=path:self.detail(folder),"plain","arrow")
            action.setEnabled((path/"project.json").exists())
            c.addLayout(row(label(f"{i:02}","number"),label(item["name"],"h2",True),None,
                            label("通过" if item["ok"] else "待核对","badge" if item["ok"] else "quiet"),action))
            c.addWidget(label(item["role"] or "职责待分配","deskText",True))
            price=cost(item["money"]) if item["money"] else "待核价"
            c.addWidget(label(item["id"]+"   /   "+TYPES[item["variant"]]+"   /   "+price+"   /   "+item["detail"][:230],"muted",True))
            l.addWidget(card)
        l.addStretch()
