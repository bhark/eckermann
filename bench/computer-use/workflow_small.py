"""A single CPU pass predicts physical actions and points into the input for open vocabulary text."""

import hashlib
import re
from collections import Counter
from functools import lru_cache

import numpy as np

from workflow_dialogue import GRID
from workflow_policy import KEYS, transcript
from workflow_sources import WORK

TOKENS = re.compile(r"[^\W_]+|[^\s]")
BUCKETS = 16384
LENGTH = 208
ACTIONS = 20
COPY = ("@0", "@1", "@2", "=")
VOCAB = ("", "?", ".", *COPY, *sorted(KEYS), GRID)
FEATURES = 13


@lru_cache(maxsize=16384)
def bucket(word):
    return (
        int.from_bytes(hashlib.blake2s(word.encode(), digest_size=4).digest(), "big") % BUCKETS + 1
    )


def tokens(request, recent, screen):
    parts = [TOKENS.findall(s) for s in [request, recent, *screen]]
    counts = [
        Counter(w.casefold() for line in chunk for w in line)
        for chunk in [parts[:1], parts[1:2], parts[2:]]
    ]
    words = []
    features = []
    if not parts[0] or len(parts[0]) > 100:
        raise ValueError("request length")
    for group, part in enumerate(parts):
        if len(words) >= LENGTH:
            break
        for j, word in enumerate(part[: LENGTH - len(words)]):
            key = word.casefold()
            words.append((group, word))
            features.append(
                [
                    bucket(key),
                    min(group, 2) + 1,
                    min(32, j) + 1,
                    int(j == len(part) - 1),
                    int(word[0].isupper()),
                    int(word.isdecimal()),
                    int(word.isalpha()),
                    min(len(word), 12) / 12,
                    *(min(2, c[key]) for c in counts),
                    min(1.0, group / 18),
                    min(1.0, (len(part) - 1 - j) / 10),
                ]
            )
    return words, np.asarray(features, dtype=np.float32)


def labels(steps, words):
    if not 0 < len(steps) < ACTIONS:
        raise ValueError("unsupported action count")
    result = np.full((ACTIONS, 3), -100, dtype=np.int64)
    for i, step in enumerate(steps):
        if step.startswith(("@", "=")):
            op, text = step.split(" ", 1) if step.startswith("@") else ("=", step[1:])
            phrase = text.split()
            for j, (group, word) in enumerate(words):
                if word == phrase[0] and words[j : j + len(phrase)] == [(group, s) for s in phrase]:
                    result[i] = VOCAB.index(op), j, j + len(phrase) - 1
                    break
            else:
                raise ValueError("no source span")
        else:
            result[i, 0] = VOCAB.index(step)
    result[len(steps), 0] = 0
    return result


def roles(request, steps):
    """Mark only unambiguous spans in the command. Do not train on conflicting labels."""
    words = TOKENS.findall(request)
    labels = [False] * len(words)
    for step in steps:
        if not step.startswith("="):
            continue
        value = TOKENS.findall(step[1:])
        starts = [i for i in range(len(words)) if words[i : i + len(value)] == value]
        if len(starts) != 1 or not value:
            return None
        start = starts[0]
        labels[start : start + len(value)] = [True] * len(value)
    return tuple(labels)


def decode(outputs, words):
    if len(outputs) not in (3, 4):
        raise ValueError("unexpected policy outputs")
    actions, starts, ends = (a.argmax(-1) for a in outputs[:3])
    plan = []
    confidence = 1.0
    for i, action in enumerate(actions):
        op = VOCAB[action]
        confidence = min(confidence, float(outputs[0][i, action]))
        if not op:
            if not plan:
                raise ValueError("empty plan")
            return plan, confidence
        if op in COPY:
            j, k = starts[i], ends[i]
            if j > k or k >= len(words) or words[j][0] != words[k][0]:
                raise ValueError("invalid span")
            if op == "=" and len(outputs) == 4:
                # The optional fourth output sees the unmasked command only.
                # Veto strong disagreement on any word of the requested text.
                if (
                    words[j][0] != 0
                    or k >= len(outputs[3])
                    or not np.all(outputs[3][j : k + 1] >= 0.05)
                ):
                    raise ValueError("unsupported replacement wording")
            confidence = min(confidence, float(outputs[1][i, j]), float(outputs[2][i, k]))
            op += ("" if op == "=" else " ") + " ".join(w for _, w in words[j : k + 1])
        plan.append(op)
    raise ValueError("unterminated plan")


class Small:
    def __init__(self, name, threshold=0.0, *, folder=WORK, language=None):
        import onnxruntime as rt

        if not re.fullmatch(r"small-[a-zA-Z0-9-]+", name):
            raise ValueError("invalid model name")
        if not 0 <= threshold <= 1:
            raise ValueError("invalid confidence threshold")
        opts = rt.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self.session = rt.InferenceSession(
            str(folder / (name + ".onnx")), opts, providers=["CPUExecutionProvider"]
        )
        self.encoder = None
        if len(self.session.get_inputs()) == 2:
            from workflow_verifier import Encoder, inference_path

            self.encoder = Encoder(path=language or inference_path())
        self.threshold = threshold
        self.confidence = None

    def predict(self, instruction, recent, screen):
        self.confidence = None
        try:
            words, x = tokens(instruction, recent[-350:], screen)
            inputs = {"features": x[None]}
            if self.encoder:
                from workflow_features import aligned

                inputs["language"] = next(aligned(self.encoder, [instruction]))[None]
            outputs = self.session.run(None, inputs)
            plan, self.confidence = decode([a[0] for a in outputs], words)
        except ValueError:
            return ["?"]
        return plan if self.confidence >= self.threshold else ["?"]

    def __call__(self, post, instruction, recent, image, words, memory):
        return self.predict(instruction, recent, transcript(words))
