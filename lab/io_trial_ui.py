"""An isolated editor for temporary replay inputs. The source scenario remains read-only."""
from __future__ import annotations
import re
from .targets import profile
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView,QCheckBox,QDialog,QHeaderView,QLineEdit,
                                 QTableWidget,QTableWidgetItem,QVBoxLayout)
from .io_trial import case_for
from .style import label,button,row


class Inputs(QDialog):
    def __init__(self,parent,d,r):
        super().__init__(parent)
        self.setWindowTitle("改输入试跑")
        self.d=d
        layout=QVBoxLayout(self)
        layout.setContentsMargins(20,18,20,18);layout.setSpacing(12)
        layout.addWidget(label("输入时序   /   "+r["name"],"h2",True))
        layout.addWidget(label("双击修改毫秒数。每一行表示该段时间内所有有效输入，勾选表示动作。每次从复位执行已验证固件。","muted",True))
        layout.addWidget(label("这次试跑不带原场景的断言，不会写入工程，也不会修改验收进度。","warn",True))
        self.adc=bool(d.get("hx711") or d.get("pot"))
        if d.get("pot"):
            layout.addWidget(label(f"旋钮原码为 0–{profile(d).adc_max}，每 10 ms 读取一次。每一步内保持同一个值。","muted",True))
        elif self.adc:layout.addWidget(label("原码 −8388608 到 8388607。留空模拟未就绪，400 ms 起每隔 100 ms 取所在步的数。","muted",True))
        self.table=t=QTableWidget(0,len(d["inputs"])+1+self.adc)
        t.setAlternatingRowColors(True)
        t.setHorizontalHeaderLabels(["持续 / ms"]+[a["label"]+"\n"+a["pin"] for a in d["inputs"]]+([d["pot"]["label"]+"\n"+d["pot"]["pin"]+" 原码"] if d.get("pot") else ["HX711 原码"] if self.adc else []))
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        t.horizontalHeader().setMinimumSectionSize(72)
        t.horizontalHeader().setStretchLastSection(True)
        t.verticalHeader().setDefaultSectionSize(36)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setAccessibleName("输入状态时序表")
        t.setStyleSheet("QTableWidget{background:white;alternate-background-color:#f2f7f5;gridline-color:#dce7e3;"
                        "selection-background-color:#c6eee1;selection-color:#134c40}"
                        "QTableCornerButton::section{background:#d8e8e3;border:0}"
                        "QHeaderView::section{padding:5px;background:#e8f0ed;border:1px solid #dae6e2}"
                        "QTableWidget::indicator{width:17px;height:17px;border-radius:4px;border:1px solid #9fb8b3}"
                        "QTableWidget::indicator:checked{background:#078261;border:1px solid #09714e}")
        layout.addWidget(t,1)
        self.offline=QCheckBox("全程断屏")
        self.offline.setChecked(bool(r.get("offline",r["display"]["nacks"] and not r.get("outages"))))
        self.offline.setVisible(d["oled"])
        self.total=label("","quiet")
        layout.addLayout(row(button("复制到下一行",self.duplicate,"plain","plus"),button("插入全释放",self.add,"plain"),
                             button("删除本行",self.remove,"plain"),None,self.offline,self.total))
        self.schedules={}
        for key,available,title,sep,hint in [
            ("outages",d["oled"],"断屏区间","-","开始-结束，例 100-500  800-900"),
            ("skips",not profile(d).legacy,"计时丢拍","+","采样刻度+额外延时，例 100+50  800+30")]:
            if not available:continue
            edit=QLineEdit();edit.setMaxLength(1200);edit.setClearButtonEnabled(True)
            edit.setPlaceholderText(hint+"　可留空，按 10 ms 对齐")
            edit.setAccessibleName(title+"，毫秒。"+hint)
            edit.setText("  ".join(f"{a}{sep}{b}" for a,b in r.get(key,[])))
            self.schedules[key]=(edit,sep,hint)
            if key=="outages":
                edit.setDisabled(self.offline.isChecked())
                self.offline.toggled.connect(edit.setDisabled)
            layout.addLayout(row(label(title+" / ms","muted"),edit))
        self.error=label("","warn",True);self.error.setVisible(False)
        self.error.setMinimumWidth(120)
        self.run_btn=button("从复位运行",self.execute,"primary","play")
        layout.addLayout(row(self.error,None,button("取消",self.reject,"plain"),self.run_btn))
        for _,ms,active,_,*extra in r["steps"]:self.insert(t.rowCount(),str(ms),active,*extra)
        t.setCurrentCell(0,0);t.scrollToTop()
        t.itemChanged.connect(self.update_total);self.update_total()
        self.resize(min(1120,max(720,len(d["inputs"])*85+228)),min(708,max(435,t.rowCount()*36+309)+len(self.schedules)*48))
    def insert(self,index,ms,active,code=None):
        t=self.table
        if t.rowCount()>=400:
            self.error.show();self.error.setText("最多 400 步。");return
        if self.d.get("pot") and code is None:code=0
        t.insertRow(index)
        duration=QTableWidgetItem(ms);duration.setTextAlignment(Qt.AlignCenter)
        t.setItem(index,0,duration)
        for i,a in enumerate(self.d["inputs"],1):
            b=QTableWidgetItem(a["id"])
            b.setToolTip(f"{a['label']}  ·  {a['pin']}  /  {a['ms']} ms")
            b.setFlags(Qt.ItemIsEnabled|Qt.ItemIsSelectable|Qt.ItemIsUserCheckable)
            b.setCheckState(Qt.Checked if a["id"] in active.split() else Qt.Unchecked)
            t.setItem(index,i,b)
        if self.adc:t.setItem(index,t.columnCount()-1,QTableWidgetItem("" if code is None else str(code)))
        t.setCurrentCell(index,0)
        self.update_total()
    def active(self,index):
        return " ".join(a["id"] for j,a in enumerate(self.d["inputs"],1)
                        if self.table.item(index,j).checkState()==Qt.Checked)
    def duplicate(self):
        i=max(0,self.table.currentRow())
        self.insert(i+1,self.table.item(i,0).text(),self.active(i),self.table.item(i,self.table.columnCount()-1).text() if self.adc else None)
    def add(self):
        self.insert(self.table.currentRow()+1,"100","")
    def remove(self):
        if self.table.rowCount()==1:self.error.show();self.error.setText("至少保留一步。");return
        self.table.removeRow(max(0,self.table.currentRow()));self.update_total()
    def update_total(self):
        try:
            items=[self.table.item(i,0) for i in range(self.table.rowCount())]
            total=sum(int(item.text()) for item in items if item)
            self.total.setText(f"{len(items)} 步  /  {total/1000:g} s")
        except ValueError:self.total.setText("检查时长")
    def execute(self):
        try:
            self.rows=[[int(self.table.item(i,0).text()),self.active(i)] for i in range(self.table.rowCount())]
            if self.adc:
                for i,item in enumerate(self.rows):
                    value=self.table.item(i,self.table.columnCount()-1).text().strip()
                    if self.d.get("pot") and not value:raise ValueError(f"第 {i+1} 行的旋钮原码不能为空。")
                    try:item.append(int(value) if value else None)
                    except ValueError:raise ValueError(f"第 {i+1} 行的原码请填整数或留空。") from None
            self.events={}
            for key,(edit,sep,hint) in self.schedules.items():
                if not edit.isEnabled() or not edit.text().strip():continue
                parts=edit.text().split()
                if not all(re.fullmatch(r"\d{1,10}"+re.escape(sep)+r"\d{1,10}",part) for part in parts):
                    raise ValueError(hint+"，多项用空格分开。")
                self.events[key]=[list(map(int,part.split(sep))) for part in parts]
            case_for(self.d,self.rows,self.offline.isChecked(),self.events)
        except ValueError as exc:
            self.error.show();self.error.setText("时长需为整数毫秒。" if "invalid literal" in str(exc) else str(exc));return
        self.accept()
