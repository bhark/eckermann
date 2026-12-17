"""Download pinned model weights to the project data directory."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path("/data/eckermann/computer-use")
MODELS = json.loads(Path(__file__).with_name("models.json").read_text())


def digest(path, sha):
    if len(sha) == 40:
        return hashlib.sha1(
            f"blob {path.stat().st_size}\0".encode() + path.read_bytes()
        ).hexdigest()
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(name):
    model = MODELS[name]
    folder = ROOT / "models"
    if name.startswith("d1-") or name in ("controller", "verifier", "multilingual", "voices"):
        folder = folder / name
    folder.mkdir(exist_ok=True, parents=True)
    for filename, sha in model["files"].items():
        dest = folder / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists() and digest(dest, sha) == sha:
            continue
        part = dest.with_suffix(".part")
        url = f"https://huggingface.co/{model['repo']}/resolve/{model['rev']}/{filename}"
        print(filename, flush=True)
        subprocess.run(["curl", "-fsSL", "--retry", "4", "-C", "-", url, "-o", part], check=True)
        if digest(part, sha) != sha:
            part.unlink()
            raise ValueError(f"{filename} failed checksum verification")
        part.replace(dest)


if __name__ == "__main__":
    for key in sys.argv[1:] or MODELS:
        fetch(key)
