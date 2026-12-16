"""Run only upstream inference in its own Python environment. Input stays in the guest."""

import base64
import json
import os
import select
import subprocess as sp
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from fetch import ROOT


def worker(width):
    out = sys.stdout
    sys.stdout = sys.stderr
    import torch
    from dexter_model.episode import PixelSize, format_task_prompt
    from dexter_server.config import PLAY_NUMBERS
    from dexter_server.runner import ModelRunner
    from dexter_server.session import (
        ConnectionState,
        JpegFrame,
        Observation,
        decide_step_status,
    )
    from vla_client.screen import MouseIntent, MousePolicy
    from vla_protocol import Rect

    if not torch.cuda.is_available():
        raise RuntimeError("Dexter requires CUDA")
    height = width * 9 // 16
    model = ModelRunner.load(ROOT / "models", "cuda:0", (PixelSize(width, height),))
    print("ready", file=out, flush=True)
    for line in sys.stdin:
        data = json.loads(line)
        if data.get("task"):
            state = ConnectionState(
                model.checkpoint, format_task_prompt(data["task"], "pc", width, height)
            )
            state.begin("lab")
            policy = MousePolicy(PLAY_NUMBERS)
            count = 0
        frame = data["frame"]
        x, y = frame["cursor"]
        cursor = [
            x / 1920,
            y / 1080,
            float(policy.left_down),
            float(policy.right_down),
            policy.take_scroll(),
        ]
        jpeg = JpegFrame.read(base64.b64decode(frame["image"]))
        state.observe(Observation("lab", jpeg, cursor, count, time.monotonic(), True))
        count += 1
        result = model.run(state.take_call().fire)
        actions = []
        for values in result.actions.tolist():
            before = policy.left_down, policy.right_down
            decision = policy.decide(MouseIntent(*values), Rect(0, 0, 1920, 1080))
            c = decision.command
            action = dict(op="pointer", x=c.position.x, y=c.position.y, scroll=c.scroll_ticks)
            if before[0] != c.left_down:
                action["left"] = c.left_down
            if before[1] != c.right_down:
                action["right"] = c.right_down
            actions.append(action)
        print(
            json.dumps(dict(actions=actions, status=decide_step_status(result.task_status).value)),
            file=out,
            flush=True,
        )


@contextmanager
def pointer_worker(width):
    python = ROOT / "downloads/dexter/src/server/.venv/bin/python"
    env = dict(
        os.environ,
        HF_HUB_OFFLINE="1",
        HF_HOME=str(ROOT / "downloads/hf"),
        LD_LIBRARY_PATH="/run/opengl-driver/lib:" + os.environ.get("POINTER_LIBS", ""),
        TRITON_LIBCUDA_PATH="/run/opengl-driver/lib",
        TRITON_CACHE_DIR=str(ROOT / "downloads/triton"),
    )
    env.pop("PYTHONPATH", None)
    p = sp.Popen(
        [python, Path(__file__).resolve(), str(width)],
        env=env,
        stdin=sp.PIPE,
        stdout=sp.PIPE,
        text=True,
    )

    def read(timeout):
        if not select.select([p.stdout], [], [], timeout)[0]:
            raise TimeoutError("pointer timed out")
        reply = p.stdout.readline()
        if not reply:
            raise RuntimeError("pointer exited")
        return reply.strip()

    def execute(send, task, frame, deadline):
        trace = []
        pressed = set()
        try:
            for i in range(16):
                print(
                    json.dumps(dict(task=task if i == 0 else None, frame=frame)),
                    file=p.stdin,
                    flush=True,
                )
                reply = json.loads(read(60))
                trace.append(reply)
                if reply["status"] == "impossible":
                    break
                proposed = reply["actions"]
                reply["actions"] = []
                for a in proposed:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("pointer deadline")
                    if not (0 <= a["x"] < 1920 and 0 <= a["y"] < 1080 and abs(a["scroll"]) <= 12):
                        raise ValueError("invalid pointer input")
                    for button in ("left", "right"):
                        if button in a:
                            (pressed.add if a[button] else pressed.discard)(button)
                    reply["actions"].append(a)
                    send(action=a)
                    if any(a.get(k) is False for k in ("left", "right")):
                        return trace
                    time.sleep(1 / 30)
                if reply["status"] == "complete":
                    break
                frame = send(width=width)
        finally:
            if pressed:
                send(action=dict(op="pointer", scroll=0, **dict.fromkeys(pressed, False)))
        return trace

    try:
        if read(120) != "ready":
            raise RuntimeError("pointer startup failed")
        yield execute, p.pid
    finally:
        p.kill()
        p.wait()


if __name__ == "__main__":
    worker(int(sys.argv[1]))
