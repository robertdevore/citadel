"""Install a checkout OCR worker with its verified local dependency closure."""
import argparse
from pathlib import Path
import shutil
import subprocess

from native_macos import bundle_dependencies, verify_native_versions


def install(staging):
    build = staging.parent
    name = "citadel-ocr-worker"
    original = staging / "raw" / name
    worker = staging / name
    frameworks = staging / "Frameworks"
    frameworks.mkdir()
    shutil.copy2(original, worker)
    libraries, _ = bundle_dependencies(
        [(build / "citadel-host", None), (original, worker)], frameworks
    )
    verify_native_versions(libraries, frameworks)
    link = staging / "publish"
    link.symlink_to(Path(staging.name) / name)
    link.replace(build / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staging", type=Path)
    args = parser.parse_args()
    staging = args.staging.resolve(strict=True)
    build = (Path(__file__).resolve().parents[1] / ".build").resolve()
    if staging.parent != build or not staging.name.startswith("ocr."):
        parser.error("Expected an OCR staging directory in the local build.")
    try:
        install(staging)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        shutil.rmtree(staging)
        parser.exit(1, str(error) + "\n")


if __name__ == "__main__":
    main()
