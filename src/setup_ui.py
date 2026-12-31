"""Per-user setup. Never inspect a journal in the download directory."""
import os
from pathlib import Path
import shutil
import sys
import subprocess
import tempfile
import threading
import queue
import tkinter as tk
from tkinter import messagebox
import profiles as pf
import engine as lab
import portable
import registration
from registration import destination
from desktop import box,label,button,DARK,MINT,TEAL,SUB,INK,BG,GOLD,FONT

def verify(src,target):
    pf.validate(src)
    pf.validate(target)
    pf.need(src.is_file() and target.is_file() and pf.digest(src.read_bytes())==pf.digest(target.read_bytes()),
        "В этой папке уже есть другая версия. Откройте её из папки Prompt Labs Public. Данные не заменены.")

def retained(target):
    root=target.parent/"Prompt-Labs.data"
    if not os.path.lexists(root):
        return False
    header=root/"PROMPT-LAB.md"
    for path in (header,root/"data/LESSONS.md",root/"data/lessons.sqlite"):
        pf.validate(path)
        pf.need(path.is_file(),"В папке неполная база. Сохраните её и проверьте файлы перед установкой.")
    pf.need(pf.plain(pf.read(header)).startswith("# Лаборатория промптов · v13\n")
            or pf.plain(pf.read(header)).startswith("# Лаборатория промптов · v13\r\n"),
            "Проверьте версию сохранённой базы.")
    return True

def install(src,target):
    pf.validate(src)
    pf.validate(target)
    pf.need(target==destination(),"Неизвестная папка установки.")
    registration.snapshot(target)
    if os.path.lexists(target):
        verify(src,target)
        registration.register(target)
        return
    parent=target.parent
    pf.need(not os.path.lexists(parent) or not any(parent.iterdir()) or retained(target),
            "Папка уже содержит данные. Установка остановлена, прежние файлы сохранены.")
    pf.stable.check(target,pf.validate)
    parent.mkdir(exist_ok=True)
    pf.validate(target)
    with tempfile.NamedTemporaryFile(dir=parent,delete=False) as out:
        work=Path(out.name)
    try:
        # Windows rename will not replace an existing target.
        shutil.copyfile(src,work)
        verify(src,work)
        pf.validate(target)
        os.rename(work,target)
        try:
            verify(src,target)
            registration.register(target)
        except Exception:
            verify(src,target)
            target.unlink()
            raise
    finally:
        if work.exists():work.unlink()

def shortcut(target):
    # No interpolation of paths in a command. An existing shortcut always wins.
    ps=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    script="""$ErrorActionPreference='Stop'
$s=New-Object -ComObject WScript.Shell
$desktop=$s.SpecialFolders.Item('Desktop')
if(-not $desktop -or -not (Test-Path -LiteralPath $desktop -PathType Container)){exit 2}
$file=Join-Path $desktop 'Prompt Labs Public.lnk'
if(Test-Path -LiteralPath $file){exit 3}
$temp=Join-Path $desktop ([guid]::NewGuid().ToString('N')+'.lnk')
try {
 $link=$s.CreateShortcut($temp)
 $link.TargetPath=$env:PUBLIC_LAB_TARGET
 $link.WorkingDirectory=[IO.Path]::GetDirectoryName($env:PUBLIC_LAB_TARGET)
 $link.Save()
 [IO.File]::Move($temp,$file)
}finally{if([IO.File]::Exists($temp)){[IO.File]::Delete($temp)}}"""
    p=subprocess.run([str(ps),"-NoProfile","-NoLogo","-NonInteractive","-Command",script],
        env=dict(os.environ,PUBLIC_LAB_TARGET=str(target)),capture_output=True,timeout=12,
        creationflags=subprocess.CREATE_NO_WINDOW)
    return p.returncode==0

def launch(path):
    subprocess.Popen([str(path)],cwd=path.parent,creationflags=subprocess.CREATE_NO_WINDOW,
                     env=dict(os.environ,PYINSTALLER_RESET_ENVIRONMENT="1"),close_fds=True)

def intro(source,target):
    root=tk.Tk()
    root.title("Установка Prompt Labs")
    root.configure(bg=BG)
    root.resizable(False,False)
    head=box(root,DARK)
    head.pack(fill="x")
    label(head,"PROMPT LABS     /     WINDOWS",10,MINT,True).pack(anchor="w",padx=30,pady=(22,6))
    label(head,"Память для вашего ИИ",20,"white",True).pack(anchor="w",padx=30,pady=(0,22))
    body=box(root)
    body.pack(fill="both",expand=True,padx=21,pady=(18,10))
    label(body,"Что будет после установки",13,INK,True).pack(anchor="w",padx=22,pady=(16,9))
    label(body,"Вы подключите своего помощника. Он сможет сохранять полезные выводы из исправлений и находить их в следующих чатах.",11,INK,wraplength=485).pack(anchor="w",padx=22,pady=(0,13))
    label(body,"Ваши данные",11,TEAL,True).pack(anchor="w",padx=22)
    notice="Найдена сохранённая база. После установки ваши уроки снова будут доступны." if retained(target) else "Журнал создаётся пустым. Уроки хранятся на этом компьютере."
    label(body,notice+" Файлы с инструкциями останутся без изменений.",10,SUB,wraplength=485).pack(anchor="w",padx=22,pady=(4,10))
    label(body,"Удалить программу можно в параметрах Windows, в разделе «Установленные приложения».",10,SUB,wraplength=485).pack(anchor="w",padx=22,pady=(0,12))
    label(body,"Папка программы",10,INK,True).pack(anchor="w",padx=22)
    label(body,r"%LOCALAPPDATA%\Prompt Labs Public",9,SUB,wraplength=485).pack(anchor="w",padx=22,pady=(3,8))
    create=tk.BooleanVar(value=True)
    cb=tk.Checkbutton(body,text="Добавить ярлык на рабочий стол",variable=create,bg="white",fg=INK,activebackground="white",font=(FONT,10),cursor="hand2")
    cb.pack(anchor="w",padx=18,pady=(1,14))
    bar=box(root,BG)
    bar.pack(fill="x",padx=22,pady=(4,18))
    progress=label(bar,"Шаг 1 из 2",10,SUB,True)
    progress.pack(side="left")
    def begin():
        for widget in (ok,cancel,cb):widget.configure(state="disabled")
        root.protocol("WM_DELETE_WINDOW",lambda:None)
        progress.configure(text="Устанавливаем…")
        result=queue.SimpleQueue()
        make_icon=create.get()
        def work():
            try:
                install(source,target)
                warning=False
                if make_icon:
                    try:warning=not shortcut(target)
                    except (OSError,subprocess.TimeoutExpired):warning=True
                launch(target)
                result.put((None,warning))
            except Exception as e:result.put((e,False))
        def ready():
            if result.empty():
                root.after(100,ready)
                return
            err,warn=result.get()
            if err:
                messagebox.showerror("Установка остановлена",str(err),parent=root)
                root.protocol("WM_DELETE_WINDOW",root.destroy)
                progress.configure(text="Попробуйте ещё раз")
                for widget in (ok,cancel,cb):widget.configure(state="normal")
                return
            if warn:
                messagebox.showinfo("Ярлык не добавлен","Приложение установлено. Если ярлык уже был, он сохранён. Открыть программу можно здесь\n\n"+str(target),parent=root)
            root.destroy()
        threading.Thread(target=work,daemon=True).start()
        ready()
    ok=button(bar,"Установить и открыть",begin,True)
    ok.pack(side="right")
    cancel=button(bar,"Отмена",root.destroy)
    cancel.pack(side="right",padx=9)
    root.update_idletasks()
    width=max(580,root.winfo_reqwidth())
    height=root.winfo_reqheight()
    root.geometry(f"{width}x{height}+{max(0,(root.winfo_screenwidth()-width)//2)}+{max(0,(root.winfo_screenheight()-height)//2)}")
    root.mainloop()

PREVIOUS="96c866910d10c2f6f1097715f2d4b01f5be010fb9afdd96c6cc36fa7fd4cf900"
PREVIOUS_BUILDS={PREVIOUS,"468c60ae4e43107910176e25c27ed356da93abb23b6dd7190c00e8eea385c2b4","45f72859f52cc87206d78b6eac52d96a542b57d63bd67d5f4886421a134bcf8e"}

def replace_public(source,target):
    # Only update the exact, known previous public binary after consent.
    pf.validate(source)
    pf.validate(target)
    old=target.read_bytes()
    pf.need(target==destination() and pf.digest(old) in PREVIOUS_BUILDS,"Установленная версия изменилась.")
    registration.snapshot(target)
    pf.stable.check(target,pf.validate)
    root=target.parent/"Prompt-Labs.data"
    for file in ("PROMPT-LAB.md","data/LESSONS.md","data/lessons.sqlite"):
        pf.validate(root/file)
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as out:
        work=Path(out.name)
    try:
        shutil.copyfile(source,work)
        verify(source,work)
        pf.validate(target)
        pf.need(target.read_bytes()==old,"Установленная версия изменилась.")
        try:os.replace(work,target)
        except PermissionError as exc:
            raise ValueError("Закройте приложение и подключённые клиенты, затем повторите обновление.") from exc
        verify(source,target)
        try:
            registration.register(target)
        except Exception:
            with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as rollback:
                work=Path(rollback.name)
                rollback.write(old)
            verify(source,target)
            os.replace(work,target)
            raise
    finally:
        if work.exists():work.unlink()

def enter():
    source=Path(sys.executable)
    pf.validate(source)
    target=destination()
    if source!=target:
        if os.path.lexists(target):
            if pf.digest(target.read_bytes()) in PREVIOUS_BUILDS:
                if not messagebox.askokcancel("Обновление Prompt Labs Public",
                        "Обновить до "+registration.VERSION+"? Закройте Prompt Labs и подключённые клиенты. Уроки сохранятся. Для автопоиска откройте «Агенты» и подтвердите обновление подключения.",default="cancel"):
                    return False
                replace_public(source,target)
            else:
                verify(source,target)
                registration.register(target)
            launch(target)
        else:
            intro(source,target)
        return False
    registration.register(target)
    if not os.path.lexists(lab.ROOT):
        portable.bootstrap()
    return True
