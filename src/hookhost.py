"""Self-contained LAB hook v1. The host never loads the main application or a user script."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import hook

EVENTS=("UserPromptSubmit","PreToolUse","PostToolUse","Stop","Interrupt")

def regular(p):
    for node in (p,*p.parents):
        st=node.lstat()
        if node.is_symlink() or getattr(st,"st_file_attributes",0)&1024:
            raise ValueError("link")
    if not p.is_file() or p.stat().st_nlink!=1:
        raise ValueError("file")

def handle(agent,item,db,standalone):
    event=item.get("hook_event_name")
    if event not in EVENTS:
        return {}
    if agent=="claude":
        pid=item.get("prompt_id","")
        if not re.fullmatch(r"[a-zA-Z0-9-]{8,100}",pid) or item.get("agent_id"):
            return {}
        item["turn_id"]="claude-"+hashlib.sha256(pid.encode()).hexdigest()[:48]
        if event in ("PreToolUse","PostToolUse"):
            name=(item.get("tool_input") or {}).get("file_path","")
            if item.get("tool_name")!="Read" or Path(name).suffix.lower() not in {".jpg",".jpeg",".png",".gif",".webp",".bmp"}:
                return {}
            item["tool_name"]="view_image"
    result=hook.run(item,db)
    return result

def main():
    operation,agent,scope,pin=sys.argv[1:]
    if operation!="hook" or agent not in ("codex","claude") or scope!="local":
        raise ValueError("arguments")
    exe=Path(sys.executable)
    regular(exe)
    if hashlib.sha256(exe.read_bytes()).hexdigest()!=pin:
        raise ValueError("digest")
    root=exe.parent
    if scope=="local":
        root=root/"Prompt-Labs.data"
    db=root/"data/lessons.sqlite"
    for p in (db,root/"PROMPT-LAB.md",root/"data/LESSONS.md"):
        regular(p)
    raw=sys.stdin.buffer.read(16*1024*1024+1)
    if len(raw)>16*1024*1024:
        raise ValueError("size")
    return handle(agent,json.loads(raw),db,scope=="local")

if __name__=="__main__":
    try:
        print(json.dumps(main()),flush=True)
    except Exception:
        print("LAB: check hook integrity, path and schema.",file=sys.stderr)
        print("{}")
        sys.exit(1)
