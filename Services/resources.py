from pathlib import Path
import sys


def resource_path(relative_path: str) -> Path:
    """Return a resource path for source runs and PyInstaller bundles."""
    bundle_root = getattr(sys, "_MEIPASS", None)
    root = Path(bundle_root) if bundle_root else Path(__file__).resolve().parents[1]
    return root / relative_path
