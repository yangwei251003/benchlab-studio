"""Launch the actual desktop entry in an isolated profile, off screen."""
from pathlib import Path
import os
import sys
import tempfile
import traceback
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
(BASE/".check").mkdir(exist_ok=True)
profile=tempfile.TemporaryDirectory(dir=BASE/".check",prefix="首次使用 空间 ")
os.environ["BENCHLAB_HOME"]=profile.name
import main
from lab import desk
from lab.manualview import Handbook,PAGES
from PySide6.QtCore import Qt,QTimer,QUrl
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtGui import QTextDocument

finished=[]

def blocked(*args):
    print("Unexpected dialog",args[1:3],flush=True)
    os._exit(4)

class Hidden(main.Window):
    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WA_DontShowOnScreen)
        QTimer.singleShot(120,self.check)
        QTimer.singleShot(30000,lambda:os._exit(6))

    def check(self):
        try:
            assert main.ROOT==Path(profile.name)
            assert self.isVisible() and self.screen=="home" and not self.bot
            self.manual.click()
            help_window=Handbook(self)
            help_window.setAttribute(Qt.WA_DontShowOnScreen)
            help_window.show()
            app=QApplication.instance()
            app.processEvents()
            assert help_window.pages.count()==len(PAGES)
            for i,filename in enumerate(PAGES):
                help_window.pages.setCurrentIndex(i)
                app.processEvents()
                text=help_window.text.toPlainText()
                assert len(text)>250 and "手册文件无法读取" not in text,(filename,text[:45])
                assert not help_window.grab().isNull()
            help_window.go(QUrl.fromLocalFile(str(BASE/"README.md")))
            assert help_window.pages.currentData()=="README.md"
            img=help_window.text.loadResource(QTextDocument.ImageResource,
                                             QUrl.fromLocalFile(str(BASE/"docs/images/welcome.png")))
            assert img and not img.isNull() and img.width()<=690
            assert help_window.text.loadResource(QTextDocument.ImageResource,QUrl("https://invalid.local/image")) is None
            help_window.go(QUrl.fromLocalFile(str(BASE/"docs/INSTALL_AGENT.md")))
            assert help_window.pages.currentData()=="docs/INSTALL_AGENT.md"
            with patch.object(desk,"QApplication") as qt:
                self.copy_agent_install()
                clipboard=qt.clipboard.return_value.setText
                clipboard.assert_called_once()
                prompt=clipboard.call_args.args[0]
                assert "bench.py validate" in prompt and "install.cmd mcp" in prompt and "```" not in prompt
                assert self.banner.objectName()=="confirmed"
                with patch.object(desk,"BASE",main.ROOT):
                    self.copy_agent_install()
                clipboard.assert_called_once()
                assert self.banner.objectName()=="problem" and "恢复" in self.alert.text()
            help_window.close()
            self.new_btn.click()
            assert self.screen=="home"
            print("PASS main.start / desktop /",len(PAGES),"handbook pages / copy prompt / missing document")
            finished.append(True)
        except BaseException:
            traceback.print_exc()
        finally:
            self.close()
            QApplication.instance().quit()

if __name__=="__main__":
    main.Window=Hidden
    QMessageBox.critical=QMessageBox.information=QMessageBox.warning=blocked
    main.start()
    assert finished and not (main.ROOT/"data/BenchLab.lock").exists()
    assert not (main.ROOT/"data/error.log").exists()
    profile.cleanup()
