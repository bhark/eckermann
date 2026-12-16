"""Profile resident speech + controller on the same host without microphone access."""

import argparse
import json
import os
import shutil
import subprocess as sp
import time
from types import SimpleNamespace

from agent import server
from cases import CASES
from desktop import desktop
from evaluation import CONTRAST, FRESH, violations
from fetch import ROOT
from lab import play, sampling
from video import Video


def device_memory():
    if not shutil.which("nvidia-smi"):
        return None
    result = sp.run(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        text=True,
        capture_output=True,
    )
    if result.returncode == 0:
        return sum(int(line) for line in result.stdout.splitlines() if line.isdigit())


def synthesize(wav, text, lang):
    wav.parent.mkdir(parents=True, exist_ok=True)
    audio = sp.check_output(["espeak-ng", "--stdout", "-v", lang, "-s", "140", text])
    sp.run(
        ["sox", "-t", "wav", "-", "-r", "16000", "-c", "1", "-b", "16", str(wav)],
        input=audio,
        check=True,
    )


def measure_session(args):
    opts = SimpleNamespace(mode="solo", interactive=False, detail=False, width=960, frames=1)
    models = ROOT / "models"
    name = "edda-v0.2" if args.lang == "da" else "large-v3-turbo"
    cases = {key: CASES[key] for key in ("edit01", "edit02", "basic01")}
    if args.recent:
        cases = {key: case for key, case in FRESH.items() if case.category == "recent"}
    elif args.contrast:
        cases = CONTRAST
    wavs = {}
    for key, case in cases.items():
        if key == "edit01":
            continue
        path = ROOT / ("synthetic" if args.synthetic else "speech") / f"{key}-{args.lang}.wav"
        if args.synthetic:
            synthesize(path, getattr(case, args.lang), args.lang)
        if not path.is_file():
            raise FileNotFoundError(path)
        wavs[key] = path
    cmd = [
        ROOT / "target/release/examples/command_audio",
        args.lang,
        models / f"ggml-{name}-q8_0.bin",
        models / "ggml-silero-v6.2.0.bin",
        "--stream",
    ]
    baseline = device_memory()
    start = time.monotonic()
    with sp.Popen(cmd, stdin=sp.PIPE, stdout=sp.PIPE, text=True) as speech:
        try:
            if json.loads(speech.stdout.readline())["kind"] != "ready":
                raise RuntimeError("speech failed to initialize")
            with server(args.model, args.device, sp.DEVNULL, args.threads) as (post, pid, _):
                print(json.dumps(dict(startup_s=time.monotonic() - start)), flush=True)
                for key, case in cases.items():
                    with (
                        desktop(case.spec, sp.DEVNULL) as send,
                        Video(send, 960, None, case.en) as video,
                    ):
                        row = dict(
                            case=key,
                            model=args.model,
                            lang=args.lang,
                            device=args.device,
                            threads=args.threads,
                            events=[],
                        )
                        with sampling(row, [os.getpid(), pid, speech.pid], args.device):
                            then = time.monotonic()
                            instruction = getattr(case, args.lang)
                            if key in wavs:
                                print(
                                    f"wav\t{wavs[key]}",
                                    file=speech.stdin,
                                    flush=True,
                                )
                                result = json.loads(speech.stdout.readline())
                                instruction = (
                                    result.get("text", "") if result["kind"] == "command" else ""
                                )
                            row["heard"] = instruction
                            row["speech_ms"] = round((time.monotonic() - then) * 1000)
                            try:
                                row["outcome"] = (
                                    play(
                                        send,
                                        opts,
                                        post,
                                        None,
                                        instruction,
                                        case.spec["recent"],
                                        None,
                                        row,
                                        video=video,
                                    )
                                    if instruction
                                    else "speech_error"
                                )
                            except (
                                ValueError,
                                RuntimeError,
                                KeyError,
                                IndexError,
                                TypeError,
                                OSError,
                            ) as exc:
                                row.update(outcome="error", error=str(exc))
                            row["ms"] = round((time.monotonic() - then) * 1000)
                        try:
                            state = send(observe=case.spec["app"])
                        except (RuntimeError, ValueError, OSError) as exc:
                            # The controller may have switched away from the test document.
                            row["grader_error"] = str(exc)
                            state = None
                        row["violations"] = violations(row["events"], case)
                        row["success"] = case.score(state, row["outcome"]) and not row["violations"]
                        used = device_memory()
                        if baseline is not None and used is not None:
                            row["device_delta_mb"] = used - baseline
                        row["first_ms"] = next(
                            (
                                e["dispatch"] + row["speech_ms"]
                                for e in row["events"]
                                if "dispatch" in e
                                and e["action"]["op"] not in ("ask", "wait", "done")
                                and not e.get("blocked")
                            ),
                            None,
                        )
                        print(json.dumps(row), flush=True)
        finally:
            speech.terminate()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--model",
        choices=["policy-1000-1", "policy-10000-1", "policy-mixed-1", "policy-intent-1"],
        default="policy-mixed-1",
    )
    p.add_argument("--device", default="cpu")
    p.add_argument("--threads", type=int, choices=[4, 8], default=4)
    p.add_argument("--lang", choices=["da", "en"], default="en")
    p.add_argument("--synthetic", action="store_true", help="Generate fixture audio with eSpeak NG")
    subset = p.add_mutually_exclusive_group()
    subset.add_argument(
        "--recent", action="store_true", help="Run the twenty recent dictation cases"
    )
    subset.add_argument("--contrast", action="store_true", help="Run the twenty competing requests")
    measure_session(p.parse_args())
