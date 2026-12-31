from pathlib import Path
import atexit,contextlib,os,sys,shutil,tempfile,sqlite3,ctypes as ct,winreg
import _winapi
tmp=Path(tempfile.gettempdir())
assert tmp.name.startswith("run-") and tmp.parent.name=="prompt-lab"
src=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(src/"src"))
import uninstall as un,setup_ui as setup,profiles as pf,registration as reg,portable,engine as lab
home=tmp/"Test Local"
home.mkdir()
os.environ.update(USERPROFILE=str(home),LOCALAPPDATA=str(home),CODEX_HOME=str(home/".codex"))
os.environ.pop("CLAUDE_CONFIG_DIR",None)
exe=reg.destination()
assert exe.is_relative_to(home)
assert reg.snapshot(exe) is None
@atexit.register
def cleanup():
    if reg.snapshot(exe):
        reg.unregister(exe,reg.snapshot(exe))
un.desktop_shortcut=lambda target:None
source=Path(sys.argv[1]).absolute()
def refused(fn,*args):
    try:fn(*args)
    except (ValueError,OSError):return
    raise AssertionError("Unexpected success")
def fault(*a):raise PermissionError("test only")
orig=reg.register
reg.register=fault
refused(setup.install,source,exe)
assert not exe.exists() and not reg.snapshot(exe)
reg.register=orig
setup.install(source,exe)
lab.BASE_DIR=exe.parent
root=lab.ROOT=exe.parent/"Prompt-Labs.data"
db=lab.DB=root/"data/lessons.sqlite"
lab.LEDGER=root/"data/LESSONS.md"
lab.OUT=root/"lab-backups"
portable.bootstrap()
before=reg.snapshot(exe)
host=pf.stable.path(exe)
shutil.copyfile(src/"runtime"/host.name,host)
for agent in [pf.CODEX,pf.CLAUDE]:
    pf.plan(agent,exe).apply()
cfg,hooks=pf.locations()[pf.CODEX]
def saved():
    return [(f,pf.digest(f.read_bytes())) for f in sorted(home.rglob("*")) if f.is_file()]
old=saved()
plan=un.Removal(exe)
body=cfg.read_bytes()
cfg.write_bytes(body+b"# edit\n")
refused(plan.remove)
assert cfg.read_bytes()==body+b"# edit\n"
cfg.write_bytes(body)
plan=un.Removal(exe)
prior=reg.unregister
reg.unregister=fault
refused(plan.remove)
reg.unregister=prior
assert old==saved() and reg.snapshot(exe)==before
print("Failed registration, concurrent edits and rollback of both profiles OK",flush=True)
plan=un.Removal(exe)
plan.preview_data()
with winreg.OpenKey(reg.USER,reg.key_for(exe),0,winreg.KEY_SET_VALUE) as k:
    winreg.SetValueEx(k,"UninstallString",0,winreg.REG_SZ,"unexpected")
    refused(plan.remove,True)
    winreg.SetValueEx(k,"UninstallString",0,winreg.REG_SZ,before["UninstallString"][0])
assert old==saved()
external=tmp/"External"
external.mkdir()
sentinel=external/"protected.txt"
sentinel.write_text("unchanged")
folder=lab.OUT
for dest in (external,tmp/"Missing"):
    if not dest.exists():dest.mkdir()
    _winapi.CreateJunction(str(dest),str(folder))
    try:
        if dest!=external:dest.rmdir()
        refused(plan.preview_data)
        assert sentinel.read_text()=="unchanged"
    finally:
        folder.rmdir()
assert old==saved()
print("Altered registry and existing and broken junctions rejected OK",flush=True)
backup=Path(portable.packet()["file"])
assert backup.exists()
decoy=folder/"Local-20261230T001225Z-123456789abc.zip"
decoy.write_bytes(b"untouched")
lock=ct.windll.kernel32.CreateFileW
lock.restype=ct.c_void_p
handle=lock(str(db),0x80000000,0,None,3,0,None)
assert handle not in (0,-1,ct.c_void_p(-1).value)
try:
    plan=un.Removal(exe)
    plan.preview_data()
    refused(plan.remove,True)
finally:ct.windll.kernel32.CloseHandle(ct.c_void_p(handle))
assert exe.exists() and reg.snapshot(exe)==before and hooks.exists()
plan=un.Removal(exe)
plan.preview_data()
plan.remove(True)
assert not exe.exists() and not hooks.exists() and not backup.exists() and not db.exists()
assert decoy.read_bytes()==b"untouched" and not reg.snapshot(exe)
print("Locked database, explicit purge and preservation of non-owned files OK")
