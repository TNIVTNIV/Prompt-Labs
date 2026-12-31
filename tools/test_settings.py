from pathlib import Path
import tempfile,sys,os,json,shutil,tomllib
work=Path(tempfile.gettempdir())
assert work.name.startswith("run-") and work.parent.name=="prompt-lab"
src=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(src/"src"))
import profiles as pf
folder=work/"Рабочая папка (app)"
folder.mkdir()
exe=folder/"Prompt-Labs.exe"
exe.write_bytes(b"test")
shutil.copy(src/"runtime"/pf.stable.NAME,folder/pf.stable.NAME)
def profile(agent,conf,hooks):
    home=Path(tempfile.mkdtemp(dir=work))
    a,b=pf.locations(home)[agent]
    for f,raw in ((a,conf),(b,hooks)):
        f.parent.mkdir(parents=True,exist_ok=True)
        if raw is not None:f.write_bytes(raw)
    for f in (home/".codex/AGENTS.md",home/".codex/AGENTS.override.md",home/".claude/CLAUDE.md"):
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(b"\xff\xfe\x00POLICY\xff\r\n## Prompt Labs\n")
    return home
def snap(home):
    return {f.relative_to(home):(f.read_bytes(),f.stat().st_mtime_ns) for f in home.rglob("*") if f.is_file()}
def expected_failure(fn):
    try:fn()
    except Exception as e:
        assert isinstance(e,(ValueError,TypeError,RuntimeError,PermissionError,UnicodeError)),repr(e)
        return
    raise AssertionError("expected conflict")
def run(agent,conf,hooks):
    home=profile(agent,conf,hooks)
    orig=snap(home)
    md={k:v for k,v in orig.items() if k.suffix==".md"}
    def plan(off=False):return pf.plan(agent,exe,off,home)
    assert not plan(True).changes
    preview=plan()
    assert snap(home)==orig
    preview.apply()
    assert not plan().changes
    assert {k:v for k,v in snap(home).items() if k.suffix==".md"}==md
    plan(True).apply()
    assert {k:v[0] for k,v in orig.items()}=={k:v[0] for k,v in snap(home).items()},(orig,snap(home))
    assert {k:v for k,v in snap(home).items() if k.suffix==".md"}==md
settings=b'\xef\xbb\xbf{\r\n "hooks": {"Stop": [{"hooks":[{"type":"command","command":"keep"}]}], "Other": [], "Interrupt": []}, "keep": 1.235006789123456789, "a": {"b":[]}\r\n}\r\n'
codex=b'# user\r\nmodel = "configured"\r\n[mcp_servers.test]\r\ncommand = "example"'
claude=b' { "before":12, "mcpServers": {"existing":{"command":"abc"}}, "hello": true }\n'
for agent,base in [(pf.CODEX,codex),(pf.CLAUDE,claude)]:
    for c in [None,base,(b"\xef\xbb\xbf# text\n" if agent==pf.CODEX else b'{"mcpServers": { }}'),b"" if agent==pf.CODEX else b'{}']:
        for h in [None,b'{}',b'{ "hooks" : {   } }',settings]:
            run(agent,c,h)
    for c,h in [(base,b'{'),(base,b'{"a":1,"a":2}'),(base,b'{"hooks":{"PreToolUse":[{"hooks":[{"command":"Prompt-Labs.exe"}]}]}}'),(b'[mcp_servers.prompt_lab]\ncommand="other"' if agent==pf.CODEX else b'{"mcpServers":{"prompt_lab":{"command":"other"}}}',None)]:
        home=profile(agent,c,h)
        b=snap(home)
        expected_failure(lambda:pf.plan(agent,exe,False,home))
        assert snap(home)==b
    home=profile(agent,base,settings)
    a,b=pf.locations(home)[agent]
    p=pf.plan(agent,exe,False,home)
    b.write_bytes(settings+b" ")
    expected_failure(p.apply)
    assert a.read_bytes()==base and b.read_bytes()==settings+b" "
    replace=pf.replace
    def fail(path,before,after):
        if path==b:raise PermissionError("test")
        return replace(path,before,after)
    pf.replace=fail
    expected_failure(pf.plan(agent,exe,False,home).apply)
    pf.replace=replace
    assert a.read_bytes()==base and b.read_bytes()==settings+b" "
    pf.plan(agent,exe,False,home).apply()
    if agent==pf.CODEX:
        with a.open("ab") as out:out.write(b"\r\n[other]\r\nkey=42\r\n")
    doc=pf.parse_json(b.read_bytes())
    doc["new"]="new addition"
    b.write_text(json.dumps(doc))
    pf.plan(agent,exe,True,home).apply()
    assert pf.parse_json(b.read_bytes())["new"]=="new addition"
    assert a.read_bytes()==(base+b"\r\n[other]\r\nkey=42\r\n" if agent==pf.CODEX else base)
    print(agent,"16 profile round trips + conflicts, preview, race, rollback, later edits OK")
print("OK")
