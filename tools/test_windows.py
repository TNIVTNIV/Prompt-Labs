from pathlib import Path
import tempfile,sys,os,ctypes as ct,struct,shutil,time
tmp=Path(tempfile.gettempdir())
assert tmp.name.startswith("run-") and tmp.parent.name=="prompt-lab"
src=Path(__file__).resolve().parents[1]
dest=src/"verification"
dest.mkdir(exist_ok=True)
sys.path.insert(0,str(src/"src"))
home=tmp/"Test User"
home.mkdir()
os.environ.update(USERPROFILE=str(home),LOCALAPPDATA=str(home/"Local"),CODEX_HOME=str(home/".codex"))
os.environ.pop("CLAUDE_CONFIG_DIR",None)
(home/"Local").mkdir()
import app,desktop,engine as lab,profiles,portable,setup_ui,tkinter as tk,tkinter.ttk
from tkinter import messagebox
def capture(win,name):
    win.update()
    w,h=win.winfo_width(),win.winfo_height()
    user,gdi=ct.windll.user32,ct.windll.gdi32
    handle=win.winfo_id()
    gdi.CreateCompatibleDC.restype=ct.c_void_p
    gdi.CreateCompatibleBitmap.restype=ct.c_void_p
    gdi.SelectObject.restype=ct.c_void_p
    user.GetDC.restype=ct.c_void_p
    dc=ct.c_void_p(user.GetDC(handle))
    mem=ct.c_void_p(gdi.CreateCompatibleDC(dc))
    bmp=ct.c_void_p(gdi.CreateCompatibleBitmap(dc,w,h))
    orig=ct.c_void_p(gdi.SelectObject(mem,bmp))
    assert user.PrintWindow(handle,mem,3)
    gdi.SelectObject(mem,orig)
    body=ct.create_string_buffer(w*h*4)
    head=ct.create_string_buffer(struct.pack("<IiiHHIIiiII",40,w,h,1,32,0,len(body),0,0,0,0))
    assert gdi.GetDIBits(mem,bmp,0,h,body,head,0)
    out=dest/(name+".png")
    import zlib
    def chunk(key,b):
        return struct.pack(">I",len(b))+key+b+struct.pack(">I",zlib.crc32(key+b))
    pixels=bytearray(body.raw)
    rgb=bytearray(w*h*3)
    rgb[0::3]=pixels[2::4]
    rgb[1::3]=pixels[1::4]
    rgb[2::3]=pixels[0::4]
    out.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",w,h,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(b"\0"+rgb[i*w*3:(i+1)*w*3] for i in reversed(range(h)))))+chunk(b"IEND",b""))
    gdi.DeleteObject(bmp)
    gdi.DeleteDC(mem)
    user.ReleaseDC(handle,dc)

def children(win):
    for w in win.winfo_children():
        yield w
        yield from children(w)
def press(win,title):
    button=next(w for w in children(win) if isinstance(w,tk.Button) and w["text"]==title)
    button.invoke()
    win.update()

source=Path(sys.argv[1]).absolute()
target=setup_ui.destination()
assert target.is_relative_to(home)
import atexit,registration
assert target.is_relative_to(tmp) and registration.snapshot(target) is None
def cleanup_test_key():
    snap=registration.snapshot(target)
    if snap:registration.unregister(target,snap)
atexit.register(cleanup_test_key)
old=tk.Tk.mainloop
def fake_main(win):
    win.update()
    capture(win,"install")
    press(win,"Отмена")
import gc
tk.Tk.mainloop=fake_main
setup_ui.intro(source,target)
gc.collect()
assert not target.parent.exists()
# Exercise the installer action using only a temporary Desktop.
import subprocess
shell_run=subprocess.run
testdesk=home/"Test Desktop"
testdesk.mkdir()
def shell_in_fixture(command,**kwargs):
    key="$desktop=$s.SpecialFolders.Item('Desktop')"
    assert key in command[-1]
    command[-1]=command[-1].replace(key,"$desktop=$env:PUBLIC_TEST_DESKTOP")
    kwargs["env"]["PUBLIC_TEST_DESKTOP"]=str(testdesk)
    return shell_run(command,**kwargs)
subprocess.run=shell_in_fixture
launched=[]
setup_ui.launch=lambda p:launched.append(p)
errors=[]
messagebox.showerror=lambda *a,**k:errors.append(str(a))
messagebox.showinfo=lambda *a,**k:errors.append(str(a))
def begin(win):
    win.update()
    win.after(15000,win.destroy)
    win.after(5,lambda:press(win,"Установить и открыть"))
    old(win)
tk.Tk.mainloop=begin
setup_ui.intro(source,target)
tk.Tk.mainloop=old
gc.collect()
assert not errors,errors
assert launched==[target] and target.read_bytes()==source.read_bytes()
icon=testdesk/"Prompt Labs Public.lnk"
assert icon.is_file()
original=icon.read_bytes()
assert not setup_ui.shortcut(target)
assert icon.read_bytes()==original
subprocess.run=shell_run
print("Installer confirmation, launch dispatch and shortcut in a fake desktop OK")
setup_ui.install(source,target)
setup_ui.install(source,target)
shutil.copy(src/"runtime"/profiles.stable.NAME,target.parent/profiles.stable.NAME)
lab.BASE_DIR=target.parent
lab.ROOT=lab.BASE_DIR/"Prompt-Labs.data"
lab.DB=lab.ROOT/"data/lessons.sqlite"
lab.LEDGER=lab.ROOT/"data/LESSONS.md"
lab.OUT=lab.ROOT/"lab-backups"
portable.bootstrap()
assert app.status()["lessons"]==0
config,hook_file=profiles.locations()[profiles.CODEX]
assert all(f.is_relative_to(home) for f in (config,hook_file))
config.parent.mkdir()
md=config.parent/"AGENTS.md"
md.write_bytes(b"custom file\r\n")
state=md.stat().st_mtime_ns
config.write_bytes(b'# existing\n[mcp_servers.notes]\ncommand = "different"\n')
orig=config.read_bytes()
root=tk.Tk()
errors=[]
try:
    w=desktop.Window(root,app)
    root.report_callback_exception=lambda t,v,tb:errors.append(str(v))
    messagebox.showerror=lambda *a,**k:errors.append(str(a))
    root.geometry("1000x660+35+35")
    root.update()
    capture(root,"connect")
    assert w.page==4
    messagebox.askokcancel=lambda *a,**k:False
    press(root,"Подключить Codex")
    assert not hook_file.exists() and orig==config.read_bytes()
    messagebox.askokcancel=lambda *a,**k:True
    def wait():
        for i in range(600):
            root.update()
            if not w.working:break
            time.sleep(.04)
        assert not errors and not w.working,errors
    press(root,"Подключить Codex")
    wait()
    capture(root,"connected")
    assert hook_file.is_file()
    press(root,"Проверить связь")
    wait()
    press(root,"Отключить")
    wait()
    assert not hook_file.exists() and config.read_bytes()==orig
    assert md.read_bytes()==b"custom file\r\n" and md.stat().st_mtime_ns==state
    for i,name in enumerate(("overview","empty","stats","backup","agents","guide")):
        w.show(i)
        root.update()
        capture(root,name)
    token="c"*32
    with lab.connection(write=True) as db:
        db.execute("INSERT INTO turns(token,state,created) VALUES(?,?,?)",(token,"open",lab.now()))
    app.candidate(token,lab.sha(lab.LEDGER.read_bytes()),"Общий опыт","Практика","Проверять ширину подписей","Текст не помещается на кнопке","Проверить окно с длинным названием","На узком экране подпись обрезалась","Для элементов с ограничением ширины")
    app.invoke("lab_record",dict(token=token,lesson="L001",outcome="unknown",basis="report",assessment="positive"),True)
    w.show(2)
    root.update()
    capture(root,"before_rating")
    press(root,"Оценить применение")
    dialog=next(x for x in root.winfo_children() if isinstance(x,tk.Toplevel))
    from tkinter import filedialog,ttk
    selector=next(x for x in children(dialog) if isinstance(x,ttk.Combobox))
    assert selector.current()==0 and "L001" in selector.get()
    report=home/"check.xml"
    report.write_bytes(b'<testsuite tests="1"><testcase name="example"/></testsuite>')
    filedialog.askopenfilename=lambda **k:str(report)
    press(dialog,"Добавить отчёт")
    capture(dialog,"report")
    messagebox.askokcancel=lambda *a,**k:False
    press(dialog,"Помогло")
    assert app.status()["confirmed"]==0
    messagebox.askokcancel=lambda *a,**k:True
    press(root,"Помогло")
    root.update()
    capture(root,"after_rating")
    assert app.status()["confirmed"]==1
    assert not errors,errors
    print("Review, explicit confirmation, cancel and statistics OK")
    print("GUI OK. Setup cancel / install / connect preview / connect / test / disconnect and 6 pages")
finally:
    # The next test creates a second Tk interpreter in the same process.
    # Cancel this window's queued callbacks before destroying their Tcl commands.
    for timer_id in root.tk.splitlist(root.tk.call("after", "info")):
        root.after_cancel(timer_id)
    root.destroy()

import registration,uninstall
assert registration.snapshot(target)["DisplayVersion"][0]==registration.VERSION
assert registration.snapshot(target)["UninstallString"][0]=='"'+str(target)+'" uninstall'
profiles.plan(profiles.CODEX,target).apply()
profiles.plan(profiles.CLAUDE,target).apply()
subprocess.run=shell_in_fixture
removal=uninstall.Removal(target)
assert removal.link==icon and len(removal.agents)==2
def cancel_remove(win):
    win.update()
    capture(win,"uninstall")
    press(win,"Отмена")
tk.Tk.mainloop=cancel_remove
uninstall.dialog(removal)
assert registration.snapshot(target) and icon.exists() and hook_file.is_file()
def keep_data(win):
    win.update()
    press(win,"Удалить программу")
notes=[]
messagebox.showinfo=lambda *a,**kw:notes.append(a)
tk.Tk.mainloop=keep_data
uninstall.dialog(removal)
assert not errors,errors
assert len(notes)==1 and not icon.exists() and not target.exists() and not registration.snapshot(target)
assert config.read_bytes()==orig and not hook_file.exists() and md.read_bytes()==b"custom file\r\n"
assert lab.DB.exists() and not profiles.stable.path(target).exists()
setup_ui.install(source,target)
assert app.status()["confirmed"]==1 and setup_ui.retained(target)
other=target.parent/"other.txt"
other.write_bytes(b"foreign")
def purge(win):
    win.update()
    next(w for w in children(win) if isinstance(w,tk.Checkbutton)).invoke()
    win.update()
    capture(win,"purge")
    messagebox.askyesno=lambda *a,**kw:False
    press(win,"Удалить программу")
    assert target.exists() and lab.DB.exists()
    messagebox.askyesno=lambda *a,**kw:True
    press(win,"Удалить программу")
tk.Tk.mainloop=purge
uninstall.dialog(uninstall.Removal(target))
tk.Tk.mainloop=old
subprocess.run=shell_run
assert not errors,errors
assert not lab.ROOT.exists() and not target.exists() and other.read_bytes()==b"foreign"
assert registration.snapshot(target) is None
print("Windows uninstall UI cancel / keep + reinstall / cancel wipe / wipe / foreign file and profiles preserved OK")
