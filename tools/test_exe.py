from pathlib import Path
import tempfile,sys,os,shutil,hashlib,sqlite3,subprocess as sp,time,ctypes as ct,struct,json,re,zipfile
tmp=Path(tempfile.gettempdir())
assert tmp.name.startswith("run-") and tmp.parent.name=="prompt-lab"
src=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(src/"src"))
from ctypes import wintypes as wt
codex=shutil.which("codex.exe")
home=tmp/"Binary Test User"
home.mkdir()
os.environ.update(USERPROFILE=str(home),LOCALAPPDATA=str(home/"Local"),CODEX_HOME=str(home/".codex"),APPDATA=str(home/"Roaming"))
os.environ.pop("CLAUDE_CONFIG_DIR",None)
(home/"Local").mkdir()
import profiles,setup_ui as ui
source=Path(sys.argv[1]).absolute()
os.chdir(tmp)
exe=ui.destination()
assert exe.is_relative_to(home)
import atexit,registration
assert exe.is_relative_to(tmp) and registration.snapshot(exe) is None
def cleanup_test_key():
    snap=registration.snapshot(exe)
    if snap:registration.unregister(exe,snap)
atexit.register(cleanup_test_key)
data=exe.parent/"Prompt-Labs.data"
ui.install(source,exe)
exe_hash=hashlib.sha256(exe.read_bytes()).hexdigest()
dest=src/"verification"
dest.mkdir(exist_ok=True)
env={k:os.environ[k] for k in ("TEMP","TMP","SYSTEMROOT","WINDIR","COMSPEC","APPDATA","LOCALAPPDATA","USERPROFILE","CODEX_HOME") if k in os.environ}
env["PATH"]=str(Path(os.environ["SystemRoot"])/"System32")
env["PATHEXT"]=".COM;.EXE;.BAT;.CMD"
env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
user=ct.windll.user32
# Interact exclusively with top-level windows owned by our PyInstaller child process.
def children(pid):
    q=sp.run([str(Path(env["SYSTEMROOT"])/"System32/WindowsPowerShell/v1.0/powershell.exe"),"-NoProfile","-NonInteractive","-Command","Get-CimInstance Win32_Process -Filter 'ParentProcessId = "+str(int(pid))+"' | Select-Object -ExpandProperty ProcessId"],capture_output=True,env=env,creationflags=sp.CREATE_NO_WINDOW,timeout=10)
    return {int(s) for s in q.stdout.split() if s.isdigit()}
def ownedwin(pids):
    matches=[]
    @ct.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    def visit(h,x):
        pid=wt.DWORD()
        user.GetWindowThreadProcessId(h,ct.byref(pid))
        if pid.value in pids and user.IsWindowVisible(h):
            title=ct.create_unicode_buffer(201)
            user.GetWindowTextW(h,title,200)
            if "Prompt Labs" in title.value:matches.append((h,title.value))
        return True
    user.EnumWindows(visit,0)
    return matches
desktop=sp.Popen([str(exe)],cwd=exe.parent,env=env,creationflags=sp.CREATE_NO_WINDOW)
try:
    time.sleep(2)
    pids=children(desktop.pid)|{desktop.pid}
    for _ in range(60):
        matches=ownedwin(pids)
        if matches:break
        time.sleep(.15)
    assert matches,desktop.poll()
    handle,title=matches[0]
    assert "Лаборатория" in title,title
    assert (data/"data/lessons.sqlite").is_file()
    print("Finished binary launched. Created a new, empty store.",flush=True)
finally:
    for hwnd,title in ownedwin(pids):
        user.PostMessageW(hwnd,0x10,0,0)
    try:desktop.wait(timeout=6)
    except sp.TimeoutExpired:
        for pid in pids-{desktop.pid}:
            child=ct.windll.kernel32.OpenProcess(1,False,pid)
            if child:ct.windll.kernel32.TerminateProcess(child,1);ct.windll.kernel32.CloseHandle(child)
        desktop.wait(timeout=4)
assert desktop.returncode==0
def call(command,args=(),input=b""):
    proc=sp.run([str(exe),command,*args],input=input,capture_output=True,env=env,cwd=tmp,timeout=22,creationflags=sp.CREATE_NO_WINDOW)
    assert proc.returncode==0,proc.stderr.decode("utf8","replace")[-350:]
    return proc.stdout
def req(i,m,p):
    return {"jsonrpc":"2.0","id":i,"method":m,"params":p}
status=json.loads(call("status"))
assert status["lessons"]==status["applications"]==status["topics"]==0 and status["live_remote"]=="disabled"
def counts():
    with sqlite3.connect((data/"data/lessons.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        return {name:db.execute("SELECT COUNT(*) FROM "+name).fetchone()[0] for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
assert sum(counts().values())==0
assert not (data/"lab-backups").exists()
assert not (exe.parent/profiles.stable.NAME).exists()
assert not (home/".codex").exists()
(home/".codex").mkdir()
md=home/".codex/AGENTS.md"
md.write_bytes(b"# Original rules\r\n")
orig=(md.read_bytes(),md.stat().st_mtime_ns)
# Use the actual payload of this exact binary for the same frozen handler extraction path.
from PyInstaller.archive.readers import CArchiveReader
import types
code=CArchiveReader(str(exe)).open_embedded_archive("PYZ.pyz").extract("host_payload")
blob=next(x for x in code.co_consts if isinstance(x,bytes) and len(x)>100000)
sys.modules["host_payload"]=types.SimpleNamespace(BLOB=blob)
sys.frozen=True
try:profiles.plan(profiles.CODEX,exe,home=home).apply()
finally:
    del sys.frozen
    del sys.modules["host_payload"]
assert (md.read_bytes(),md.stat().st_mtime_ns)==orig
settings=json.loads((home/".codex/hooks.json").read_bytes())["hooks"]
assert len(settings)==5
def hook(event,prompt="A_NOT_FOR_STORAGE",read_only=False,uid="fixture-synthetic-5555"):
    script=settings[event][0]["hooks"][0]["command"]
    msg=dict(hook_event_name=event,turn_id=uid,prompt=prompt,read_only=read_only,tool_name="view_image",tool_response={"success":True})
    proc=sp.run([str(Path(env["SYSTEMROOT"])/"System32/WindowsPowerShell/v1.0/powershell.exe"),"-NoProfile","-NonInteractive","-Command",script],env=env,input=json.dumps(msg).encode()+b"\n",capture_output=True,timeout=15,creationflags=sp.CREATE_NO_WINDOW)
    assert proc.returncode==0,proc.stderr[:100]
    return json.loads(proc.stdout)
ctx=hook("UserPromptSubmit")["hookSpecificOutput"]["additionalContext"]
assert "lab_search" in ctx and "lab_add" in ctx and "журнал пуст" in ctx
token=re.search("[a-f0-9]{32}",ctx)[0]
for event in ["PreToolUse","PostToolUse"]:hook(event)
def run(rows,rw=True):
    batch=b"".join(json.dumps(req(i,"tools/call",dict(name=n,arguments=a)),ensure_ascii=False).encode()+b"\n" for i,(n,a) in enumerate(rows))
    return [json.loads(l) for l in call("mcp",["--events" if rw else "--read-only"],batch).splitlines()]
add=("lab_add",dict(base=status["hash"],topic="Общий опыт",group="Практика",title="Проверять работу в узком окне",condition="На маленьком экране подпись не помещается",action="Сравнить ширину и высоту после переноса строк",evidence="После переноса кнопка снова стала видна",limit="Применять только к изменяемым окнам",token=token))
restricted=run([add],False)[0]
assert "error" in restricted or restricted["result"]["isError"]
assert json.loads(call("status"))["lessons"]==0
records=run([add,("lab_search",dict(query="ширина окна")),("lab_pick",dict(lesson="L001",token=token)),("lab_record",dict(lesson="L001",token=token,basis="report",outcome="unknown",assessment="positive")),("lab_visual",dict(token=token,state="checked"))])
for i,r in enumerate(records):
    assert "result" in r and not r["result"]["isError"],(i,str(r).replace(token,"removed")[:280])
search=records[1]["result"]["structuredContent"]
assert search["mode"]=="hybrid" and search["matches"][0]["id"]=="L001"
hook("Stop")
hook("Interrupt")
empty=counts()
assert not hook("UserPromptSubmit","ширина окна",True,"fixture-readonly-001")
assert counts()==empty
auto=hook("UserPromptSubmit","ширина окна\npassword: A_NOT_FOR_STORAGE",uid="fixture-second-0001")["hookSpecificOutput"]["additionalContext"]
assert 'LAB RAG · hybrid' in auto and '"id":"L001"' in auto and "A_NOT_FOR_STORAGE" not in auto
assert 'L001' not in hook("UserPromptSubmit","zxqvv zzqqxbb rrzzbw",uid="fixture-second-0002")["hookSpecificOutput"]["additionalContext"]
print("Auto retrieval from actual user-created lesson, read-only and no match OK",flush=True)
latest=json.loads(call("status"))
assert latest["lessons"]==latest["applications"]==1 and latest["confirmed"]==0 and latest["agent_estimates"]=={"positive":1}
packet=json.loads(call("backup"))
with zipfile.ZipFile(packet["file"]) as z:
    assert set(z.namelist())=={"PROMPT-LAB.md","data/LESSONS.md","data/lessons.sqlite"}
    assert not any(b"A_NOT_FOR_STORAGE" in z.read(n) for n in z.namelist())
assert hashlib.sha256(exe.read_bytes()).hexdigest()==exe_hash
print("Empty DB, no local Python on PATH, 5 registered events, read-only rejection, write, search, outcome, backup and EXE immutability OK",flush=True)
assert codex
if codex:
    init=req(1,"initialize",{"clientInfo":{"name":"packaging-check","title":"MCP check","version":"1.0"},"capabilities":{"experimentalApi":True}})
    import threading,queue
    q=queue.Queue()
    p=sp.Popen([codex,"app-server"],env=env,cwd=tmp,creationflags=sp.CREATE_NO_WINDOW,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL)
    def read():
        for l in p.stdout:
            q.put(json.loads(l))
        q.put({})
    threading.Thread(target=read,daemon=True).start()
    def send(a):
        p.stdin.write((json.dumps(a)+"\n").encode())
        p.stdin.flush()
    def receive(i):
        while True:
            msg=q.get(timeout=17)
            assert msg,"app-server exit"
            if msg.get("id")==i:
                assert "error" not in msg,msg["error"]
                return msg["result"]
    try:
        send(init)
        receive(1)
        send({"method":"initialized","params":{}})
        send(req(2,"mcpServerStatus/list",{}))
        servers=receive(2)["data"]
        found=[x for x in servers if x["name"]=="prompt_lab"]
        print("Codex client discovered",len(found),"test server(s). Tools:",sorted(found[0]["tools"]) if found else [],flush=True)
        assert found and len(found[0]["tools"])==7
        assert 'broad' in json.dumps(found[0]["tools"]["lab_search"])
        send(req(3,"hooks/list",{"cwds":[str(tmp)]}))
        hook_status=receive(3)
        registered=json.dumps(hook_status)
        for event in ("userPromptSubmit","preToolUse","postToolUse","stop","interrupt"):
            assert event in registered,event
        print("Codex reports all five event types. Trust unchanged.",flush=True)
    finally:
        p.stdin.close()
        try:
            p.wait(timeout=7)
        except sp.TimeoutExpired:
            p.terminate()
            p.wait(timeout=4)


profiles.plan(profiles.CODEX,exe,True,home).apply()
assert (md.read_bytes(),md.stat().st_mtime_ns)==orig
assert not (home/".codex/hooks.json").exists()
print("Temporary profile detached with AGENTS.md untouched")
# Exercise the other registered command without installing a second client.
cl=home/".claude"
cl.mkdir(exist_ok=True)
(cl/"CLAUDE.md").write_bytes(b"# Existing profile\n")
p=profiles.plan(profiles.CLAUDE,exe,home=home)
p.apply()
cmd=json.loads((cl/"settings.json").read_bytes())["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
payload=dict(prompt_id="demo-claude-0042",hook_event_name="UserPromptSubmit")
test=sp.run(cmd,input=json.dumps(payload).encode(),capture_output=True,timeout=10,env=env,creationflags=sp.CREATE_NO_WINDOW)
assert not test.returncode and "lab_search" in json.loads(test.stdout)["hookSpecificOutput"]["additionalContext"]
profiles.plan(profiles.CLAUDE,exe,True,home).apply()
assert (cl/"CLAUDE.md").read_bytes()==b"# Existing profile\n"
print("Claude Code event fixture and disconnect OK")
time.sleep(2.5)
