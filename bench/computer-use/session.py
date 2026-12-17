"""Focused push-and-hold lab window. No global bindings or host desktop input."""

import argparse
import base64
import io
import json
import queue
import subprocess
import threading
import time
import tkinter as tk
from collections import deque
from contextlib import ExitStack, contextmanager
from importlib import import_module
from types import SimpleNamespace

from PIL import Image, ImageTk

from agent import plan, server, validate
from desktop import desktop
from document_control import execute
from fetch import ROOT
from lab import play
from reading import Reader, decode
from speech_check import PROMPT, minimum_score, norm
from video import Video, difference, thumbnail
from workflow_policy import DEFAULT_SUPPORT


class Gesture:
    def __init__(self, threshold=0.3):
        self.active = False
        self.start = None
        self.threshold = threshold

    def down(self, now):
        if self.start is None:
            self.start = now
            if self.active:
                return "down"

    def held(self, now):
        return self.active and self.start is not None and now - self.start >= self.threshold

    def up(self, now):
        if self.start is None:
            return
        command = self.held(now)
        self.start = None
        if command:
            return "release"
        self.active = not self.active
        return "start" if self.active else "stop"

    def abort(self):
        self.active = False
        self.start = None
        return "abort"


class Interrupted(Exception):
    pass


class WorkingMemory:
    """Keep only the current session's last few turns and their small visual snapshots."""

    def __init__(self):
        self.turns = deque(maxlen=4)

    def remember(self, request, events, outcome, before, after):
        actions = [
            {k: v[:120] if isinstance(v, str) else v for k, v in event["action"].items()}
            for event in events
            if "dispatch" in event
            and not event.get("blocked")
            and event["action"]["op"] not in ("wait", "done")
        ]
        self.turns.append(
            (dict(request=request[-200:], actions=actions[-3:], outcome=outcome), before, after)
        )

    def context(self):
        result = []
        for index, (turn, before, after) in enumerate(self.turns):
            if index == len(self.turns) - 1 and turn["outcome"] == "dictated":
                continue  # Already present in the recent dictation field.
            entry = turn.copy()
            if before is not None and after is not None:
                entry["changed_region"] = difference(before, after)
            result.append(entry)
        return result


def guarded(send, cancelled):
    def invoke(**request):
        if cancelled.is_set():
            raise Interrupted()
        return send(**request)

    return invoke


@contextmanager
def speech(lang, output):
    models = ROOT / "models"
    name = "edda-v0.2" if lang == "da" else "large-v3-turbo"
    proc = subprocess.Popen(
        [
            ROOT / "target/release/examples/command_audio",
            lang,
            models / f"ggml-{name}-q8_0.bin",
            models / "ggml-silero-v6.2.0.bin",
            "--stream",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )

    def read():
        try:
            for line in proc.stdout:
                output.put(json.loads(line))
        finally:
            output.put(dict(kind="offline"))

    threading.Thread(target=read, daemon=True).start()
    try:
        yield lambda msg: print(msg, file=proc.stdin, flush=True)
    finally:
        proc.terminate()
        proc.wait(timeout=5)
        proc.stdin.close()
        proc.stdout.close()


def workflow(model):
    return model.startswith(("small-", "policy-flow"))


class Operator:
    """Serialize actions and subsequent speech without blocking the key listener."""

    def __init__(
        self, send, video, output, model, device, memory=False, support=DEFAULT_SUPPORT, lang="en"
    ):
        self.send, self.video, self.output = send, video, output
        self.model, self.device = model, device
        self.support, self.lang = support, lang
        if workflow(model) or model.startswith("policy-pages-"):
            # This binding initializes signal handlers on first import. Load it
            # on the main thread, then create the OCR instance inside the worker.
            import_module("tesserocr")
        self.jobs = queue.Queue()
        self.closed = threading.Event()
        self.memory = WorkingMemory() if memory else None
        self.hints = None
        self.thread = threading.Thread(target=self.process, daemon=True)
        self.thread.start()

    def process(self):
        recent = ""
        question = ""
        pending = []
        paused = False
        stack = ExitStack()
        post = None
        candidate = None
        prepared = None
        workflows = workflow(self.model)
        if workflows:
            from workflow_control import Insertion
            from workflow_dialogue import GRID, Clarification

            dialogue = Clarification()
            insertion = Insertion()
        documents = workflows or self.model.startswith("policy-pages-")
        reader = None
        unavailable = None
        last_use = 0
        args = SimpleNamespace(width=960, frames=1, mode="solo", interactive=False, detail=False)

        def insert(text, token):
            nonlocal recent
            if token.is_set():
                return
            if recent and not recent[-1].isspace() and text[0] not in " \n.,!?;:":
                text = " " + text
            if self.memory or workflows:
                previous, before = self.video.grab()
            if token.is_set():
                return
            self.send(action=validate(dict(op="type", text=text)))
            if workflows:
                insertion.clear()
                for delay in (0.10, 0.20):
                    if token.wait(delay):
                        recent = ""
                        return
                    pasted, after = self.video.grab()
                    insertion.remember(previous, pasted)
                    if insertion.last:
                        break
            if self.memory:
                if not workflows:
                    after = self.video.grab()[1]
                self.memory.remember(text, [], "dictated", before, after)
            recent = text

        try:
            while True:
                if post is not None and time.monotonic() - last_use >= 60:
                    stack.close()
                    post = candidate = prepared = None
                    reader = None
                try:
                    job = self.jobs.get(
                        timeout=max(0.01, 60 + last_use - time.monotonic()) if post else None
                    )
                except queue.Empty:
                    continue
                if job is None or self.closed.is_set():
                    return
                kind, text, token = job
                if workflows and kind in ("reset", "uncertain", "dictation"):
                    dialogue.clear()
                if kind == "reset":
                    if workflows:
                        insertion.clear()
                    self.hints = None
                    question = recent = ""
                    candidate = prepared = None
                    if self.memory:
                        self.memory.turns.clear()
                    paused = False
                    pending.clear()
                    continue
                if kind == "uncertain":
                    if not token.is_set():
                        paused = True
                    continue
                if kind == "dictation" and token.is_set():
                    continue
                if kind == "dictation":
                    if paused:
                        pending.append((text, token))
                        self.output.put(
                            dict(kind="status", text="Dictation waiting for a correction")
                        )
                    else:
                        insert(text, token)
                    continue
                if token.is_set():
                    continue
                if post is None:
                    if not unavailable or token is not unavailable[0]:
                        try:
                            if workflows:
                                from workflow_engine import engine

                                post, reader = stack.enter_context(
                                    engine(self.model, self.device, support=self.support)
                                )
                            else:
                                post, _, _ = stack.enter_context(
                                    server(self.model, self.device, subprocess.DEVNULL)
                                )
                            if documents and not workflows:
                                reader = Reader()
                                stack.callback(reader.close)
                            unavailable = None
                        except (OSError, RuntimeError) as exc:
                            stack.close()
                            post = None
                            unavailable = (token, str(exc))
                    if unavailable:
                        if kind == "command":
                            paused = True
                            self.output.put(
                                dict(kind="result", text="Paused · " + unavailable[1], token=token)
                            )
                        continue
                last_use = time.monotonic()
                if token.is_set():
                    continue
                context = self.memory.context() if self.memory else []
                if kind == "warm":
                    candidate = None
                    prepared = None
                    if not workflows:
                        continue
                    # Start reading while the command is still being spoken.
                    kind = "preview"
                if kind == "preview":
                    frame, _ = self.video.grab()
                    try:
                        if documents:
                            if not prepared or prepared[0] != frame["image"]:
                                prepared = (frame["image"], reader(decode(frame)))
                            names = [
                                w.text
                                for w in prepared[1]
                                if w.text.isalpha() and w.text.istitle() and w.confidence >= 80
                            ]
                            self.hints = (token, " ".join(dict.fromkeys(names))[:140])
                            continue
                        state = dict(
                            instruction=question + text,
                            last_dictation=recent,
                            actions=[],
                            memory=context,
                        )
                        first = plan(post, state, [frame], "solo")[0]
                        candidate = (
                            token,
                            question + text,
                            recent,
                            frame["image"],
                            frame.get("cursor"),
                            first,
                        )
                    except (
                        ValueError,
                        RuntimeError,
                        OSError,
                        TypeError,
                        KeyError,
                        IndexError,
                        subprocess.SubprocessError,
                    ):
                        candidate = None
                    continue
                row = {"events": []}
                before = thumbnail(self.video.latest) if self.memory and self.video.latest else None
                request = question + text
                question = ""
                self.output.put(dict(kind="status", text="Acting · " + text))
                try:
                    call = guarded(self.send, token)
                    proposal = (
                        candidate[3:]
                        if candidate and candidate[:3] == (token, request, recent)
                        else None
                    )
                    candidate = None
                    if workflows:
                        outcome = post(
                            call,
                            request,
                            recent,
                            row,
                            dialogue=dialogue,
                            insertion=insertion,
                            memory=context,
                            cancelled=token,
                            video=self.video,
                            prepared=prepared,
                        )
                        prepared = None
                    elif documents:
                        outcome = execute(
                            call,
                            post,
                            request,
                            row,
                            memory=context,
                            cancelled=token,
                            video=self.video,
                            prepared=prepared,
                            reader=reader,
                            check_parts=True,
                        )
                        prepared = None
                    else:
                        outcome = play(
                            call,
                            args,
                            post,
                            None,
                            request,
                            recent,
                            None,
                            row,
                            video=self.video,
                            proposal=proposal,
                            cancelled=token,
                            memory=context,
                        )
                    if token.is_set():
                        raise Interrupted()
                    if outcome == "ask":
                        message = row["events"][-1]["action"]["text"]
                        if workflows and row.get("plan") == [GRID]:
                            if self.lang == "da":
                                message = "Hvor mange rækker og kolonner?"
                        elif workflows:
                            message = (
                                "Prøv igen med hele ændringen og målet"
                                if self.lang == "da"
                                else "Repeat the full change and name the target"
                            )
                        else:
                            question = request + "\n" + message + "\n"
                    elif outcome == "unchanged":
                        message = "Ingen ændringer" if self.lang == "da" else "Left unchanged"
                    elif outcome == "paused":
                        message = "Paused · " + row.get("reason", "check the document")
                    else:
                        message = "Check the result" if outcome == "done" else "Paused · " + outcome
                except Interrupted:
                    outcome, message = "interrupted", "Interrupted"
                except (
                    ValueError,
                    RuntimeError,
                    OSError,
                    TypeError,
                    KeyError,
                    IndexError,
                    subprocess.SubprocessError,
                ) as exc:
                    outcome, message = "error", str(exc)
                if workflows and (token.is_set() or outcome != "ask"):
                    dialogue.clear()
                if workflows and (
                    row.get("stale_dictation")
                    or any(e["action"]["op"] != "ask" for e in row["events"])
                ):
                    # An interrupted edit may have changed the undo stack.
                    recent = ""
                    insertion.clear()
                    prepared = None
                paused = outcome not in ("done", "unchanged")
                if self.memory:
                    after = thumbnail(self.video.latest) if self.video.latest else None
                    self.memory.remember(text, row["events"], outcome, before, after)
                if not paused:
                    recent = ""
                    if workflows:
                        insertion.clear()
                    for part, session in pending:
                        insert(part, session)
                    pending.clear()
                self.output.put(dict(kind="result", text=message, token=token))
        except Exception as exc:
            self.output.put(dict(kind="offline", text=str(exc)))
        finally:
            if self.memory:
                self.memory.turns.clear()
            stack.close()

    def close(self):
        self.closed.set()
        self.jobs.put(None)
        self.thread.join(timeout=3)


class Window:
    def __init__(self, root, args, send, video, emit, events):
        self.root, self.args, self.video, self.emit, self.events = root, args, video, emit, events
        self.video.enabled.clear()
        self.gesture = Gesture(args.hold_ms / 1000)
        self.operator = Operator(
            send,
            video,
            events,
            args.model,
            args.device,
            getattr(args, "memory", False),
            getattr(args, "support", DEFAULT_SUPPORT),
            getattr(args, "lang", "en"),
        )
        self.turn = 0
        self.token = threading.Event()
        self.busy = False
        self.ready = False
        self.dictation = threading.Event()
        self.session = 0
        self.image = None
        self.release = None
        self.status = tk.StringVar(value="Loading speech…")
        self.detail = tk.StringVar()
        root.title("Eckermann · isolated editor")
        root.configure(bg="#172322")
        for variable in (self.status, self.detail):
            tk.Label(
                root,
                textvariable=variable,
                font=("sans", 14),
                bg="#172322",
                fg="#f1e4c6",
                wraplength=900,
            ).pack(pady=5)
        self.screen = tk.Label(root, bg="#172322")
        self.screen.pack()
        tk.Label(
            root,
            text=f"{args.key}   Tap to toggle dictation     Hold to command     Esc to cancel",
            bg="#172322",
            fg="white",
        ).pack(pady=10)
        root.bind("<KeyPress>", self.press)
        root.bind("<KeyRelease>", self.up)
        root.bind("<FocusOut>", lambda _: self.abort())
        root.bind("<ButtonPress>", lambda _: self.abort())
        self.refresh()

    def abort(self):
        self.video.enabled.clear()
        self.dictation.set()
        self.token.set()
        self.operator.jobs.put(("reset", "", None))
        if self.ready and self.gesture.active:
            self.emit(self.gesture.abort())
        else:
            self.gesture.abort()
        self.busy = False
        self.session = -abs(self.session)
        self.detail.set("Cancelled")

    def press(self, event):
        if not self.ready:
            return
        if event.keysym != self.args.key:
            self.abort()
            return
        if self.release:
            self.root.after_cancel(self.release)
            self.release = None
        msg = self.gesture.down(time.monotonic())
        if msg:
            self.status.set("Listening…")
            self.turn += 1
            self.token.set()
            self.token = threading.Event()
            self.emit(msg)
            self.operator.jobs.put(("warm", "", self.token))

    def up(self, event):
        if event.keysym == self.args.key and self.ready:
            # X11 emits a synthetic release/press pair during auto-repeat.
            now = time.monotonic()
            self.release = self.root.after_idle(lambda: self.finish(now))

    def finish(self, now):
        self.release = None
        msg = self.gesture.up(now)
        if not msg:
            return
        if msg == "start":
            self.video.enabled.set()
            self.dictation = threading.Event()
            self.session = abs(self.session) + 1
            self.detail.set("")
            self.operator.jobs.put(("reset", "", None))
        elif msg == "release":
            self.busy = True
            self.detail.set("Recognizing command…")
            if getattr(self.args, "cross_check", False):
                prompt = (
                    PROMPT
                    if self.args.lang == "da"
                    else "Select, replace, undo, remove or add a period."
                )
                hints = self.operator.hints
                if hints and hints[0] is self.token:
                    prompt += " " + hints[1]
                msg += "\t" + prompt
        else:
            self.video.enabled.clear()
            self.token.set()
            self.operator.jobs.put(("reset", "", None))
            self.busy = False
        self.emit(msg)

    def receive(self, event):
        kind = event["kind"]
        text = event.get("text", "").strip()
        if "id" in event and event["id"] != self.session:
            return
        if kind in ("preview", "command") and event["turn"] != self.turn:
            return
        if kind == "ready":
            self.ready = True
        elif kind == "offline":
            if not text:
                self.ready = False
            self.abort()
            self.ready = False
            self.status.set(text or "Speech helper stopped")
        elif kind == "error":
            self.abort()
            self.detail.set(text)
        elif kind == "result":
            if event["token"] is self.token and not self.token.is_set():
                self.busy = False
                self.detail.set(text)
        elif kind == "status" and self.gesture.active:
            self.detail.set(text)
        elif kind == "command":
            if self.token.is_set():
                return
            if text and minimum_score(event) < getattr(self.args, "speech_floor", 0):
                self.busy = False
                self.operator.jobs.put(("uncertain", "", self.token))
                prompt = (
                    "Gentag hele kommandoen"
                    if self.args.lang == "da"
                    else "Repeat the full command"
                )
                self.detail.set(prompt + " · " + text)
            elif "alternative" in event and norm(text) != norm(event["alternative"]):
                self.busy = False
                self.operator.jobs.put(("uncertain", "", self.token))
                self.detail.set("Hold again and repeat · " + text + " / " + event["alternative"])
            elif not text:
                self.busy = False
                self.detail.set("No command detected")
            else:
                self.operator.jobs.put((kind, text, self.token))
        elif kind in ("dictation", "preview"):
            if kind == "preview" and self.gesture.held(time.monotonic()):
                self.detail.set(text)
                if (
                    text
                    and self.operator.jobs.empty()
                    and (self.args.device != "cpu" or workflow(self.args.model))
                ):
                    self.operator.jobs.put(("preview", text, self.token))
            elif kind == "dictation" and text:
                if self.busy and text.lower().strip(" .!") in ("stop", "afbryd", "cancel"):
                    self.abort()
                else:
                    self.operator.jobs.put((kind, text, self.dictation))
                    if not self.gesture.active:
                        self.operator.jobs.put(("reset", "", None))

    def refresh(self):
        while not self.events.empty():
            self.receive(self.events.get_nowait())
        if self.ready:
            self.status.set(
                "Command"
                if self.gesture.held(time.monotonic())
                else "Listening…"
                if self.gesture.active and self.gesture.start is not None
                else "Dictating"
                if self.gesture.active
                else "Off"
            )
        frame = self.video.latest
        if frame and self.image is not frame:
            self.image = frame
            picture = Image.open(io.BytesIO(base64.b64decode(frame["image"])))
            picture.thumbnail((960, 540))
            self.photo = ImageTk.PhotoImage(picture)
            self.screen.configure(image=self.photo)
        self.root.after(25, self.refresh)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", default="F2")
    parser.add_argument("--hold-ms", type=int, default=300)
    parser.add_argument("--lang", choices=["da", "en"], default="da")
    parser.add_argument(
        "--model",
        choices=[
            "policy-1000-1",
            "policy-10000-1",
            "policy-mixed-1",
            "policy-intent-1",
            "policy-pages-2000-1",
            "policy-pages-10000-1",
            "policy-flow-1",
            "small-edit",
            "small-contrast",
            "small-context",
            "small-role",
            "small-repair",
            "small-compact",
            "small-language",
            "tiny",
            "holo",
        ],
        default="policy-intent-1",
    )
    parser.add_argument(
        "--speech-floor",
        type=float,
        help="Ask for repetition below this token score. Workflow default 0.5",
    )
    parser.add_argument("--device", default="CUDA0")
    parser.add_argument("--editor", choices=("pad", "geany", "writer"), default="pad")
    parser.add_argument("--sample", action="store_true", help="Start with a short sample document")
    parser.add_argument(
        "--support",
        type=float,
        default=DEFAULT_SUPPORT,
        help="Minimum language support for workflow edits. Set to zero for the unverified experiment.",
    )
    parser.add_argument(
        "--cross-check",
        action="store_true",
        help="Pause and ask for repetition when two command transcriptions disagree",
    )
    parser.add_argument(
        "--memory",
        action="store_true",
        help="Include recent turns and visual changes during the active session",
    )
    args = parser.parse_args()
    if args.hold_ms < 100:
        parser.error("Use a hold threshold of at least 100 ms")
    if args.speech_floor is None:
        args.speech_floor = 0.5 if workflow(args.model) else 0
    if not 0 <= args.speech_floor <= 1:
        parser.error("Choose a speech floor between zero and one")
    if not 0 <= args.support <= 1:
        parser.error("Choose a support threshold between 0 and 1")
    if args.model.startswith("small-"):
        args.device = "cpu"
    doc = ""
    if args.sample:
        from workflow_engine import sample

        doc = sample(args.editor, args.lang)
    root = tk.Tk()
    events = queue.Queue()
    with (
        desktop(dict(app=args.editor, doc=doc), subprocess.DEVNULL) as send,
        Video(
            send,
            1920 if workflow(args.model) or args.model.startswith("policy-pages-") else 960,
            None,
            "",
        ) as video,
        speech(args.lang, events) as emit,
    ):
        window = Window(root, args, send, video, emit, events)
        try:
            root.mainloop()
        finally:
            window.token.set()
            window.dictation.set()
            window.operator.close()


if __name__ == "__main__":
    main()
