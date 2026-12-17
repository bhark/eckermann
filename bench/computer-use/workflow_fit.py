"""Fit either a general action adapter or a short-plan editor on the local GPU."""

import argparse
import hashlib
import os
import random

import torch
from peft import PeftModel, get_peft_model_state_dict, set_peft_model_state_dict
from transformers import AutoModelForMultimodalLM, AutoProcessor

from fetch import ROOT
from train import application_rows, expanded_rows, fit, intention_rows
from workflow_replay import human_rows


def mix(rng, source, n):
    examples = list(source)
    if n and not examples:
        raise ValueError("Missing replay data")
    return rng.sample(examples, min(len(examples), n))


def train(args):
    torch.manual_seed(42)
    rng = random.Random(42)
    data = []
    if args.human:
        data.extend(human_rows())
        print("human examples", len(data), flush=True)
        if not data:
            raise ValueError("Collect the offline examples first")
    if args.general:
        data += mix(rng, application_rows(), args.general // 4)
        data += mix(rng, intention_rows(rng), args.general // 2)
        data += mix(rng, expanded_rows(10000, rng), args.general // 4)
    if args.pages or args.recent or args.rich or args.dictated:
        from workflow_data import rows

        data.extend(
            rows(
                args.pages,
                args.recent,
                args.rich,
                refreshed=args.refreshed,
                augment=args.augment,
                dictated=args.dictated,
            )
        )
    if not data:
        raise ValueError("Choose a training distribution")
    print("training", args.name, "base", args.base, len(data), "examples", flush=True)
    path = ROOT / "models/controller"
    processor = AutoProcessor.from_pretrained(path)
    processor.tokenizer.padding_side = "left"
    model = AutoModelForMultimodalLM.from_pretrained(path, dtype=torch.bfloat16).cuda()
    model = PeftModel.from_pretrained(model, ROOT / args.base, is_trainable=True)
    model.train()
    optimizer = torch.optim.AdamW(
        (p for p in model.parameters() if p.requires_grad), lr=args.lr, fused=True
    )
    # The same seeded shuffle can be replayed after a machine interruption.
    path = ROOT / "workflows" / f"resume-{args.name}.pt"
    digest = hashlib.sha256(args.base.encode())
    for item in data:
        digest.update(repr(item).encode())
    fingerprint = digest.hexdigest()
    offset = 0
    if args.resume:
        state = torch.load(path, map_location="cpu", weights_only=True)
        if state["fingerprint"] != fingerprint or state["seen"] >= args.epochs * len(data):
            raise ValueError("Mismatched or already complete checkpoint")
        set_peft_model_state_dict(model, state["model"])
        optimizer.load_state_dict(state["optimizer"])
        torch.set_rng_state(state["torch"])
        torch.cuda.set_rng_state(state["cuda"])
        offset = state["seen"]
        print("resume at", offset, flush=True)
        del state
    last = offset

    def save(seen):
        nonlocal last
        if seen - last < args.checkpoint or seen == args.epochs * len(data):
            return
        tmp = path.with_suffix(".tmp")
        torch.save(
            dict(
                model=get_peft_model_state_dict(model),
                optimizer=optimizer.state_dict(),
                torch=torch.get_rng_state(),
                cuda=torch.cuda.get_rng_state(),
                fingerprint=fingerprint,
                seen=seen,
            ),
            tmp,
        )
        tmp.replace(path)
        last = seen

    fit(
        model,
        processor,
        optimizer,
        data,
        rng,
        args.name,
        args.epochs,
        args.batch,
        skip=offset,
        checkpoint=save if args.checkpoint else None,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--refreshed", action="store_true")
    p.add_argument("--augment", action="store_true")
    p.add_argument("--name", required=True)
    p.add_argument("--base", default="policy-intent-1")
    p.add_argument("--human", action="store_true")
    p.add_argument("--general", type=int, default=0, help="Number of general action replay rows")
    p.add_argument("--pages", type=int, default=0)
    p.add_argument("--dictated", type=int, default=0)
    p.add_argument("--rich", type=int, default=0)
    p.add_argument("--recent", type=int, default=0)
    p.add_argument("--lr", type=float, default=0.00006)
    p.add_argument("--batch", type=int, default=6)
    p.add_argument("--epochs", type=int, default=1)
    p.add_argument("--resume", action="store_true")
    p.add_argument(
        "--checkpoint", type=int, default=0, help="Save restart state after this many examples"
    )
    args = p.parse_args()
    os.umask(0o077)
    if (
        any(not name.replace("-", "").isalnum() for name in (args.name, args.base))
        or min(args.epochs, args.batch) < 1
        or min(args.checkpoint, args.general, args.pages, args.rich, args.recent) < 0
    ):
        p.error("Expected simple names and positive sizes")
    train(args)
