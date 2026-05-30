"""
================================================================================
  patch_ultralytics.py  —  Fastener-YOLO: Ultralytics Source Patching Script
================================================================================
  Patches the installed Ultralytics codebase so the YAML parser recognises
  two custom modules:

    1. CBAM  — already defined in conv.py but NOT registered in parse_model.
    2. DSConv — Depthwise Separable Convolution (depthwise k×k + pointwise 1×1).
               NOT present in Ultralytics at all; must be injected.

  Run once:   python patch_ultralytics.py
  To undo:    restore *.bak files created in the same directories.
================================================================================
"""

import shutil
import sys
from datetime import datetime
from pathlib import Path


def find_ultralytics_root() -> Path:
    """Return the ultralytics package directory."""
    try:
        import ultralytics
        return Path(ultralytics.__file__).resolve().parent
    except ImportError:
        pass
    local = Path(__file__).resolve().parent / "ultralytics"
    if local.exists():
        return local
    print("ERROR: Could not find ultralytics package.")
    sys.exit(1)


def backup(filepath: Path) -> Path:
    """Create a timestamped backup of a file."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = filepath.with_suffix(f"{filepath.suffix}.bak_{ts}")
    shutil.copy2(filepath, dst)
    print(f"  [BACKUP] {dst}")
    return dst


# ═══════════════════════════════════════════════════════════════════════════════
#  DSConv class — injected at the end of conv.py
# ═══════════════════════════════════════════════════════════════════════════════
DSCONV_CLASS = '''

class DSConv(nn.Module):
    """Depthwise Separable Convolution (depthwise k×k + pointwise 1×1).

    This is the true depthwise separable convolution as described by Howard et al.
    (MobileNets, 2017): a spatial depthwise convolution followed by a 1×1 pointwise
    convolution, each with its own BatchNorm and activation.

    Compared to Ultralytics' built-in DWConv (which is a single grouped conv),
    this module is architecturally faithful to the MobileNet definition and
    provides better FLOP reduction when c1 != c2.

    Attributes:
        dw (nn.Conv2d): Depthwise spatial convolution (groups=c1).
        bn1 (nn.BatchNorm2d): BatchNorm after depthwise conv.
        pw (nn.Conv2d): Pointwise 1×1 convolution.
        bn2 (nn.BatchNorm2d): BatchNorm after pointwise conv.
        act (nn.Module): Activation function (SiLU by default).
    """

    default_act = nn.SiLU()

    def __init__(self, c1, c2, k=1, s=1, p=None, d=1, act=True):
        """Initialize Depthwise Separable Convolution.

        Args:
            c1 (int): Number of input channels.
            c2 (int): Number of output channels.
            k (int): Kernel size for depthwise convolution.
            s (int): Stride for depthwise convolution.
            p (int, optional): Padding (auto-computed if None).
            d (int): Dilation.
            act (bool | nn.Module): Activation function.
        """
        super().__init__()
        if p is None:
            p = autopad(k, None, d)
        # Depthwise: spatial k×k, groups=c1, does NOT change channels
        self.dw = nn.Conv2d(c1, c1, k, s, p, dilation=d, groups=c1, bias=False)
        self.bn1 = nn.BatchNorm2d(c1)
        # Pointwise: 1×1 conv to project c1 → c2
        self.pw = nn.Conv2d(c1, c2, 1, 1, 0, bias=False)
        self.bn2 = nn.BatchNorm2d(c2)
        self.act = self.default_act if act is True else act if isinstance(act, nn.Module) else nn.Identity()

    def forward(self, x):
        """Apply depthwise then pointwise convolution.

        Args:
            x (torch.Tensor): Input tensor.

        Returns:
            (torch.Tensor): Output tensor.
        """
        return self.act(self.bn2(self.pw(self.act(self.bn1(self.dw(x))))))
'''


def patch_conv_py(root: Path) -> None:
    """Inject DSConv class into conv.py and update __all__."""
    conv_py = root / "nn" / "modules" / "conv.py"
    content = conv_py.read_text(encoding="utf-8")

    if "class DSConv" in content:
        print("  [OK] DSConv already exists in conv.py")
        return

    backup(conv_py)

    # Add to __all__
    if '"DWConv",' in content:
        content = content.replace('"DWConv",', '"DSConv",\n    "DWConv",', 1)
    # Append class at the end
    content += DSCONV_CLASS
    conv_py.write_text(content, encoding="utf-8")
    print("  [PATCHED] conv.py — added DSConv class + __all__ entry")


def patch_init_py(root: Path) -> None:
    """Add DSConv to the nn/modules/__init__.py exports."""
    init_py = root / "nn" / "modules" / "__init__.py"
    content = init_py.read_text(encoding="utf-8")

    if "DSConv" in content:
        print("  [OK] DSConv already in __init__.py")
        return

    backup(init_py)

    # Add to imports from .conv
    content = content.replace(
        "from .conv import (\n    CBAM,",
        "from .conv import (\n    CBAM,\n    DSConv,",
        1,
    )
    # Add to __all__
    content = content.replace(
        '    "DWConv",',
        '    "DSConv",\n    "DWConv",',
        1,
    )
    init_py.write_text(content, encoding="utf-8")
    print("  [PATCHED] __init__.py — added DSConv import + __all__")


def patch_tasks_py(root: Path) -> None:
    """Patch tasks.py: import CBAM/DSConv, add elif blocks, add to base_modules."""
    tasks_py = root / "nn" / "tasks.py"
    content = tasks_py.read_text(encoding="utf-8")
    changed = False

    # ── Import CBAM ──────────────────────────────────────────────────────
    if "CBAM," not in content.split("from ultralytics.nn.modules import (")[1].split(")")[0] if "from ultralytics.nn.modules import (" in content else "":
        anchor = "from ultralytics.nn.modules import ("
        if anchor in content:
            content = content.replace(anchor, anchor + "\n    CBAM,", 1)
            changed = True
            print("  [PATCH] Added CBAM import")
    else:
        print("  [OK] CBAM already imported")

    # ── Import DSConv ────────────────────────────────────────────────────
    if "DSConv," not in content:
        # Insert after CBAM import or after the opening paren
        if "CBAM,\n" in content:
            content = content.replace("CBAM,\n", "CBAM,\n    DSConv,\n", 1)
        else:
            anchor = "from ultralytics.nn.modules import ("
            content = content.replace(anchor, anchor + "\n    DSConv,", 1)
        changed = True
        print("  [PATCH] Added DSConv import")
    else:
        print("  [OK] DSConv already imported")

    # ── Add DSConv to base_modules frozenset ─────────────────────────────
    if "DSConv," not in content.split("base_modules")[1].split("}")[0] if "base_modules" in content else "":
        # Insert after DWConv in the frozenset
        content = content.replace(
            "            DWConv,\n",
            "            DSConv,\n            DWConv,\n",
            1,
        )
        changed = True
        print("  [PATCH] Added DSConv to base_modules")
    else:
        print("  [OK] DSConv already in base_modules")

    # ── Add CBAM elif block in parse_model ───────────────────────────────
    if "elif m is CBAM:" not in content:
        anchor = "        elif m is torch.nn.BatchNorm2d:"
        patch = (
            "        elif m is CBAM:\n"
            "            c1 = ch[f]\n"
            "            c2 = c1                        # CBAM does not change channel count\n"
            "            args = [c1, *args]             # forward (c1, kernel_size) to ctor\n"
            "        elif m is torch.nn.BatchNorm2d:"
        )
        if anchor in content:
            content = content.replace(anchor, patch, 1)
            changed = True
            print("  [PATCH] Added CBAM elif block in parse_model")
        else:
            print("  [WARN] Could not find BatchNorm2d anchor for CBAM elif")
    else:
        print("  [OK] CBAM elif block already present")

    if changed:
        backup(tasks_py)
        tasks_py.write_text(content, encoding="utf-8")
        print("  [SAVED] tasks.py")
    else:
        print("  [OK] tasks.py — no changes needed")


def verify() -> None:
    """Quick import check."""
    try:
        from ultralytics.nn.modules.conv import CBAM, DSConv
        print(f"  [OK] CBAM   → {CBAM}")
        print(f"  [OK] DSConv → {DSConv}")
    except ImportError as e:
        print(f"  [WARN] Import check failed: {e}")


if __name__ == "__main__":
    print("=" * 60)
    print("  Fastener-YOLO — Ultralytics Patch Script")
    print("=" * 60)

    root = find_ultralytics_root()
    print(f"[FOUND] {root}\n")

    print("[1/3] Patching conv.py …")
    patch_conv_py(root)

    print("\n[2/3] Patching __init__.py …")
    patch_init_py(root)

    print("\n[3/3] Patching tasks.py …")
    patch_tasks_py(root)

    print("\n[VERIFY]")
    verify()

    print("\nDone. You can now use 'CBAM' and 'DSConv' in your custom YAML.\n")
