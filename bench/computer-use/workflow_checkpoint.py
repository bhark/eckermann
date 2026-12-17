"""Export a recoverable intermediate adapter for evaluation without changing optimizer state."""

import argparse
import os
import shutil

import torch
from safetensors.torch import save_file

from workflow_sources import ROOT, WORK

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True)
    p.add_argument("--name", required=True)
    args = p.parse_args()
    if any(not s.replace("-", "").isalnum() for s in (args.base, args.name)):
        p.error("Expected simple names")
    os.umask(0o077)
    snap = torch.load(WORK / f"resume-{args.name}.pt", map_location="cpu", weights_only=True)
    adapter = ROOT / f"policy-{args.name}-step-{snap['seen']}"
    adapter.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / args.base / "adapter_config.json", adapter / "adapter_config.json")
    save_file(snap["model"], adapter / "adapter_model.safetensors", metadata={"format": "pt"})
    print(adapter.name)
