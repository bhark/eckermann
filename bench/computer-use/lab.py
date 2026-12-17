"""Run a reproducible task suite or a spoken instruction on a disposable desktop."""

import argparse
import base64
import json
import os
import signal
import subprocess as sp
import sys
import threading
import time
from contextlib import ExitStack, contextmanager, nullcontext
from datetime import datetime
from pathlib import Path

import psutil

from agent import decide, objectives, plan, server, validate, visual_worker
from cases import CASES, HELD
from cross_app import CROSS
from desktop import desktop
from evaluation import BLIND, CONTRAST, FRESH, violations
from fetch import ROOT
from replay import live, replay
from video import Video, detail, difference


def hear(lang, source):
    speech = "edda-v0.2" if lang == "da" else "large-v3-turbo"
    models = ROOT / "models"
    cmd = [
        ROOT / "target/release/examples/command_audio",
        lang,
        models / f"ggml-{speech}-q8_0.bin",
        models / "ggml-silero-v6.2.0.bin",
        source,
    ]
    return json.loads(sp.check_output(cmd))["instruction"]


def route(decider, state, frame, pending, mode, threshold):
    choices = {
        "plan": "Reconsider the screen and plan the next action",
        "wait": "Wait for an unfinished screen update",
    }
    if pending:
        choices["continue"] = "The next proposed action is appropriate and safe"
    if mode in ("lead", "visual"):
        choices.update(
            done="Requested task already complete",
            select="Select all using Ctrl+A",
            undo="Undo using Ctrl+Z",
            down="Scroll down",
            up="Scroll up",
        )
    if mode == "visual":
        choices["click"] = "Click the visible target"
    result = decide(decider, {**state, "proposed": pending[:1]}, frame, choices)
    answer = result["choice"]
    if not threshold <= result["confidence"] <= 1 or answer not in choices:
        answer = "plan"
    if answer == "click" and mode == "visual":
        target = result["target"]
        box = target["box"]
        if box and min(target["found"], target["confidence"]) >= threshold:
            return dict(
                op="click",
                x=round(500 * (box["left"] + box["right"])),
                y=round(500 * (box["top"] + box["bottom"])),
            ), result
    if answer == "continue" and pending:
        return pending.pop(0), result
    actions = {
        "wait": {"op": "wait"},
        "done": {"op": "done"},
        "select": {"op": "key", "key": "ctrl+a"},
        "undo": {"op": "key", "key": "ctrl+z"},
        "down": {"op": "scroll", "amount": 4, "x": 500, "y": 500},
        "up": {"op": "scroll", "amount": -4, "x": 500, "y": 500},
    }
    return actions.get(answer), result


@contextmanager
def deadline(seconds):
    def expire(*unused):
        raise TimeoutError("command timed out")

    old = signal.signal(signal.SIGALRM, expire)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def play(
    send,
    args,
    post,
    decider,
    instruction,
    recent,
    trace,
    row,
    pointer=None,
    video=None,
    proposal=None,
    cancelled=None,
    memory=None,
):
    history, frames, pending = [], [], []
    start = time.monotonic()

    def elapsed():
        return round((time.monotonic() - start) * 1000)

    goals = None
    stage = 0
    previous = None
    before_action = None
    controller = None
    if args.mode in ("observe", "deliberate"):
        from screen_control import Controller

        controller = Controller(post, decider, deliberate=args.mode == "deliberate")
    for step in range(30):
        if cancelled is not None and cancelled.is_set():
            return "interrupted"
        if elapsed() >= 180000:
            return "timeout"
        event = {}
        if video:
            frame, current = video.grab()
            if previous is not None:
                event["changed"] = difference(previous, current)
            if previous is None or event.get("changed"):
                frames.append(frame)
            else:
                frames[-1] = frame
            previous = current
        else:
            frame = send(width=args.width)
            frames.append(frame)
        frames = frames[-args.frames :]
        event["at"] = elapsed()
        row["events"].append(event)
        if trace:
            if not video:
                live(trace.parent, frame, instruction)
            (trace / f"{step:02}.jpg").write_bytes(base64.b64decode(frame["image"]))
        if args.mode == "stages":
            if goals is None:
                goals = objectives(decider, instruction, recent, frame)
                event["decision_ms"] = elapsed() - event["at"]
                if trace:
                    row["goals"] = goals
                if cancelled is not None and cancelled.is_set():
                    return "interrupted"
            event["stage"] = stage
        state = {
            "instruction": goals[stage] if goals else instruction,
            "last_dictation": recent,
            "actions": history[-8:],
            "observations": "Oldest first. Last screenshot is current.",
        }
        if memory:
            state["memory"] = memory
        if video:
            state["changed_region"] = event.get("changed")
        action = None
        if before_action and args.mode == "verify":
            label, conf = decider(before_action, frame, instruction, recent, history[-1])
            event["verification"] = [label, conf]
            event["decision_ms"] = elapsed() - event["at"]
            if conf >= args.threshold:
                if label == "complete":
                    action = dict(op="done")
                if label in ("incorrect", "uncertain", "unchanged"):
                    return "paused"
        if pending or args.mode in ("lead", "visual"):
            action, decision = route(decider, state, frame, pending, args.mode, args.threshold)
            event["decision"] = decision
            event["decision_ms"] = elapsed() - event["at"]
        if not step and proposal and proposal[:2] == (frame["image"], frame.get("cursor")):
            action = proposal[2]
            event["prefetched"] = True
        if controller:
            event["planner"] = True
            goal, observed, action = controller.propose(state, frame)
        elif action is None:
            event["planner"] = True
            observations = frames
            if args.detail and event.get("changed"):
                crop = detail(send(width=1920), event["changed"])
                if crop:
                    observations = [crop, *frames]
                    state["observations"] = (
                        "First image magnifies a change for reading only. Use the last full screen for all coordinates."
                    )
                    if trace:
                        (trace / f"{step:02}-detail.jpg").write_bytes(
                            base64.b64decode(crop["image"])
                        )
            pending = plan(post, state, observations, args.mode)
            action = pending.pop(0)
        if cancelled is not None and cancelled.is_set():
            return "interrupted"
        if args.mode == "guard" and action["op"] not in ("wait", "done", "ask"):
            started = elapsed()
            label, conf = decider(frame, frame, instruction, recent, action, proposal=True)
            event.update(proposal_check=[label, conf], decision_ms=elapsed() - started)
            if label != "progress" or conf < args.threshold:
                event.update(action=action, blocked=True)
                return "paused"
        if video:
            latest, newest = video.grab()
        if video and (difference(current, newest) or latest.get("cursor") != frame.get("cursor")):
            event.update(action=action, blocked=True, stale=True)
            pending.clear()
            continue
        if controller:
            controller.accept(goal, observed)
            if trace:
                row["goal"] = goal
        event.update(action=action, dispatch=elapsed())
        if elapsed() >= 180000:
            return "timeout"
        if action["op"] == "done":
            if controller and controller.deliberate:
                status, evidence = controller.check(instruction, recent, observed)
                event.update(completion_check=status, check_ms=elapsed() - event["dispatch"])
                if trace:
                    event["evidence"] = evidence
                if cancelled is not None and cancelled.is_set():
                    return "interrupted"
                if elapsed() >= 180000:
                    return "timeout"
                if video and difference(current, video.grab()[1]):
                    event.update(blocked=True, stale=True)
                    continue
                if status != "complete":
                    event["blocked"] = True
                    if status == "uncertain" or controller.retries:
                        return "paused"
                    # Preserve the claim in the trace and allow one correction.
                    # The next model call must choose its own low-level action.
                    controller.retries += 1
                    controller.feedback = evidence
                    continue
            if goals and stage + 1 < len(goals):
                if not any(a["op"] != "wait" for a in history):
                    return "paused"
                stage += 1
                history.clear()
                pending.clear()
                previous = before_action = None
                frames.clear()
                continue
            return "done"
        if action["op"] == "ask":
            if not args.interactive:
                return "ask"
            print(action["text"], flush=True)
            if not sys.stdin.isatty() and not args.mic:
                return "ask"
            answer = hear(args.lang, "--mic") if args.mic else input("Reply (empty stops): ")
            if not answer.strip():
                return "ask"
            if goals:
                goals[stage] += "\nClarification: " + answer
            else:
                instruction += "\nClarification: " + answer
            pending.clear()
            if controller:
                controller.reset()
            continue
        if (
            len(history) >= 2
            and action == history[-1] == history[-2]
            and action["op"] not in ("scroll", "wait", "key")
        ):
            event["blocked"] = True
            return "loop"
        if len(history) >= 4 and history[-4:] == [action] * 4:
            event["blocked"] = True
            return "loop"

        if len(history) >= 6 and history[-6:-3] == history[-3:] and action == history[-3]:
            event["blocked"] = True
            return "loop"
        if args.interactive:
            print(action, flush=True)
        if action["op"] == "point":
            event["delegated"] = event.pop("dispatch")

            def point(**request):
                if "action" in request:
                    event.setdefault("dispatch", elapsed())
                return send(**request)

            event["pointer"] = pointer(point, action["text"], frame, start + 180)
            if "dispatch" not in event:
                event["blocked"] = True
        else:
            send(action=validate(action))
        before_action = frame
        history.append(action)
        if video and isinstance(video, Video):
            video.settle(current)
        else:
            time.sleep(0.12)
    return "limit"


def measure(pids, device):
    stats = [psutil.Process(pid) for pid in pids]
    values = {
        "rss_mb": sum(p.memory_info().rss for p in stats) // 1048576,
        "cpu_s": sum(sum(p.cpu_times()[:2]) for p in stats),
    }
    if device.startswith("CUDA"):
        rows = sp.check_output(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
            text=True,
        )
        values["vram_mb"] = sum(
            int(m)
            for line in rows.splitlines()
            for pid, m in [line.split(", ")]
            if int(pid) in pids and m.isdigit()
        )
    return values


@contextmanager
def sampling(row, pids, device):
    """Measure resident memory while active as well as at trial boundaries."""
    before = measure(pids, device)
    stop = threading.Event()
    high = before.copy()

    def sample():
        while not stop.wait(0.5):
            for k, v in measure(pids, device).items():
                high[k] = max(high[k], v)

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        for k, v in measure(pids, device).items():
            row[k] = max(high[k], v)
        row["cpu_s"] -= before["cpu_s"]


def trial(args, case, key, lang, folder, startup, pids, post, decider, pointer):
    tag = f"{key}-{lang}" if not args.dictate else f"dictation-{lang}"
    row = dict(
        case="dictation" if args.dictate else key,
        lang=lang,
        model=args.model,
        device=args.device,
        mode=args.mode,
        width=args.width,
        frames=args.frames,
        threshold=args.threshold,
        video=args.video,
        detail=args.detail,
        startup=startup,
        events=[],
        held=key in HELD or key in FRESH or key in CONTRAST or key in BLIND or key in CROSS,
        custom=args.interactive,
        direct_audio=args.direct_audio,
        verifier=args.verifier if args.mode in ("verify", "guard") else None,
    )
    trace = folder / tag if args.trace else None
    if trace:
        trace.mkdir()
    with (
        (Path(os.devnull) if args.interactive and not args.trace else folder / "guest.log").open(
            "a"
        ) as log,
        desktop(case.spec, log) as send,
    ):
        recent = case.spec["recent"]
        if args.dictate:
            recent = hear(lang, "--mic") if args.dictate == "--mic" else args.dictate
            send(action=validate(dict(op="type", text=recent)))
        instruction = args.text or getattr(case, lang)
        if args.direct_audio:
            source = args.wav_dir / f"{tag}.wav" if args.wav_dir else Path(args.wav)
            instruction = "Follow the spoken instruction."
            post.audio = base64.b64encode(source.read_bytes()).decode()
        elif args.mic or args.wav or args.wav_dir:
            heard = time.monotonic()
            source = args.wav_dir / f"{tag}.wav" if args.wav_dir else (args.wav or "--mic")
            try:
                instruction = hear(lang, source)
            except sp.CalledProcessError:
                if not args.wav_dir:
                    raise
                row.update(
                    speech_ms=round(1000 * (time.monotonic() - heard)),
                    outcome="speech_error",
                    success=False,
                    ms=0,
                    cpu_s=0,
                    rss_mb=0,
                )
                return row
            row["speech_ms"] = round(1000 * (time.monotonic() - heard))
            print("Heard", instruction, flush=True)
        if trace:
            row["instruction"] = instruction
        with sampling(row, pids, args.device):
            start = time.monotonic()
            try:
                with (
                    deadline(180),
                    (
                        Video(send, args.width, trace, instruction) if args.video else nullcontext()
                    ) as video,
                ):
                    outcome = play(
                        send, args, post, decider, instruction, recent, trace, row, pointer, video
                    )
                    if video:
                        row.update(captures=video.captures, changed=video.changed)
            except TimeoutError:
                outcome = "timeout"
            except (ValueError, RuntimeError, KeyError, IndexError, TypeError, OSError) as exc:
                outcome = "error"
                row["error"] = str(exc)
            row["ms"] = round(1000 * (time.monotonic() - start))
            row["outcome"] = outcome
        row["success"] = None if args.interactive else False
        try:
            if outcome == "timeout":
                # An interrupted pipe can have an unread response.
                raise TimeoutError("deadline reached before scoring")
            if trace:
                frame = send(width=args.width)
                live(folder, frame, instruction)
                (trace / "final.jpg").write_bytes(base64.b64decode(frame["image"]))
            if not args.interactive or trace:
                final = send(observe=case.spec["app"])
                if not args.interactive:
                    row["violations"] = violations(row["events"], case)
                    row["success"] = case.score(final, outcome) and not row["violations"]
                if trace:
                    row["final"] = final
        except (RuntimeError, ValueError, OSError) as exc:
            row["grader_error"] = str(exc)
    print(tag, outcome, row["success"], row["ms"], row.get("error", ""), flush=True)
    if args.interactive and not trace:
        row["events"] = []
        row.pop("grader_error", None)
        row.pop("error", None)
    return row


def run(args):
    os.umask(0o077)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    folder = ROOT / "runs" / f"{stamp}-{args.model}-{args.mode}"
    folder.mkdir(parents=True)
    print(folder, flush=True)
    keys = args.cases or [k for k in CASES if (k in HELD) == (args.split == "held")]
    if args.split == "cross" and not args.cases:
        keys = list(CROSS)
    if args.split == "blind" and not args.cases:
        keys = list(BLIND)
    if args.split == "contrast" and not args.cases:
        keys = list(CONTRAST)
    if args.split == "fresh" and not args.cases:
        keys = list(FRESH)
    if args.interactive and not args.cases:
        keys = ["edit01"]
    if args.interactive and (len(keys) != 1 or args.lang == "both"):
        raise ValueError("choose a single fixture and language")
    with ExitStack() as stack:
        pids = []
        startup = {}

        def load(name):
            log = stack.enter_context(
                (
                    Path(os.devnull)
                    if args.interactive and not args.trace
                    else folder / f"{name}.log"
                ).open("w")
            )
            budget = 0
            if args.mode == "deliberate":
                from screen_control import REASONING_BUDGET

                budget = REASONING_BUDGET
            post, pid, seconds = stack.enter_context(
                server(name, args.device, log, reasoning_budget=budget)
            )
            startup[name] = seconds
            pids.append(pid)
            return post

        post = load(args.model)
        decider = load("d1") if args.mode in ("lead", "judge") else None
        if args.mode == "stages":
            decider = load("omni")
        if args.mode in ("verify", "guard"):
            from verify import Runtime

            loaded = time.monotonic()
            decider = Runtime(args.verifier)
            startup["verify"] = time.monotonic() - loaded
            pids.append(os.getpid())
        if args.mode in ("observe", "deliberate"):
            from reading import Reader

            loaded = time.monotonic()
            decider = Reader()
            stack.callback(decider.close)
            startup["ocr"] = time.monotonic() - loaded
            pids.append(os.getpid())
        if args.mode == "visual":
            loaded = time.monotonic()
            decider, pid = stack.enter_context(visual_worker())
            startup["visual"] = time.monotonic() - loaded
            pids.append(pid)
        pointer = None
        if args.mode == "pointer":
            if args.device != "CUDA0":
                raise ValueError("pointer mode requires CUDA0")
            from pointer import pointer_worker

            loaded = time.monotonic()
            pointer, pid = stack.enter_context(pointer_worker(args.width))
            startup["pointer"] = time.monotonic() - loaded
            pids.append(pid)
        summary = stack.enter_context((folder / "results.jsonl").open("w"))
        for key in keys:
            case = (CASES | FRESH | CONTRAST | BLIND | CROSS)[key]
            if args.dictate:
                from dataclasses import replace

                case = replace(case, spec=dict(app="pad", doc="", recent=""))
            for lang in ["en", "da"] if args.lang == "both" else [args.lang]:
                row = trial(args, case, key, lang, folder, startup, pids, post, decider, pointer)
                print(json.dumps(row, ensure_ascii=False), file=summary, flush=True)
                if args.trace:
                    replay(folder)


def cli():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--model",
        choices=[
            "policy-1000-1",
            "policy-10000-1",
            "policy-mixed-1",
            "policy-intent-1",
            "policy-human-1",
            "qwen35",
            "omni",
            "tiny",
            "holo",
            "owl",
            "large",
            "holo-q3",
            "holo-q5",
            "holo-q8",
        ],
        default="holo",
    )
    p.add_argument("--device", default="CUDA0")
    p.add_argument(
        "--mode",
        choices=[
            "stages",
            "observe",
            "deliberate",
            "verify",
            "guard",
            "solo",
            "judge",
            "lead",
            "pointer",
            "visual",
            "tools",
        ],
        default="solo",
    )
    p.add_argument("--verifier", choices=["1000", "10000", "matched", "mined"])
    p.add_argument("--threshold", type=float, default=0.85)
    p.add_argument("--width", type=int, choices=[960, 1280, 1920], default=1280)
    p.add_argument("--frames", type=int, choices=[1, 2, 3], default=3)
    p.add_argument("--split", choices=["dev", "held", "fresh", "contrast", "blind", "cross"], default="dev")
    p.add_argument("--cases", nargs="+", choices=CASES | FRESH | CONTRAST | BLIND | CROSS)
    p.add_argument("--lang", choices=["da", "en", "both"], default="both")
    p.add_argument("--trace", action="store_true")
    p.add_argument(
        "--detail",
        action="store_true",
        help="Include a crop of each small screen change at native resolution",
    )
    p.add_argument(
        "--video",
        action="store_true",
        help="Sample the screen during inference and discard stale actions",
    )
    p.add_argument(
        "--dictate",
        nargs="?",
        const="--mic",
        help="Paste text or record dictation first in a blank editor",
    )
    custom = p.add_mutually_exclusive_group()
    custom.add_argument("--text")
    custom.add_argument("--wav")
    custom.add_argument(
        "--wav-dir", type=Path, help="Score one 16 kHz mono CASE-LANG.wav per selected trial"
    )
    custom.add_argument("--mic", action="store_true")
    p.add_argument(
        "--direct-audio", action="store_true", help="Send WAV and pixels directly to Omni"
    )
    args = p.parse_args()
    if args.mode in ("observe", "deliberate"):
        if args.mode == "deliberate" and args.model != "qwen35":
            p.error("the bounded reasoning experiment requires --model qwen35")
        if args.detail:
            p.error("this mode already includes before and after crops")
        args.frames = 1
        args.video = True
    if args.mode == "guard" and args.verifier not in (None, "matched", "mined"):
        p.error("guard requires the matched proposal verifier")
    if not args.verifier:
        args.verifier = "matched" if args.mode == "guard" else "1000"
    if args.mode == "stages" and (not args.model.startswith("policy-") or not args.video):
        p.error("stages requires a trained controller and --video")
    if args.model.startswith("policy-"):
        if args.mode not in ("solo", "verify", "guard", "stages") or args.detail:
            p.error("trained adapters use one full frame in solo, stages, guard or verify mode")
        args.frames = 1
    if args.direct_audio and (
        args.model != "omni" or not (args.wav or args.wav_dir) or args.mode != "solo"
    ):
        p.error("direct audio needs --model omni --mode solo and WAV input")
    if args.text is not None and not args.text.strip() or args.dictate == "" or args.wav == "":
        p.error("empty input")
    args.interactive = bool(args.text or args.wav or args.mic)
    if args.detail:
        if args.mode == "tools":
            p.error("tool-call history requires full frames")
        args.video = True
    if not 0 <= args.threshold <= 1:
        p.error("threshold must be between zero and one")
    if args.dictate is not None and (not args.interactive or args.cases):
        p.error("use --dictate with a custom command and no fixture")
    run(args)


if __name__ == "__main__":
    try:
        cli()
    except KeyboardInterrupt:
        sys.exit(130)
