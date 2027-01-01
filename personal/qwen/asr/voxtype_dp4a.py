import torch
import triton
import triton.language as tl
from bitsandbytes.backends.cuda import ops


@triton.jit
def dot4(A, B, O, K: tl.constexpr, N: tl.constexpr):
    i = tl.program_id(0)
    j = tl.program_id(1) * 8 + tl.arange(0, 8)
    k = tl.arange(0, 128)
    acc = tl.full((8, 128), 0, tl.int32)
    for t in range(tl.cdiv(K, 128)):
        p = t * 128 + k
        x = tl.load(A + i * K + p, p < K, 0)
        y = tl.load(B + j[:, None] * K + p[None, :], p[None, :] < K, 0)
        acc = tl.inline_asm_elementwise(
            "dp4a.s32.s32 $0, $1, $2, $3;",
            constraints="=r,r,r,r",
            args=[x[None, :], y, acc],
            dtype=tl.int32,
            is_pure=True,
            pack=1,
        )
    tl.store(O + i * N + j, tl.sum(acc, axis=1))


def mm(A, B, out):
    assert (
        A.is_contiguous()
        and B.is_contiguous()
        and B.size(0) % 8 == 0
        and B.size(1) % 4 == 0
    )
    dot4[(A.numel() // A.size(-1), B.size(0) // 8)](
        A.view(torch.int32), B.view(torch.int32), out, B.size(1) // 4, B.size(0)
    )
    return out


def install():
    ops._int8_linear_matmul_impl = mm
