#!/usr/bin/env python3
import copy
import hashlib
import io
import stat
import tempfile
import unittest
import warnings
import zipfile
from email.message import Message
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from test_prepare_release_package import CANDIDATE, TAG, RUNS, create_input
from download_source_artifacts import download_sources
from prepare_release_package import prepare
from release_contract import EXPECTED
from verify_release_manifest import verify


class Response(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data)
        self.status, self.headers = status, headers or {}

    def getcode(self):
        return self.status


class FakeAPI:
    def __init__(self, archives):
        self.archives = archives
        self.requests, self.redirects = [], []
        self.opener = self
        self.redirect = "https://example.invalid/signed?secret=fixture"
        self.status = 302
        self.direct = False
        self.encoding = "identity"
        self.redirect_status = 200
        self.redirect_body = None

    def request(self, path, **kwargs):
        self.requests.append((path, kwargs))
        artifact_id = path.split("/")[-2]
        self.body = self.archives[artifact_id]
        if self.direct:
            return Response(self.body, self.redirect_status, {"Content-Encoding": self.encoding})
        headers = Message()
        if self.redirect is not None:
            headers["Location"] = self.redirect
        raise HTTPError("https://api.github.com" + path, self.status,
                        "fixture status", headers, io.BytesIO())

    def open(self, request, timeout):
        self.redirects.append(request)
        return Response(self.body if self.redirect_body is None else self.redirect_body,
                        self.redirect_status, {"Content-Encoding": self.encoding})


class ArtifactDownloadTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.original = self.root / "original"
        self.output = self.root / "input"
        create_input(self.original)
        self.runs = copy.deepcopy(RUNS)
        self.archives = {}
        for platform in EXPECTED:
            raw = io.BytesIO()
            with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.comment = b"fixture-a"
                for f in sorted((self.original / platform).iterdir()):
                    archive.write(f, f.name)
            self.replace(platform, raw.getvalue())
        self.api = FakeAPI(self.archives)

    def record(self, platform="linux-x64-core"):
        return self.runs[platform.split("-")[0]]["artifacts"][platform]

    def replace(self, platform, raw):
        record = self.record(platform)
        record.update(size=len(raw), digest="sha256:" + hashlib.sha256(raw).hexdigest())
        self.archives[record["id"]] = raw

    def run_download(self):
        download_sources(self.api, self.runs, CANDIDATE, self.output)

    def reject(self, message):
        with self.assertRaisesRegex(ValueError, message):
            self.run_download()
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".verified-artifacts-*")))

    def test_exact_ids_unauthenticated_redirects_and_identical_package_bytes(self):
        self.run_download()
        self.assertEqual([p for p, _ in self.api.requests],
                         ["/actions/artifacts/" + self.record(p)["id"] + "/zip" for p in EXPECTED])
        self.assertEqual(len(self.api.redirects), 5)
        for request in self.api.redirects:
            self.assertNotIn("Authorization", request.headers)
            self.assertNotIn("Cookie", request.headers)
        for platform in EXPECTED:
            for item in (self.original / platform).iterdir():
                self.assertEqual(item.read_bytes(), (self.output / platform / item.name).read_bytes())
        direct, bound = self.root / "direct", self.root / "bound"
        expected = prepare(self.original, direct, CANDIDATE, TAG, self.runs)
        self.assertEqual(prepare(self.output, bound, CANDIDATE, TAG, self.runs), expected)
        self.assertEqual(verify(bound, TAG, expected, CANDIDATE, self.runs), expected)
        for item in direct.rglob("*"):
            if item.is_file():
                self.assertEqual(item.read_bytes(), (bound / item.relative_to(direct)).read_bytes())

    def test_direct_200_is_also_bound_to_record(self):
        self.api.direct = True
        self.run_download()
        self.assertFalse(self.api.redirects)

    def test_wrong_digest_rejected_before_any_extraction(self):
        self.record()["digest"] = "sha256:" + "0" * 64
        with patch("download_source_artifacts.extract_zip") as extract:
            self.reject("digest mismatch")
            extract.assert_not_called()

    def test_too_short_and_too_long(self):
        record = self.record()
        size = record["size"]
        for wrong, error in [(size + 1, "size mismatch"), (size - 1, "exceeds recorded size")]:
            with self.subTest(size=wrong):
                record["size"] = wrong
                self.reject(error)

    def test_swapped_valid_archive_same_size_rejected(self):
        record = self.record()
        raw = bytearray(self.archives[record["id"]])
        # Change only the comment, preserving size and all valid payload bytes.
        raw[-1] = ord("b")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            self.assertIsNone(archive.testzip())
        self.api.redirect_body = bytes(raw)
        self.reject("digest mismatch")

    def test_unsafe_redirects_and_no_credential_forwarding(self):
        for location in [None, "http://example.invalid/zip",
                         "https://user:password@example.invalid/zip",
                         "https://example.invalid:444/zip", "https://example.invalid/zip#x",
                         "//example.invalid/zip"]:
            with self.subTest(location=location):
                self.api.redirect = location
                self.reject("unsafe artifact download redirect")
        self.assertFalse(self.api.redirects)

    def test_api_expiry_missing_and_forbidden_fail_closed(self):
        for code in (404, 403, 410):
            with self.subTest(code=code):
                self.api.status = code
                self.reject("API status " + str(code))

    def test_signed_url_failure_is_sanitized(self):
        with patch.object(self.api, "open", side_effect=URLError(self.api.redirect)):
            self.reject("^signed artifact download failed$")
        error = HTTPError(self.api.redirect, 302, "second redirect", Message(), io.BytesIO())
        with patch.object(self.api, "open", side_effect=error):
            self.reject("^signed artifact download failed$")

    def test_malformed_zip_with_matching_digest_cannot_expose_input(self):
        self.replace("macos-arm64-qt", b"not a ZIP file")
        with self.assertRaises(zipfile.BadZipFile):
            self.run_download()
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".verified-artifacts-*")))

    def test_response_status_and_encoding(self):
        self.api.redirect_status = 302
        self.reject("unexpected artifact download status")
        self.api.redirect_status = 200
        self.api.encoding = "gzip"
        self.reject("unexpected artifact content encoding")

    def malformed(self, mode):
        # Use new digest metadata for malformed ZIP, exercising extraction gates
        # rather than only transport rejection. Fail on last variant to exercise cleanup.
        platform = "macos-arm64-qt"
        files = sorted((self.original / platform).iterdir())
        raw = io.BytesIO()
        with zipfile.ZipFile(raw, "w") as archive:
            for index, item in enumerate(files):
                if index == 0 and mode == "missing":
                    continue
                name = "../" + item.name if index == 0 and mode == "traversal" else item.name
                info = zipfile.ZipInfo(name)
                if index == 0 and mode == "symlink":
                    info.create_system = 3
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(info, b"" if index == 0 and mode == "empty" else item.read_bytes())
            if mode == "extra":
                archive.writestr("unreviewed.txt", b"bad")
            if mode == "duplicate":
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr(files[0].name, b"bad")
        self.replace(platform, raw.getvalue())

    def test_exact_inventory_and_no_partial_input_after_last_variant_failure(self):
        for mode in ("missing", "extra", "duplicate", "traversal"):
            with self.subTest(mode=mode):
                self.malformed(mode)
                self.reject("inventory mismatch")
        self.assertFalse((self.root / "unreviewed.txt").exists())

    def test_unsafe_member_rejected(self):
        for mode in ("symlink", "empty"):
            with self.subTest(mode=mode):
                self.malformed(mode)
                self.reject("unsafe artifact ZIP member")

    def test_unpacked_size_bound(self):
        with patch("download_source_artifacts.MAX_UNPACKED", 1):
            self.reject("exceeds unpacked limit")

    def test_preexisting_input_not_overwritten(self):
        self.output.mkdir()
        marker = self.output / "keep"
        marker.write_text("unchanged")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.run_download()
        self.assertEqual(marker.read_text(), "unchanged")
        self.assertFalse(self.api.requests)

    def test_invalid_source_metadata_blocks_download(self):
        self.record()["id"] = self.record("windows-x64-core")["id"]
        self.reject("invalid source artifact identity")
        self.assertFalse(self.api.requests)


if __name__ == "__main__":
    unittest.main()
