#!/usr/bin/env python3
"""Check packaging, payload preservation, reproducibility, and wrong-SKU rejection."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

spec = importlib.util.spec_from_file_location("migration", Path(__file__).with_name("make-legacy-sysupgrade.py"))
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)
fwtool = str(Path(sys.argv[1]).resolve())
with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    source = root / "source.bin"
    with tarfile.open(source, "w") as archive:
        directory = tarfile.TarInfo(migration.PREFIX)
        directory.type = tarfile.DIRTYPE
        archive.addfile(directory)
        for name in ("CONTROL", "kernel", "root"):
            content = (name + " fixture").encode()
            info = tarfile.TarInfo(migration.PREFIX + "/" + name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    metadata = root / "metadata.json"
    metadata.write_text(json.dumps({"metadata_version": "1.1", "compat_version": "1.0",
                                   "supported_devices": [migration.BOARD], "version": {
                                       "board": "jiorouter_ax6000-jidu6411", "target": "qualcommbe/ipq95xx"}}))
    subprocess.run([fwtool, "-I", str(metadata), str(source)], check=True)
    first, second = root / "first.bin", root / "second.bin"
    report = migration.make_legacy(fwtool, source, first)
    migration.make_legacy(fwtool, source, second)
    assert first.read_bytes() == second.read_bytes()
    assert report["payload_sha256"] == migration.payload_hashes(source, migration.PREFIX)
    with tarfile.open(first) as archive:
        assert archive.extractfile(migration.OLD_PREFIX + "/CONTROL").read() == b"BOARD=jiorouter_ax6000-jidu6j11\n"
    try:
        migration.make_legacy(fwtool, first, root / "wrong-sku.bin")
    except AssertionError:
        pass
    else:
        raise AssertionError("Non-JIDU6411 source accepted")
    assert not (root / "wrong-sku.bin").exists()
print("PASS: legacy CONTROL, unchanged payloads, reproducibility, and wrong-SKU rejection")
