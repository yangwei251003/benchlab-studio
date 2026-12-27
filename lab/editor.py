"""Inspect project files, compare prior versions, edit through the same validated writer."""
from __future__ import annotations

import difflib
from pathlib import Path
import re
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QFont, QKeySequence, QShortcut, QSyntaxHighlighter, QTextCharFormat, QColor
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QPlainTextEdit,QComboBox,QMessageBox,
                               QLineEdit,QInputDialog,QHBoxLayout,QWidget)
from .style import label, button, row
from .workspace import Workspace


class Syntax(QSyntaxHighlighter):
    def __init__(self,doc):
        super().__init__(doc)
        self.diff=False
        self.patterns=[]
        for regex,col in [
            (r"\b(?:int|unsigned|volatile|char|long|short|return|extern|if|else|static|struct|void|while|do|case|break|for|typedef|switch|uint(?:8|16|32)_t|const|true|false|null)\b","#843da4"),
            (r"\b(?:0[xX][0-9a-fA-F]+[uUlL]*|\d+(?:\.\d+)?[uUlL]*)\b","#046f95"),
            (r"\b[A-Za-z_]\w*(?=\()","#165eb4"),
            (r"^\s*#\s*\w+","#97511c"),
            (r'"(?:[^"\\]|\\.)*"',"#08795b"),
            (r"//.*|/\*.*?\*/","#788981")]:
            self.patterns.append((re.compile(regex),QColor(col)))

    def highlightBlock(self,text):
        if self.diff:
            tone={"+":"#05785b","-":"#b54130","@":"#1661bb"}.get(text[:1])
            if tone:self.setFormat(0,len(text),QColor(tone))
            return
        if len(text)>2000:return
        for pattern,tone in self.patterns:
            for m in pattern.finditer(text):
                self.setFormat(m.start(),m.end()-m.start(),tone)


def accessible(ws):
    names=[]
    for name in ("firmware/main.c","firmware/pins.h","circuit.json","board.json","assembly.json",
                 "prices.json","checks.json","bom.csv","装配与验收.md","需求与验证.md","project.json","decision.json",
                 "build/workflow.json","build/result.json","build/receipt.json","design/netlist.json","design/pads.csv"):
        if ws.file(name).is_file():names.append(name)
    if (ws.path/"io.json").is_file():
        names+=["io.json"]
        if (ws.path/"scenarios.json").is_file():names+=["scenarios.json"]
    for pattern in ("firmware/*.c","firmware/*.h","*.md"):
        for path in sorted(ws.path.glob(pattern)):
            name=path.relative_to(ws.path).as_posix()
            if name in names:continue
            try:ws.file(name)
            except ValueError:continue
            names.append(name)
    return names


class WorkspaceEditor(QDialog):
    def __init__(self,parent,folder):
        super().__init__(parent)
        self.setWindowTitle("工程文件与历史版本  ·  "+folder.name)
        self.resize(980,685)
        self.ws=Workspace(folder)
        self.current=""
        self.saved=False
        self.original=None
        self.diff_view=False
        self.setMinimumSize(740,470)
        l=QVBoxLayout(self)
        l.setContentsMargins(22,19,22,18)
        l.setSpacing(12)
        self.files=QComboBox();self.files.setMinimumWidth(192)
        self.files.addItems(accessible(self.ws))
        self.versions=QComboBox();self.versions.setMinimumWidth(188)
        self.compare=button("对照差异",self.toggle_diff,"plain","log")
        self.restore=button("恢复此版",self.apply_prior,"","check")
        l.addLayout(row(label("项目文件","h2"),self.files,button("新文件",self.add_file,"plain","plus"),
                        None,self.versions,self.compare,self.restore,gap=7))
        self.hint=label("","muted",True);l.addWidget(self.hint)
        self.code=QPlainTextEdit()
        self.code.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.code.setStyleSheet('QPlainTextEdit{color:#143d3e;background:#f7faf9;selection-color:white;selection-background-color:#16826c;font:14px "Consolas";padding:10px;border:1px solid #d6e4de;border-radius:7px;}')
        self.code.setTabStopDistance(34)
        self.syntax=Syntax(self.code.document())
        l.addWidget(self.code,1)
        self.position=label("","quiet")
        self.search=QLineEdit();self.search.setPlaceholderText("查找信号或代码");self.search.setMaximumWidth(230)
        self.search.returnPressed.connect(self.find)
        self.save_btn=button("保存版本",self.save,"primary","check")
        self.back=button("关闭",self.reject,"plain")
        l.addLayout(row(self.search,button("下一个",self.find,"plain"),self.position,None,self.back,self.save_btn))
        for b in (self.compare,self.restore,self.save_btn,self.back):
            b.setAutoDefault(False)
        self.files.currentTextChanged.connect(self.open_file)
        self.versions.currentIndexChanged.connect(self.show_version)
        self.code.cursorPositionChanged.connect(self.move_cursor)
        QShortcut(QKeySequence.Save,self,activated=lambda:self.save() if self.save_btn.isEnabled() else None)
        QShortcut(QKeySequence.Find,self,activated=self.search.setFocus)
        self.open_file(self.files.currentText())

    def move_cursor(self):
        c=self.code.textCursor()
        self.position.setText(f'行 {c.blockNumber()+1}   列 {c.columnNumber()+1}')

    def find(self):
        key=self.search.text()
        if not key:return
        if self.code.find(key):return
        cursor=self.code.textCursor()
        cursor.setPosition(0)
        self.code.setTextCursor(cursor)
        if not self.code.find(key):self.position.setText("没有匹配项")

    def discard(self):
        return not self.code.document().isModified() or QMessageBox.question(
            self,"修改尚未保存","放弃当前内容的修改？",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes

    def reject(self):
        if self.discard():super().reject()

    def add_file(self):
        name,ok=QInputDialog.getText(self,"新建文本文件","例如 firmware/check.c、项目说明.md 或 测试计划.md")
        if not ok or not name:return
        try:
            f=self.ws.file(name,True)
            if f.exists():raise ValueError("此文件已存在，请在左上角切换。")
        except ValueError as err:
            self.hint.setText(str(err));return
        if self.files.findText(name)==-1:self.files.addItem(name)
        self.files.setCurrentText(name)

    def open_file(self,name):
        if not name:return
        if not self.discard():
            with QSignalBlocker(self.files):self.files.setCurrentText(self.current)
            return
        self.current=name
        path=self.ws.file(name)
        self.original=path.read_bytes() if path.is_file() else None
        try:self.ws.file(name,True);self.editable=True
        except ValueError:self.editable=False
        with QSignalBlocker(self.versions):
            self.versions.clear()
            self.versions.addItem("当前文件")
            for f in sorted((self.ws.path/"revisions").glob("*/"+name),reverse=True)[:120]:
                if f.resolve()==f and f.is_file():
                    tag=f.relative_to(self.ws.path/"revisions").parts[0]
                    self.versions.addItem(tag[:8]+"  "+tag[9:15]+"  "+tag[-3:],str(f))
        self.code.document().setModified(False)
        self.show_version(0)

    def show_version(self,index):
        if not self.discard():
            with QSignalBlocker(self.versions):self.versions.setCurrentIndex(0)
            return
        self.diff_view=False
        self.paint_code()

    def toggle_diff(self):
        self.diff_view=not self.diff_view
        self.paint_code()

    def paint_code(self):
        old=self.versions.currentData()
        source=(self.original or b"").decode("utf-8-sig",errors="replace").replace("\r\n","\n")
        archived=Path(old).read_text(encoding="utf-8-sig",errors="replace") if old else ""
        data=archived if old else source
        if self.diff_view:
            diff=difflib.unified_diff(archived.splitlines(),source.splitlines(),fromfile="历史版本",tofile="当前文件",lineterm="")
            data="\n".join(diff) or "两个版本内容相同"
        self.syntax.diff=self.diff_view
        self.code.setPlainText(data)
        self.code.setReadOnly(not self.editable or bool(old))
        self.restore.setEnabled(self.editable and bool(old))
        self.compare.setEnabled(bool(old));self.compare.setText("返回原文" if self.diff_view else "对照差异")
        self.save_btn.setEnabled(self.editable and not old)
        self.versions.setEnabled(self.versions.count()>1)
        self.hint.setText("历史版本只读。恢复后检查内容，点击保存才替换当前文件。" if old else
            "可编辑   ·   Ctrl + S 保存并保留上个版本，修改源码后请重跑验证。" if self.editable else
            "只读   ·   自动生成的引脚和图纸请通过「修改电路」创建副本。")
        self.move_cursor()

    def apply_prior(self):
        prior=self.versions.currentData()
        if not prior or not self.editable:return
        data=Path(prior).read_text(encoding="utf-8-sig")
        self.versions.setCurrentIndex(0)
        self.code.setPlainText(data)
        self.code.document().setModified(True)
        self.hint.setText("历史版本已载入编辑区。检查后点击「保存版本」生效。")

    def save(self):
        if not self.save_btn.isEnabled():return
        try:
            path=self.ws.file(self.current,True)
            if (path.read_bytes() if path.exists() else None)!=self.original:
                raise ValueError("磁盘文件已变化，未覆盖。请复制当前修改并重新打开。")
            content=self.code.toPlainText()
            if content==(self.original or b"").decode("utf-8-sig").replace("\r\n","\n"):
                self.code.document().setModified(False)
                self.hint.setText("与磁盘内容相同。")
                return
            self.ws.write_file(self.current,content,"手动")
            self.saved=True
            self.code.document().setModified(False)
            self.open_file(self.current)
            self.hint.setText("已保存。关闭后可直接重跑验证，旧记录不会替代本次检查。")
        except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError) as err:
            self.hint.setText("未写入。"+str(err)[:300])
