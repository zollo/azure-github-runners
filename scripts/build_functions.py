#!/usr/bin/env python3
"""Build the deployment package for the Function Apps.

Dependencies are bundled as Linux wheels, so the package can be built on any
OS and Azure doesn't need to build anything. Needs only Python and pip.

    python scripts/build_functions.py [--output dist/functions.zip]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "functions"
# Keep in step with the runtime version in modules/function-app/main.tf.
PYTHON_VERSION = "3.13"
PLATFORMS = ["manylinux_2_28_x86_64", "manylinux_2_17_x86_64", "manylinux2014_x86_64"]


def install_dependencies(target: Path) -> None:
    command = [sys.executable, "-m", "pip", "install", "--quiet", "--no-compile"]
    command += ["--disable-pip-version-check", "--requirement", str(SOURCE / "requirements.txt")]
    command += ["--target", str(target), "--only-binary", ":all:"]
    command += ["--implementation", "cp", "--python-version", PYTHON_VERSION]
    for platform in PLATFORMS:
        command += ["--platform", platform]
    subprocess.run(command, check=True)


def add(archive: zipfile.ZipFile, path: Path, name: str) -> None:
    # A fixed timestamp makes the same input give the same package.
    info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
    info.external_attr = 0o644 << 16
    archive.writestr(info, path.read_bytes(), zipfile.ZIP_DEFLATED)


def build(output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        packages = Path(temporary) / "packages"
        install_dependencies(packages)
        with zipfile.ZipFile(output, "w") as archive:
            for name in ("function_app.py", "host.json", "requirements.txt"):
                add(archive, SOURCE / name, name)
            for path in sorted((SOURCE / "ghrunners").iterdir()):
                if path.suffix in (".py", ".sh"):
                    add(archive, path, f"ghrunners/{path.name}")
            for path in sorted(packages.rglob("*")):
                relative = path.relative_to(packages)
                if (
                    path.is_file()
                    and "__pycache__" not in relative.parts
                    and relative.parts[0] != "bin"
                ):
                    add(archive, path, f".python_packages/lib/site-packages/{relative.as_posix()}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "functions.zip")
    output = parser.parse_args().output.resolve()
    build(output)
    print(f"{output} ({output.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
