"""Mocked API only: no token, network, subprocess, or live operation."""
import copy
import hashlib
import os
import tempfile
import unittest
from pathlib import Path

from test_prepare_release_package import CANDIDATE, TAG, RUNS, create_input
from prepare_release_package import prepare
from release_contract import EXPECTED, REPO, public_names
from release_remote import (EXPECTED_JOBS, approved_notes, dispatch_context, promote,
                            require_publication, require_draft, source_run, validate_sources, verify_staging_run,
                            publish_existing, review_sha, text_sha)

STABLE = TAG.rsplit("-rc", 1)[0]
ENV = {"GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REF": "refs/heads/development",
       "GITHUB_REPOSITORY": REPO, "GITHUB_WORKFLOW_REF": REPO + "/.github/workflows/release-promotion.yml@refs/heads/development",
       "DRAFT_ENABLED": "v2-owner-reviewed"}
PUB_ENV = dict(ENV, GITHUB_WORKFLOW_REF=REPO + "/.github/workflows/release-publication.yml@refs/heads/development",
               PUBLICATION_ENABLED="v2-owner-reviewed")


class FakeGitHub:
    def __init__(self, directory):
        self.mutations = []
        self.tags = {TAG: CANDIDATE}
        self.releases = {"1": {"id": 1, "tag_name": TAG, "draft": False, "prerelease": True, "body": "RC"}}
        self.assets = {"1": {i: (p.name, p.read_bytes()) for i, p in enumerate(sorted(directory.iterdir()), 1)}}

    def absent(self, path):
        if "/tags/" in path and path.rsplit("/", 1)[-1] in self.tags:
            raise ValueError("existing ref")

    def pages(self, path, key=None):
        if path == "/releases":
            return list(self.releases.values())
        rid = path.split("/")[2]
        return [{"id": rid_id * 1000 + i, "name": name, "size": len(content), "state": "uploaded",
                 "digest": "sha256:" + hashlib.sha256(content).hexdigest()}
                for i, (name, content) in self.assets[rid].items() for rid_id in [int(rid)]]

    def download(self, asset_id, path):
        rid, idx = divmod(asset_id, 1000)
        path.write_bytes(self.assets[str(rid)][idx][1])

    def json(self, path, method="GET", data=None, upload=False):
        if method == "GET":
            if path.startswith("/git/ref/tags/"):
                return {"object": {"type": "commit", "sha": self.tags[path.rsplit("/", 1)[-1]]}}
            return copy.deepcopy(self.releases[path.split("/")[2]])
        self.mutations.append((path, method))
        if path == "/git/refs":
            self.tags[data["ref"].rsplit("/", 1)[-1]] = data["sha"]
            return {}
        if path == "/releases":
            self.releases["2"] = dict(data, id=2, html_url="https://github.com/" + REPO + "/releases/tag/" + data["tag_name"])
            self.assets["2"] = {}
            return copy.deepcopy(self.releases["2"])
        if upload:
            from urllib.parse import parse_qs, urlsplit
            name = parse_qs(urlsplit(path).query)["name"][0]
            self.assets["2"][len(self.assets["2"]) + 1] = (name, data)
            return {"name": name, "state": "uploaded"}
        self.releases["2"].update(data)
        return copy.deepcopy(self.releases["2"])


class PromoteTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        old = Path.cwd()
        self.addCleanup(os.chdir, old)
        os.chdir(temp.name)
        create_input(Path("input"))
        self.digest = prepare(Path("input"), Path("stage"), CANDIDATE, TAG, RUNS)
        public = Path("public")
        public.mkdir()
        for p in [Path("stage/release-manifest.json"), *Path("stage/packages").iterdir()]:
            (public / p.name).write_bytes(p.read_bytes())
        self.api = FakeGitHub(public)

    def run_promotion(self, **kwargs):
        args = dict(api=self.api, rc_release_id="1", rc_tag=TAG, stable_tag=STABLE,
                    candidate=CANDIDATE, manifest_sha=self.digest, notes="Reviewed", env=ENV)
        args.update(kwargs)
        return promote(**args)

    def test_promotion_exact_bytes_and_source(self):
        review = self.run_promotion()
        self.assertTrue(self.api.releases["2"]["draft"])
        self.assertNotIn(("/releases/2", "PATCH"), self.api.mutations)
        with tempfile.TemporaryDirectory() as publish_dir:
            old = Path.cwd()
            os.chdir(publish_dir)
            try:
                publish_existing(self.api, "2", CANDIDATE, TAG, STABLE, self.digest,
                                 text_sha("Reviewed"), review_sha(review), PUB_ENV, "1")
            finally:
                os.chdir(old)
        self.assertEqual(self.api.tags[STABLE], CANDIDATE)
        self.assertEqual(dict(self.api.assets["1"].values()), dict(self.api.assets["2"].values()))
        self.assertTrue(self.api.releases["1"]["prerelease"])
        self.assertFalse(self.api.releases["2"]["prerelease"])
        self.assertFalse(self.api.releases["2"]["draft"])
        self.assertEqual(self.api.mutations[-1], ("/releases/2", "PATCH"))

    def test_unapproved_wrong_ref_event_repo_or_enable_latch_never_mutate(self):
        for key, value in [("DRAFT_ENABLED", ""), ("GITHUB_REF", "refs/heads/feature"),
                           ("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_REPOSITORY", "fork/badcoin")]:
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    self.run_promotion(env=dict(ENV, **{key: value}))
                self.assertEqual(self.api.mutations, [])

    def test_wrong_rc_tag_candidate_manifest_or_stable_tag_never_mutate(self):
        for args in [{"rc_tag": "invalid"}, {"candidate": "b"*40}, {"stable_tag": "v2.0.0.0"}]:
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    self.run_promotion(**args)
                self.assertEqual(self.api.mutations, [])
        with self.assertRaises(ValueError):
            self.run_promotion(manifest_sha="f"*64)
        self.assertEqual(self.api.mutations, [])

    def test_missing_extra_duplicate_or_tampered_assets_never_mutate(self):
        original = copy.deepcopy(self.api.assets["1"])
        for mutation in ("missing", "extra", "duplicate", "tampered"):
            self.api.assets["1"] = copy.deepcopy(original)
            if Path("accepted-rc").exists():
                import shutil
                shutil.rmtree("accepted-rc")
            if mutation == "missing":
                self.api.assets["1"].pop(1)
            elif mutation == "extra":
                self.api.assets["1"][99] = ("extra", b"x")
            elif mutation == "duplicate":
                self.api.assets["1"][99] = original[1]
            else:
                self.api.assets["1"][1] = (original[1][0], b"altered")
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    self.run_promotion()
                self.assertEqual(self.api.mutations, [])

    def test_rejects_draft_non_rc_existing_stable(self):
        self.api.releases["1"]["draft"] = True
        with self.assertRaises(ValueError):
            self.run_promotion()
        self.api.releases["1"]["draft"] = False
        self.api.releases["1"]["prerelease"] = False
        with self.assertRaises(ValueError):
            self.run_promotion()
        self.api.releases["1"]["prerelease"] = True
        self.api.tags[STABLE] = CANDIDATE
        with self.assertRaises(ValueError):
            self.run_promotion()
        self.assertEqual(self.api.mutations, [])

    def test_draft_readback_mismatch_prevents_publication(self):
        download = self.api.download
        def alter(asset_id, path):
            download(asset_id, path)
            if path.parent.name == "draft-readback" and path.name == "release-manifest.json":
                path.write_bytes(b"tampered")
        self.api.download = alter
        with self.assertRaises(ValueError):
            self.run_promotion()
        self.assertTrue(self.api.releases["2"]["draft"])
        self.assertNotIn(("/releases/2", "PATCH"), self.api.mutations)

    def test_notes_review_hash_required_and_footer_separate(self):
        text = "Reviewed public notes\n"
        digest = hashlib.sha256(text.encode()).hexdigest()
        self.assertIn("Packages are unsigned.", approved_notes(text, digest, TAG, True))
        with self.assertRaises(ValueError):
            approved_notes(text, "f"*64, TAG)


class SourceRunTest(unittest.TestCase):
    def setUp(self):
        self.run = {"id": 101, "status": "completed", "conclusion": "success", "head_sha": CANDIDATE,
                    "head_branch": "development", "event": "push", "path": ".github/workflows/linux-artifacts.yml",
                    "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO}, "run_attempt": 2}
        self.jobs = [{"name": job, "conclusion": "success"} for job in EXPECTED_JOBS["linux"]]
        self.artifacts = [{"id": 1234, "name": "badcoin-linux-x64-core", "expired": False,
                           "size_in_bytes": 10, "digest": "sha256:" + "c"*64,
                           "workflow_run": {"id": 101, "head_sha": CANDIDATE}}]

    def json(self, path):
        return self.run

    def pages(self, path, key=None):
        return self.jobs if key == "jobs" else self.artifacts

    def test_identity_and_job_attempt(self):
        self.assertEqual(source_run(self, "101", "linux", CANDIDATE)["run_attempt"], "2")
        for key, value in [("id", 102), ("head_sha", "b"*40), ("head_branch", "feature"), ("event", "pull_request"),
                           ("status", "in_progress"), ("conclusion", "cancelled"), ("run_attempt", 0),
                           ("path", ".github/workflows/windows-artifacts.yml"), ("head_repository", {"full_name": "fork/coin"})]:
            with self.subTest(key=key):
                old = self.run[key]
                self.run[key] = value
                with self.assertRaises(ValueError):
                    source_run(self, "101", "linux", CANDIDATE)
                self.run[key] = old

    def test_docs_skip_and_bad_artifacts_never_qualify(self):
        self.jobs[0]["conclusion"] = "skipped"
        with self.assertRaises(ValueError):
            source_run(self, "101", "linux", CANDIDATE)
        self.jobs[0]["conclusion"] = "success"
        self.artifacts[0]["expired"] = True
        with self.assertRaises(ValueError):
            source_run(self, "101", "linux", CANDIDATE)
        self.artifacts[0]["expired"] = False
        self.artifacts.append(self.artifacts[0])
        with self.assertRaises(ValueError):
            source_run(self, "101", "linux", CANDIDATE)

    def test_rejects_wrong_staging_run_and_candidate_or_tag(self):
        self.run.update({"path": ".github/workflows/release-preparation.yml", "event": "workflow_dispatch"})
        self.artifacts = [{"name": "badcoin-release-ready-staging", "expired": False, "size_in_bytes": 10}]
        self.absent = lambda path: None
        self.pages = lambda path, key=None: self.artifacts if key == "artifacts" else []
        verify_staging_run(self, "101", CANDIDATE, CANDIDATE, TAG)
        for run_id, workflow_sha, candidate, tag in [("102", CANDIDATE, CANDIDATE, TAG),
                ("101", "b"*40, CANDIDATE, TAG), ("101", CANDIDATE, "invalid", TAG),
                ("101", CANDIDATE, CANDIDATE, "v1.0.0.0")]:
            with self.subTest(run_id=run_id, workflow_sha=workflow_sha, candidate=candidate, tag=tag):
                with self.assertRaises(ValueError):
                    verify_staging_run(self, run_id, workflow_sha, candidate, tag)

    def test_duplicate_source_run_ids_refused_before_api(self):
        with self.assertRaises(ValueError):
            validate_sources(self, CANDIDATE, TAG, ["101", "101", "103"])
