"""Pinned public sources for the offline lab. Never load external code or execute a recorded action."""

import argparse
import hashlib
import os
import subprocess as sp
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from fetch import ROOT

WORK = ROOT / "workflows"
SOURCES = WORK / "sources"
# Dataset, revision, remote relative path, byte count and SHA-256. Keep individual
# corpora separate so their terms, exclusion lists and splits stay attributable.
VIDEO = "ServiceNow/VideoCUA", "6ecc530df848f916bf0d195c66823ef8363abb93"
AGENT = "xlangai/AgentNet", "d76ee50a63fad81cfdbe576416757d7c2091ed50"
DANISH = "danish-foundation-models/danish-dynaword", "01d4b48cec5dca1fb2bf9238b95284604b340b59"
SPEECH = "google/fleurs", "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
FILES = {
    "fleurs-train-da.tsv": (
        *SPEECH,
        "data/da_dk/train.tsv",
        1350983,
        "770ba4a3e6a528f6b783d3f17c9f504f1c4f85d3c391da70c36b7092474a24b1",
    ),
    "fleurs-train-en.tsv": (
        *SPEECH,
        "data/en_us/train.tsv",
        1414907,
        "3ccfc83672cc03a835143e325abb38b4163e3a21725bc1a7d1165bc309b95852",
    ),
    "fleurs-da.tsv": (
        *SPEECH,
        "data/da_dk/test.tsv",
        542644,
        "84f731c8393f1ea0bcabee26ba6a9a797ec331b8ab4144054a2722955df803b6",
    ),
    "fleurs-da.tar.gz": (
        *SPEECH,
        "data/da_dk/audio/test.tar.gz",
        520839098,
        "2b49ad7a59ea8066f5b719ecc9c3e111fe00a9260ce8f0a0e62c52b7fb6f8456",
    ),
    "fleurs-en.tsv": (
        *SPEECH,
        "data/en_us/test.tsv",
        367864,
        "74c046239374deeb60fa63f258f907388093a32bcaa3140965f70ef05c79f7ca",
    ),
    "fleurs-en.tar.gz": (
        *SPEECH,
        "data/en_us/audio/test.tar.gz",
        289851356,
        "d9c2e37b41aacd41bc283554a0a82b5476b36887049774ecb2819dcaaa55a356",
    ),
    "agentnet-license.txt": (
        *AGENT,
        "LICENSE.txt",
        1076,
        "a53fdf6cdedc93c99879b2881d8626d61b09e9a03841b3dc6ebe4e267f4fb2bf",
    ),
    "videocua-readme.md": (
        *VIDEO,
        "README.md",
        6248,
        "41b871f55b233cc8424ff55fa4294a66fd2f88fe1dbce9dea924fd651ae1b778",
    ),
    "dynaword-readme.md": (
        *DANISH,
        "README.md",
        52366,
        "3cf62cbabceebe9ac658d3d9e3dd7d21c93ed4f7998674b97deb96ca1617e824",
    ),
    "writer.zip": (
        *VIDEO,
        "raw_data/LibreOffice Writer.zip",
        205071660,
        "d21c1dde1170a9a5fa83d0fb309ab5baef39a34f60140541338cdd4c043ca409",
    ),
    "gedit.zip": (
        *VIDEO,
        "raw_data/Gedit.zip",
        130086902,
        "27253b7863d2c21dac455b13733825007dac2aa1045f569b02c0a47eff662fec",
    ),
    "onlyoffice.zip": (
        *VIDEO,
        "raw_data/OnlyOffice Document Editor.zip",
        237034412,
        "00904664856693a3cf569f580d7d2e342105737d081539b0d21d859f7ad502af",
    ),
    "ubuntu.jsonl": (
        *AGENT,
        "agentnet_ubuntu_5k.jsonl",
        282313437,
        "8e24c5a5a1ef5a5113755b33ed12164fc37ce8fbbd35d1c7dba81bf950d53d00",
    ),
    "win_mac.jsonl": (
        *AGENT,
        "agentnet_win_mac_18k.jsonl",
        1400605632,
        "5c0d782cbf55af02835c3d6d9120072b87c06d24c5a8354c2544bd8d3568e72c",
    ),
    "meetings.parquet": (
        *DANISH,
        "data/municipality_meetings/data.parquet",
        28752964,
        "d7ab340e4a42bf558ef2883a20c36fab559bacb7bbbaf6d876b2ed2df02a1e12",
    ),
    "speeches.parquet": (
        *DANISH,
        "data/danske-taler/data.parquet",
        16089529,
        "d007e606854f868febcf61a513302f7299ff35222fe9de487d17b9baaaedf248",
    ),
    "news.parquet": (
        *DANISH,
        "data/nordjyllandnews/data.parquet",
        71432563,
        "8a55787f77e8713ddc0a1d51255f06cc9959ffb1f929538142519b3d8c3509ec",
    ),
}


def verify(path: Path, size: int, sha: str):
    if path.stat().st_size != size:
        raise ValueError(f"Wrong length for {path.name}")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha:
            raise ValueError(f"Wrong digest for {path.name}")


def fetch(name):
    repo, revision, remote, size, sha = FILES[name]
    dest = SOURCES / name
    prior = {
        "fleurs-da.tar.gz": ROOT.parent / "live-dictation" / "fleurs-da-test.tar.gz",
        "fleurs-da.tsv": ROOT / "da-test.tsv",
    }.get(name)
    if prior and prior.exists() and not dest.exists():
        verify(prior, size, sha)
        dest.symlink_to(prior)
    if dest.exists():
        verify(dest, size, sha)
    else:
        tmp = dest.with_suffix(dest.suffix + ".part")
        if tmp.exists() and tmp.stat().st_size >= size:
            verify(tmp, size, sha)
        else:
            url = f"https://huggingface.co/datasets/{repo}/resolve/{revision}/{quote(remote)}"
            sp.run(
                [
                    "curl",
                    "-fsSL",
                    "--retry",
                    "4",
                    "--proto",
                    "=https",
                    "-C",
                    "-",
                    "--max-filesize",
                    str(size),
                    "-o",
                    tmp,
                    url,
                ],
                check=True,
            )
            verify(tmp, size, sha)
        tmp.replace(dest)
    print(name, size, sha, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", nargs="*", help="Local names to fetch, empty downloads all")
    a = p.parse_args()
    if any(n not in FILES for n in a.files):
        p.error(f"Choose from {list(FILES)}")
    os.umask(0o077)
    SOURCES.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(fetch, dict.fromkeys(a.files or FILES)))
