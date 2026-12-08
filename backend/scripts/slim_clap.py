"""Strip the LAION CLAP training checkpoint to a bare float32 state dict (D027).

The original file carries optimizer state and a ``module.`` prefix (2.35 GB, ~3.5 GB RSS to load).
The slim copy loads with ``mmap=True`` in seconds. Usage: slim_clap.py FULL.pt SLIM.pt
"""
import sys

import torch


def main(src: str, dst: str) -> None:
    checkpoint = torch.load(src, map_location="cpu", weights_only=False)  # noqa: S614 - pinned upstream checkpoint
    state = checkpoint.get("state_dict", checkpoint)
    slim = {k.removeprefix("module."): (v.float() if v.is_floating_point() else v).contiguous()
            for k, v in state.items() if torch.is_tensor(v)}
    torch.save(slim, dst)
    print(f"{len(slim)} tensors -> {dst}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
