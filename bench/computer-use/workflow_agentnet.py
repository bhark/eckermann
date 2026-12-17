"""Read selected annotated screen/action pairs from pinned, split AgentNet archives."""

import argparse
import ast
import hashlib
import json
import os
import re
import struct
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from agent import validate
from workflow_sources import AGENT, FILES, SOURCES, WORK, verify
from workflow_video import (
    MEDIA,
    clean,
    eligible,
    finish,
    partition,
    safe_literal,
    save_image,
    summary,
)

# Only ingest a small, document-related subset. The instruction filter belongs
# in the offline importer and never runs on user requests.
DOC = re.compile(
    r"\b(lib(re)?office writer|writer document|word document|microsoft word|ms word|word processor|textedit|notepad|gedit|onlyoffice document|pages document|paragraph|line spacing|heading style)\b",
    re.I,
)
RISK = re.compile(
    r"\b(open a (web|browser)|terminal|server|sensitive|email|address|inbox|email|phone|executable|publish|send|personal|customer|invoice|login|install|bank|contact|patient|confidential|username|credit|chat|message|cv|resume|passport|photo)\b",
    re.I,
)
MAX_BYTES = 16 * 1024 * 1024


def convert(code):
    """Treat the annotation as untrusted text. Accept one literal call only."""
    if not isinstance(code, str) or len(code) > 384:
        return
    try:
        call = ast.parse(code.strip(), mode="eval").body
        if not (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id == "pyautogui"
        ):
            return
        if not all(
            isinstance(arg, ast.Constant) for arg in [*call.args, *(k.value for k in call.keywords)]
        ):
            return
        args = [a.value for a in call.args]
        kwargs = {a.arg: a.value.value for a in call.keywords}
        if len(kwargs) != len(call.keywords):
            return
        method = call.func.attr
        if method in ("click", "rightClick", "doubleClick"):
            if not args and set(kwargs) == {"x", "y"}:
                args = [kwargs["x"], kwargs["y"]]
            elif kwargs:
                return
            if len(args) != 2 or not all(type(a) in (int, float) and 0 <= a <= 1 for a in args):
                return
            a = dict(
                op=dict(click="click", rightClick="right", doubleClick="double")[method],
                x=round(args[0] * 1000),
                y=round(args[1] * 1000),
            )
        elif method in ("hotkey", "press") and not kwargs and 1 <= len(args) <= 3:
            if method == "press" and len(args) != 1:
                return
            a = validate(dict(op="key", key="+".join(args).lower()))
        elif method == "write" and not kwargs and len(args) == 1 and safe_literal(args[0]):
            a = dict(op="type", text=args[0])
        else:
            return
        if eligible(a):
            return a
    except (ValueError, SyntaxError, TypeError):
        return


def read_range(path, offset, n):
    if (
        not re.fullmatch(r"(ubuntu|win_mac)_images/images\.z(\d{2}|ip)", path)
        or not 0 < n <= 50 * 1024 * 1024
    ):
        raise ValueError("invalid archive location")
    req = Request(
        f"https://huggingface.co/datasets/{AGENT[0]}/resolve/{AGENT[1]}/{path}",
        headers={"Range": f"bytes={offset}-{offset + n - 1}"},
    )
    for i in range(5):
        try:
            with urlopen(req, timeout=45) as f:
                if f.status != 206 or not f.getheader("Content-Range", "").startswith(
                    f"bytes {offset}-{offset + n - 1}/"
                ):
                    raise ValueError("server did not honor byte range")
                data = f.read(n + 1)
                if len(data) != n:
                    raise OSError("truncated range")
                return data
        except (URLError, TimeoutError, OSError) as exc:
            if i == 4 or (isinstance(exc, HTTPError) and exc.code < 500 and exc.code != 429):
                raise
            time.sleep(2**i + (40 if isinstance(exc, HTTPError) and exc.code == 429 else 0))


def directory(group):
    # The central directory in each pinned release fits on the last disk.
    cache = WORK / (group + ".central")
    size, start, length, disk = {
        "ubuntu": (3727419649, 3718164065, 9255486, 13),
        "win_mac": (855815467, 816575299, 39240070, 23),
    }[group]
    if not cache.exists():
        assert size - start == length + 98
        data = read_range(group + "_images/images.zip", start, length)
        tmp = cache.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(cache)
    data = cache.read_bytes()
    if len(data) != length:
        raise ValueError("truncated index")
    pos = 0
    while pos < length:
        fields = struct.unpack_from("<4s6H3L5H2L", data, pos)
        if fields[0] != b"PK\x01\x02":
            raise ValueError("corrupt central directory")
        method = fields[4]
        crc, n, size, fn, extra, comment, part = fields[7:14]
        offset = fields[-1]
        name = data[pos + 46 : pos + 46 + fn].split(b"/")[-1].decode("utf8")
        cursor = pos + 46 + fn
        end = cursor + extra
        while cursor + 4 <= end:
            tag, length2 = struct.unpack_from("<HH", data, cursor)
            if tag == 1 and offset == 0xFFFFFFFF:
                offset = struct.unpack_from("<Q", data, cursor + 4)[0]
            cursor += 4 + length2
        pos = end + comment
        if method not in (0, 8) or n > MAX_BYTES or size > MAX_BYTES or part > disk:
            continue
        fname = "images.zip" if part == disk else f"images.z{part + 1:02}"
        if offset + n + 4096 > (size_on_disk(group) if part == disk else 5368709120):
            continue
        yield name, (group + "_images/" + fname, offset, method, n, size, crc)


def size_on_disk(group):
    return {"ubuntu": 3727419649, "win_mac": 855815467}[group]


def image(entry, name):
    path, offset, method, n, size, crc = entry
    raw = read_range(path, offset, n + 4096)
    if raw[:4] != b"PK\x03\x04":
        raise ValueError("bad local ZIP header")
    fn, extra = struct.unpack_from("<HH", raw, 26)
    if raw[30 : 30 + fn].split(b"/")[-1] != name.encode() or fn + extra + 30 > 4096:
        raise ValueError("unexpected filename")
    start = 30 + fn + extra
    payload = raw[start : start + n]
    if method == 8:
        d = zlib.decompressobj(-15)
        payload = d.decompress(payload, MAX_BYTES + 1)
        if not d.eof:
            raise ValueError("unexpected compressed data")
    if len(payload) != size or zlib.crc32(payload) != crc:
        raise ValueError("bad screenshot length or checksum")
    return payload


def candidates(group):
    path = SOURCES / (group + ".jsonl")
    verify(path, *FILES[path.name][-2:])
    with path.open() as f:
        for line in f:
            j = json.loads(line)
            t = (j.get("instruction") or "").strip()
            if not (
                str(j.get("task_completed")).lower() == "true"
                and int(j.get("alignment_score") or 0) >= 8
                and int(j.get("efficiency_score") or 0) >= 6
                and clean(t)
                and DOC.search(t)
                and not RISK.search(t)
            ):
                continue
            uid = hashlib.sha256(j["task_id"].encode()).hexdigest()[:20]
            steps = []
            for i, step in enumerate(j["traj"]):
                v = step["value"]
                a = convert(v.get("code"))
                if not a:
                    continue
                if a["op"] == "type" and a["text"].lower() not in t.lower():
                    continue
                if i + 1 < len(j["traj"]):
                    nxt = j["traj"][i + 1]["value"]
                    if (
                        nxt.get("last_step_correct") is False
                        or nxt.get("last_step_redundant") is True
                    ):
                        continue
                name = step["image"].split("/")[-1]
                if re.fullmatch(r"[a-zA-Z0-9_-]+\.(?:png|jpeg|jpg)", name):
                    steps.append(dict(index=len(steps), name=name, source_step=i, action=a))
                else:
                    break
            if steps:
                yield dict(
                    source="AgentNet",
                    app=group,
                    id=uid,
                    instruction=t,
                    partition=partition(t),
                    steps=steps,
                )


def collect(group, limit, workers, per_task):
    data = sorted(candidates(group), key=lambda d: d["id"])
    print(group, "candidates", len(data), sum(len(d["steps"]) for d in data), flush=True)
    index = dict(directory(group))
    print("index", len(index), flush=True)
    chosen = []
    for row in data:
        steps = row["steps"][:per_task]
        if all(step["name"] in index for step in steps):
            chosen.append(dict(row, steps=steps))
    print("matched", len(chosen), flush=True)

    def load(row):
        folder = MEDIA / group / row["id"]
        folder.mkdir(parents=True, exist_ok=True)
        for step in row["steps"]:
            if not (folder / f"{step['index']}.jpg").exists():
                name = step["name"]
                raw = image(index[name], name)
                save_image(folder, step["index"], raw)
        finish(folder, row)
        return len(row["steps"])

    with ThreadPoolExecutor(workers) as pool:
        total = 0
        for i, k in enumerate(pool.map(load, chosen[:limit])):
            total += k
            if i % 10 == 0:
                print(i, total, flush=True)
        print(group, total, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tasks", type=int, default=128, help="Cap per archive")
    p.add_argument("--per-task", type=int, default=5)
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args()
    os.umask(0o077)
    for group in ("ubuntu", "win_mac"):
        collect(group, args.tasks, args.workers, args.per_task)
    summary()
