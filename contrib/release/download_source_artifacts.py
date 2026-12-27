#!/usr/bin/env python3
"""Download pinned Actions artifact ZIPs and verify their bytes before extraction."""
import argparse
import hashlib
import os
import stat
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from release_contract import EXPECTED, POSITIVE, matches, names, read_json, require, source_runs
from release_remote import GitHub, dispatch_context

BLOCK = 1024 * 1024
# Far above the five current artifact sizes, but bounds decompression work.
MAX_UNPACKED = 1024 * 1024 * 1024


def open_zip(api, artifact_id):
    require(matches(POSITIVE, artifact_id), "invalid artifact ID")
    try:
        return api.request("/actions/artifacts/" + artifact_id + "/zip",
                           accept="application/octet-stream")
    except HTTPError as error:
        if error.code != 302:
            error.close()
            raise ValueError("artifact download API status %s" % error.code) from None
        with error:
            location = error.headers.get("Location", "")
        try:
            target = urlsplit(location)
            safe = (target.scheme == "https" and bool(target.hostname)
                    and target.username is None and target.password is None
                    and target.port in (None, 443) and not target.fragment
                    and not any(ord(c) <= 32 or ord(c) == 127 for c in location))
        except ValueError:
            safe = False
        require(safe, "unsafe artifact download redirect")
        # GitHub returns a signed, short-lived URL. Do not forward the API token.
        # The existing NoRedirect opener also refuses further redirects.
        try:
            return api.opener.open(Request(location, headers={
                "User-Agent": "badcoin-release-v2",
                "Accept-Encoding": "identity",
            }), timeout=180)
        except (HTTPError, URLError, OSError, ValueError) as error:
            if isinstance(error, HTTPError):
                error.close()
            raise ValueError("signed artifact download failed") from None
    except (URLError, OSError):
        raise ValueError("artifact download request failed") from None


def download_zip(api, record, path):
    digest = hashlib.sha256()
    size = 0
    with open_zip(api, record["id"]) as response, path.open("xb") as output:
        require(response.getcode() == 200, "unexpected artifact download status")
        require(response.headers.get("Content-Encoding", "identity").lower() == "identity",
                "unexpected artifact content encoding")
        for block in iter(lambda: response.read(BLOCK), b""):
            size += len(block)
            require(size <= record["size"], "artifact exceeds recorded size")
            digest.update(block)
            output.write(block)
        require(size == record["size"], "artifact size mismatch")
        require("sha256:" + digest.hexdigest() == record["digest"], "artifact digest mismatch")


def extract_zip(path, destination, platform):
    if platform.startswith("macos"):
        expected = set(names(platform)[:2]) | {platform + ".provenance.json"}
    else:
        expected = set(EXPECTED[platform]) | {"SHA256SUMS.txt", "provenance.json"}
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        require(len(members) == len(expected) and {m.filename for m in members} == expected,
                "artifact ZIP inventory mismatch: " + platform)
        require(sum(m.file_size for m in members) <= MAX_UNPACKED, "artifact ZIP exceeds unpacked limit")
        for member in members:
            require(member.orig_filename == member.filename and not member.is_dir()
                    and stat.S_IFMT(member.external_attr >> 16) in (0, stat.S_IFREG)
                    and not (member.flag_bits & 1) and member.file_size > 0,
                    "unsafe artifact ZIP member: " + platform)
        destination.mkdir()
        for member in members:
            size = 0
            with archive.open(member) as source, (destination / member.filename).open("xb") as output:
                for block in iter(lambda: source.read(BLOCK), b""):
                    size += len(block)
                    require(size <= member.file_size, "artifact ZIP member exceeds declared size")
                    output.write(block)
                require(size == member.file_size, "artifact ZIP member size mismatch")


def download_sources(api, runs, candidate, output):
    source_runs(runs, candidate)
    require(not output.exists() and not output.is_symlink(), "input directory already exists")
    with tempfile.TemporaryDirectory(prefix=".verified-artifacts-", dir=output.parent) as temporary:
        root = Path(temporary)
        payload = root / "input"
        payload.mkdir()
        for platform in EXPECTED:
            record = runs[platform.split("-")[0]]["artifacts"][platform]
            raw = root / (record["id"] + ".zip")
            download_zip(api, record, raw)
            # No member is opened before exact raw ZIP digest and length match.
            extract_zip(raw, payload / platform, platform)
            print("Verified artifact %s id=%s bytes=%s %s" %
                  (platform, record["id"], record["size"], record["digest"]))
        require(not output.exists() and not output.is_symlink(), "input directory appeared during download")
        payload.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-runs", type=Path, required=True)
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        dispatch_context("release-preparation.yml", os.environ)
        download_sources(GitHub(os.environ.get("GH_TOKEN")), read_json(args.source_runs),
                         args.candidate, args.output_dir)
    except (ValueError, OSError, zipfile.BadZipFile, RuntimeError, EOFError) as error:
        # The helpers deliberately never include signed URLs or tokens in errors.
        print("Artifact verification failed: " + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
