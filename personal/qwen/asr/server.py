import gc
import logging
import os

os.environ.setdefault("TRITON_CACHE_DIR", os.path.abspath("triton_cache"))
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
import re
import threading
import wave

import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, HTTPException, UploadFile
from qwen_asr import Qwen3ASRModel

torch.set_num_threads(6)


def load_int8():
    import bitsandbytes as b
    import voxtype_dp4a

    voxtype_dp4a.install()

    c = torch.cuda
    mib = 1024**2
    budget = min(2480 * mib, c.mem_get_info()[0] - 400 * mib)
    if budget < 2200 * mib:
        raise RuntimeError("Insufficient free GPU memory")
    c.set_per_process_memory_fraction(budget / c.get_device_properties(0).total_memory)
    path = "model"
    kw = {"dtype": torch.float16, "max_inference_batch_size": 1, "max_new_tokens": 512}
    # Quantize the largest projection first to bound temporary allocations.
    a = Qwen3ASRModel.from_pretrained(path, device_map="cpu", **kw)

    class Emb(torch.nn.Module):
        def __init__(self, orig):
            super().__init__()
            self.orig = orig

        def forward(self, x):
            return self.orig(x.cpu()).cuda()

    def convert(m):
        for k, l in sorted(m.named_children(), key=lambda pair: pair[0] != "lm_head"):
            if isinstance(l, torch.nn.Linear):
                with torch.device("meta"):
                    q = b.nn.Linear8bitLt(
                        l.in_features,
                        l.out_features,
                        bias=l.bias is not None,
                        has_fp16_weights=False,
                        threshold=0.0,
                    )
                q.weight = b.nn.Int8Params(
                    l.weight.data, requires_grad=False, has_fp16_weights=False
                )
                q.bias = l.bias
                setattr(m, k, q.cuda())
            elif isinstance(l, torch.nn.Embedding):
                setattr(m, k, Emb(l))
            else:
                convert(l)
        for p in m.parameters(recurse=False):
            p.data = p.data.cuda()
        for k, v in m.named_buffers(recurse=False):
            setattr(m, k, v.cuda())

    convert(a.model)
    # Greedy decoding consumes only the final position, including during prefill.
    a.model.thinker.lm_head.register_forward_pre_hook(
        lambda module, args: (args[0][:, -1:, :].contiguous(),)
    )
    a.device = torch.device("cuda:0")
    if sum(isinstance(l, b.nn.Linear8bitLt) for l in a.model.modules()) != 344:
        raise RuntimeError("Unexpected INT8 layer count")
    return a


def use_cpu():
    global asr, device
    asr = None
    device = "loading-cpu"
    gc.collect()
    if torch.cuda.is_initialized():
        torch.cuda.empty_cache()
    asr = Qwen3ASRModel.from_pretrained(
        "model",
        device_map="cpu",
        dtype=torch.float32,
        max_inference_batch_size=1,
        max_new_tokens=512,
    )
    device = "cpu"


try:
    asr = load_int8()
    device = "cuda:0"
except Exception:
    logging.getLogger(__name__).exception("INT8 startup failed, falling back to CPU")
    asr = None
if asr is None:
    use_cpu()


def infer(x):
    try:
        return asr.transcribe(audio=(x, 16000), language="Chinese")[0].text
    except Exception as exc:
        if device != "cuda:0":
            raise
        logging.getLogger(__name__).warning(
            "GPU failure (%s), retrying on CPU", type(exc).__name__
        )
    use_cpu()
    return asr.transcribe(audio=(x, 16000), language="Chinese")[0].text


app = FastAPI()
lock = threading.Lock()


@app.get("/health")
def health():
    return {"device": device, "precision": "int8" if device == "cuda:0" else "float32"}


@app.post("/v1/audio/transcriptions")
def transcribe(file: UploadFile):
    with wave.open(file.file, "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (
            1,
            2,
            16000,
        ) or w.getnframes() > 16000 * 65:
            raise HTTPException(400, "Expected mono 16 kHz PCM16, up to 65s")
        x = (
            np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype("float32")
            / 32768
        )
    if not x.any():
        return {"text": ""}
    with lock, torch.inference_mode():
        s = infer(x)
    for pattern, term in [
        (r"\bvox\s*type\b", "VoxType"),
        (r"\bqwen\s*3\b", "Qwen3"),
        (r"\bjson\b", "JSON"),
    ]:
        s = re.sub(pattern, term, s, flags=re.IGNORECASE | re.ASCII)
    return {"text": s}


uvicorn.run(
    app,
    host="127.0.0.1",
    port=int(os.getenv("VOXTYPE_QWEN_PORT", "18763")),
    access_log=False,
)
