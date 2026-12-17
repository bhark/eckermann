"""Shared local inference and screen reader for interactive document trials."""

import re
import subprocess as sp
import time
from contextlib import ExitStack, closing, contextmanager

from agent import server
from desktop import desktop
from workflow_control import run
from workflow_policy import DEFAULT_SUPPORT, propose
from workflow_read import PageReader


@contextmanager
def editor(spec):
    """Start an isolated application before timing a scripted command."""
    with ExitStack() as stack:
        try:
            send = stack.enter_context(desktop(spec, sp.DEVNULL))
        except RuntimeError as err:
            # Only retry a missing initial window, before the first command.
            if str(err) != f"{spec['app']} did not open":
                raise
            send = stack.enter_context(desktop(spec, sp.DEVNULL))
        # Writer asynchronously populates rulers and status bars after opening.
        # A spoken command would normally arrive well after this first update.
        if spec["app"] == "writer":
            time.sleep(1.0)
        elif spec.get("recent"):
            # Let the initial clipboard paste paint before taking a screenshot.
            time.sleep(0.2)
        yield send


@contextmanager
def model(name, device, threshold=0.0):
    if name.startswith("small-"):
        from workflow_small import Small

        yield None, Small(name, threshold)
        return
    if not re.fullmatch(r"policy-(?:flow|pages)[a-zA-Z0-9-]+", name):
        raise ValueError("expected a local editor adapter")
    if threshold:
        raise ValueError("confidence thresholds require a small model")
    with server(name, device, sp.DEVNULL) as (post, _, _):
        yield post, None


def review(support, planner=None):
    if support:
        from workflow_verifier import Review

        return Review(support, encoder=getattr(planner, "encoder", None))


@contextmanager
def engine(name, device, threshold=0.0, support=DEFAULT_SUPPORT):
    with ExitStack() as stack:
        try:
            post, planner = stack.enter_context(model(name, device, threshold))
            reader = stack.enter_context(closing(PageReader()))
            verifier = review(support, planner)
        except Exception as err:
            raise RuntimeError(
                f"Cannot load local workflow {name}. Check the model and verifier files."
            ) from err

        def command(send, instruction, recent, row, **kwargs):
            result = run(
                send,
                post,
                instruction,
                recent,
                row,
                reader=reader,
                planner=planner or propose,
                verifier=verifier,
                **kwargs,
            )
            if planner is not None:
                row["confidence"] = planner.confidence
            return result

        yield command, reader


def sample(editor, lang):
    if editor == "writer":
        return "Rejseplan\nRiga Bergen" if lang == "da" else "Travel plans\nRiga Bergen"
    if lang == "da":
        return "Noter fra mødet\nVi ses i Oslo fredag.\nKirsten tager toget til Paris."
    return "Meeting notes\nWe meet in Oslo on Friday.\nKirsten takes the train to Paris."
