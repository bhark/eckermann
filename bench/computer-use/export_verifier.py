"""Export the shared SigLIP encoders once for local CPU inference."""

import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from torch import nn
from transformers import SiglipModel

from verify import BASE, ROOT


class Encoders(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = SiglipModel.from_pretrained(BASE, attn_implementation="eager").eval()

    def forward(self, pixels, tokens):
        x = self.net.vision_model(pixel_values=pixels).pooler_output
        t = self.net.text_model(input_ids=tokens).pooler_output
        return torch.cat([x[:1], x[1:], x[1:] - x[:1], t], dim=1)


if __name__ == "__main__":
    path = ROOT / "encoders.onnx"
    torch.onnx.export(
        Encoders().eval(),
        (torch.zeros(2, 3, 224, 224), torch.ones(1, 64, dtype=torch.long)),
        path,
        input_names=["pixels", "tokens"],
        output_names=["features"],
        dynamo=False,
        opset_version=18,
    )
    quantize_dynamic(
        path,
        ROOT / "encoders-int8.onnx",
        weight_type=QuantType.QInt8,
        op_types_to_quantize=["MatMul", "Gemm", "Gather"],
    )
