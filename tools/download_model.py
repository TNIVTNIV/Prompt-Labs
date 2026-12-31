"""Download two public data files. No authentication, transformers or remote Python code."""
from pathlib import Path
import hashlib
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from embed import MODEL, REV, TOKENIZER, WEIGHTS

FILES = {"tokenizer.json": (2413691, TOKENIZER), "model.safetensors": (116781184, WEIGHTS)}


def verify(path, size, digest):
    if path.is_symlink() or path.stat().st_size != size:
        raise ValueError(f"{path.name}: unexpected file or length")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"{path.name}: SHA-256 mismatch")


def download(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for name, (size, digest) in FILES.items():
        dest = folder / name
        if not dest.exists():
            url = f"https://huggingface.co/{MODEL}/resolve/{REV}/{name}?download=true"
            print(f"Downloading {name} ({size} bytes)", flush=True)
            data = bytearray()
            while len(data) < size:
                start = len(data)
                end = min(start + 8 * 1024**2, size) - 1
                request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
                for retry in range(3):
                    try:
                        with urllib.request.urlopen(request, timeout=60) as response:
                            chunk = response.read(size + 1)
                            expected = f"bytes {start}-{end}/{size}"
                            if not (start == 0 and len(chunk) == size) and (
                                response.headers.get("Content-Range") != expected
                                or len(chunk) != end - start + 1
                            ):
                                raise ValueError("Unexpected HTTP range")
                        break
                    except (OSError, ValueError):
                        if retry == 2:
                            raise
                        time.sleep(retry + 1)
                data.extend(chunk)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"{name}: download failed checksum")
            with dest.open("xb") as stream:
                stream.write(data)
        verify(dest, size, digest)
        print(f"Verified {name} {digest}", flush=True)


if __name__ == "__main__":
    download(Path(sys.argv[1]))
