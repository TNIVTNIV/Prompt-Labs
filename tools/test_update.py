from pathlib import Path
import tempfile,sys,os,shutil,hashlib,sqlite3,subprocess as sp,time,json,re
tmp=Path(tempfile.gettempdir())
assert tmp.name.startswith("run-") and tmp.parent.name=="prompt-lab"
src=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(src/"src"))
import engine as lab,portable,profiles
source=Path(sys.argv[1]).absolute()
import setup_ui as setup
home=tmp/"Install Example"
home.mkdir()
os.environ.update(USERPROFILE=str(home),LOCALAPPDATA=str(home),CODEX_HOME=str(home/".codex"))
exe=setup.destination()
import atexit,registration
assert exe.is_relative_to(tmp) and registration.snapshot(exe) is None
def cleanup_test_key():
    snap=registration.snapshot(exe)
    if snap:registration.unregister(exe,snap)
atexit.register(cleanup_test_key)
sandbox=exe.parent
previous=Path(sys.argv[2]).resolve()
exe.parent.mkdir()
shutil.copyfile(previous,exe)
assert profiles.digest(exe.read_bytes())==setup.PREVIOUS
lab.BASE_DIR=sandbox
lab.ROOT=sandbox/"Prompt-Labs.data"
lab.LEDGER=lab.ROOT/"data/LESSONS.md"
lab.DB=lab.ROOT/"data/lessons.sqlite"
lab.OUT=lab.ROOT/"lab-backups"
lab.LEDGER.parent.mkdir(parents=True)
lab.LEDGER.write_text(lab.EMPTY,encoding="utf-8")
(lab.ROOT/"PROMPT-LAB.md").write_text("# Лаборатория промптов · v13\n",encoding="utf-8")
with sqlite3.connect(lab.DB) as c:
    c.executescript(lab.SCHEMA)
    lab.upgrade(c)
    assert not lab.has_ratings(c)
def run(rows,rw=True):
    batch=b"".join(json.dumps(dict(id=i,jsonrpc="2.0",method="tools/call",params=dict(name=n,arguments=a)),ensure_ascii=False).encode()+b"\n" for i,(n,a) in enumerate(rows))
    proc=sp.run([str(exe),"mcp","--events" if rw else "--read-only"],input=batch,timeout=22,cwd=sandbox,capture_output=True,creationflags=sp.CREATE_NO_WINDOW)
    assert proc.returncode==0,proc.stderr[:140]
    answers=[json.loads(line) for line in proc.stdout.splitlines()]
    assert len(answers)==len(rows)
    return [r.get("result",{}).get("structuredContent") for r in answers]
def turn(n):
    payload=dict(hook_event_name="UserPromptSubmit",turn_id="fixture-case-%04d"%n)
    proc=sp.run([str(host),"hook","codex","local",profiles.stable.PIN],input=json.dumps(payload).encode(),timeout=12,cwd=sandbox,capture_output=True,creationflags=sp.CREATE_NO_WINDOW,check=True)
    return re.search(r"[a-f0-9]{32}",json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"])[0]
host=profiles.stable.path(exe)
shutil.copyfile(src/"runtime"/host.name,host)
tokens=[turn(n) for n in range(5)]
add=("lab_add",dict(base=lab.sha(lab.LEDGER.read_bytes()),topic="Общий опыт",group="Практика",title="Сверять заголовки таблицы",condition="После импорта таблицы изменился заголовок",action="Сравнить заголовки до обработки",evidence="Проверка нашла пропущенное поле",limit="Одинаковый формат входа",token=tokens[0]))
assert run([add])[0]["lesson"]=="L001"
def record(i,**opts):
    return ("lab_record",dict(dict(token=tokens[i],lesson="L001",basis="test",outcome="positive"),**opts))
def pick(i):
    return ("lab_pick",dict(token=tokens[i],lesson="L001"))
forged=[record(0),record(1,proof="f"*64),record(2,episode="a"*32),record(2,basis="user"),record(3,basis="review"),record(3,proof=hashlib.sha256(b"test").hexdigest())]
rows=run([pick(1),pick(2),pick(3),*forged,("lab_get",dict(lesson="L001"))])
print("accepted (missing, arbitrary, unregistered, user, review, unrelated)",[v is not None for v in rows[3:-1]])
print("totals",rows[-1]["reports"])

assert rows[-1]["reports"]["positive"]==4
assert [x is not None for x in rows[3:-1]]==[True,True,False,True,True,True]
# Legacy releases installed five identical pinned commands and no search host.
base=profiles.plan(profiles.CODEX,exe,home=home)
before_host=profiles.stable.ensure_submit
profiles.stable.ensure_submit=lambda *a:None
try:
    h=profiles.locations(home)[profiles.CODEX][-1]
    for i,(path,oldbytes,newbytes) in enumerate(base.files):
        if path==h:
            doc=profiles.parse_json(newbytes)
            doc["hooks"]["UserPromptSubmit"][0]["hooks"][0].update(command=profiles.hook_command(exe,profiles.CODEX),timeout=10)
            base.files[i]=(path,oldbytes,__import__("json").dumps(doc).encode())
    base.apply()
finally:profiles.stable.ensure_submit=before_host
def snapshot():
    return {f:profiles.digest(f.read_bytes()) for f in home.rglob("*") if f.is_file() and f!=exe}
before=snapshot()
setup.launch=lambda x:None
sys.executable=str(source)
setup.messagebox.askokcancel=lambda *a,**k:False
assert setup.enter()==False
assert snapshot()==before and profiles.digest(exe.read_bytes())==setup.PREVIOUS and registration.snapshot(exe) is None
setup.messagebox.askokcancel=lambda *a,**k:True
assert setup.enter()==False
assert snapshot()==before and profiles.digest(exe.read_bytes())==profiles.digest(source.read_bytes())
assert registration.snapshot(exe)["DisplayVersion"][0]==registration.VERSION
m=profiles.plan(profiles.CODEX,exe,home=home)
assert len(m.changes)==1 and m.changes[0][0]==h
m.apply()
assert profiles.stable.submit_check(exe,profiles.validate)
assert not profiles.plan(profiles.CODEX,exe,home=home).changes
before=snapshot()
get=("lab_get",dict(lesson="L001"))
res=run([get,("lab_status",{})],False)
assert snapshot()==before
assert res[0]["reports"]["positive"]==0 and res[0]["reports"]["unknown"]==4 and res[0]["reports"]["agent_estimates"]["positive"]==4
assert res[1]["version"]=="15.0.0-public.1"
assert run(forged)==[None]*len(forged)
assert run([record(4,outcome="unknown",basis="report")])[0]["result"]=="unknown"
with lab.connection() as c:
    assert lab.has_ratings(c) and lab.audit(c)["results"]=={"unknown":5}
    assert c.execute("SELECT COUNT(*) FROM origins WHERE proof!=''").fetchone()[0]==2
assert not profiles.plan(profiles.CODEX,exe,home=home).changes
assert turn(37)
print("Upgrade .1 -> 15: cancellation, one hook migration, all previous reports retained, 0 confirmations; live writes OK")
