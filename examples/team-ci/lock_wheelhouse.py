"""Emit a pip SHA-256 requirements lock for one trusted wheelhouse."""

from __future__ import annotations

import argparse
import hashlib
import re
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheelhouse", type=Path)
    args = parser.parse_args()
    requirements = {}
    for path in sorted(args.wheelhouse.glob("*.whl")):
        with ZipFile(path) as wheel:
            metadata, = (name for name in wheel.namelist() if name.endswith(".dist-info/METADATA"))
            package = BytesParser().parsebytes(wheel.read(metadata))
        name = re.sub(r"[-_.]+", "-", package["Name"]).lower()
        if name in requirements:
            parser.error(f"found more than one wheel for {name}; use one wheelhouse per environment")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        requirements[name] = f"{name}=={package['Version']} --hash=sha256:{digest}"
    if not requirements:
        parser.error("no wheel files found")
    for name in sorted(requirements):
        print(requirements[name])


if __name__ == "__main__":
    main()
