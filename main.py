import sys,os,traceback,hashlib
from pathlib import Path
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import Qt,QLockFile,QTimer
from PySide6.QtNetwork import QLocalServer,QLocalSocket
from lab.style import STYLE
from lab.config import HOME as ROOT,ensure_home
from lab.desk import Desk as Window

def start():
    app=QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    app.setApplicationName('BenchLab')
    try:ensure_home(ROOT)
    except (OSError,ValueError) as e:
        QMessageBox.critical(None,'BenchLab','无法创建个人工作区。请将 BENCHLAB_HOME 设为可写目录后重启。\n'+str(e))
        return
    lock=QLockFile(str(ROOT/'data/BenchLab.lock'))
    endpoint='BenchLab-'+hashlib.sha256(str(ROOT.resolve()).lower().encode('utf8')).hexdigest()[:20]
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        conn=QLocalSocket()
        conn.connectToServer(endpoint)
        if conn.waitForConnected(1000):
            conn.write(b'show\n');conn.flush()
            if conn.bytesToWrite():conn.waitForBytesWritten(600)
            conn.disconnectFromServer()
            return
        QMessageBox.information(None,'BenchLab','工作台已运行，请从任务栏切换到 BenchLab。')
        return
    def exception(t,v,b):
        with (ROOT/'data/error.log').open('a',encoding='utf8') as f:
            traceback.print_exception(t,v,b,file=f)
        QMessageBox.critical(None,'BenchLab',str(v)[:400])
    sys.excepthook=exception
    w=Window()
    server=QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    def incoming():
        while server.hasPendingConnections():
            client=server.nextPendingConnection()
            def reveal(sock=client):
                if not sock.canReadLine():return
                if bytes(sock.readLine(16))==b'show\n':
                    if w.isMinimized():w.showNormal()
                    w.raise_();w.activateWindow()
                sock.disconnectFromServer()
            client.setReadBufferSize(32)
            client.readyRead.connect(reveal)
            client.disconnected.connect(client.deleteLater)
            QTimer.singleShot(1600,client,client.abort)
            reveal()
    server.newConnection.connect(incoming)
    server.listen(endpoint)
    area=app.primaryScreen().availableGeometry()
    w.resize(min(1420,area.width()-45),min(810,area.height()-65))
    w.setAttribute(Qt.WA_ShowWithoutActivating)
    w.show()
    app.exec()
    server.close()
    lock.unlock()
if __name__=='__main__': start()
