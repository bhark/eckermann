"""Fine-tune a compact controller on verified visual demonstrations."""

import argparse
import json
import random
import time

import torch
from peft import LoraConfig, PeftModel, get_peft_model
from PIL import Image
from transformers import AutoModelForMultimodalLM, AutoProcessor

from fetch import ROOT
from policy import messages, samples
from policy import prompt as make_prompt


def records(count):
    for i in range(count):
        folder = ROOT / "learning" / f"{i:06d}"
        path = folder / "record.json"
        if not path.is_file():
            raise FileNotFoundError(f"Missing {path}. Rerun demonstrations.py --count {count}")
        yield folder, json.loads(path.read_text())


def rows(count):
    for folder, item in records(count):
        for i, (prompt, action) in enumerate(samples(item)):
            yield (
                folder / f"{i}.jpg",
                prompt,
                json.dumps(action, ensure_ascii=False, separators=(",", ":")),
            )


def batch(processor, group):
    texts = []
    images = []
    sizes = []
    for path, prompt, answer in group:
        prefix = processor.apply_chat_template(
            messages(dict(type="image"), prompt),
            tokenize=False,
            enable_thinking=False,
            add_generation_prompt=True,
        )
        suffix = answer + "<|im_end|>"
        sizes.append(len(processor.tokenizer.encode(suffix, add_special_tokens=False)))
        texts.append(prefix + suffix)
        images.append(Image.open(path).convert("RGB").resize((448, 256)))
    inputs = processor(images=images, text=texts, padding=True, return_tensors="pt").to("cuda")
    inputs["pixel_values"] = inputs.pixel_values.bfloat16()
    target = inputs.input_ids[:, -max(sizes) :].clone()
    for row, n in zip(target, sizes):
        row[:-n] = -100
    return inputs, target


def expanded_rows(count, rng):
    # Sample one step per trajectory for each epoch, with extra stopping examples.
    for folder, item in records(count):
        actions = item["actions"]
        if actions == [dict(op="key", key="ctrl+z")]:
            item["instruction"] = rng.choice(
                [
                    item["instruction"],
                    "No, undo that.",
                    "Get rid of my last addition.",
                    "Actually, forget the last part.",
                    "Cancel the change I just made.",
                    "Please delete the words I added.",
                    "Remove my most recent paragraph.",
                    "I don't want that after all.",
                    "Put it back the way it was.",
                    "Det sidste skal væk.",
                    "Fortryd lige det der.",
                    "Nej, om igen.",
                    "Fjern det jeg lige sagde.",
                    "Gendan den tidligere udgave.",
                    "Det sidste afsnit skal ud.",
                    "Det blev forkert, fortryd.",
                    "Slet venligst min sidste tilføjelse.",
                    "Rul min seneste ændring tilbage.",
                ]
            )
        steps = list(enumerate(samples(item)))
        selected = steps if actions == [dict(op="key", key="ctrl+z")] else [rng.choice(steps)]
        for i, (query, act) in selected:
            yield (
                folder / f"{i}.jpg",
                query,
                json.dumps(act, ensure_ascii=False, separators=(",", ":")),
            )
        if item["index"] % 20 == 0:
            cmd, question = rng.choice(
                [
                    ("Change it.", "Which part?"),
                    ("Ret lige noget.", "Hvilken del?"),
                    ("Do the thing.", "What should I change?"),
                    ("Lav det om.", "Hvad skal ændres?"),
                ]
            )
            yield (
                folder / "0.jpg",
                make_prompt(cmd, "", []),
                json.dumps(
                    dict(op="ask", text=question), ensure_ascii=False, separators=(",", ":")
                ),
            )


def application_rows():
    for path in sorted((ROOT / "applications").glob("*/record.json")):
        record = json.loads(path.read_text())
        for lang in ("instruction", "da"):
            item = {**record, "instruction": record[lang]}
            for i, (query, act) in enumerate(samples(item)):
                yield (
                    path.parent / f"{i}.jpg",
                    query,
                    json.dumps(act, ensure_ascii=False, separators=(",", ":")),
                )


def intention_rows(rng):
    from intentions import records as matched

    for folder, item in matched():
        # A previous select-all leaves exactly the same state as the disturbed fixture.
        if item["setup"] == ["ctrl+a"] and rng.random() < 0.5:
            previous = json.loads((folder.parent / "select" / "record.json").read_text())
            item["memory"] = [
                dict(request=previous["instruction"], actions=previous["actions"], outcome="done")
            ]
        for i, (query, act) in enumerate(samples(item)):
            yield (
                folder / f"{i}.jpg",
                query,
                json.dumps(act, ensure_ascii=False, separators=(",", ":")),
            )


def train(count, epochs, size, mixed, intentions=False):
    torch.manual_seed(42)
    rng = random.Random(42)
    path = ROOT / "models/controller"
    processor = AutoProcessor.from_pretrained(path)
    processor.tokenizer.padding_side = "left"
    model = AutoModelForMultimodalLM.from_pretrained(path, dtype=torch.bfloat16).cuda()
    config = LoraConfig(
        r=16,
        lora_alpha=32,
        target_modules=r".*language_model.layers.\d+\.(self_attn\.(q_proj|k_proj|v_proj|o_proj)|mlp\.(up_proj|down_proj|gate_proj))",
    )
    if mixed or intentions:
        base = "mixed" if intentions else str(count)
        model = PeftModel.from_pretrained(model, ROOT / f"policy-{base}-1", is_trainable=True)
    else:
        model = get_peft_model(model, config)
    model.train()
    model.print_trainable_parameters()
    optimizer = torch.optim.AdamW(
        (p for p in model.parameters() if p.requires_grad),
        lr=0.0001 if mixed or intentions else 0.0002,
        fused=True,
    )
    data = list(rows(count) if count <= 1000 else expanded_rows(count, rng))
    if intentions:
        apps = list(application_rows())
        if not apps:
            raise ValueError("Collect application demonstrations first")
        data = (
            rng.sample(data, 800)
            + rng.sample(apps, min(len(apps), 600))
            + list(intention_rows(rng))
        )
    elif mixed:
        apps = list(application_rows())
        if not apps:
            raise ValueError("Collect application demonstrations first")
        data = rng.sample(data, min(len(data), len(apps))) + apps
    if not data:
        raise ValueError("No verified examples")
    print("steps", len(data), flush=True)
    start = time.monotonic()
    for epoch in range(epochs):
        rng.shuffle(data)
        for i in range(0, len(data), size):
            inputs, target = batch(processor, data[i : i + size])
            optimizer.zero_grad(set_to_none=True)
            out = model(**inputs, use_cache=False, logits_to_keep=target.size(1) + 1)
            logits = out.logits[:, :-1].float()
            loss = torch.nn.functional.cross_entropy(logits.flatten(0, 1), target.flatten())
            if not torch.isfinite(loss):
                raise ValueError("nonfinite loss")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            if i % (10 * size) == 0:
                print(
                    epoch,
                    i,
                    round(loss.item(), 4),
                    round(time.monotonic() - start, 1),
                    torch.cuda.max_memory_allocated() // 2**20,
                    flush=True,
                )
        name = "intent" if intentions else "mixed" if mixed else str(count)
        model.save_pretrained(ROOT / f"policy-{name}-{epoch + 1}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--count", type=int, default=1000)
    p.add_argument("--epochs", type=int, default=1)
    p.add_argument("--batch", type=int, default=8)
    continuation = p.add_mutually_exclusive_group()
    continuation.add_argument(
        "--intentions",
        action="store_true",
        help="Continue mixed training with matched requests and recovery examples",
    )
    continuation.add_argument(
        "--mixed",
        action="store_true",
        help="Continue a saved adapter on app demonstrations and matched editor replay",
    )
    a = p.parse_args()
    train(a.count, a.epochs, a.batch, a.mixed, a.intentions)
