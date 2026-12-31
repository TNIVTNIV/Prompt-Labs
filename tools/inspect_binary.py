from pathlib import Path
import re,sys,io,marshal,base64,zipfile,types,hashlib,collections,os,tempfile
from PyInstaller.archive.readers import CArchiveReader
project=Path(__file__).resolve().parents[1]
app=Path(sys.argv[1]).resolve()
work=Path(tempfile.gettempdir())
assert work.name.startswith("run-") and work.parent.name=="prompt-lab"
result=collections.Counter()
bad=set()
patterns=[s for s in (str(Path.home()),str(project.parent),str(Path(sys.base_prefix)),str(work),r"C:\Users\\", "C:/Users/", "Users/"+Path.home().name, project.parent.name,"github.json",*sys.argv[2:],"BEGIN OPENSSH PRIVATE KEY","BEGIN RSA PRIVATE KEY","BEGIN PRIVATE KEY") if len(s)>3]
patterns=[s.rstrip("\\") if s.startswith("C:\\Users") else s for s in patterns]
pattern=re.compile(b"|".join(re.escape(s.encode(enc)) for s in patterns for enc in ("utf8","utf-16-le"))+rb"|(?:ghp_|github_pat_|sk-proj-)[a-zA-Z0-9_\-]{25,}",re.I)
def check(name,blob):
    result["items"]+=1
    if len(blob)>100000:
        lower=blob.lower()
        markers=[s.encode(enc).lower() for s in patterns for enc in ("utf8","utf-16-le")]
        if not any(k in lower for k in markers+[b"ghp_",b"github_pat_",b"sk-proj-"]):return
    for hit in pattern.finditer(blob):
        word=hit[0].replace(b"\0",b"").decode("utf-8","replace")
        bad.add((name, word[:10] if len(word)<20 else "long marker"))
def code(name,c):
    todo=[c]
    while todo:
        code=todo.pop()
        if not isinstance(code,types.CodeType):continue
        check(name,code.co_filename.encode())
        if re.match(r"[A-Za-z]:[\\/]",code.co_filename):bad.add((name,"absolute source"))
        todo.extend(x for x in code.co_consts if isinstance(x,types.CodeType))
def scan(binary):
    ar=CArchiveReader(str(binary))
    check(binary.name,binary.read_bytes())
    print(binary.name,len(ar.toc),"archive members")
    for n,entry in ar.toc.items():
        check("member",n.encode())
        if re.search(r"(?i)(?:^|[\\/])(?:lessons|agents|claude|github|hooks|config)\.(?:toml|json|md|sqlite)$|\.(?:db|sqlite|pem|log|bak)$",n):bad.add((n,"data file"))
        if entry[-1]=="z":
            pyz=ar.open_embedded_archive(n)
            print("  Python modules",len(pyz.toc))
            for key in pyz.toc:
                if key in ("test","search_checks","quality","regression","test_agents","assets"):bad.add((key,"test"))
                module=pyz.extract(key)
                if module is None:continue
                if key in ("host_payload","model_payload"):
                    encoded=next(x for x in module.co_consts if isinstance(x,bytes) and len(x)>100000)
                    packed=base64.b64decode(encoded,validate=True)
                    if key=="host_payload":
                        host=project/"runtime/Prompt-Labs-Hook-Public-v1.exe"
                        assert host.read_bytes()==packed
                        result["hook"]+=1
                        scan(host)
                    else:
                        assert hashlib.sha256(packed).hexdigest()=="d3eb8a6fe4e2134c4ab08cbbb50fd4ff88efc5a30344c3b4b6d5cc75b4ff496f"
                        result["model"]+=1
                        with zipfile.ZipFile(io.BytesIO(packed)) as z:
                            print("  pinned model",len(z.namelist()),"arrays")
                            assert all(s.endswith(".npy") for s in z.namelist())
                            for s in z.namelist():
                                if "vocab" in s or "tok" in s:check(s,z.read(s))
                    code(key,module)
                else:
                    check(key,marshal.dumps(module))
                    code(key,module)
            continue
        data=ar.extract(n)
        if n=="base_library.zip":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for f in z.namelist():
                    b=z.read(f)
                    check(f,b)
                    if f.endswith(".pyc"):code(f,marshal.loads(b[16:]))
        else:
            if entry[-1]=="s":code(n,marshal.loads(data))
            check(n,data)
scan(app)
print("totals",result,"detections",len(bad),sorted(bad)[:20])
assert result["model"]==result["hook"]==1 and not bad
