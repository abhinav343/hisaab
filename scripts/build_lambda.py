"""Assemble what AWS SAM deploys, without Docker.

  build/app            hisaab/ + data/ + samples/ + Lambda handlers
  build/layer-engine   casparser and dependencies, Linux x86_64 wheels for Python 3.13
  build/layer-agent    strands-agents and dependencies, same platform

    python scripts/build_lambda.py [--skip-layers]
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
LAYERS = {
    "layer-engine": ["casparser==1.5.0"],
    "layer-agent": ["strands-agents[gemini]==1.70.0"],
}
# Already in the Lambda runtime, or never imported at run time.
PRUNE = ("boto3", "botocore", "s3transfer", "pip", "setuptools", "wheel")


def copytree(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def build_app() -> None:
    app = BUILD / "app"
    shutil.rmtree(app, ignore_errors=True)
    app.mkdir(parents=True)
    copytree(ROOT / "hisaab", app / "hisaab")
    copytree(ROOT / "data", app / "data")
    copytree(ROOT / "samples", app / "samples")
    copytree(ROOT / "lambda" / "handlers", app / "handlers")
    print("app ->", app)


def build_layer(name: str, reqs: list[str]) -> None:
    target = BUILD / name / "python"
    shutil.rmtree(target.parent, ignore_errors=True)
    target.mkdir(parents=True)
    # uv resolves dependency markers for the target platform (pip applies the host's, e.g. Windows-only deps).
    # Lambda python3.13 runs on Amazon Linux 2023 (glibc 2.34), so manylinux_2_28 wheels work.
    subprocess.run([shutil.which("uv") or "uv", "pip", "install", "--quiet", "--target", str(target),
                    "--python-platform", "x86_64-manylinux_2_28", "--python-version", "3.13",
                    "--only-binary", ":all:", *reqs], check=True)
    for p in target.iterdir():
        if p.name.split("-")[0].lower() in PRUNE or p.name.endswith(".dist-info") and p.name.split("-")[0].lower() in PRUNE:
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink()
    size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file()) / 1e6
    print(f"{name}: {size:.1f} MB unzipped")


if __name__ == "__main__":
    build_app()
    if "--skip-layers" not in sys.argv:
        for name, reqs in LAYERS.items():
            build_layer(name, reqs)
