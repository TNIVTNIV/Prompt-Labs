from pathlib import Path
import tempfile,sys,os,shutil,hashlib,sqlite3,subprocess as sp,time,json,re
tmp=Path(tempfile.gettempdir())
assert tmp.name.startswith("run-") and tmp.parent.name=="prompt-lab"
src=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(src/"src"))
import engine as lab,portable,profiles
source=Path(sys.argv[1]).absolute()
sandbox=tmp/"Sample"
sandbox.mkdir()
exe=sandbox/"Prompt-Labs.exe"
shutil.copyfile(source,exe)
lab.BASE_DIR=sandbox
lab.ROOT=sandbox/"Prompt-Labs.data"
lab.LEDGER=lab.ROOT/"data/LESSONS.md"
lab.DB=lab.ROOT/"data/lessons.sqlite"
lab.OUT=lab.ROOT/"lab-backups"
portable.bootstrap()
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
assert rows[0] and rows[1] and rows[2]
assert rows[3:-1]==[None]*len(forged)
assert rows[-1]["reports"]["applications"]==0
reject=[record(0,basis="report",outcome="positive"),record(0,basis="test",outcome="negative"),
        record(0,basis="report",outcome="unknown",proof="0"*64),
        record(0,basis="report",outcome="unknown",episode="e"*32)]
assert run(reject)==[None]*len(reject)
with lab.connection(write=True) as db:
    for call,args in forged+reject:
        try:lab.put(db,**args)
        except ValueError:db.rollback()
        else:raise AssertionError("core accepted an unsupported result")
    assert not db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
ok=record(1,outcome="unknown",basis="report",assessment="positive")
delayed=record(2,episode=tokens[1],outcome="unknown",basis="report",assessment="negative")
assert run([ok],False)==[None]
replies=run([ok,ok,delayed,("lab_get",dict(lesson="L001")),("lab_status",{})])
assert all(r["result"]=="unknown" and r["confirmed"]==False for r in replies[:3])
summary=replies[3]["reports"]
assert summary["positive"]==0 and summary["negative"]==0 and summary["unknown"]==1 and summary["applications"]==1
assert summary["agent_estimates"]=={"positive":1,"negative":1} and replies[-1]["conflicts"]==1
from junit import inspect_report,LIMIT
passed=b'<testsuites tests="1"><testsuite name="sample"><testcase name="ok"><system-out>DO_NOT_STORE_BODY</system-out></testcase></testsuite></testsuites>'
failed=b'<testsuite tests="2" failures="1" skipped="1"><testcase name="bad"><failure/></testcase><testcase name="skip"><skipped/></testcase></testsuite>'
assert inspect_report(passed)==(hashlib.sha256(passed).hexdigest(),1,0,0)
assert inspect_report(failed)[1:]==(2,1,1)
invalid=[b"",b"0"*64,b"<testsuite/>",b"<not-junit/>",b"<testsuite>",b"<testsuite tests='20'/>",
         b"<testsuite><testcase name='skipped'><skipped/></testcase></testsuite>",
         passed.replace(b'tests="1"',b'tests="2"'),failed.replace(b'failures="1"',b'failures="0"'),
         b'<!DOCTYPE testsuite><testsuite><testcase name="ok"/></testsuite>',b' '*LIMIT+b'!',b'\xff\x00',b'<testsuite><testcase name="oops" status="failed"/></testsuite>']
for blob in invalid:
    try:inspect_report(blob)
    except ValueError:pass
    else:raise AssertionError("invalid report")
def confirm(token,rating,report=None):
    with lab.connection(write=True) as db:
        pair=db.execute("SELECT episode,lesson,revision FROM outcomes WHERE episode=?",(token,)).fetchone()
        assert pair
        lab.confirm_local(db,pair,rating,attachment=report)
def fail(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("should have refused")
fail(lambda:confirm(tokens[1],"positive",failed))
fail(lambda:confirm(tokens[1],"positive",b"f"*64))
(lab.ROOT/"READ_ONLY").write_text("1")
fail(lambda:confirm(tokens[1],"positive",passed))
(lab.ROOT/"READ_ONLY").unlink()
confirm(tokens[1],"positive",passed)
fail(lambda:confirm(tokens[1],"positive",passed))
ok2=record(2,basis="report",outcome="unknown")
assert run([ok2])[0]["result"]=="unknown"
fail(lambda:confirm(tokens[2],"positive",passed))
confirm(tokens[2],"negative",failed)
assert run([record(4,outcome="unknown",basis="report")])[0]
confirm(tokens[4],"positive")
with lab.connection() as db:
    assert not lab.pending(db)
    audit=lab.audit(db)
    assert audit["linked"]==2 and audit["results"]==dict(positive=2,negative=1)
    assert all(v[0]=="unknown" and v[1]=="report" for v in db.execute("SELECT outcome,basis FROM evidence"))
    assert b"DO_NOT_STORE_BODY" not in db.serialize()
assert run([record(0,proof=inspect_report(passed)[0])])==[None]
last=run([("lab_get",dict(lesson="L001")),("lab_status",{})])
assert last[0]["reports"]["positive"]==2 and last[0]["reports"]["negative"]==1 and last[1]["confirmed"]==3
print("core + MCP + JUnit checks + optional local confirmations + late reports + no double counting OK")
# Reproduce prior schema and old assessment, then check the read-only and transactional upgrade paths.
with sqlite3.connect(lab.DB) as c:
    c.execute("DROP VIEW outcomes")
    c.execute("DROP TABLE decisions")
    c.execute("DROP TABLE ratings")
    c.execute("CREATE VIEW outcomes AS SELECT episode,lesson,revision,MAX(seen) AS updated,'positive' AS result FROM evidence GROUP BY episode,lesson,revision")
    c.execute("UPDATE evidence SET basis='test',outcome='positive'")
    c.execute("UPDATE origins SET basis='test',outcome='positive',proof=?",("d"*64,))
saved=lab.DB.read_bytes()
old=run([("lab_get",dict(lesson="L001")),("lab_status",{})],False)
assert old[0]["reports"]["positive"]==0 and old[0]["reports"]["unknown"]==3 and old[1]["confirmed"]==0
assert lab.DB.read_bytes()==saved
assert run([ok])[0]["result"]=="unknown"
with lab.connection() as db:
    assert lab.has_ratings(db) and lab.audit(db)["results"]=={"unknown":3}
    assert db.execute("SELECT COUNT(*) FROM origins WHERE proof=?",("d"*64,)).fetchone()[0]>0
    assert lab.report_counts(db)=={"positive":3}
print("Old reports visible, old hashes excluded from confirmed totals; read-only unchanged; upgrade OK")
