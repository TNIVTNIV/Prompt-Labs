"""Build from source without touching installed profiles or the published hook pin."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
MODEL_SHA = "d3eb8a6fe4e2134c4ab08cbbb50fd4ff88efc5a30344c3b4b6d5cc75b4ff496f"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(options, work):
    work = work.resolve()
    project = work / "public"
    project.mkdir()
    for folder in ("src", "tools"):
        dest = project / folder
        dest.mkdir()
        for source in (ROOT / folder).iterdir():
            if source.suffix in {".py", ".ps1"} and not source.is_symlink() and source.is_file():
                shutil.copyfile(source, dest / source.name)
    shutil.copyfile(ROOT / "LICENSE", project / "LICENSE")
    env = os.environ.copy()
    for key in ("TMP", "TEMP", "TMPDIR"):
        env[key] = str(work)
    for key in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "PROMPT_LAB_READ_ONLY", "PROMPT_LAB_CHILD"):
        env.pop(key, None)

    def invoke(*args):
        subprocess.run(args, cwd=project, check=True, env=env)

    def run(script, *args):
        invoke(sys.executable, "-I", "-B", "-X", "utf8", script, *args)

    data = options.model_dir.resolve() if options.model_dir else work / "weights"
    run("tools/download_model.py", data)
    model = work / "encoder.npz"
    run("src/embed.py", data, model)
    if digest(model) != MODEL_SHA:
        raise ValueError("Unexpected encoder.npz. Check Python and NumPy versions.")
    invoke("pwsh", "-NoProfile", "-NonInteractive", "-File", "tools/build_hook.ps1",
           "-Python", sys.executable)
    run("tools/package.py", model)
    (exe,) = (project / "builds").glob("*/Prompt-Labs.exe")
    run("tools/inspect_binary.py", exe)
    tests = ["test_settings", "test_proof"]
    if options.windows_tests:
        tests += ["test_windows", "test_uninstall_safety", "test_exe"]
    for test in tests:
        sandbox = work.parent / ("run-" + uuid.uuid4().hex)
        sandbox.mkdir()
        for key in ("TMP", "TEMP", "TMPDIR"):
            env[key] = str(sandbox)
        run(f"tools/{test}.py", exe)
    sha = digest(exe)
    dest = ROOT / "builds" / sha[:12]
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / exe.name
    if not target.exists():
        with exe.open("rb") as source, target.open("xb") as output:
            shutil.copyfileobj(source, output)
    if digest(target) != sha:
        raise ValueError("Checksum mismatch in output directory")
    print(f"\nBuilt {target}\nSHA-256 {sha}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, help="Cache the two pinned model files in this directory")
    parser.add_argument("--windows-tests", action="store_true", help="Run extra desktop tests with Codex in PATH")
    options = parser.parse_args()
    if sys.platform != "win32" or sys.version_info[:2] != (3, 13) or sys.maxsize < 2**32:
        parser.error("Use 64-bit CPython 3.13 on Windows x64")
    if not shutil.which("pwsh"):
        parser.error("PowerShell 7.2+ is required")
    if options.windows_tests and not shutil.which("codex.exe"):
        parser.error("Optional desktop checks require codex.exe in PATH")
    with tempfile.TemporaryDirectory(prefix="pl-build-") as temp:
        work = Path(temp) / "prompt-lab" / ("run-" + uuid.uuid4().hex)
        work.mkdir(parents=True)
        build(options, work)


if __name__ == "__main__":
    main()
