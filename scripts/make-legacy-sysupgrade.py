#!/usr/bin/env python3
"""Wrap a JIDU6411 image for the older generic-board firmware, without changing payloads."""
import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

BOARD = "jiorouter,ax6000-jidu6411"
LEGACY = "jiorouter,ax6000-jidu6j11"
PREFIX = "sysupgrade-jiorouter_ax6000-jidu6411"
OLD_PREFIX = "sysupgrade-jiorouter_ax6000-jidu6j11"


def payload_hashes(image, prefix):
    with tarfile.open(image) as archive:
        return {name: hashlib.sha256(archive.extractfile(prefix + "/" + name).read()).hexdigest()
                for name in ("kernel", "root")}


def make_legacy(fwtool, source, output):
    source, output = Path(source), Path(output)
    assert source.resolve() != output.resolve() and not output.exists(), "Refusing to overwrite an image"
    with tempfile.TemporaryDirectory() as temporary:
        metadata_file = Path(temporary) / "metadata.json"
        subprocess.run([fwtool, "-i", str(metadata_file), str(source)], check=True)
        metadata = json.loads(metadata_file.read_text())
        assert metadata["supported_devices"] == [BOARD], "Expected a JIDU6411-only source image"
        assert metadata["version"]["board"] == "jiorouter_ax6000-jidu6411"
        assert metadata["version"]["target"] == "qualcommbe/ipq95xx"
        assert metadata.get("compat_version", "1.0") == "1.0", "Unexpected configuration compatibility"
        hashes = payload_hashes(source, PREFIX)
        candidate = Path(temporary) / "legacy.bin"
        with tarfile.open(source) as original, tarfile.open(candidate, "w", format=tarfile.USTAR_FORMAT) as result:
            assert set(original.getnames()) == {PREFIX, *(PREFIX + "/" + name for name in ("CONTROL", "kernel", "root"))}, "Unexpected archive members"
            for member in original:
                assert member.isdir() or member.isfile(), "Links and special files are not supported"
                renamed = copy.copy(member)
                renamed.name = OLD_PREFIX + member.name[len(PREFIX):]
                if member.name.endswith("/CONTROL"):
                    control = ("BOARD=" + OLD_PREFIX.removeprefix("sysupgrade-") + "\n").encode()
                    renamed.size = len(control)
                    result.addfile(renamed, io.BytesIO(control))
                else:
                    result.addfile(renamed, original.extractfile(member) if member.isfile() else None)
        metadata["supported_devices"] = [LEGACY]
        metadata_file.write_text(json.dumps(metadata, sort_keys=True) + "\n")
        subprocess.run([fwtool, "-I", str(metadata_file), str(candidate)], check=True)
        subprocess.run([fwtool, "-i", str(metadata_file), str(candidate)], check=True)
        assert json.loads(metadata_file.read_text()) == metadata, "Metadata verification failed"
        assert payload_hashes(candidate, OLD_PREFIX) == hashes, "Kernel or rootfs changed"
        with output.open("xb") as target:
            target.write(candidate.read_bytes())
    return {"source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "migration_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            "payload_sha256": hashes, "physical_sku_required": "JIDU6411"}


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: make-legacy-sysupgrade.py <fwtool> <source-image> <output-image>")
    print(json.dumps(make_legacy(*sys.argv[1:]), indent=2))
