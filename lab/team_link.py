"""One local app-server, isolated ephemeral Codex threads, no shell, MCP or device tools.

Only the dispatcher reads the transport queue. Responses are matched by RPC id;
progress and dynamic tool calls must match the exact originating thread as well.
"""
from __future__ import annotations

from contextlib import suppress
import queue
import re
import threading
import time

from .assistant import Codex, local_diagnostic


def clean(text, folder):
    text=local_diagnostic(str(text),folder)
    text=re.sub(r"(?i)(?:bearer\s+|(?:sk|sess|ghp|github_pat)[-_])[A-Za-z0-9._-]{8,}","[已隐藏]",text)
    text=re.sub(r"[\x00-\x08\x0b-\x1f]"," ",text)
    return text


class Channel(Codex):
    """A logical client with its own conversation and restricted capability set."""
    def __init__(self,hub):
        super().__init__()
        self.hub=hub
        self.models=hub.server.models
        self.efforts=hub.server.efforts
        self.allowed=hub.server.allowed

    def _send(self, data):
        self.hub.server._send(data)

    def _post(self, method, params):
        return self.hub.post(self,method,params)

    def _next(self,end):
        while time.monotonic()<end:
            if self.hub.stopping.is_set():raise InterruptedError("团队已停止")
            try:item=self.events.get(timeout=.25)
            except queue.Empty:continue
            if item is None:raise RuntimeError("Codex 连接已断开。请检查登录状态后从断点继续。")
            return item
        raise TimeoutError("本次 Codex 响应超时，已保留前面通过的成果。")

    def close(self):
        with suppress(OSError,ValueError,RuntimeError):self.interrupt()
        self.stop=True


class Link:
    """Connect once per job. Never share a planning, development or review thread."""
    def __init__(self,server=None):
        self.server=server or Codex()
        self.stopping=threading.Event()
        self.lock=threading.RLock()
        self.clients={}
        self.routes={}
        self.pending={}
        self.closed=False
        self.reader=None

    def connect(self,model):
        try:
            models=self.server.connect()
            if self.stopping.is_set():raise InterruptedError("已取消")
            if model not in models:raise ValueError("请在工作台重新选择可用的 Codex 模型。")
            if not self.server.allowed:raise RuntimeError("账号普通额度不可用，已保留当前任务。")
            self.reader=threading.Thread(target=self._listen,daemon=True,name="BenchLab-Codex")
            self.reader.start()
        except BaseException:
            self.server.close()
            raise

    def post(self,client,method,params):
        with self.lock:
            if self.closed or (self.stopping.is_set() and method!="turn/interrupt"):
                raise InterruptedError("团队连接已关闭")
            n=self.server._post(method,params)
            self.pending[n]=(client,method)
            return n

    def _listen(self):
        try:
            while not self.stopping.is_set():
                event=self.server.events.get()
                if event is None:return
                self._route(event)
        finally:
            with self.lock:
                self.closed=True
                for client in self.clients.values():client.events.put(None)

    def _route(self,event):
        with self.lock:
            if "id" in event and "method" not in event:
                route=self.pending.pop(event["id"],None)
                if route:
                    client,kind=route
                    if kind=="thread/start" and "result" in event:
                        tid=event["result"]["thread"]["id"]
                        if tid in self.routes:
                            client.events.put(dict(id=event["id"],error=dict(message="无法确认线程独立性。")))
                            return
                        self.routes[tid]=client
                    client.events.put(event)
                return
            params=event.get("params") or {}
            client=self.routes.get(params.get("threadId"))
            if "id" in event:
                if not client or event.get("method")!="item/tool/call" or client.stop:
                    self.server._send(dict(id=event["id"],error=dict(code=-32601,message="Unsupported tool")))
                    return
            if client and not client.stop:client.events.put(event)

    def channel(self,role,*,fresh=False):
        with self.lock:
            if self.closed or self.stopping.is_set():raise InterruptedError("团队连接已结束")
            if role in self.clients and fresh:
                self.clients.pop(role).close()
            return self.clients.setdefault(role,Channel(self))

    def interrupt(self):
        self.stopping.set()
        with self.lock:clients=list(self.clients.values())
        for client in clients:client.close()

    def close(self):
        self.interrupt()
        self.server.close()
        self.server.events.put(None)
        if self.reader:self.reader.join(timeout=1)
