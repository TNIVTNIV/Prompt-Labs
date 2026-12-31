"""Exercise the actual quoted registration in Windows, scoped to a disposable install."""
import os,sys,atexit,time,subprocess as sp,ctypes as ct,shutil,tempfile,hashlib
from ctypes import wintypes as wt
from pathlib import Path
src=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(src/"src"))
tmp=Path(tempfile.gettempdir())
assert tmp.name.startswith("run-") and tmp.parent.name=="prompt-lab"
home=tmp/"Windows Test"
home.mkdir()
os.environ.update(USERPROFILE=str(home),LOCALAPPDATA=str(home),CODEX_HOME=str(home/".codex"),APPDATA=str(home/"Roaming"))
os.environ.pop("CLAUDE_CONFIG_DIR",None)
import setup_ui as setup,profiles as pf,registration as reg,portable,engine as lab
target=reg.destination()
assert target.is_relative_to(home)
assert reg.snapshot(target) is None
@atexit.register
def cleanup_key():
    entry=reg.snapshot(target)
    if entry:reg.unregister(target,entry)
source=Path(sys.argv[1]).absolute()
old=Path(sys.argv[2]).absolute()
target.parent.mkdir()
shutil.copyfile(old,target)
assert pf.digest(target.read_bytes()) in setup.PREVIOUS_BUILDS
lab.BASE_DIR=target.parent
lab.ROOT=target.parent/"Prompt-Labs.data"
lab.LEDGER=lab.ROOT/"data/LESSONS.md"
lab.DB=lab.ROOT/"data/lessons.sqlite"
lab.OUT=lab.ROOT/"lab-backups"
portable.bootstrap()
db=lab.DB.read_bytes()
config,hooks=pf.locations()[pf.CODEX]
assert config.is_relative_to(home) and hooks.is_relative_to(home)
config.parent.mkdir()
md=config.parent/"AGENTS.md"
md.write_bytes(b"untouched")
config.write_bytes(b"# own\n")
host=pf.stable.path(target)
shutil.copyfile(src/"runtime"/host.name,host)
# Legacy releases installed five identical pinned commands and no search host.
base=pf.plan(pf.CODEX,target)
before_host=pf.stable.ensure_submit
pf.stable.ensure_submit=lambda *a:None
try:
    h=pf.locations(home)[pf.CODEX][-1]
    for i,(path,oldbytes,newbytes) in enumerate(base.files):
        if path==h:
            doc=pf.parse_json(newbytes)
            doc["hooks"]["UserPromptSubmit"][0]["hooks"][0].update(command=pf.hook_command(target,pf.CODEX),timeout=10)
            base.files[i]=(path,oldbytes,__import__("json").dumps(doc).encode())
    base.apply()
finally:pf.stable.ensure_submit=before_host
prior=hooks.read_bytes()
# Test both branches of the prompt without running the client.
setup.launch=lambda x:None
sys.executable=str(source)
setup.messagebox.askokcancel=lambda *a,**k:False
assert not setup.enter() and reg.snapshot(target) is None
assert target.read_bytes()==old.read_bytes()
setup.messagebox.askokcancel=lambda *a,**k:True
assert not setup.enter() and reg.snapshot(target) is not None
assert target.read_bytes()==source.read_bytes() and prior==hooks.read_bytes() and lab.DB.read_bytes()==db
m=pf.plan(pf.CODEX,target)
assert len(m.changes)==1 and m.changes[0][0]==h
m.apply()
assert pf.stable.submit_check(target,pf.validate)
assert prior!=hooks.read_bytes()
prior=hooks.read_bytes()
assert not pf.plan(pf.CODEX,target).changes
print("Approved update from",pf.digest(old.read_bytes())[:12],"registered; cancel preserved old build and profiles",flush=True)
user=ct.windll.user32
user.GetWindow.restype=wt.HWND
user.GetParent.restype=wt.HWND
user.GetAncestor.restype=wt.HWND
user.GetDlgItem.restype=wt.HWND
def managed():
    matches=[]
    @ct.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    def visit(h,x):
        pid=wt.DWORD()
        user.GetWindowThreadProcessId(h,ct.byref(pid))
        if not user.IsWindowVisible(h):return True
        buf=ct.create_unicode_buffer(256)
        user.GetWindowTextW(h,buf,256)
        if buf.value not in ("Удаление Prompt Labs Public","Готово","Удаление не завершено","Prompt Labs Public"):return True
        proc=ct.windll.kernel32.OpenProcess(0x1000,False,pid)
        if not proc:return True
        try:
            path=ct.create_unicode_buffer(32768)
            length=wt.DWORD(32768)
            if ct.windll.kernel32.QueryFullProcessImageNameW(proc,0,path,ct.byref(length)):
                exe=Path(path.value)
                if exe.name==target.name and exe.is_relative_to(tmp) and exe!=target:
                    matches.append((h,buf.value,exe))
        finally:ct.windll.kernel32.CloseHandle(proc)
        return True
    user.EnumWindows(visit,0)
    return matches
def wait_title(title):
    for _ in range(160):
        windows=managed()
        for h,name,exe in windows:
            if title==name:
                time.sleep(.25)
                bounds=wt.RECT()
                if not user.GetClientRect(h,ct.byref(bounds)) or bounds.right<50:continue
                if name.startswith("Удаление Prompt") and (bounds.right<580 or bounds.bottom<360):continue
                return h,exe
        if any(name=="Удаление не завершено" for _,name,_ in windows):break
        time.sleep(.12)
    raise AssertionError(("window missing",title,windows))
def invoke():
    props=reg.snapshot(target)
    assert props["DisplayName"][0]=="Prompt Labs Public" and props["DisplayVersion"][0]==reg.VERSION
    command=props["UninstallString"][0]
    assert command=='"'+str(target)+'" uninstall'
    assert sp.run(command,creationflags=sp.CREATE_NO_WINDOW,cwd=tmp,timeout=16).returncode==0
    h,exe=wait_title("Удаление Prompt Labs Public")
    assert exe.read_bytes()==source.read_bytes()
    return h,exe
def wait_gone(file):
    for i in range(100):
        if not file.parent.exists():return
        time.sleep(.12)
    raise AssertionError("temp worker still present")
def click_button(hwnd):
    # Send messages only to the actual test worker's own Tk window. No system input.
    box=wt.RECT()
    user.GetClientRect(hwnd,ct.byref(box))
    print("window size",box.right,box.bottom,flush=True)
    assert box.right>=580 and box.bottom>=360
    pt=wt.POINT(box.right-78,box.bottom-36)
    user.ClientToScreen(hwnd,ct.byref(pt))
    controls=[]
    @ct.WINFUNCTYPE(wt.BOOL,wt.HWND,wt.LPARAM)
    def visit(child,l):
        rc=wt.RECT()
        user.GetWindowRect(child,ct.byref(rc))
        if rc.left<=pt.x<rc.right and rc.top<=pt.y<rc.bottom and user.IsWindowVisible(child):
            controls.append(((rc.right-rc.left)*(rc.bottom-rc.top),child))
        return True
    user.EnumChildWindows(hwnd,visit,0)
    assert controls
    area,button=min(controls)
    assert 1800<area<20000,(area,controls)
    user.ScreenToClient(button,ct.byref(pt))
    pos=pt.y*65536+pt.x
    for message,state in ((0x200,0),(0x201,1),(0x202,0)):
        user.PostMessageW(button,message,state,pos)
        time.sleep(.12)
    time.sleep(1.3)
    if not target.exists() or not any(h==hwnd for h,_,_ in managed()):return
    print("Use keyboard navigation in the isolated dialog",flush=True)
    # On a remote desktop Tk rejects a mouse release outside the real pointer.
    # Default focus is Cancel. Tab through the keep checkbox to the removal button.
    user.PostMessageW(hwnd,0x0007,0,0)
    time.sleep(.15)
    for key in (9,9,32):
        scan=user.MapVirtualKeyW(key,0)<<16
        user.PostMessageW(hwnd,0x100,key,scan|1)
        time.sleep(.09)
        user.PostMessageW(hwnd,0x101,key,scan|0xc0000001)
        time.sleep(.13)
try:
    h,exe=invoke()
    user.PostMessageW(h,0x10,0,0)
    wait_gone(exe)
    assert reg.snapshot(target) and hooks.read_bytes()==prior and target.exists()
    print("Real EXE cancellation and worker cleanup OK",flush=True)
    h,exe=invoke()
    click_button(h)
    ok,owner=wait_title("Готово")
    assert owner==exe and not target.exists()
    user.PostMessageW(ok,0x10,0,0)
    wait_gone(exe)
    assert not reg.snapshot(target) and not host.exists() and not target.exists()
    assert not hooks.exists() and config.read_bytes()==b"# own\n" and md.read_bytes()==b"untouched"
    assert lab.DB.read_bytes()==db
    print("Registered UninstallString -> actual EXE -> removal, profile restoration, data and temp cleanup OK")
finally:
    for hwnd,title,worker in managed():
        user.PostMessageW(hwnd,0x10,0,0)
    time.sleep(1)
