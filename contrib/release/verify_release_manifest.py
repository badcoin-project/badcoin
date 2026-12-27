#!/usr/bin/env python3
"""Independently verify an exact RC staging or public asset set."""
import argparse
import sys
import tarfile
import zipfile
from pathlib import Path
from release_contract import (DIGEST, EXPECTED, RC, SCHEMA, exact_tree, matches,
                              names, public_names, read_json, report_text, require,
                              sha256, source_runs, verify_platform_assets)


def verify_assets(manifest_path, package_dir, expected_tag, expected_manifest_sha=None,
                  expected_candidate=None, expected_runs=None):
    manifest_sha = sha256(manifest_path)
    if expected_manifest_sha is not None:
        require(matches(DIGEST, expected_manifest_sha) and manifest_sha == expected_manifest_sha,
                "release manifest checksum mismatch")
    manifest = read_json(manifest_path)
    require(isinstance(manifest, dict) and set(manifest) == {
        "schema", "candidate_commit", "release_tag", "unsigned", "signing_status",
        "source_runs", "artifacts"}, "invalid manifest fields")
    require(manifest["schema"] == SCHEMA and manifest["unsigned"] is True and
            manifest["signing_status"] == "not-configured", "unexpected schema or signing declaration")
    candidate, tag = manifest["candidate_commit"], manifest["release_tag"]
    require(matches(RC, tag) and tag == expected_tag, "release manifest tag mismatch")
    if expected_candidate is not None:
        require(candidate == expected_candidate, "manifest candidate mismatch")
    runs = source_runs(manifest["source_runs"], candidate)
    if expected_runs is not None:
        require(runs == expected_runs, "manifest source run mismatch")
    expected = {name: platform for platform in EXPECTED for name in names(platform)}
    require(set(expected) == public_names(), "flat asset collision")
    entries = manifest["artifacts"]
    require(isinstance(entries, list), "invalid manifest artifacts")
    seen = set()
    for entry in entries:
        require(isinstance(entry, dict) and set(entry) == {"filename", "platform", "sha256", "size"},
                "invalid manifest artifact")
        name = entry["filename"]
        require(isinstance(name, str) and name in expected and name not in seen and
                entry["platform"] == expected[name], "unexpected or duplicate manifest artifact")
        require(matches(DIGEST, entry["sha256"]) and type(entry["size"]) is int and entry["size"] > 0,
                "invalid asset digest/size")
        seen.add(name)
        path = package_dir / name
        require(path.is_file() and not path.is_symlink() and path.stat().st_size == entry["size"]
                and sha256(path) == entry["sha256"], "staged asset checksum mismatch: " + name)
    require(seen == set(expected), "incomplete manifest inventory")
    for platform in EXPECTED:
        verify_platform_assets(package_dir, platform, candidate, runs)
    return manifest_sha, manifest


def verify(staging_dir, expected_tag, expected_manifest_sha=None, expected_candidate=None, expected_runs=None):
    exact_tree(staging_dir, files=("release-manifest.json", "VALIDATION-REPORT.txt"), dirs=("packages",))
    exact_tree(staging_dir / "packages", files=public_names())
    sha, manifest = verify_assets(staging_dir / "release-manifest.json", staging_dir / "packages",
                                  expected_tag, expected_manifest_sha, expected_candidate, expected_runs)
    require((staging_dir / "VALIDATION-REPORT.txt").read_text(encoding="utf-8") == report_text(manifest, sha),
            "validation report mismatch")
    return sha


def verify_public(directory, expected_tag, expected_manifest_sha, expected_candidate):
    exact_tree(directory, files=public_names() | {"release-manifest.json"})
    return verify_assets(directory / "release-manifest.json", directory, expected_tag,
                         expected_manifest_sha, expected_candidate)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--staging-dir", required=True, type=Path)
    parser.add_argument("--expected-tag", required=True)
    parser.add_argument("--expected-manifest-sha")
    parser.add_argument("--expected-candidate")
    args = parser.parse_args()
    try:
        result = verify(args.staging_dir, args.expected_tag, args.expected_manifest_sha, args.expected_candidate)
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
        print("release manifest validation failed:", error, file=sys.stderr)
        return 1
    print("release manifest validation passed:", result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
