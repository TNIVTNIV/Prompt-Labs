"""Follow the installed stdio implementation across upgrades. Never replay a failed request."""
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import engine as lab
import profiles

class Current:
    def __init__(self,version,events,local):
        self.version=version
        self.local=local
        self.events=events
        self.readonly=lab.readonly()
        self.entry=Path(sys.executable) if lab.FROZEN else lab.HERE/"app.py"
        self.proc=None
        self.child_stamp=None
        self.original=self.stamp()
    def stamp(self):
        profiles.validate(self.entry)
        st=self.entry.stat()
        release=None
        if not lab.PORTABLE:
            with lab.safe(lab.ROOT/"PROMPT-LAB.md").open(encoding="utf-8-sig") as f:
                title=f.readline(256).strip()
            release=re.fullmatch(r"# Лаборатория промптов · v([1-9]\d*)",title)
            if not release:
                raise ValueError()
            release=release[1]
        return st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,release
    def close(self):
        p,self.proc=self.proc,None
        self.child_stamp=None
        if p is None:
            return
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(timeout=6)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        p.stdout.close()
    @staticmethod
    def pump(stream,out):
        try:
            for line in stream:
                out.put(line)
        finally:
            out.put(None)
    def exchange(self,req):
        self.proc.stdin.write(lab.canonical(req)+b"\n")
        self.proc.stdin.flush()
        if type(req)==dict and "id" not in req and req.get("jsonrpc")=="2.0" and type(req.get("method"))==str:
            return None
        line=self.out.get(timeout=60)
        if not line:
            raise OSError()
        reply=json.loads(line)
        rid=req.get("id") if type(req)==dict else None
        if reply.get("id")!=rid or reply.get("jsonrpc")!="2.0":
            raise ValueError()
        return reply
    def launch(self,stamp,req):
        cmd=[str(self.entry)] if lab.FROZEN else [sys.executable,"-I","-B","-X","utf8",str(self.entry)]
        cmd.append("mcp")
        if self.readonly:
            cmd.append("--read-only")
        elif self.events:
            cmd.append("--events")
        env=dict(os.environ,PYINSTALLER_RESET_ENVIRONMENT="1",PROMPT_LAB_CHILD="1")
        self.proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env,
                                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        self.out=queue.Queue()
        threading.Thread(target=self.pump,args=(self.proc.stdout,self.out),daemon=True).start()
        hello=self.exchange(dict(jsonrpc="2.0",method="initialize",id="lab-upgrade",
                                 params=dict(protocolVersion="2025-11-25",clientInfo=dict(name="prompt-labs",version=self.version),capabilities={})))
        info=hello["result"]["serverInfo"]
        if info["name"]!="prompt-labs" or (stamp[-1] and info["version"].split(".")[0]!=stamp[-1]) or stamp!=self.stamp():
            raise ValueError()
        self.exchange(dict(jsonrpc="2.0",method="notifications/initialized"))
        self.child_stamp=stamp
    def reply(self,req):
        try:
            stamp=self.stamp()
            if stamp==self.original and (not stamp[-1] or self.version.split(".")[0]==stamp[-1]):
                if self.proc is not None:
                    self.close()
                return self.local(req,self.events)
            if os.environ.get("PROMPT_LAB_CHILD")=="1":
                raise ValueError()
            if self.child_stamp!=stamp or self.proc is None or self.proc.poll() is not None:
                self.close()
                self.launch(stamp,req)
            return self.exchange(req)
        except (OSError,ValueError,TypeError,RuntimeError,KeyError,AttributeError,queue.Empty,subprocess.SubprocessError):
            self.close()
            if type(req)==dict and "id" not in req:
                return None
            return dict(jsonrpc="2.0",id=req.get("id") if type(req)==dict else None,
                        error=dict(code=-32603,message="LAB обновляется или недоступна. Проверь состояние перед повторной записью."))
