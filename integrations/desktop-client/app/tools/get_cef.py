"""Download the pinned CEF, check its size and SHA-256, unpack it. Usage: get_cef.py <empty folder>. Prints its root."""
import hashlib
import json
import pathlib
import subprocess
import sys
import urllib.request

lock = json.loads((pathlib.Path(__file__).parent.parent / "cef.lock.json").read_text("utf-8"))
target = pathlib.Path(sys.argv[1]).resolve()
target.mkdir(parents=True, exist_ok=True)
root = target / lock["folder"]
if not root.exists():
    archive = target / "cef.tar.xz"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(lock["url"], timeout=60) as answer, archive.open("wb") as out:
                while block := answer.read(1 << 20):
                    out.write(block)
            break
        except OSError as error:
            print("download failed:", type(error).__name__, file=sys.stderr)
            if attempt == 3:
                raise
    if archive.stat().st_size != lock["size"]:
        sys.exit("CEF: the size is not the pinned one")
    with archive.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != lock["sha256"]:
            sys.exit("CEF: the checksum is not the pinned one")
    subprocess.run(["C:/Windows/System32/tar.exe", "-xf", "cef.tar.xz"], cwd=target, check=True)
    archive.unlink()
print(root.as_posix())
