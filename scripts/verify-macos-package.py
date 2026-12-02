#!/usr/bin/env python3
"""Verify a local Citadel bundle before running its contents."""
import argparse
import json
from pathlib import Path

from native_macos import verify_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--manifest-sha256", required=True, type=str.lower,
                        help="SHA-256 of Contents/Resources/manifest.json from a trusted source.")
    args = parser.parse_args()
    try:
        count = verify_bundle(args.bundle.expanduser().absolute(), args.manifest_sha256)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"verified_files": count, "manifest_sha256": args.manifest_sha256}))


if __name__ == "__main__":
    main()
