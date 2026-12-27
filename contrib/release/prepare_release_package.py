#!/usr/bin/env python3
"""Build a deterministic, nonpublishing RC staging package from exact inputs."""
import argparse
import gzip
import io
import json
import shutil
import sys
import tarfile
import zipfile
from pathlib import Path
from release_contract import (EXPECTED, RC, SCHEMA, exact_tree, matches, names,
                              provenance_for, public_names, read_json, report_text,
                              require, sha256, source_runs, verify_binary_checksums,
                              verify_platform_assets)


def pack(source, archive, platform):
    members = sorted((*EXPECTED[platform], "SHA256SUMS.txt"))
    if platform.startswith("windows"):
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as out:
            for name in members:
                info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                out.writestr(info, (source / name).read_bytes())
    else:
        with archive.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w") as out:
                for name in members:
                    data = (source / name).read_bytes()
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    info.mode = 0o644 if name == "SHA256SUMS.txt" else 0o755
                    out.addfile(info, io.BytesIO(data))


def prepare(input_dir, output_dir, candidate_sha, release_tag, runs):
    require(matches(RC, release_tag), "invalid release tag")
    source_runs(runs, candidate_sha)
    exact_tree(input_dir, dirs=EXPECTED)
    require(not output_dir.exists(), "output directory already exists")
    output_dir.mkdir(parents=True)
    package_dir = output_dir / "packages"
    package_dir.mkdir()
    entries = []
    for platform, binaries in EXPECTED.items():
        source = input_dir / platform
        archive, checksum, provenance = names(platform)
        if platform.startswith("macos"):
            source_provenance = platform + ".provenance.json"
            # Actual artifact layout emitted by macos-artifacts.yml (including PR #34).
            exact_tree(source, files=(archive, checksum, source_provenance))
            shutil.copyfile(source / archive, package_dir / archive)
            shutil.copyfile(source / checksum, package_dir / checksum)
        else:
            source_provenance = "provenance.json"
            exact_tree(source, files=(*binaries, "SHA256SUMS.txt", source_provenance))
            verify_binary_checksums(source, binaries)
            pack(source, package_dir / archive, platform)
            (package_dir / checksum).write_text("%s  %s\n" % (sha256(package_dir / archive), archive), encoding="utf-8")
        require(read_json(source / source_provenance) == provenance_for(platform, candidate_sha, runs),
                "candidate identity mismatch or invalid provenance: " + platform)
        shutil.copyfile(source / source_provenance, package_dir / provenance)
        verify_platform_assets(package_dir, platform, candidate_sha, runs)
        for filename in names(platform):
            path = package_dir / filename
            entries.append({"platform": platform, "filename": filename, "sha256": sha256(path),
                            "size": path.stat().st_size})
    exact_tree(package_dir, files=public_names())
    manifest = {
        "schema": SCHEMA, "candidate_commit": candidate_sha, "release_tag": release_tag,
        "unsigned": True, "signing_status": "not-configured", "source_runs": runs,
        "artifacts": entries,
    }
    manifest_path = output_dir / "release-manifest.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    manifest_sha = sha256(manifest_path)
    (output_dir / "VALIDATION-REPORT.txt").write_text(report_text(manifest, manifest_sha), encoding="utf-8")
    return manifest_sha


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--candidate-sha", required=True)
    parser.add_argument("--release-tag", required=True)
    parser.add_argument("--source-runs", required=True, help="JSON records independently obtained from Actions API")
    args = parser.parse_args()
    try:
        result = prepare(args.input_dir, args.output_dir, args.candidate_sha, args.release_tag, json.loads(args.source_runs))
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
        print("release staging validation failed:", error, file=sys.stderr)
        return 1
    print("release staging validation passed:", result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
