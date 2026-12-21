"""Build dist/: the whole program as one runnable file, plus the installers."""
import shutil
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def build():
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "app"
        shutil.copytree(ROOT / "src" / "coldcase", app / "coldcase",
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "src" / "coldcase" / "__main__.py", app / "__main__.py")
        zipapp.create_archive(app, DIST / "coldcase.pyz",
                              interpreter="/usr/bin/env python3", compressed=True)
    for name in ("install.sh", "install.ps1"):
        shutil.copy(ROOT / name, DIST / name)
    print(*sorted(p.name for p in DIST.iterdir()))


if __name__ == "__main__":
    build()
