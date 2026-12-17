"""Measure local planning on saved lab screens. The benchmark cannot dispatch actions."""

import argparse
import base64
import hashlib
import json
import os
import platform
import resource
import shutil
import subprocess as sp
import tempfile
import time
from contextlib import ExitStack, closing
from pathlib import Path

import numpy as np
from PIL import Image

from fetch import MODELS, ROOT, digest
from reading import Word, decode
from workflow_control import check
from workflow_dialogue import GRID
from workflow_light import ASSETS
from workflow_policy import transcript
from workflow_read import PageReader
from workflow_small import Small
from workflow_sources import WORK
from workflow_verifier import Encoder, Review, inference_path

# Fixed synthetic examples for timing. No scored tasks, clipboard, speech or private documents.
SAMPLES = [
    (
        "pad",
        "Delivery notes\nThe flight departs from Oslo.\nMeet in Rome.",
        "",
        ["Change Oslo to Berlin", "Select Rome", "Don't change anything"],
    ),
    (
        "geany",
        "Togplan",
        "\nVi ses i Kolding på torsdag.",
        ["Ret Kolding til Odense", "Fortryd det jeg lige sagde", "Markér hele teksten"],
    ),
    (
        "writer",
        "Trip report\nOur team left from Bristol at noon.\nField notes\nWe first visited Madrid. Others stayed in Lisbon.",
        "",
        [
            "Split the final paragraph between the sentences. Make the line above it a heading and put a table below it with three rows and four columns.",
            "Insert a table with three cells and four columns",
            "Lav anden linje om til overskrift to",
        ],
    ),
]


def checksum(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def pack_runner(folder):
    """Include just the local runner and its imports. Never copy a working tree or run logs."""
    lab = Path(__file__).resolve().parent
    scripts = folder / "lab"
    scripts.mkdir()
    modules = (
        "agent document_control fetch page_policy reading workflow_bench workflow_cards "
        "workflow_control workflow_dialogue workflow_features workflow_light workflow_policy "
        "workflow_practice workflow_read workflow_small workflow_sources workflow_verifier "
        "speech_stream workflow_voice_bench"
    )
    for name in modules.split():
        shutil.copyfile(lab / (name + ".py"), scripts / (name + ".py"))
    shutil.copyfile(lab / "models.json", scripts / "models.json")
    shutil.copyfile(lab / "LAPTOP.md", folder / "README.md")


def make(name, support, practice=False, recordings=False):
    # Only creation needs the Linux guest. Never package screen traces supplied by a user.
    from desktop import desktop

    planner = Small(name)
    parent = ROOT / "portable"
    parent.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=parent, prefix=name + "-"))
    shutil.copyfile(WORK / (name + ".onnx"), folder / (name + ".onnx"))
    if support:
        shutil.copyfile(WORK / "support.npz", folder / "support.npz")
    if planner.encoder or support:
        language = inference_path()
        files = (
            dict.fromkeys(ASSETS) if language.name == "mapped" else MODELS["multilingual"]["files"]
        )
        for path, sha in files.items():
            src = language / path
            if sha and digest(src, sha) != sha:
                raise ValueError(f"Incorrect multilingual asset {path}")
            dest = folder / "language" / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    with closing(PageReader()) as reader:
        for app, doc, recent, _ in SAMPLES:
            with desktop(dict(app=app, doc=doc, recent=recent), sp.DEVNULL) as send:
                frame = send(width=1920)
            (folder / f"{app}.jpg").write_bytes(base64.b64decode(frame["image"]))
            words = reader(decode(frame))
            (folder / f"{app}.json").write_text(json.dumps([vars(w) for w in words]))
    if practice:
        from workflow_cards import build

        build(folder / "exercises")
        pack_runner(folder)
        if recordings:
            from workflow_voice_bench import make as make_recordings

            make_recordings(folder)
    hashes = {str(p.relative_to(folder)): checksum(p) for p in folder.rglob("*") if p.is_file()}
    manifest = dict(version=1, model=name, support=support, sha256=hashes)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(folder)


def restore(folder):
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest["version"] != 1:
        raise ValueError("Unsupported timing bundle")
    for path, sha in manifest["sha256"].items():
        candidate = (folder / path).resolve()
        if not candidate.is_relative_to(folder.resolve()) or checksum(candidate) != sha:
            raise ValueError("Damaged timing bundle")
    return manifest


def load_policy(folder, config):
    name, minimum = config["model"], config["support"]
    language = folder / "language"
    planner = Small(name, folder=folder, language=language)
    review = (
        Review(minimum, encoder=planner.encoder or Encoder(path=language), folder=folder)
        if minimum
        else None
    )
    return planner, review


def load_words(path):
    saved = json.loads(path.read_text())
    return [Word(w["text"], tuple(w["box"]), w["confidence"], tuple(w["line"])) for w in saved]


def run(folder, repeat, ocr):
    config = restore(folder)
    name, minimum = config["model"], config["support"]
    start = time.perf_counter()
    planner, review = load_policy(folder, config)
    samples = []
    with ExitStack() as stack:
        reader = stack.enter_context(closing(PageReader())) if ocr else None
        for app, _, recent, requests in SAMPLES:
            with Image.open(folder / f"{app}.jpg") as image:
                screen = image.convert("RGB")
            words = load_words(folder / f"{app}.json")
            samples.extend((screen, words, request, recent) for request in requests)
        load = 1000 * (time.perf_counter() - start)
        timings = []
        cpu = time.process_time()
        for iteration in range(repeat + 1):
            outcomes = []
            for image, words, request, recent in samples:
                t0 = time.perf_counter()
                if reader:
                    words = reader(image)
                t1 = time.perf_counter()
                steps = planner.predict(request, recent, transcript(words))
                t2 = time.perf_counter()
                try:
                    check(steps, request, recent, words, image.size)
                    if steps in (["?"], [GRID], ["."]):
                        status = "no input"
                    elif review and review(request, steps, {}):
                        status = "veto"
                    else:
                        status = "proposal"
                except ValueError:
                    status = "blocked"
                t3 = time.perf_counter()
                outcomes.append((steps, status))
                if iteration:
                    timings.append([t1 - t0, t2 - t1, t3 - t2, t3 - t0])
            if not iteration:
                reference = outcomes
                cpu = time.process_time()
            elif reference != outcomes:
                raise RuntimeError("Run produced inconsistent decisions")
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    scale = 1024**2 if platform.system() == "Darwin" else 1024
    stats = np.percentile(np.array(timings) * 1000, [50, 95], axis=0).T
    return dict(
        model=name,
        platform=platform.system(),
        machine=platform.machine(),
        support=minimum,
        ocr=ocr,
        trial_count=len(timings),
        load_ms=round(load, 2),
        p50_p95_ms=dict(zip(("ocr", "plan", "checks", "total"), stats.round(2).tolist())),
        process_cpu_ms_per_sample=round(1000 * (time.process_time() - cpu) / len(timings), 2),
        peak_rss_mib=round(peak / scale, 1),
        decisions=[v for _, v in reference],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--make", metavar="MODEL", help="Collect timing fixtures on Linux")
    source.add_argument("--bundle", type=Path, help="Use a trusted local benchmark folder")
    p.add_argument("--support", type=float, default=None, help="Include a verifier in a new bundle")
    p.add_argument("--repeat", type=int, default=20)
    p.add_argument("--practice", action="store_true", help="Include before and after exercises")
    p.add_argument("--recordings", action="store_true", help="Include synthetic command WAVs")
    p.add_argument(
        "--ocr",
        action="store_true",
        help="Reread each screenshot instead of reusing its saved word boxes",
    )
    args = p.parse_args()
    if args.practice and not args.make:
        p.error("Use --practice when making a new bundle")
    if args.recordings and not args.practice:
        p.error("Use --recordings with --practice")
    if args.repeat < 1 or (
        args.support is not None and (not args.make or not 0 <= args.support <= 1)
    ):
        p.error(
            "Expected a positive repeat count and optional support from zero to one when making a bundle"
        )
    os.umask(0o077)
    if args.make:
        make(args.make, args.support or 0, args.practice, args.recordings)
    else:
        print(json.dumps(run(args.bundle, args.repeat, args.ocr), indent=2))
