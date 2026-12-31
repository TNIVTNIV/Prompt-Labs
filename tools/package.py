from pathlib import Path
import tempfile,sys,subprocess,hashlib,base64,os,struct,zlib,ast,re
root=Path(__file__).resolve().parents[1]
src=root/"src"
work=Path(tempfile.gettempdir())
assert work.name.startswith("run-") and work.parent.name=="prompt-lab" and sys.platform=="win32"
payload=work/"payload"
payload.mkdir()
def embed(path,name,pin):
    blob=path.read_bytes()
    assert hashlib.sha256(blob).hexdigest()==pin
    (payload/name).write_bytes(b"BLOB=b'"+base64.b64encode(blob)+b"'\n")
embed(Path(sys.argv[1]),"model_payload.py","d3eb8a6fe4e2134c4ab08cbbb50fd4ff88efc5a30344c3b4b6d5cc75b4ff496f")
host=root/"runtime/Prompt-Labs-Hook-Public-v1.exe"
pin=ast.literal_eval((src/"host_pin.py").read_text().split("=")[1].strip())
embed(host,"host_payload.py",pin)
for f in src.glob("*.py"):
    ast.parse(f.read_bytes(),filename=f.name)
# Draw the three stacked diamonds of the desktop logo at each Windows icon size.
def chunk(tag,body):
    return struct.pack(">I",len(body))+tag+body+struct.pack(">I",zlib.crc32(tag+body))
def logo(d):
    def rgba(x,y):
        if max(abs(x-50),abs(y-50))>49 or max(0,abs(x-50)-32)**2+max(0,abs(y-50)-32)**2>17**2:return (0,0,0,0)
        for level,col in [(34,(183,245,222)),(50,(85,200,168)),(66,(12,137,123))]:
            distance=abs(x-50)+2.05*abs(y-level)
            if distance<34:return col+(255,)
            if distance<39:break
        return (18,38,58,255)
    rows=bytearray()
    for y in range(d):
        rows.append(0)
        for x in range(d):
            points=[rgba((x+(a+.5)/3)*100/d,(y+(b+.5)/3)*100/d) for a in range(3) for b in range(3)]
            count=sum(p[3]!=0 for p in points) or 1
            rows.extend([sum(p[i] for p in points)//(9 if i==3 else count) for i in range(4)])
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",d,d,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b"")
sizes=(16,24,32,48,64,128,256)
header=struct.pack("<HHH",0,1,len(sizes))
images=b""
for d in sizes:
    blob=logo(d)
    header+=struct.pack("<BBBBHHII",d%256,d%256,0,0,1,32,len(blob),6+16*len(sizes)+len(images))
    images+=blob
icon=work/"public.ico"
icon.write_bytes(header+images)
version=work/"version.txt"
version.write_text("""VSVersionInfo(ffi=FixedFileInfo(filevers=(15,0,0,1),prodvers=(15,0,0,1),mask=63,flags=0,OS=262148,fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo([StringTable('040904b0',[StringStruct('ProductName','Prompt Labs Public'),StringStruct('FileDescription','Prompt Labs Public Setup and Desktop'),StringStruct('FileVersion','15.0.0.1'),StringStruct('OriginalFilename','Prompt-Labs.exe'),StringStruct('ProductVersion','15.0.0.1')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])""",encoding="utf-8")
notices=work/"NOTICES.txt"
lib=Path(sys.base_prefix)
packages=Path(sys.prefix)/"Lib/site-packages"
parts=[(root/"LICENSE").read_text(encoding="utf-8"),"""Prompt Labs Public 15.0.0.1
Local model: sergeyzh/rubert-tiny-turbo (MIT), converted for CPU inference.
https://huggingface.co/sergeyzh/rubert-tiny-turbo/tree/93769a3baad2b037e5c2e4312fccf6bcfe082bf1
Copyright (c) the model authors and contributors.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

SQLite: https://sqlite.org/copyright.html"""]
for title,f in [("Python",lib/"LICENSE.txt"),("Tcl/Tk",lib/"tcl/tk8.6/license.terms"),
                ("NumPy",next(packages.glob("numpy-*.dist-info/LICENSE.txt"))),
                ("PyInstaller",next(packages.glob("pyinstaller-*.dist-info/licenses/COPYING.txt")))]:
    parts.extend([title,f.read_text(encoding="utf-8-sig",errors="strict")])
notices.write_text("\n\n".join(parts),encoding="utf-8")
command=[sys.executable,"-I","-B","-X","utf8","-m","PyInstaller","--onefile","--console","--hide-console","hide-early","--log-level","WARN","--noupx","--name","Prompt-Labs","--icon",str(icon),"--version-file",str(version),
         "--paths",str(payload),"--paths",str(src),"--add-data",str(notices)+":.",
         "--distpath",str(work/"dist"),"--workpath",str(work/"build"),"--specpath",str(work),str(src/"app.py")]
# Only build-time diagnostic path fields in the bundled NumPy configuration
# are cleared. Leave the installed library, extension modules and licenses alone.
env=dict(os.environ,PYINSTALLER_CONFIG_DIR=str(work/"cache"))
# Generate a one-file spec and replace the wheel's build directory metadata.
make=[sys.executable,"-I","-B","-X","utf8","-c","from PyInstaller.utils.cliutils.makespec import run; run()"]
opts=command[7:]
for flag in ("--distpath","--workpath"):
    i=opts.index(flag)
    del opts[i:i+2]
subprocess.run(make+opts,cwd=work,check=True,env=env)
spec=work/"Prompt-Labs.spec"
body=spec.read_text(encoding="utf-8")
assert "pyz = PYZ(a.pure)" in body
extra="""from PyInstaller.config import CONF
from pathlib import Path
import ast
cache=CONF["code_cache"][id(a.pure)]
config_name="numpy.__config__"
config=next(f for k,f,t in a.pure if k==config_name)
tree=ast.parse(Path(config).read_bytes())
for node in ast.walk(tree):
    if isinstance(node,ast.Constant) and isinstance(node.value,str) and node.value.replace(chr(92),"/").casefold().startswith("c:/users/"):
        node.value="(build environment)"
clean=compile(tree,"numpy/__config__.py","exec",dont_inherit=True)
if cache is None:
    cache={}
    CONF["code_cache"][id(a.pure)]=cache
cache[config_name]=clean
"""
spec.write_text(body.replace("pyz = PYZ(a.pure)",extra+"pyz = PYZ(a.pure)"),encoding="utf-8")
subprocess.run(command[:7]+["--log-level","WARN","--distpath",str(work/"dist"),"--workpath",str(work/"build"),str(spec)],cwd=work,check=True,env=env)
candidate=work/"dist/Prompt-Labs.exe"
digest=hashlib.sha256(candidate.read_bytes()).hexdigest()
dest=root/"builds"/digest[:12]
dest.mkdir(parents=True,exist_ok=True)
target=dest/candidate.name
if not target.exists():
    with target.open("xb") as f:f.write(candidate.read_bytes())
assert hashlib.sha256(target.read_bytes()).hexdigest()==digest
print("built",digest,flush=True)
