import torch
import voxtype_dp4a as mm

torch.manual_seed(0)
for m, n, k in [(78, 1024, 7680), (1, 128, 2048), (9, 32, 1024)]:
    a, b = [torch.randint(-127, 128, (r, k), dtype=torch.int8) for r in [m, n]]
    out = torch.empty((m, n), dtype=torch.int32, device="cuda")
    mm.mm(a.cuda(), b.cuda(), out)
    assert torch.equal(out.cpu(), a.int() @ b.int().T)
    print(m, n, k, "OK")
