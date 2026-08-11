"""Register custom Fastener-YOLO modules without modifying Ultralytics files."""

from __future__ import annotations

import torch.nn as nn


def register_ultralytics_modules() -> type[nn.Module]:
    """Expose DSConv at the module path stored in published checkpoints.

    The checkpoint references ``ultralytics.nn.modules.conv.DSConv``. Registering
    the class in memory is sufficient for loading and inference and avoids
    patching a root-owned system package on Jetson.
    """
    import ultralytics.nn.modules as modules
    import ultralytics.nn.modules.conv as conv

    existing = getattr(conv, "DSConv", None)
    if existing is not None:
        return existing

    class DSConv(nn.Module):
        default_act = nn.SiLU()

        def __init__(self, c1, c2, k=1, s=1, p=None, d=1, act=True):
            super().__init__()
            if p is None:
                p = conv.autopad(k, None, d)
            self.dw = nn.Conv2d(
                c1, c1, k, s, p, dilation=d, groups=c1, bias=False
            )
            self.bn1 = nn.BatchNorm2d(c1)
            self.pw = nn.Conv2d(c1, c2, 1, 1, 0, bias=False)
            self.bn2 = nn.BatchNorm2d(c2)
            self.act = (
                self.default_act
                if act is True
                else act
                if isinstance(act, nn.Module)
                else nn.Identity()
            )

        def forward(self, x):
            x = self.act(self.bn1(self.dw(x)))
            return self.act(self.bn2(self.pw(x)))

    # Make newly saved objects use the same stable path as the published model.
    DSConv.__module__ = conv.__name__
    DSConv.__qualname__ = "DSConv"
    conv.DSConv = DSConv
    modules.DSConv = DSConv
    return DSConv


def load_yolo(weights: str, task: str = "detect"):
    """Load a YOLO model after registering Fastener-YOLO custom modules."""
    register_ultralytics_modules()
    from ultralytics import YOLO

    return YOLO(weights, task=task)
