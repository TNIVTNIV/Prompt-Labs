"""Per-user Windows Installed Apps entry, scoped to this public installation."""
import os
from pathlib import Path
import winreg as reg
import profiles as pf

VERSION="15.0.0.1"
PRODUCT="Prompt Labs Public"
UNINSTALL=r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
USER=reg.HKEY_CURRENT_USER

def destination():
    path=Path(os.environ["LOCALAPPDATA"])/PRODUCT/"Prompt-Labs.exe"
    pf.validate(path)
    return path

def key_for(target):
    # A different installation root must never take ownership of an old entry.
    ident=pf.digest(str(target).casefold().encode("utf-8"))[:24]
    return UNINSTALL+"\\"+"PromptLabsPublic-"+ident

def values(target):
    pf.need(target==destination() and target.is_file(),"Проверьте папку установленной программы.")
    return dict(DisplayName=PRODUCT,DisplayVersion=VERSION,
                DisplayIcon='"'+str(target)+'",0',Publisher="Prompt Labs",
                InstallLocation=str(target.parent),UninstallString='"'+str(target)+'" uninstall',
                NoModify=1,NoRepair=1,EstimatedSize=(target.stat().st_size+1023)//1024)

def snapshot(target):
    try:
        handle=reg.OpenKey(USER,key_for(target))
    except FileNotFoundError:
        return None
    with handle:
        children,count,_=reg.QueryInfoKey(handle)
        pf.need(not children,"В записи Windows есть дополнительные разделы. Удаление остановлено.")
        raw={k:(v,t) for k,v,t in (reg.EnumValue(handle,i) for i in range(count))}
    for k,v in (("InstallLocation",str(target.parent)),("UninstallString",'"'+str(target)+'" uninstall'),("DisplayName",PRODUCT)):
        pf.need(raw.get(k)==(v,reg.REG_SZ),"Запись об установке изменена. Проверьте её перед продолжением.")
    return raw

def register(target):
    wanted=values(target)
    previous=snapshot(target)
    desired={k:(v,reg.REG_SZ if isinstance(v,str) else reg.REG_DWORD) for k,v in wanted.items()}
    if previous is not None and all(previous.get(k)==v for k,v in desired.items()):
        return
    key=key_for(target)
    with reg.CreateKeyEx(USER,key,0,reg.KEY_READ|reg.KEY_SET_VALUE) as h:
        pf.need((previous is not None and snapshot(target)==previous) or
                (previous is None and reg.QueryInfoKey(h)[:2]==(0,0)),"Запись установки изменилась.")
        changed=[]
        try:
            for name,(value,kind) in desired.items():
                reg.SetValueEx(h,name,0,kind,value)
                changed.append(name)
            current=snapshot(target)
            pf.need(all(current.get(k)==v for k,v in desired.items()),"Windows не сохранила запись об установке.")
        except Exception:
            for name in reversed(changed):
                if previous and name in previous:
                    val,kind=previous[name]
                    reg.SetValueEx(h,name,0,kind,val)
                else:
                    reg.DeleteValue(h,name)
            if previous is None and reg.QueryInfoKey(h)[:2]==(0,0):
                reg.DeleteKey(USER,key)
            raise

def unregister(target,before):
    pf.need(target==destination() and before and snapshot(target)==before,
            "Регистрация Windows изменилась. Снова откройте удаление.")
    reg.DeleteKey(USER,key_for(target))
