"""Runs only inside the disposable X server. No inference or host access."""

import base64
import io
import json
import os
import subprocess as sp
import sys
import time
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from PIL import Image
from Xlib import X, display


def run(*args, data=None):
    return sp.check_output(args, input=data, timeout=3).decode().strip()


def launch(*args):
    return sp.Popen(args, stdin=sp.DEVNULL, stdout=sys.stderr)


def key(combo):
    run("xdotool", "key", "--delay", "18", combo)


def clipboard(text, delay=0.04):
    # The X selection owner must outlive the requesting process.
    p = sp.Popen(
        ["xclip", "-selection", "clipboard", "-quiet"],
        stdin=sp.PIPE,
        stdout=sp.DEVNULL,
        stderr=sp.DEVNULL,
    )
    p.stdin.write(text.encode())
    p.stdin.close()
    time.sleep(delay)


def paste(text):
    clipboard(text)
    key("ctrl+v")
    time.sleep(0.07)


def act(a):
    op = a["op"]
    if "x" in a:
        run("xdotool", "mousemove", str(a["x"]), str(a["y"]))
    if op == "pointer":
        for k, button in (("left", "1"), ("right", "3")):
            if k in a:
                run("xdotool", "mousedown" if a[k] else "mouseup", button)
        if a["scroll"]:
            run(
                "xdotool",
                "click",
                "--delay",
                "10",
                "--repeat",
                str(abs(a["scroll"])),
                "4" if a["scroll"] > 0 else "5",
            )
        return
    if op in ("click", "right", "double"):
        run(
            "xdotool",
            "click",
            "--repeat",
            "2" if op == "double" else "1",
            "3" if op == "right" else "1",
        )
    elif op == "drag":
        run("xdotool", "mousedown", "1")
        try:
            for i in range(1, 13):
                run(
                    "xdotool",
                    "mousemove",
                    *(str(round(a[k] + (a[k + "2"] - a[k]) * i / 12)) for k in ("x", "y")),
                )
                time.sleep(0.012)
        finally:
            run("xdotool", "mouseup", "1")
    elif op == "scroll":
        run(
            "xdotool",
            "click",
            "--repeat",
            str(abs(a["amount"])),
            "--delay",
            "30",
            "5" if a["amount"] > 0 else "4",
        )
    elif op == "key":
        key(a["key"])
    elif op == "type":
        paste(a["text"])
    elif op == "wait":
        time.sleep(0.4)
    elif op != "move":
        raise ValueError(op)


def frame(width):
    raw = root.get_image(0, 0, 1920, 1080, X.ZPixmap, 0xFFFFFFFF)
    im = Image.frombytes("RGB", (1920, 1080), raw.data, "raw", "BGRX")
    if width != 1920:
        im = im.resize((width, width * 9 // 16), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    pt = root.query_pointer()
    return dict(image=base64.b64encode(buf.getvalue()).decode(), cursor=[pt.root_x, pt.root_y])


PAGE = """<!doctype html><meta charset="utf-8"><title>Notebook</title>
<style>body{font:26px sans-serif;margin:80px}input,button,select{font:inherit;margin:18px}</style>
<h1>Notebook</h1><label>Name<input id="namefield"></label>
<label><input id="news" type="checkbox">Weekly news</label>
<select id="city"><option>Odense<option>Aarhus<option>Oslo</select>
<button onclick="saved=true;this.innerText='Saved'">Save</button>
<p><a href="#notes">Go to notes</a></p><div style="height:1300px"></div>
<h2 id="notes">Notes</h2><button onclick="read=true;this.innerText='Done'">Mark as read</button>
<script>
let saved=false,read=false;
function report(){document.title='Notebook '+JSON.stringify([namefield.value,news.checked,
city.value,saved,read])+' END'}
onkeydown=e=>{if(e.key==="F8")report()}
</script>"""


def start(spec):
    app = spec["app"]
    if app == "writer":
        from odf.opendocument import OpenDocumentText
        from odf.text import P

        doc = OpenDocumentText()
        for line in spec["doc"].split("\n"):
            doc.text.addElement(P(text=line))
        doc.save("letter.odt")
        launch(
            "libreoffice",
            "-env:UserInstallation=file:///home/lab/lo",
            "--norestore",
            "--nofirststartwizard",
            "--writer",
            "letter.odt",
        )
        title = "letter.odt"
    elif app == "web":
        Path("notebook.html").write_text(PAGE)
        Path("profile").mkdir()
        Path("profile/user.js").write_text(
            'user_pref("browser.shell.checkDefaultBrowser",false);'
            'user_pref("browser.aboutwelcome.enabled",false);user_pref("browser.startup.homepage_override.mstone","ignore");'
            'user_pref("datareporting.policy.dataSubmissionPolicyBypassNotification",true);'
        )
        launch(
            "firefox",
            "--no-remote",
            "--profile",
            str(Path("profile").absolute()),
            Path("notebook.html").absolute().as_uri(),
        )
        title = "Notebook"
    elif app == "files":
        Path("Projects").mkdir()
        for f in ["Draft.txt", "Notes.txt", "Report.txt"]:
            Path("Projects", f).write_text(f)
        launch("pcmanfm", str(Path("Projects").absolute()))
        title = "Projects"
    else:
        if spec.get("collect_words"):
            # Keep successive demonstration clicks out of GTK's triple-click interval.
            settings = Path(".config/gtk-3.0/settings.ini")
            settings.parent.mkdir(exist_ok=True, parents=True)
            settings.write_text("[Settings]\ngtk-double-click-time=100\n")
        Path("letter.txt").write_text(spec["doc"])
        if app == "geany":
            launch("geany", "-i", "-s", "letter.txt")
        else:
            launch("mousepad", "--disable-server", "letter.txt")
        title = "letter.txt"
    for _ in range(150):
        try:
            win = run("xdotool", "search", "--onlyvisible", "--name", title).splitlines()[-1]
            w, h, x, y = map(str, spec.get("geometry", (1750, 950, 70, 45)))
            run(
                "xdotool",
                "windowactivate",
                win,
                "windowsize",
                win,
                w,
                h,
                "windowmove",
                win,
                x,
                y,
            )
            time.sleep(0.35)
            if app == "writer":
                time.sleep(0.45)
                if "Welcome" in run("xdotool", "getactivewindow", "getwindowname"):
                    key("Escape")
                    time.sleep(0.25)
            if app in ("writer", "pad", "geany"):
                for _ in range(spec.get("zoom", 0)):
                    key("ctrl+plus")
                key("ctrl+End")
                if spec.get("prior"):
                    paste(spec["prior"])
                if spec.get("recent"):
                    paste(spec["recent"])
                for combo in spec.get("setup", []):
                    key(combo)
                    time.sleep(0.35 if combo == "ctrl+o" else 0.08)
            return
        except sp.CalledProcessError:
            time.sleep(0.1)
    raise RuntimeError(f"{app} did not open")


def odt(path):
    # Only examine persisted document state after the run.
    with ZipFile(path) as f:
        tree = ET.fromstring(f.read("content.xml"))
    for el in tree.iter():
        el.tag = el.tag.split("}")[-1]
        el.attrib = {k.split("}")[-1]: v for k, v in el.attrib.items()}
    blocks = []
    for el in tree.find(".//body/text"):
        if el.tag in ("h", "p"):
            blocks.append(["".join(el.itertext()), int(el.get("outline-level", "0"))])
        if el.tag == "table":
            rows = el.findall(".//table-row")
            blocks.append(
                [
                    "table",
                    len(rows),
                    sum(
                        int(c.get("number-columns-repeated", "1"))
                        for c in rows[0].findall("table-cell")
                    ),
                ]
            )
    return blocks


def demonstrate(item):
    # This fixture has a genuine edit history before the dictation paste.
    def hit(combo):
        run("xdotool", "key", "--delay", "5", combo)
        time.sleep(0.021)

    def read():
        hit("ctrl+a")
        hit("ctrl+c")
        return sp.check_output(["xclip", "-selection", "clipboard", "-o"], timeout=2).decode()

    hit("ctrl+a")
    paste(item["doc"])
    if item["recent"]:
        paste(item["recent"])
    for combo in item.get("setup", []):
        hit(combo)
        time.sleep(0.35 if combo == "ctrl+o" else 0.06)
    images = []
    for action in item["actions"]:
        images.append(frame(960)["image"])
        if action["op"] == "key":
            hit(action["key"])
            if action["key"] == "Escape":
                time.sleep(0.16)
        else:
            act(action)
    images.append(frame(960)["image"])
    if item.get("check_selection"):
        clipboard("__empty_selection__")
        hit("ctrl+c")
        selection = run("xclip", "-selection", "clipboard", "-o")
        return dict(actual=read(), selection=selection, frames=images)
    actual = read()
    hit("ctrl+End")
    hit("BackSpace")
    images.append(frame(960)["image"])
    return dict(
        actual=actual, spoiled=read(), frames=images, negative=dict(op="key", key="BackSpace")
    )


def copy_selection():
    # Keep whitespace and distinguish a failed copy from clipboard contents.
    probe = os.urandom(16).hex()
    clipboard(probe)
    key("ctrl+c")
    time.sleep(0.07)
    value = sp.check_output(["xclip", "-selection", "clipboard", "-o"], timeout=3).decode()
    return None if value == probe else value


def verify_text(saved):
    """A menu or dialog can swallow Save. Check the actual buffer after the run."""
    key("ctrl+a")
    live = copy_selection()
    if live is None and saved in ("", "\n"):
        # A truly empty document has no selection to copy. Prove that the
        # editor is focused by appending an unsaved marker in this spent guest.
        marker = os.urandom(16).hex()
        key("ctrl+End")
        paste(marker)
        key("ctrl+a")
        if copy_selection() == marker:
            return ""
    if live is None or saved not in (live, live + "\n"):
        raise ValueError("could not confirm saved text against the live editor")
    return live


def observe(app):
    if app == "web":
        key("F8")
        time.sleep(0.12)
    title = run("xdotool", "getactivewindow", "getwindowname")
    if app == "web":
        return json.loads(title.split("Notebook ", 1)[1].split(" END")[0])
    if app == "files":
        return {
            str(p.relative_to("Projects")): None if p.is_dir() else p.read_text()
            for p in Path("Projects").rglob("*")
        }
    if app == "writer":
        if "letter.odt" not in title:
            raise ValueError(title)
        key("ctrl+s")
        time.sleep(0.5)
        blocks = odt("letter.odt")
        if all(len(block) == 2 for block in blocks):
            verify_text("\n".join(block[0] for block in blocks))
        return blocks
    if "letter.txt" not in title:
        raise ValueError(title)
    selection = copy_selection()
    key("ctrl+s")
    time.sleep(0.15)
    return dict(
        doc=verify_text(Path("letter.txt").read_text()),
        selection=selection if selection is not None else "__empty_selection__",
    )


def example_trace(req):
    """Collection only. Reset the editor, do physical inputs and grade the whole result."""

    def hit(combo):
        run("xdotool", "key", "--delay", "5", combo)
        time.sleep(0.015)

    def put(text):
        clipboard(text, 0.016)
        hit("ctrl+v")

    def get():
        clipboard("__empty_selection__", 0.015)
        hit("ctrl+c")
        return sp.check_output(["xclip", "-selection", "clipboard", "-o"], timeout=2).decode()

    hit("ctrl+a")
    put(req["doc"])
    if req.get("recent"):
        put(req["recent"])
    hit("ctrl+End")
    for combo in req.get("setup", []):
        hit(combo)
    if req.get("capture"):
        time.sleep(0.045)
        return frame(1920)
    for pos, actn in enumerate(req["actions"]):
        op = actn["op"]
        if op == "double":
            if pos:
                time.sleep(0.14)
            run(
                "xdotool",
                "mousemove",
                str(actn["x"]),
                str(actn["y"]),
                "click",
                "--repeat",
                "2",
                "--delay",
                "20",
                "1",
            )
            time.sleep(0.02)
        elif op == "key":
            hit(actn["key"])
        elif op == "type":
            put(actn["text"])
        elif op == "drag":
            run("xdotool", "mousemove", str(actn["x"]), str(actn["y"]), "mousedown", "1")
            try:
                for step in (0.25, 0.65, 1):
                    xx = round(actn["x"] + (actn["x2"] - actn["x"]) * step)
                    run("xdotool", "mousemove", str(xx), str(actn["y2"]))
                    time.sleep(0.013)
            finally:
                run("xdotool", "mouseup", "1")
            time.sleep(0.02)
        else:
            raise ValueError(op)
    selection = get()
    hit("ctrl+a")
    return dict(selection=selection, doc=get())


def proof(request):
    """Verify a demonstrated double click and an optional literal insertion."""

    def hit(combo):
        run("xdotool", "key", "--delay", "4", combo)
        time.sleep(0.015)

    def insert(text):
        clipboard(text, 0.015)
        hit("ctrl+v")

    def copy():
        clipboard("__empty_selection__", 0.015)
        hit("ctrl+c")
        return sp.check_output(["xclip", "-selection", "clipboard", "-o"], timeout=2).decode()

    hit("ctrl+a")
    insert(request["doc"])
    click = request["click"]
    time.sleep(0.04)
    run(
        "xdotool",
        "mousemove",
        str(click["x"]),
        str(click["y"]),
        "click",
        "--repeat",
        "2",
        "--delay",
        "20",
        "1",
    )
    time.sleep(0.018)
    selected = copy()
    if request["text"]:
        insert(request["text"])
    hit("ctrl+a")
    return dict(selection=selected, doc=copy())


if __name__ == "__main__":
    if os.getenv("HOME") != "/home/lab" or not Path("/guest.py").exists():
        sys.exit("Requires the disposable guest")
    launch("openbox")
    root = display.Display().screen().root
    for line in sys.stdin:
        try:
            req = json.loads(line)
            if "init" in req:
                start(req["init"])
            elif "example_trace" in req:
                print(json.dumps(example_trace(req["example_trace"])), flush=True)
                continue
            elif "proof" in req:
                print(json.dumps(proof(req["proof"])), flush=True)
                continue
            elif "demo" in req:
                print(json.dumps(demonstrate(req["demo"])), flush=True)
                continue
            elif "action" in req:
                act(req["action"])
            elif "observe" in req:
                print(json.dumps(observe(req["observe"])), flush=True)
                continue
            print(json.dumps(frame(req["width"]) if "width" in req else True), flush=True)
        except Exception as e:
            print(json.dumps(dict(error=str(e))), flush=True)
