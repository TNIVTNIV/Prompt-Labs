"""Compare our Python modules to the pinned Windows release without executing that EXE."""
from pathlib import Path
import ast
import base64
import hashlib
import marshal
import sys
import tempfile

from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[1]
APP = "88e80e6dda6df01b75b6b71f43223fa1f4b60bd7504d1e986fca338e18a431da"
MODEL = "d3eb8a6fe4e2134c4ab08cbbb50fd4ff88efc5a30344c3b4b6d5cc75b4ff496f"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def compare(exe, paths):
    archive = CArchiveReader(str(exe))
    modules = archive.open_embedded_archive("PYZ.pyz")
    for path in paths:
        name = path.stem
        obj = modules.extract(name) if name in modules.toc else marshal.loads(archive.extract(name))
        local = compile(path.read_bytes(), obj.co_filename, "exec", dont_inherit=True, optimize=0)
        require(local == obj, f"Module mismatch: {path.name}")
    print(f"{exe.name}: {len(paths)} matching modules")
    return modules


def payload(modules, name, sha):
    code = modules.extract(name)
    data, = (v for v in code.co_consts if isinstance(v, bytes) and len(v) > 100000)
    raw = base64.b64decode(data, validate=True)
    require(hashlib.sha256(raw).hexdigest() == sha, f"Hash mismatch: {name}")
    return raw


def verify(exe):
    require(sys.version_info[:3] == (3, 13, 5), "Use CPython 3.13.5 for comparison")
    with tempfile.TemporaryDirectory() as tmp:
        # Only deserialize a private copy whose exact bytes match the public release.
        blob = exe.read_bytes()
        require(hashlib.sha256(blob).hexdigest() == APP, "Expected the original Public 15.0.0.1 installer")
        copy = Path(tmp) / "Prompt-Labs.exe"
        copy.write_bytes(blob)
        source = ROOT / "src"
        modules = compare(copy, sorted(source.glob("*.py")))
        pin = ast.literal_eval((source / "host_pin.py").read_text(encoding="utf-8").split("=", 1)[1].strip())
        helper = Path(tmp) / "Prompt-Labs-Hook-Public-v1.exe"
        helper.write_bytes(payload(modules, "host_payload", pin))
        compare(helper, [source / "hook.py", source / "hookhost.py"])
        payload(modules, "model_payload", MODEL)
        print("Installer, embedded hook and encoder hashes OK")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
