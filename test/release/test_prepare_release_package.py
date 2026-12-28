#!/usr/bin/env python3
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "contrib/release"))
from prepare_release_package import prepare
from release_contract import EXPECTED, FAMILIES, WORKFLOWS, names, public_names, provenance_for, sha256
from verify_release_manifest import verify, verify_public

CANDIDATE = "a" * 40
TAG = "v1.0.0.0-rc99"
RUNS = {family: {"run_id": str(i), "run_attempt": "2", "head_sha": CANDIDATE,
                "head_branch": "development", "event": "workflow_dispatch",
                "workflow": WORKFLOWS[family], "repository": "badcoin-project/badcoin"}
        for i, family in enumerate(FAMILIES, 101)}
RUNS["arm64"]["artifacts"] = {}
for i, platform in enumerate(EXPECTED, 200):
    RUNS[platform.split("-")[0]].setdefault("artifacts", {})[platform] = {
        "id": str(i), "digest": "sha256:" + "c"*64, "size": 100}



def create_input(root, candidate=CANDIDATE):
    for platform, binaries in EXPECTED.items():
        dest = root / platform
        dest.mkdir(parents=True)
        data = {name: (platform + name).encode() for name in binaries}
        data["SHA256SUMS.txt"] = "".join("%s  %s\n" % (hashlib.sha256(data[name]).hexdigest(), name)
                                          for name in binaries).encode()
        if platform.startswith("macos"):
            archive, checksum, _ = names(platform)
            with tarfile.open(dest / archive, "w:gz") as tar:
                info = tarfile.TarInfo(".")
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
                for name, content in data.items():
                    info = tarfile.TarInfo("./" + name)
                    info.size = len(content)
                    info.mode = 0o644 if name == "SHA256SUMS.txt" else 0o755
                    tar.addfile(info, io.BytesIO(content))
            (dest / checksum).write_text("%s  %s\n" % (sha256(dest / archive), archive))
            prov = platform + ".provenance.json"
        else:
            for name, content in data.items():
                (dest / name).write_bytes(content)
            prov = "provenance.json"
        (dest / prov).write_text(json.dumps(provenance_for(platform, candidate, RUNS)))


class ReleasePackageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.input, self.output = self.root / "input", self.root / "output"
        create_input(self.input)

    def prep(self, runs=RUNS, tag=TAG, candidate=CANDIDATE):
        return prepare(self.input, self.output, candidate, tag, runs)

    def test_prepares_complete_unsigned_package_and_preserves_macos(self):
        digest = self.prep()
        self.assertEqual(verify(self.output, TAG, digest, CANDIDATE, RUNS), digest)
        manifest = json.loads((self.output / "release-manifest.json").read_text())
        self.assertEqual(manifest["candidate_commit"], CANDIDATE)
        self.assertTrue(manifest["unsigned"])
        self.assertEqual(len(manifest["artifacts"]), 15)
        self.assertEqual({entry["filename"] for entry in manifest["artifacts"]}, public_names())
        for platform in ("macos-arm64-core", "macos-arm64-qt"):
            archive, checksum, _ = names(platform)
            for name in (archive, checksum):
                self.assertEqual((self.input / platform / name).read_bytes(), (self.output / "packages" / name).read_bytes())
        second = self.root / "second"
        self.assertEqual(prepare(self.input, second, CANDIDATE, TAG, RUNS), digest)
        for p in (self.output / "packages").iterdir():
            self.assertEqual(p.read_bytes(), (second / "packages" / p.name).read_bytes())

    def test_rejects_wrong_sha_run_attempt_workflow_repository_and_platform(self):
        path = self.input / "linux-x64-core/provenance.json"
        original = json.loads(path.read_text())
        for key, value in [("commit", "b"*40), ("run_id", "909"), ("run_attempt", "1"),
                           ("workflow", "wrong.yml"), ("repository", "fork/coin"), ("platform", "windows-x64-core")]:
            with self.subTest(key=key):
                path.write_text(json.dumps(dict(original, **{key: value})))
                with self.assertRaises(ValueError):
                    prepare(self.input, self.root / key, CANDIDATE, TAG, RUNS)

    def test_rejects_missing_platform_provenance(self):
        (self.input / "windows-x64-qt/provenance.json").unlink()
        with self.assertRaises(ValueError):
            self.prep()

    def test_rejects_invalid_binary_checksum(self):
        (self.input / "linux-x64-core/badcoind").write_bytes(b"altered")
        with self.assertRaises(ValueError):
            self.prep()

    def test_rejects_invalid_tag(self):
        with self.assertRaises(ValueError):
            self.prep(tag="v1.0.0.0")

    def test_rejects_extra_recursive_file_and_extra_root(self):
        p = self.input / "windows-x64-core/nested"
        p.mkdir()
        (p / "badcoind.exe").write_bytes(b"unexpected")
        with self.assertRaises(ValueError):
            self.prep()
        (self.input / "extra").mkdir()
        with self.assertRaises(ValueError):
            prepare(self.input, self.root / "extra", CANDIDATE, TAG, RUNS)

    def test_rejects_symlink(self):
        p = self.input / "linux-x64-core/badcoin-cli"
        p.unlink()
        p.symlink_to("badcoind")
        with self.assertRaises(ValueError):
            self.prep()

    def test_rejects_macos_old_wrong_checksum_filename(self):
        p = self.input / "macos-arm64-core" / names("macos-arm64-core")[1]
        p.rename(p.with_name("badcoin-macos-arm64-core.tar.gz.SHA256SUMS.txt"))
        with self.assertRaises(ValueError):
            self.prep()

    def test_rejects_macos_archive_extra_member_even_with_valid_outer_checksum(self):
        platform = "macos-arm64-core"
        archive, checksum, _ = names(platform)
        source = self.input / platform / archive
        with tarfile.open(source, "w:gz") as tar:
            info = tarfile.TarInfo("nested/evil")
            info.size = 4
            tar.addfile(info, io.BytesIO(b"test"))
        (source.parent / checksum).write_text("%s  %s\n" % (sha256(source), archive))
        with self.assertRaises(ValueError):
            self.prep()

    def test_rejects_manifest_tamper_missing_extra_nested_and_altered_bytes(self):
        digest = self.prep()
        package = self.output / "packages"
        path = package / names("linux-x64-core")[0]
        original = path.read_bytes()
        path.write_bytes(b"tampered")
        with self.assertRaises(ValueError):
            verify(self.output, TAG, digest)
        path.unlink()
        with self.assertRaises(ValueError):
            verify(self.output, TAG, digest)
        path.write_bytes(original)
        folder = package / "nested"
        folder.mkdir()
        (folder / path.name).write_bytes(original)
        with self.assertRaises(ValueError):
            verify(self.output, TAG, digest)
        (folder / path.name).unlink()
        folder.rmdir()
        manifest = self.output / "release-manifest.json"
        data = json.loads(manifest.read_text())
        data["artifacts"].append(data["artifacts"][0])
        manifest.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            verify(self.output, TAG)  # duplicate even without pinned hash
        with self.assertRaises(ValueError):
            verify(self.output, TAG, digest)

    def test_rejects_wrong_expected_identity(self):
        digest = self.prep()
        for tag, sha, candidate in [("v1.0.0.0-rc98", digest, CANDIDATE),
                                    (TAG, "f"*64, CANDIDATE), (TAG, digest, "b"*40)]:
            with self.subTest(tag=tag, sha=sha, candidate=candidate):
                with self.assertRaises(ValueError):
                    verify(self.output, tag, sha, candidate)


if __name__ == "__main__":
    unittest.main()
