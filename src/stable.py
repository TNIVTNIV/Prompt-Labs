"""Independent event handler. Never follow a latest-executable pointer or trust a file found on disk."""
import base64
import hashlib
import os
from pathlib import Path
import re
import sys
import tempfile

from host_pin import PIN
NAME="Prompt-Labs-Hook-Public-v1.exe"

def path(exe):
    return exe.with_name(NAME)

def verify(file):
    if file.stat().st_nlink!=1 or hashlib.sha256(file.read_bytes()).hexdigest()!=PIN:
        raise ValueError("Не совпадает SHA-256 обработчика. Замена отключена.")

def check(exe,validate):
    f=path(exe)
    validate(f)
    if os.path.lexists(f):
        verify(f)
        return True
    return False

def ensure(exe,validate):
    if check(exe,validate):
        return
    if getattr(sys,"frozen",False):
        import host_payload
        body=base64.b64decode(host_payload.BLOB,validate=True)
    else:
        source=Path(__file__).resolve().parent.parent/NAME
        validate(source)
        verify(source)
        body=source.read_bytes()
    if hashlib.sha256(body).hexdigest()!=PIN:
        raise ValueError("Не совпадает SHA-256 встроенного обработчика.")
    target=path(exe)
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as t:
        temp=Path(t.name)
        try:
            t.write(body)
            t.flush()
            os.fsync(t.fileno())
        except Exception:
            t.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        verify(temp)
        validate(target)
        if os.name=="nt":
            os.rename(temp,target)
        else:
            os.link(temp,target)
    finally:
        temp.unlink(missing_ok=True)
    if not check(exe,validate):
        raise ValueError("Нет обработчика.")

def command(exe,codex,portable):
    name=path(exe).as_posix()
    if not re.fullmatch(r"[\w .:/()\-]+",name) or name.startswith("//"):
        raise ValueError("Нужен локальный путь без спецсимволов.")
    scope="local"
    if codex and os.name=="nt":
        # Hold a read-only handle against writes/replacement through launch.
        return ("$ErrorActionPreference='Stop';$f=[IO.File]::OpenRead('"+name+"');try{"
                "$h=[Security.Cryptography.SHA256]::Create();try{$s=[BitConverter]::ToString($h.ComputeHash($f)).Replace('-','')}finally{$h.Dispose()};if($s -ne '"+PIN+
                "'){throw 'LAB hook SHA256'};& '"+name+"' hook codex "+scope+" "+PIN+
                ";if($LASTEXITCODE -ne 0){throw 'LAB hook failed'}}finally{$f.Dispose()}")
    return '"'+name+'" hook '+("codex" if codex else "claude")+" "+scope+" "+PIN

# The search process is an immutable snapshot. Future releases can retain an explicitly reviewed hash.
SEARCH_PINS=frozenset()

def submit_path(exe):
    return exe.with_name(NAME.replace("-v1.exe","-Search-v1.exe"))

def submit_check(exe,validate):
    f=submit_path(exe)
    validate(f)
    if not os.path.lexists(f):return False
    pin=hashlib.sha256(f.read_bytes()).hexdigest()
    if pin not in SEARCH_PINS and pin!=hashlib.sha256(exe.read_bytes()).hexdigest():
        raise ValueError("Не совпадает SHA-256 обработчика поиска. Файл сохранён без изменений.")
    return pin

def ensure_submit(exe,validate):
    if submit_check(exe,validate):return
    f=submit_path(exe)
    with tempfile.NamedTemporaryFile(dir=f.parent,delete=False) as t:
        temp=Path(t.name)
    try:
        temp.write_bytes(exe.read_bytes())
        if hashlib.sha256(temp.read_bytes()).digest()!=hashlib.sha256(exe.read_bytes()).digest():
            raise ValueError("Сборка изменилась.")
        validate(f)
        if os.name=="nt":os.rename(temp,f)
        else:os.link(temp,f)
    finally:
        temp.unlink(missing_ok=True)
    if not submit_check(exe,validate):raise ValueError("Нет обработчика поиска.")

def submit_command(exe,codex,portable,validate):
    pin=submit_check(exe,validate) or hashlib.sha256(exe.read_bytes()).hexdigest()
    return command(exe,codex,portable).replace(" hook codex "," submit codex ").replace(" hook claude "," submit claude ").replace(PIN,pin).replace(path(exe).as_posix(),submit_path(exe).as_posix())
