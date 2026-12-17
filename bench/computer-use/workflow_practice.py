"""Try your own wording against real before and after frames. Never sends desktop input."""

import argparse
import json
import os
import time
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

from workflow_bench import load_policy, load_words, restore
from workflow_cards import cases
from workflow_control import check
from workflow_dialogue import GRID, TURN, dimensions_only
from workflow_policy import transcript

OUTCOMES = {
    "match": ("Matched the verified actions", "Matchede de afprøvede handlinger"),
    "different": ("Proposed other actions", "Foreslog andre handlinger"),
    "pause": ("Paused for a clearer command", "Har brug for en tydeligere kommando"),
    "skip": ("Skipped", "Sprunget over"),
}


def grade(policy, words, recent, reference, request, *, ask=False, answer=None):
    planner, review = policy
    if TURN.strip() in request:
        return "pause"
    screen = transcript(words)
    plan = planner.predict(request, recent, screen)
    response = request
    if plan == [GRID]:
        if answer is None:
            return "question" if ask else "pause"
        if not dimensions_only(answer):
            return "pause"
        response = answer
        request += TURN + answer
        plan = planner.predict(request, recent, screen)
        if "ctrl+F12" not in plan:
            return "pause"
    elif answer is not None:
        # A replay on another model must still ask before using the stored answer.
        return "pause"
    try:
        check(plan, response, recent, words, (1920, 1080))
    except ValueError:
        return "pause"
    if plan in (["?"], [GRID], ["."]) or (review and review(request, plan, {})):
        return "pause"
    return "match" if plan == reference else "different"


class Practice:
    def __init__(self, bundle):
        config = restore(bundle)
        self.folder = bundle / "exercises"
        self.tasks = {}
        for name, spec, plan, _ in cases():
            for suffix in (".json", "-before.png", "-after.png"):
                if "exercises/" + name + suffix not in config["sha256"]:
                    raise ValueError("Create a bundle with --practice on the lab machine")
            words = load_words(self.folder / (name + ".json"))
            self.tasks[name] = (words, spec["recent"], plan)
        self.policy = load_policy(bundle, config)
        self.digest = config["sha256"][config["model"] + ".onnx"]
        self.counts = Counter()

    def attempt(self, name, request, log=None, *, ask=False, answer=None):
        if name not in self.tasks or not isinstance(request, str) or len(request) > 1200:
            raise ValueError("Invalid exercise or command")
        if answer is not None and (not isinstance(answer, str) or len(answer) > 1200):
            raise ValueError("Invalid follow-up")
        start = time.perf_counter()
        request = request.strip()
        status = (
            grade(self.policy, *self.tasks[name], request, ask=ask, answer=answer)
            if request
            else "skip"
        )
        ms = round(1000 * (time.perf_counter() - start), 1)
        if status == "question":
            return status, ms
        if log is not None:
            log.write(
                json.dumps(
                    dict(
                        version=2,
                        task=name,
                        request=request,
                        answer=answer,
                        status=status,
                        model_sha256=self.digest,
                    ),
                    ensure_ascii=False,
                )
                + "\n"
            )
            log.flush()
        self.counts[status] += 1
        return status, ms

    def replay(self, path):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                item = json.loads(line)
                if item.get("version") not in (1, 2):
                    raise ValueError("Unsupported practice log")
                answer = item["answer"] if item["version"] == 2 else None
                status, ms = self.attempt(item["task"], item["request"], answer=answer)
                print(item["task"], status, ms, "ms")
        print(dict(self.counts))


def window(root, practice, lang, log):
    import tkinter as tk
    from tkinter import ttk

    from PIL import Image, ImageTk

    def tr(en, da):
        return da if lang == "da" else en

    names = list(practice.tasks)
    page = 0
    submitted = False
    pending = None
    ink, muted, accent = "#172b36", "#4b5c69", "#14665a"
    bg = "#f3f5f6"
    root.title(tr("Eckermann · Practice", "Eckermann · Øvelser"))
    root.configure(background=bg)
    area = tk.Frame(root, bg=bg, padx=24, pady=14)
    area.pack(fill="both", expand=True)
    area.columnconfigure(0, weight=1)

    def label(row, text="", color=ink, size=12, bold=False):
        w = tk.Label(
            area,
            text=text,
            anchor="w",
            fg=color,
            background=bg,
            font=("Helvetica", size, "bold" if bold else "normal"),
        )
        w.grid(row=row, column=0, sticky="ew", pady=2)
        return w

    heading = label(0, size=16, bold=True)
    info = label(1, color=muted)
    labels = [
        label(2, tr("Before", "Før"), accent, bold=True),
        label(4, tr("Goal", "Mål"), accent, bold=True),
    ]
    images = []
    for row in (3, 5):
        view = tk.Label(area, anchor="w", bg="white", bd=0, padx=0, pady=0)
        view.grid(row=row, column=0, sticky="ew", pady=(1, 5))
        images.append(view)
    message = label(6, color=muted)
    answer = tk.Text(
        area,
        height=2,
        width=32,
        wrap="word",
        font=("Helvetica", 14),
        padx=7,
        pady=4,
        foreground=ink,
        background="white",
        insertbackground=ink,
        highlightcolor=accent,
        borderwidth=1,
    )
    answer.grid(row=7, column=0, sticky="ew", pady=4)
    controls = ttk.Frame(area)
    controls.grid(row=8, column=0, sticky="e", pady=(6, 0))
    privacy = label(9, color=muted, size=10)
    privacy.configure(
        text=tr("Saving your words locally", "Gemmer dine ord lokalt")
        if log
        else tr("Local only · Your words are not saved", "Kun lokalt · Dine ord gemmes ikke")
    )

    def show():
        nonlocal submitted, pending
        submitted = False
        pending = None
        name = names[page]
        heading.configure(
            text=tr("Describe the change", "Beskriv ændringen") + f"     {page + 1} / {len(names)}"
        )
        recent = practice.tasks[name][1]
        info.configure(
            text=(
                tr("You just dictated the last line.", "Du har lige dikteret den sidste linje.")
                if recent
                else tr("The editor starts as shown below.", "Dokumentet ser ud som vist herunder.")
            )
        )
        width = min(780, max(340, root.winfo_screenwidth() - 100))
        height = max(64, min(226, (root.winfo_screenheight() - 408) // 2))
        for view, suffix in zip(images, ("before", "after")):
            with Image.open(practice.folder / f"{name}-{suffix}.png") as shot:
                scale = min(width / shot.width, height / shot.height, 1.8)
                pic = shot.resize(
                    (round(shot.width * scale), round(shot.height * scale)),
                    Image.Resampling.LANCZOS,
                )
                view.image = ImageTk.PhotoImage(pic)
                view.configure(image=view.image)
        answer.configure(state="normal")
        answer.delete("1.0", "end")
        answer.focus_set()
        message.configure(
            text=tr(
                "Type or dictate a command in your own words.",
                "Skriv eller diktér en kommando med dine egne ord.",
            ),
            fg=muted,
        )
        submit.configure(text=tr("Check", "Tjek"))
        skip.configure(state="normal")

    def advance():
        nonlocal page
        page += 1
        if page < len(names):
            show()
            return
        heading.configure(text=tr("Practice complete", "Øvelserne er færdige"))
        info.configure(
            text=tr(
                "Compared with verified actions. No input was sent.",
                "Sammenlignet med afprøvede handlinger. Intet blev udført.",
            )
        )
        for w in (*images, *labels, answer, message, controls):
            w.grid_remove()
        for i, (status, pair) in enumerate(OUTCOMES.items()):
            label(2 + i, f"{practice.counts[status]:2d}    " + tr(*pair), size=14)
        ttk.Button(area, text=tr("Close", "Luk"), command=root.destroy).grid(
            row=8, column=0, sticky="e"
        )
        root.bind("<Return>", lambda _: root.destroy())

    def check_answer(event=None, skipped=False):
        nonlocal submitted, pending
        if submitted:
            advance()
            return
        phrase = "" if skipped else answer.get("1.0", "end-1c").strip()
        if not skipped and not 0 < len(phrase) <= 1200:
            message.configure(
                text=tr("Enter a command up to 1,200 characters.", "Brug mellem 1 og 1.200 tegn.")
            )
            return
        status, ms = practice.attempt(
            names[page], pending or phrase, log, ask=True, answer=phrase if pending else None
        )
        if status == "question":
            pending = phrase
            message.configure(
                text=tr("How many rows and columns?", "Hvor mange rækker og kolonner?"),
                fg=accent,
            )
            answer.delete("1.0", "end")
            answer.focus_set()
            submit.configure(text=tr("Answer", "Svar"))
            return
        submitted = True
        if skipped:
            advance()
            return
        message.configure(
            text=tr(*OUTCOMES[status]) + f"   ·   {ms} ms", fg=accent if status == "match" else ink
        )
        answer.configure(state="disabled")
        skip.configure(state="disabled")
        submit.configure(text=tr("Continue", "Videre"))

    skip = ttk.Button(
        controls, text=tr("Skip", "Spring over"), command=lambda: check_answer(skipped=True)
    )
    skip.pack(side="left")
    submit = ttk.Button(controls, command=check_answer)
    submit.pack(side="left")

    def key(event):
        if event.keysym == "Tab":
            event.widget.tk_focusNext().focus_set()
        else:
            check_answer()
        return "break"

    answer.bind("<Return>", key)
    answer.bind("<Tab>", key)
    root.bind("<Escape>", lambda _: root.destroy())
    show()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--lang", choices=["da", "en"], default="en")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument(
        "--save-phrases", type=Path, help="Store commands locally in a new private file"
    )
    inputs.add_argument(
        "--review", type=Path, help="Rescore a local practice file without a window"
    )
    args = parser.parse_args()
    os.umask(0o077)
    practice = Practice(args.bundle)
    if args.review:
        practice.replay(args.review)
        return
    import tkinter as tk

    root = tk.Tk()
    with (
        args.save_phrases.open("x", encoding="utf-8") if args.save_phrases else nullcontext() as log
    ):
        window(root, practice, args.lang, log)
        root.mainloop()


if __name__ == "__main__":
    main()
