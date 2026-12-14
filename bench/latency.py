r"""Summarize one or more real-time replays, skipping the first clip of each run.

From the repository root, with the Danish models already downloaded and 16 kHz
mono WAVs. The JSON lines include the transcript, so keep them local.

    bun install --frozen-lockfile
    bun run build
    models="$HOME/Library/Application Support/dk.forn.eckermann/models"
    mkdir -p bench/runs
    cargo run --release --manifest-path src-tauri/Cargo.toml --example latency -- \
        "$models" warmup.wav clips/*.wav > bench/runs/after.jsonl
    python3 bench/latency.py bench/runs/after.jsonl

To hear the audio alongside the preview and page, insert --trace before
"$models" in the cargo command. Run bun run dev and open /bench/overlay.html.
Select the JSONL file and the matching WAV files together. A trace contains
every tentative reading and edit, including words later corrected or deleted.

For comparison, copy the same latency.rs into the older checkout's examples
and run it on the same clips. The example uses the real pipeline, a simulated
300 ms clipboard hold and an in-memory document. Times end at dispatch.

The original two runs used Danish FLEURS test.tsv (one-based row numbers,
WAV name in column two). Each started with row 3 as the warm-up. The first
used rows 1 through 14, the second used one reading per sentence from rows
25, 28, 30, 33, 36, 37, 40, 43, 46, 49, 51, 53, 55 and 58. The independent
batch used rows 61, 64, 67, 70, 73, 76, 79, 82, 84, 87, 90, 93, 94 and 97.
"""

import json
import math
import statistics
import sys
from pathlib import Path


def report(name, values):
    values = sorted(values)
    if values:
        p90 = values[math.ceil(0.9 * len(values)) - 1]
        print(f"{name:28} {len(values):5} {statistics.median(values):8.1f} {p90:7}")
    else:
        print(f"{name:28}     0")


def main(paths):
    rows = []
    for path in paths:
        lines = Path(path).read_text().splitlines()
        if len(lines) < 2:
            sys.exit(f"{path} needs a warm-up and at least one measured clip")
        rows.extend(json.loads(line) for line in lines[1:])
    title = f"{len(rows)} clips (ms)"
    print(f"{title:28} {'n':>5} {'median':>8} {'p90':>7}")
    report("First nonempty preview", (r["previews"][0] for r in rows if r["previews"]))
    gaps = (b - a for r in rows for a, b in zip(r["previews"], r["previews"][1:]))
    report("Gap between changed previews", gaps)
    report("First edit", (r["pastes"][0] for r in rows if r["pastes"]))
    report("First word retained", (r["retained"] for r in rows if r.get("retained") is not None))
    # Separate the wait for the first edit and the final correction from the
    # gaps between edits while dictation continues.
    live = [
        b - a for r in rows for a, b in zip(r["pastes"], r["pastes"][1:]) if b <= r["stop"]
    ]
    report("Gap between live edits", live)
    report("Stop to last edit", (r["pastes"][-1] - r["stop"] for r in rows if r["pastes"]))
    print(sum(gap >= 1000 for gap in live), "live edit gaps of at least one second")
    edits = sum(len(r["pastes"]) for r in rows)
    print(sum(r["deleted"] for r in rows), "characters deleted in", edits, "edits")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
