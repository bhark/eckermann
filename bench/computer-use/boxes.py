"""Measure reference and CPU ONNX localization on the same recorded screen."""

import argparse
import base64
import io
import json
import sys
import time

import torch
from PIL import Image
from transformers import AutoModel

from fetch import ROOT


def onnx_slots(engine):
    import numpy as np
    import onnxruntime as rt

    path = ROOT / "models/d1-2B-ONNX/onnx"
    options = rt.SessionOptions()
    options.intra_op_num_threads = 6

    def load(name):
        return rt.InferenceSession(
            str(path / (name + ".onnx")), options, providers=["CPUExecutionProvider"]
        )

    vision, decoder = map(load, ["vision_encoder_q8", "decoder_q4"])

    def slots(seqs, batch, positions, pointer):
        if pointer or len(batch) != 1:
            raise ValueError("This adapter expects a single visual grounding request")
        ids, _, media = engine._rows(seqs, batch)
        _, h, w = media["image_grid_thw"][0].tolist()
        patches = media["pixel_values"].numpy().reshape(h // 2, w // 2, 2, 2, 1536)
        (image,) = vision.run(None, {"pixel_values": patches})
        inputs = dict(
            input_ids=ids.numpy(),
            attention_mask=np.ones_like(ids.numpy()),
            position_ids=np.arange(ids.size(1), dtype=np.int64)[None, :],
            image_features=image,
            video_features=np.empty((0, 2048), dtype=np.float32),
            question_ids=np.array([seqs[batch[0]][4]], dtype=np.int64),
            slot_positions=np.array([s[3] for s in positions], dtype=np.int64),
        )
        (logits,) = decoder.run(["logits"], inputs)
        return torch.from_numpy(logits).log_softmax(-1), None

    return slots


def serve():
    # Build just the checkpoint's tokenizer, question packer and calibration.
    # No reference language model weights are needed for the ONNX path.
    import importlib

    from transformers import AutoConfig, AutoTokenizer

    directory = ROOT / "models/d1-2B-ONNX"
    sys.path.insert(0, str(directory.parent))
    pkg = directory.name
    importlib.import_module(pkg + ".lfm3")
    cls = importlib.import_module(pkg + ".runner").SystemOne
    calibration = importlib.import_module(pkg + ".calibration").Calibration
    shell = torch.nn.Module()
    shell.config = AutoConfig.from_pretrained(
        directory, trust_remote_code=True, local_files_only=True
    )
    engine = cls(
        model=shell,
        tokenizer=AutoTokenizer.from_pretrained(directory),
        device="cpu",
        calibration=calibration.load(directory / "calibration.json"),
    )
    engine._slot_logits = onnx_slots(engine)
    print("ready", flush=True)
    for line in sys.stdin:
        data = json.loads(line)
        image = Image.open(io.BytesIO(base64.b64decode(data["image"])))
        result = engine.system_one(data["state"], data["questions"], media=[image])
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        torch.set_num_threads(6)
        serve()
        sys.exit()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("image")
    p.add_argument("target", nargs="+")
    args = p.parse_args()
    torch.set_num_threads(6)
    im = Image.open(args.image).convert("RGB")
    model = AutoModel.from_pretrained(
        ROOT / "models/d1-2B", trust_remote_code=True, local_files_only=True, dtype=torch.float32
    )
    for backend in ("reference", "onnx"):
        if backend == "onnx":
            model.engine._slot_logits = onnx_slots(model.engine)
        for target in args.target:
            start = time.monotonic()
            result = model.system_one(
                None, {"target": {"type": "box", "instructions": target}}, media=[im]
            )
            print(
                backend,
                target,
                result["answers"]["target"],
                round((time.monotonic() - start) * 1000),
                flush=True,
            )
