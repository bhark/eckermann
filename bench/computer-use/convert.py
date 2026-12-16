"""Export the trained language adapter without a multi-token prediction head."""

import runpy
import sys

from fetch import ROOT

if __name__ == "__main__":
    path = ROOT / "downloads/llama-src"
    sys.path[:0] = [str(path), str(path / "gguf-py")]
    from conversion.qwen import Qwen3_5TextModel

    Qwen3_5TextModel.no_mtp = True
    adapter = ROOT / sys.argv[1]
    sys.argv = [
        "convert_lora_to_gguf.py",
        "--base",
        str(ROOT / "models/controller"),
        "--outfile",
        str(adapter.with_suffix(".gguf")),
        str(adapter),
    ]
    runpy.run_path(str(path / sys.argv[0]), run_name="__main__")
