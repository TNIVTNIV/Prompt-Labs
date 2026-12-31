"""Profile adapters. Never import trust, run agent commands, or export profiles."""
from pathlib import Path
from dataclasses import dataclass
import ctypes
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import tomllib
import stable

CODEX, CLAUDE = "Codex", "Claude Code"
NAME = "prompt_lab"
EVENTS = ("UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop", "Interrupt")

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(value):
    return hashlib.sha256(value).hexdigest()

def validate(path):
    need(path.is_absolute() and ".." not in path.parts and not path.drive.startswith("\\\\"),
         "Нужен абсолютный локальный путь.")
    for p in (path, *path.parents):
        if not os.path.lexists(p):
            continue
        st = p.lstat()
        need(not (p.is_symlink() or getattr(st, "st_file_attributes", 0) & 1024),
             "Ссылка в пути профиля или приложения.")
        if p == path:
            need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "Ожидается обычный файл.")
        else:
            need(stat.S_ISDIR(st.st_mode), "Неверный каталог.")

def read(path):
    validate(path)
    if not path.exists():
        return None
    need(path.stat().st_size <= 16 * 1024 * 1024, "Файл настроек слишком большой.")
    return path.read_bytes()

def plain(raw):
    return (raw or b"").decode("utf-8-sig")

def encoded(raw, text):
    if raw is not None and plain(raw) == text:
        return raw
    if not text:
        return None
    return (b"\xef\xbb\xbf" if (raw or b"").startswith(b"\xef\xbb\xbf") else b"") + text.encode()

def parse_json(raw):
    def pairs(items):
        need(len(dict(items)) == len(items), "Повторяющийся ключ в настройках JSON.")
        return dict(items)
    def bad(_):
        raise ValueError("Недопустимое число JSON.")
    obj = json.loads(plain(raw) if raw is not None else "{}", object_pairs_hook=pairs, parse_constant=bad)
    need(type(obj) is dict, "Настройки JSON должны быть объектом.")
    return obj

def new_mcp(exe, agent, readonly=False):
    return dict(command=str(exe),args=["mcp","--read-only" if readonly else "--events"],
                **({"startup_timeout_sec":10} if agent==CODEX else {"type":"stdio"}))

def edit_toml(raw,spec,remove):
    src=plain(raw)
    parsed=tomllib.loads(src)
    need(not set(parsed.get("hooks",{})).intersection(EVENTS),
         "В config.toml уже настроены события. Дубли добавлены не будут.")
    servers=parsed.get("mcp_servers",{})
    need(isinstance(servers,dict),"Не удалось прочитать список серверов.")
    present=NAME in servers
    need(not present or servers[NAME]==spec,"Имя prompt_lab уже занято. Прежнее подключение сохранено.")
    nl="\r\n" if "\r\n" in src else "\n"
    section=nl+"# Prompt Labs Public: begin"+nl+"[mcp_servers.prompt_lab]"+nl
    section+="".join(k+" = "+json.dumps(v,ensure_ascii=False)+nl for k,v in spec.items())
    section+="# Prompt Labs Public: end"+nl
    if present:
        need(src.count(section)==1, "Настройки prompt_lab изменены или созданы вручную. Автозамена отключена.")
        if not remove:
            return raw,True
        dst=src.replace(section,"",1)
    else:
        need("# Prompt Labs Public:" not in src,"Найдена незавершённая секция. Проверьте config.toml.")
        if remove:
            return raw,False
        dst=src+section
    before=tomllib.loads(dst if remove else src)
    after=tomllib.loads(src if remove else dst)
    before.setdefault("mcp_servers",{})[NAME]=spec
    need(before==after,"Не удалось безопасно добавить сервер.")
    # Keep an existing BOM and even an empty original file intact.
    bom=b"\xef\xbb\xbf" if (raw or b"").startswith(b"\xef\xbb\xbf") else b""
    return bom+dst.encode("utf-8"),present

def hook_command(exe,agent,portable=True):
    return stable.command(exe,agent==CODEX,True)

def edits(raw,group,additions,remove,keep=()):
    """Patch one member or array at a time without serializing unrelated fields."""
    root=parse_json(raw)
    obj=root.get(group,{})
    need(type(obj) is dict,"Проверьте раздел "+group+".")
    state=[]
    text=plain(raw) if raw is not None else "{}"
    decoder=json.JSONDecoder()
    def skip(i):
        while i<len(text) and text[i] in " \r\n\t":
            i+=1
        return i
    def locate(i):
        i=skip(i)
        opening=text[i]
        end="}" if opening=="{" else "]"
        entries=[]
        i=skip(i+1)
        while text[i]!=end:
            start=i
            if end=="}":
                key,i=decoder.raw_decode(text,i)
                i=skip(skip(i)+1)
            else:
                key=len(entries)
            at=i
            _,i=decoder.raw_decode(text,i)
            entries.append((key,start,at,i))
            i=skip(i)
            if text[i]==",":i=skip(i+1)
        return entries,i
    def patch(start,key,val,drop=False):
        nonlocal text
        entries,i=locate(start)
        if drop:
            n=next(n for n,entry in enumerate(entries) if entry[0]==key)
            _,a,_,b=entries[n]
            if n>0:a=entries[n-1][3]
            elif n+1<len(entries):b=entries[n+1][1]
            text=text[:a]+text[b:]
        else:
            body=json.dumps(val,ensure_ascii=False,separators=(",",":"))
            if key is not None:body=json.dumps(key)+":"+body
            # Insert after the last value to retain all outside whitespace.
            if entries:
                i=entries[-1][3]
                body=","+body
            text=text[:i]+body+text[i:]
    def pos(start,key):
        return next(r[2] for r in locate(start)[0] if r[0]==key)
    for k,target in additions.items():
        current=obj.get(k)
        if group=="hooks":
            need(k not in obj or type(current) is list,"Проверьте формат настроек хуков.")
            hits=[]
            for n,entry in enumerate(current or []):
                need(type(entry) is dict and type(entry.get("hooks")) is list,"Проверьте формат хуков.")
                if entry==target:
                    hits.append(n)
                else:
                    for part in entry["hooks"]:
                        need(type(part) is dict,"Неверный обработчик.")
                        cmd=str(part.get("command","")).lower().replace("\\","/")
                        need(not any(x in cmd for x in ("prompt-labs-hook-","prompt-labs.exe","lab/hook.py")),
                             "Обнаружена другая настройка Prompt Labs. Она останется без изменений.")
            need(len(hits)<=1,"Обнаружены дубликаты Prompt Labs.")
            exists=bool(hits)
        else:
            exists=k in obj
            need(not exists or current==target,"Имя prompt_lab уже занято. Подключение сохранено.")
        state.append(exists)
        if remove!=exists:continue
        if not remove:
            if group not in root:
                patch(0,group,{})
                root[group]=obj
            if group=="hooks" and k in obj:
                patch(pos(pos(0,group),k),None,target)
                obj[k].append(target)
            else:
                obj[k]=[target] if group=="hooks" else target
                patch(pos(0,group),k,obj[k])
        else:
            if group=="hooks" and (len(current)>1 or k in keep):
                patch(pos(pos(0,group),k),hits[0],None,True)
                obj[k].pop(hits[0])
            else:
                patch(pos(0,group),k,None,True)
                del obj[k]
            if not obj and group not in keep:
                patch(0,group,None,True)
                del root[group]
    need(all(state) or not any(state),"Список хуков Prompt Labs неполный. Проверьте изменённые настройки.")
    if remove!=all(state):return raw,all(state)
    result=encoded(raw,text)
    need(parse_json(result)==root,"Настройки профиля изменились неожиданно.")
    return result,all(state)

def edit_hooks(raw,exe,agent,remove,keep):
    cmd=hook_command(exe,agent)
    adds={}
    for event in EVENTS:
        target=dict(hooks=[dict(type="command",command=cmd,timeout=3 if event=="Interrupt" else 10)])
        if event in ("PreToolUse","PostToolUse"):
            target["matcher"]="^view_image$" if agent==CODEX else "^Read$"
        adds[event]=target
    name="UserPromptSubmit"
    legacy=adds[name]
    if legacy in parse_json(raw).get("hooks",{}).get(name,[]):
        if remove:return edits(raw,"hooks",adds,True,keep)
        # Match the entire old configuration before replacing the one entry we own.
        _,ok=edits(raw,"hooks",adds,False,keep)
        need(ok,"Проверьте прежнее подключение.")
        rest,_=edits(raw,"hooks",{name:legacy},True,(*keep,name,"hooks"))
        new=dict(hooks=[dict(type="command",command=stable.submit_command(exe,agent==CODEX,True,validate),timeout=15)])
        result,_=edits(rest,"hooks",{name:new},False,keep)
        return result,True
    adds[name]=dict(hooks=[dict(type="command",command=stable.submit_command(exe,agent==CODEX,True,validate),timeout=15)])
    return edits(raw,"hooks",adds,remove,keep)

def replace(path, before, after):
    need(read(path)==before, "Профиль изменился. Обнови предпросмотр.")
    if after is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    validate(path)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(after)
            f.flush()
            os.fsync(f.fileno())
        except Exception:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        need(read(path)==before, "Файл изменился перед записью.")
        if before is None:
            os.link(tmp,path)
        elif os.name=="nt":
            if not ctypes.windll.kernel32.ReplaceFileW(str(path),str(tmp),None,0,None,None):
                raise ctypes.WinError()
        else:
            os.chmod(tmp,stat.S_IMODE(path.stat().st_mode))
            os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

@dataclass(repr=False)
class Plan:
    agent: str
    exe: Path
    sha: str
    files: list
    states: tuple
    remove: bool
    @property
    def changes(self):
        return [r for r in self.files if r[1]!=r[2]]
    def prepare(self):
        validate(self.exe)
        need(digest(self.exe.read_bytes())==self.sha,"Сборка изменилась.")
        if not self.remove:
            stable.ensure(self.exe,validate)
            stable.ensure_submit(self.exe,validate)
    def apply(self):
        need(digest(self.exe.read_bytes())==self.sha,"Сборка изменилась.")
        def check(index):
            need(all(read(r[0])==r[index] for r in self.files),"Профиль изменился. Обнови предпросмотр.")
        check(1)
        self.prepare()
        done=[]
        try:
            for path,before,after in self.changes:
                replace(path,before,after)
                done.append((path,before,after))
            check(2)
        except Exception as exc:
            failed=[]
            for path,before,after in reversed(done):
                try:
                    replace(path,after,before)
                except Exception:
                    failed.append(path.name)
            if failed:
                raise RuntimeError("Нужна проверка файлов после параллельной правки: "+", ".join(failed)) from exc
            raise

def locations(home=None):
    if home is None:
        home=Path.home()
        codex=Path(os.environ.get("CODEX_HOME") or home/".codex")
        claude=Path(os.environ.get("CLAUDE_CONFIG_DIR") or home/".claude")
    else:
        codex,claude=home/".codex",home/".claude"
    return {CODEX:(codex/"config.toml",codex/"hooks.json"),
            CLAUDE:(claude.parent/(claude.name+".json"),claude/"settings.json")}

def plan(agent,exe,remove=False,home=None):
    need(agent in (CODEX,CLAUDE),"Выберите агента.")
    validate(exe)
    need(exe.name.lower()=="prompt-labs.exe" and exe.is_file(),"Запустите установленное приложение.")
    if not remove:
        stable.check(exe,validate)
    if agent==CLAUDE and home is None:
        need(not os.environ.get("CLAUDE_CONFIG_DIR"),"Указана нестандартная папка Claude. Автоматическое подключение отключено.")
    sig=digest(exe.read_bytes())
    config,hooks=locations(home)[agent]
    b,c=map(read,(config,hooks))
    # Ownership records only which empty containers predated us. No profile contents.
    marker=exe.parent/"Prompt-Labs.data"/("codex-owned.json" if agent==CODEX else "claude-owned.json")
    stamp=read(marker)
    keep=parse_json(stamp).get("keep",[])
    need(type(keep) is list and all(type(k) is str and k in (*EVENTS,"hooks","mcpServers","config","settings") for k in keep),
         "Повреждена запись о подключении.")
    spec=new_mcp(exe,agent)
    if agent==CODEX:
        bnew,bstate=edit_toml(b,spec,remove)
    else:
        bnew,bstate=edits(b,"mcpServers",{NAME:spec},remove,keep)
    cnew,cstate=edit_hooks(c,exe,agent,remove,keep)
    need(bstate==cstate,"Обнаружено неполное или стороннее подключение. Новые записи не добавлены.")
    need(bstate==(stamp is not None),"Настройки отличаются от сохранённого состояния. Проверьте прежнее подключение.")
    next_stamp=stamp
    if not bstate and not remove:
        prior=parse_json(c)
        keep=[x for x in EVENTS if x in prior.get("hooks",{})]
        if "hooks" in prior:keep.append("hooks")
        if agent==CLAUDE and "mcpServers" in parse_json(b):keep.append("mcpServers")
        if b is not None:keep.append("config")
        if c is not None:keep.append("settings")
        next_stamp=json.dumps(dict(keep=keep)).encode()
    if bstate and remove:
        next_stamp=None
        if "config" not in keep and bnew in (b"",b"{}"):bnew=None
        if "settings" not in keep and cnew==b"{}":cnew=None
    return Plan(agent,exe,sig,[(config,b,bnew),(hooks,c,cnew),(marker,stamp,next_stamp)],(bstate,cstate),remove)
