"""Interactive removal of the public, per-user edition only."""
from pathlib import Path
import contextlib
import os
import re
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox
import profiles as pf
import registration as reg
from desktop import box,label,button,DARK,MINT,TEAL,SUB,INK,BG,FONT

# The installed executable is locked by the Windows loader. Run the same hash-checked
# bytes in an independent temporary process. The wrapper only cleans its own copy.
_STAGE=r"""
$ErrorActionPreference='Stop'
$folder=$null
try {
 $folder=New-Item -ItemType Directory -Path ([IO.Path]::Combine([IO.Path]::GetTempPath(),[Guid]::NewGuid().ToString('N')))
 $copy=Join-Path $folder.FullName 'Prompt-Labs.exe'
 [IO.File]::Copy($env:PROMPT_LABS_SOURCE,$copy,$false)
 $stream=[IO.File]::OpenRead($copy)
 try {
  $hash=[Security.Cryptography.SHA256]::Create()
  try {$actual=[BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-','')}
  finally {$hash.Dispose()}
  if($actual -ne $env:PROMPT_LABS_DIGEST){throw 'Copy failed verification'}
  & $copy remove-ui
 } finally {$stream.Dispose()}
} catch {
 Add-Type -AssemblyName System.Windows.Forms
 [void][Windows.Forms.MessageBox]::Show($_.Exception.Message,'Prompt Labs Public')
 exit 1
} finally {
 if($folder){
  if([IO.File]::Exists($copy)){Remove-Item -LiteralPath $copy}
  [IO.Directory]::Delete($folder.FullName,$false)
 }
}
"""

def powershell():
    return [str(Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"),
            "-NoLogo","-NoProfile","-NonInteractive","-Command"]

def launch(exe):
    pf.need(exe==reg.destination() and reg.snapshot(exe),"Откройте установленную копию Prompt Labs Public.")
    env=dict(os.environ,PROMPT_LABS_SOURCE=str(exe),PROMPT_LABS_DIGEST=pf.digest(exe.read_bytes()),
             PYINSTALLER_RESET_ENVIRONMENT="1")
    return subprocess.Popen([*powershell(),_STAGE],cwd=tempfile.gettempdir(),env=env,
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,close_fds=True)

def desktop_shortcut(target):
    # A same-named shortcut with a different target or arguments belongs to the user.
    script=r"""$ErrorActionPreference='Stop'
$s=New-Object -ComObject WScript.Shell
$desktop=$s.SpecialFolders.Item('Desktop')
if(-not $desktop){exit 0}
$file=Join-Path $desktop 'Prompt Labs Public.lnk'
if(-not (Test-Path -LiteralPath $file -PathType Leaf)){exit 0}
if((Get-Item -LiteralPath $file -Force).Attributes -band [IO.FileAttributes]::ReparsePoint){exit 0}
$link=$s.CreateShortcut($file)
if($link.TargetPath -eq $env:PUBLIC_LAB_TARGET -and -not $link.Arguments){
 [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
 [Console]::Write($file)
}"""
    out=subprocess.run([*powershell(),script],env=dict(os.environ,PUBLIC_LAB_TARGET=str(target)),
        capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW,check=True)
    if out.stdout:
        path=Path(out.stdout.decode("utf-8"))
        pf.need(path.name=="Prompt Labs Public.lnk","Проверьте ярлык приложения.")
        pf.validate(path)
        return path

def stamp(path):
    pf.validate(path)
    if not os.path.lexists(path):
        return None
    s=path.lstat()
    return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns

def data_files(root):
    # Closed list only. No recursive deletion, even on an explicit data wipe.
    db=root/"data/lessons.sqlite"
    for suffix in ("-wal","-shm","-journal"):
        pf.need(not os.path.lexists(Path(str(db)+suffix)),"База занята. Закройте помощников и снова откройте удаление.")
    paths=[root/"PROMPT-LAB.md",root/"data/LESSONS.md",db]
    if pf.read(root/"READ_ONLY")==b"Prompt Labs read only\n":
        paths.append(root/"READ_ONLY")
    folder=root/"lab-backups"
    pf.validate(folder/"check")
    if folder.is_dir():
        for p in folder.iterdir():
            match=re.fullmatch(r"Local-[0-9]{8}T[0-9]{6}Z-([0-9a-f]{12})\.zip",p.name)
            if match:
                pf.validate(p)
                if pf.digest(p.read_bytes()).startswith(match[1]):
                    paths.append(p)
    return {p:s for p in paths if (s:=stamp(p)) is not None}

class Removal:
    def __init__(self,target):
        pf.need(target==reg.destination() and target.is_file(),"Не удалось найти программу.")
        self.exe=target
        self.key=reg.snapshot(target)
        pf.need(self.key,"Не найдена регистрация Prompt Labs Public. Повторно запустите установщик.")
        self.sha=pf.digest(target.read_bytes())
        self.root=target.parent/"Prompt-Labs.data"
        self.host=pf.stable.path(target)
        self.search=pf.stable.submit_check(target,pf.validate)
        self.has_host=pf.stable.check(target,pf.validate)
        self.link=desktop_shortcut(target)
        self.icon=pf.read(self.link) if self.link else None
        self.agents=[]
        self.markers=[]
        files=[]
        for agent,file in ((pf.CODEX,"codex-owned.json"),(pf.CLAUDE,"claude-owned.json")):
            marker=self.root/file
            raw=pf.read(marker)
            self.markers.append((marker,raw))
            if raw is not None:
                try:
                    plan=pf.plan(agent,target,remove=True)
                except (ValueError,OSError) as exc:
                    raise ValueError(f"{agent}. Проверьте профиль и подключение перед удалением.\n{exc}") from exc
                pf.need(plan.changes and all(plan.states),"Проверьте подключение "+agent)
                files.extend(plan.files)
                self.agents.append(agent)
        pf.need(len({p for p,_,_ in files})==len(files),"Совпадают пути к настройкам помощников.")
        self.plan=pf.Plan("Public",target,self.sha,files,(),True)
        self.user_data=None

    def preview_data(self):
        self.user_data=data_files(self.root)
        return len(self.user_data)

    def remove(self,purge=False):
        target=self.exe
        pf.need(target==reg.destination() and reg.snapshot(target)==self.key and
                self.search==pf.stable.submit_check(target,pf.validate) and
                self.has_host==pf.stable.check(target,pf.validate) and
                all(pf.read(p)==b for p,b in self.markers),"Установка изменилась. Снова откройте удаление.")
        if purge:
            pf.need(self.user_data is not None and data_files(self.root)==self.user_data,
                    "Файлы изменились. Снова откройте удаление.")
        paths=[target]+([pf.stable.submit_path(target)] if self.search else [])+([self.host] if self.has_host else [])+(list(self.user_data) if purge else [])
        if self.link:
            pf.need(desktop_shortcut(target)==self.link and pf.read(self.link)==self.icon,
                    "Ярлык изменился. Повторите удаление.")
        # Fail before touching profiles while the application or its database is in use.
        expected={p:stamp(p) for p in paths}
        for path in paths:
            with path.open("r+b"):
                pass
        self.plan.apply()
        moved=[]
        staged=None
        try:
            staged=Path(tempfile.mkdtemp(prefix=".remove-",dir=target.parent))
            for i,path in enumerate(paths):
                pf.need(stamp(path)==expected[path],"Установка изменилась во время удаления.")
                dst=staged/str(i)
                os.rename(path,dst)
                moved.append((path,dst))
            if self.link:
                pf.replace(self.link,self.icon,None)
            reg.unregister(target,self.key)
            try:
                moved[0][1].unlink()
            except Exception:
                for p,dst in reversed(moved):
                    os.rename(dst,p)
                moved.clear()
                reg.register(target)
                raise
        except Exception:
            for p,dst in reversed(moved):
                os.rename(dst,p)
            if self.link and not os.path.lexists(self.link):
                pf.replace(self.link,None,self.icon)
            for path,before,after in reversed(self.plan.changes):
                pf.replace(path,after,before)
            if staged:
                with contextlib.suppress(OSError):staged.rmdir()
            raise
        for path,dst in moved[1:]:
            pf.validate(dst)
            dst.unlink()
        staged.rmdir()
        if purge:
            for folder in (self.root/"lab-backups",self.root/"data",self.root):
                pf.validate(folder/"check")
                with contextlib.suppress(OSError):folder.rmdir()
        with contextlib.suppress(OSError):target.parent.rmdir()

def dialog(removal):
    root=tk.Tk()
    root.title("Удаление Prompt Labs Public")
    root.configure(bg=BG)
    head=box(root,DARK)
    head.pack(fill="x")
    label(head,"PROMPT LABS     /     PUBLIC",10,MINT,True).pack(anchor="w",padx=28,pady=(20,5))
    label(head,"Удалить программу?",19,"white",True).pack(anchor="w",padx=28,pady=(0,19))
    body=box(root)
    body.pack(fill="both",expand=True,padx=20,pady=(18,10))
    def say(text,color=INK,bold=False):
        label(body,text,10,color,bold,wraplength=482).pack(anchor="w",padx=21,pady=(0,10))
    box(body,height=16).pack()
    say("Сохраните работу и закройте Prompt Labs и подключённых помощников.",INK,True)
    items="Программа и запись в параметрах Windows"
    if removal.has_host:items+=", обработчик хуков"
    if removal.link:items+=", ярлык"
    say(items+" будут удалены.",SUB)
    if removal.agents:
        say("Отключим "+" и ".join(removal.agents)+". Уберём только настройки Prompt Labs Public.",TEAL,True)
        say("  ·  ".join(p.name for p,_,_ in removal.plan.changes if p.parent!=removal.root),SUB)
    else:
        say("Автоматических подключений нет.",SUB)
    say("Файлы AGENTS.md и CLAUDE.md останутся без изменений. Если вы добавили MCP вручную, удалите его в настройках своего клиента.",SUB)
    keep=tk.BooleanVar(value=True)
    opt=tk.Checkbutton(body,text="Сохранить уроки, статистику и резервные копии",variable=keep,
        bg="white",activebackground="white",font=(FONT,10,"bold"),fg=TEAL,cursor="hand2")
    opt.pack(anchor="w",padx=16,pady=(4,4))
    note=label(body,"",10,SUB,wraplength=482)
    note.pack(anchor="w",padx=21,pady=(2,16))
    def update(*_):
        note.configure(text="При повторной установке вы сможете продолжить с прежней базой." if keep.get()
                       else "Будут удалены и уроки, и локальные копии. Восстановить их из приложения будет невозможно.",
                       fg=SUB if keep.get() else "#A12D24")
    keep.trace_add("write",update)
    update()
    bar=box(root,BG)
    bar.pack(fill="x",padx=21,pady=(6,19))
    def confirm():
        purge=not keep.get()
        try:
            if purge:
                count=removal.preview_data()
                if not messagebox.askyesno("Удалить также данные?",
                    f"Файлов для удаления вместе с программой — {count}.\n\n{removal.root}\n\nУдалить уроки, статистику и локальные резервные копии без возможности отмены?",
                    icon="warning",default="no",parent=root):return
            removal.remove(purge)
        except Exception as exc:
            messagebox.showerror("Удаление не завершено",
                "Закройте приложение и подключённые клиенты. Проверьте доступ к файлам и повторите попытку.\n\n"+str(exc),parent=root)
            return
        text="Prompt Labs Public удалена."
        if not purge and removal.root.is_dir():
            text+="\n\nВаши данные сохранены в папке\n"+str(removal.root)
        elif removal.exe.parent.is_dir():
            text+="\n\nОставшиеся файлы можно проверить в папке\n"+str(removal.exe.parent)
        messagebox.showinfo("Готово",text,parent=root)
        root.destroy()
    delete=button(bar,"Удалить программу",confirm)
    delete.configure(bg="#A12D24",fg="white",activebackground="#842620")
    delete.pack(side="right")
    cancel=button(bar,"Отмена",root.destroy)
    cancel.pack(side="right",padx=9)
    root.bind("<Escape>",lambda event:root.destroy())
    root.update_idletasks()
    root.geometry(f"{max(580,root.winfo_reqwidth())}x{root.winfo_reqheight()}")
    root.resizable(False,False)
    cancel.focus_set()
    root.mainloop()

def run(worker):
    target=reg.destination()
    source=Path(sys.executable)
    pf.validate(source)
    if not worker:
        launch(source)
        return
    pf.need(source!=target and source.name==target.name and
            pf.digest(source.read_bytes())==pf.digest(target.read_bytes()),"Запустите удаление через параметры Windows.")
    dialog(Removal(target))
