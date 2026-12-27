"""Local Markdown help with an explicit image and document allowlist."""
from pathlib import Path
import markdown

from PySide6.QtWidgets import QDialog,QVBoxLayout,QTextBrowser,QComboBox
from PySide6.QtGui import QImage,QTextDocument
from PySide6.QtCore import Qt,QUrl

from .config import BASE
from .style import button,row,label,external

PAGES={"README.md":"概览与功能","docs/INSTALL.md":"安装指南","docs/USAGE.md":"操作手册",
       "docs/BOARDS.md":"主控与工具","docs/MULTI_BOARD_TESTS.md":"跨主控验收",
       "docs/TEAM.md":"协作工坊与验收","docs/OPEN_IO.md":"开放式控制项目",
       "docs/INSTALL_AGENT.md":"安装提示词","docs/INTEGRATIONS.md":"命令行与外部助手","docs/FORMAT.md":"电路与项目格式",
       "docs/TESTS.md":"测试与范围","docs/BASELINE.md":"升级前状态","SECURITY.md":"安全与隐私",
       "THIRD_PARTY.md":"依赖与许可","CONTRIBUTING.md":"参与开发"}


class Browser(QTextBrowser):
    def loadResource(self,kind,url):
        if kind==QTextDocument.ImageResource and url.isLocalFile():
            f=Path(url.toLocalFile()).resolve()
            if f.parent==(BASE/"docs/images").resolve() and f.suffix.lower()==".png":
                image=QImage(str(f))
                if not image.isNull():return image.scaledToWidth(min(image.width(),690),Qt.SmoothTransformation)
        return None


class Handbook(QDialog):
    def __init__(self,parent,start="docs/USAGE.md"):
        super().__init__(parent)
        self.resize(min(1000,parent.width()-38),min(760,parent.height()-35))
        self.setWindowTitle("BenchLab   /   本地手册")
        l=QVBoxLayout(self)
        self.pages=QComboBox()
        for f,title in PAGES.items():
            if (BASE/f).is_file():self.pages.addItem(title,f)
        l.addLayout(row(label("文档","h2"),self.pages,None,button("复制安装提示词",parent.copy_agent_install,"plain","robot"),
                    button("返回",self.accept,"","arrow")))
        self.text=Browser()
        self.text.setOpenLinks(False);self.text.setOpenExternalLinks(False)
        self.text.anchorClicked.connect(self.go)
        l.addWidget(self.text)
        self.pages.setCurrentIndex(max(0,self.pages.findData(start)))
        self.pages.currentIndexChanged.connect(self.read)
        self.read()

    def go(self,url):
        if url.scheme()=="https":return external(url.toString())
        if url.isLocalFile():
            path=Path(url.toLocalFile()).resolve()
            if not path.is_relative_to(BASE):return
            idx=self.pages.findData(path.relative_to(BASE).as_posix())
            if idx>=0:self.pages.setCurrentIndex(idx)
        if url.fragment():self.text.scrollToAnchor(url.fragment())

    def read(self):
        if not self.pages.currentData():
            self.text.setPlainText("手册缺失，请检查安装包的 docs 文件夹。");return
        file=BASE/self.pages.currentData()
        try:source=file.read_text(encoding="utf-8-sig")
        except (OSError,ValueError):
            self.text.setPlainText("手册文件无法读取。请从完整源码包恢复 "+self.pages.currentData()+"。")
            return
        body=markdown.markdown(source,extensions=["fenced_code","tables","toc"])
        html="""<style>body{font-family:'Microsoft YaHei UI';font-size:14px;color:#173d39;}
        p,li{line-height:148%;} h1,h2,h3{color:#076750;}a{color:#088168;}
        td,th{padding:6px;border:1px solid #dee8e3;}th{background-color:#ebf5ee;}
        code,pre{font-family:Consolas;background-color:#edf5f3;white-space:pre-wrap;}</style>"""
        self.text.document().setBaseUrl(QUrl.fromLocalFile(file.parent.as_posix()+"/"))
        self.text.setHtml(html+body)
        self.text.verticalScrollBar().setValue(0)
