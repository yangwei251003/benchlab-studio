"""No-window duplicate-launch test using the production QLockFile and IPC entry."""
import os,sys,tempfile,subprocess as sp
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
import main
from PySide6.QtWidgets import QMainWindow,QMessageBox,QApplication
from PySide6.QtCore import Qt,QTimer
from lab.hardware import FLAGS

def block(*args):
    print('Unexpected dialog',args[1:3],flush=True)
    os._exit(4)
QMessageBox.information=block;QMessageBox.critical=block
if len(sys.argv)>1:
    main.ROOT=Path(sys.argv[1])
    main.Window=lambda:os._exit(5)
    main.start()
    raise SystemExit(0)
asked=False
instance=None
class Hidden(QMainWindow):
    def __init__(self):
        super().__init__()
        global instance
        instance=self
        self.setAttribute(Qt.WA_DontShowOnScreen)
        QTimer.singleShot(100,self.try_again)
        QTimer.singleShot(30000,lambda:os._exit(6))
    def try_again(self):
        self.worker=sp.Popen([sys.executable,'-X','utf8',__file__,str(main.ROOT)],cwd=BASE,creationflags=FLAGS)
    def raise_(self):pass
    def activateWindow(self):
        global asked
        asked=True
        QTimer.singleShot(1900,self.close)
with tempfile.TemporaryDirectory(prefix='bench-launch-') as tmp:
    main.ROOT=Path(tmp)
    main.Window=Hidden
    main.start()
    assert asked and not (main.ROOT/'data/BenchLab.lock').exists() and instance.worker.wait(10)==0
print('PASS    second launch reaches the same instance')
