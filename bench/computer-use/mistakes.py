"""Replay wrong first edits from the previous adapter in disposable training documents."""

import base64
import json
import os
import subprocess as sp

from agent import plan, server, validate
from desktop import desktop
from fetch import ROOT
from intentions import records

DATA = ROOT / "mistakes"


def mine(post, send):
    for folder, item in records(0, 12):
        if item["setup"] or len(item["actions"]) > 1:
            continue
        state = dict(instruction=item["instruction"], last_dictation=item["recent"], actions=[])
        image = base64.b64encode((folder / "0.jpg").read_bytes()).decode()
        try:
            action = plan(post, state, [dict(image=image)], "solo")[0]
        except (ValueError, TypeError, KeyError, IndexError):
            continue
        if not (
            action == dict(op="key", key="ctrl+z")
            or action["op"] == "type"
            or action == dict(op="key", key="BackSpace")
        ):
            continue
        if [action] == item["actions"]:
            continue
        result = send(demo={**item, "check_selection": True, "actions": [validate(action)]})
        if result["actual"] in (item["goal"], item["doc"] + item["recent"]):
            continue
        out = DATA / f"{folder.parent.name}-{item['kind']}"
        out.mkdir(exist_ok=True, parents=True)
        for i, frame in enumerate(result["frames"]):
            (out / f"{i}.jpg").write_bytes(base64.b64decode(frame))
        (out / "record.json").write_text(
            json.dumps(
                {**item, "actions": [action], "mistake": True, "actual": result["actual"]},
                ensure_ascii=False,
            )
        )
        print(out.name, action, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    with (
        server("policy-mixed-1", "CUDA0", sp.DEVNULL) as (post, _, _),
        desktop(dict(app="pad", doc="Start"), sp.DEVNULL) as send,
    ):
        mine(post, send)
