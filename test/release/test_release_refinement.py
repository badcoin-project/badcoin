"""R2 local fixtures only. REST requests are simulated; no live release operations."""
import copy
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from email.message import Message
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from test_prepare_release_package import CANDIDATE, TAG, RUNS, create_input
from test_release_remote import FakeGitHub, ENV, PUB_ENV, STABLE
from prepare_release_package import prepare
from release_contract import FAMILIES, WORKFLOWS, REPO, public_names
from release_remote import (GitHub, EXPECTED_JOBS, resolve_sources, revalidate_sources,
                            create_rc_draft, create_draft, publish_existing, promote,
                            review_sha, text_sha, write_review)

DRAFT_ENV = dict(ENV, GITHUB_WORKFLOW_REF=REPO + "/.github/workflows/release-draft.yml@refs/heads/development",
                 GITHUB_SHA=CANDIDATE)
NOTES = "Independently reviewed notes.\n\nPackages are unsigned. This is a release candidate, not the stable release."


class MockSourceAPI(GitHub):
    """Exercise real pagination logic with fake REST pages and identities."""
    def __init__(self):
        self.calls, self.mutations = [], []
        self.runs, self.listed, self.jobs, self.artifacts = {}, {}, {}, {}
        self.adjust_total = {}
        for family, record in RUNS.items():
            rid = int(record["run_id"])
            row = {"id": rid, "head_sha": CANDIDATE, "head_branch": "development", "event": "workflow_dispatch",
                   "path": ".github/workflows/" + WORKFLOWS[family],
                   "repository": {"full_name": REPO}, "head_repository": {"full_name": REPO},
                   "run_attempt": 2, "status": "completed", "conclusion": "success"}
            self.runs[rid] = row
            self.listed[family] = [row]
            self.jobs[rid] = [{"id": rid*100+i, "name": name, "conclusion": "success"}
                              for i, name in enumerate(sorted(EXPECTED_JOBS[family]), 1)]
            self.artifacts[rid] = [{"id": int(a["id"]), "name": "badcoin-" + platform, "state": "uploaded",
                                    "size_in_bytes": a["size"], "digest": a["digest"], "expired": False,
                                    "workflow_run": {"id": rid, "head_sha": CANDIDATE}}
                                   for platform, a in record["artifacts"].items()]
        self.runs[500] = dict(self.runs[101], id=500, path=".github/workflows/release-preparation.yml")
        self.artifacts[500] = [{"id": 10000, "name": "badcoin-release-ready-staging", "expired": False,
                                "size_in_bytes": 999, "digest": "sha256:" + "c"*64}]

    def absent(self, path):
        self.calls.append(("absent", path))

    def json(self, path, method="GET", data=None, upload=False):
        self.calls.append((method, path))
        if method != "GET":
            self.mutations.append((method, path))
            raise AssertionError("discovery must not write")
        parts = urlsplit(path)
        query = parse_qs(parts.query)
        p = parts.path.split("/")
        if parts.path == "/releases":
            return []
        if p[1:3] == ["actions", "workflows"]:
            family = p[3].split("-")[0]
            assert query["head_sha"] == [CANDIDATE] and "status" not in query
            rows, key = self.listed[family], "workflow_runs"
        elif p[1:3] == ["actions", "runs"]:
            rid = int(p[3])
            if len(p) == 4:
                return copy.deepcopy(self.runs[rid])
            if p[-1] == "jobs":
                assert p[5] == str(self.runs[rid]["run_attempt"])
                rows, key = self.jobs[rid], "jobs"
            else:
                rows, key = self.artifacts[rid], "artifacts"
        else:
            raise AssertionError(path)
        n = int(query.get("page", ["1"])[0])
        offset = (n-1)*100
        return {key: copy.deepcopy(rows[offset:offset+100]),
                "total_count": self.adjust_total.get((key, n), len(rows))}


class ResolveTest(unittest.TestCase):
    def setUp(self):
        self.api = MockSourceAPI()

    def resolve(self):
        return resolve_sources(self.api, CANDIDATE, TAG)

    def reject(self):
        with self.assertRaises(ValueError):
            self.resolve()
        self.assertFalse(self.api.mutations)

    def test_unique_four_runs_and_five_artifacts(self):
        self.assertEqual(self.resolve(), RUNS)
        self.assertEqual(revalidate_sources(self.api, CANDIDATE, TAG, RUNS), RUNS)
        self.assertFalse(self.api.mutations)

    def test_pagination_checks_all_pages_not_only_first(self):
        run = self.api.listed["linux"][0]
        self.api.listed["linux"] = [dict(run, id=1000+i, event="pull_request") for i in range(100)] + [run]
        self.assertEqual(self.resolve(), RUNS)
        self.assertTrue(any("page=2" in p for _, p in self.api.calls))
        self.api.listed["linux"].append(dict(run, id=9999))
        self.reject()

    def test_incomplete_changed_capped_and_duplicate_paginated_inventory(self):
        original = self.api.listed["linux"][0]
        candidates = [
            ({("workflow_runs", 1): 2}, [original]),
            ({("workflow_runs", 1): 1000}, [original]),
            ({("workflow_runs", 2): 102}, [dict(original, id=1000+i, event="pull_request") for i in range(100)]+[original]),
            ({}, [original, original]),
        ]
        for totals, rows in candidates:
            with self.subTest(totals=totals):
                self.api.adjust_total = totals
                self.api.listed["linux"] = rows
                self.reject()

    def test_no_silent_selection_when_multiple_trusted_even_if_one_failed(self):
        original = self.api.listed["linux"][0]
        for conclusion in ("success", "failure", "cancelled", "skipped"):
            with self.subTest(conclusion=conclusion):
                self.api.listed["linux"] = [dict(original, id=777, conclusion=conclusion), original]
                self.reject()

    def test_missing_wrong_sha_and_untrusted_refs_events_repositories(self):
        original = self.api.listed["linux"][0]
        for rows in ([], [dict(original, head_sha="b"*40)], [dict(original, head_branch="feature")],
                     [dict(original, event="pull_request")], [dict(original, head_repository={"full_name":"fork/badcoin"})],
                     [dict(original, repository={"full_name":"fork/badcoin"})],
                     [dict(original, path=".github/workflows/not-linux.yml")]):
            with self.subTest(rows=rows):
                self.api.listed["linux"] = rows
                self.reject()

    def test_failed_cancelled_skipped_and_running_hold(self):
        original = self.api.listed["linux"][0]
        for conclusion in ("failure", "cancelled", "skipped", "timed_out", None):
            with self.subTest(conclusion=conclusion):
                self.api.listed["linux"] = [dict(original, conclusion=conclusion)]
                self.reject()
        self.api.listed["linux"] = [dict(original, status="in_progress")]
        self.reject()

    def test_no_qualification_of_skipped_job_or_expired_missing_digest_artifacts(self):
        self.api.jobs[101][0]["conclusion"] = "skipped"
        self.reject()
        self.api.jobs[101][0]["conclusion"] = "success"
        asset = self.api.artifacts[101][0]
        for key, value in (("expired", True), ("digest", None), ("size_in_bytes", 0),
                           ("workflow_run", {"id": 999, "head_sha": CANDIDATE})):
            old = asset[key]
            asset[key] = value
            self.reject()
            asset[key] = old

    def test_attempt_drift_during_selection(self):
        self.api.listed["linux"] = [dict(self.api.runs[101], run_attempt=1)]
        self.reject()

    def test_pinned_digest_attempt_or_new_run_drift_holds_no_substitution(self):
        pinned = self.resolve()
        self.api.artifacts[101][0]["digest"] = "sha256:" + "d"*64
        with self.assertRaisesRegex(ValueError, "pinned source identity changed"):
            revalidate_sources(self.api, CANDIDATE, TAG, pinned)
        self.api.artifacts[101][0]["digest"] = "sha256:" + "c"*64
        self.api.runs[101]["run_attempt"] = 3
        with self.assertRaisesRegex(ValueError, "pinned source selection changed"):
            revalidate_sources(self.api, CANDIDATE, TAG, pinned)
        self.api.runs[101]["run_attempt"] = 2
        self.api.listed["linux"] = [dict(self.api.runs[101], id=999)]
        with self.assertRaisesRegex(ValueError, "pinned source selection changed"):
            revalidate_sources(self.api, CANDIDATE, TAG, pinned)
        self.assertFalse(self.api.mutations)


class DraftAPI(FakeGitHub):
    """Release state plus exact staging/source-run responses; mutation trace only."""
    def __init__(self, public, existing_rc=False):
        super().__init__(public)
        if not existing_rc:
            self.tags, self.releases, self.assets = {}, {}, {}
        self.sources = MockSourceAPI()
        self.fail_method = None
        self.patch_after_failure = False

    def pages(self, path, key=None):
        if path.startswith("/actions/"):
            return self.sources.pages(path, key)
        return super().pages(path, key)

    def json(self, path, method="GET", data=None, upload=False):
        if path.startswith("/actions/"):
            return self.sources.json(path, method, data, upload)
        if method != "GET" and self.fail_method == (method, "upload" if upload else path):
            self.mutations.append((path, method))
            raise ValueError("simulated remote write failure")
        result = super().json(path, method, data, upload)
        if method == "PATCH" and self.patch_after_failure:
            raise ValueError("simulated lost publication response after transition")
        return result


class DraftLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        old = Path.cwd()
        self.addCleanup(os.chdir, old)
        os.chdir(self.root)
        create_input(Path("input"))
        self.manifest = prepare(Path("input"), Path("staging"), CANDIDATE, TAG, RUNS)
        public = Path("public")
        public.mkdir()
        for path in [Path("staging/release-manifest.json"), *Path("staging/packages").iterdir()]:
            (public / path.name).write_bytes(path.read_bytes())
        self.api = DraftAPI(public)

    def draft(self, **overrides):
        args = dict(api=self.api, staging=Path("staging"), candidate=CANDIDATE, tag=TAG,
                    manifest_sha=self.manifest, notes=NOTES, env=DRAFT_ENV, staging_run="500")
        args.update(overrides)
        return create_rc_draft(**args)

    def publish(self, record, **overrides):
        args = dict(api=self.api, release_id=record["draft_id"], candidate=CANDIDATE, rc_tag=TAG,
                    target_tag=record["target_tag"], manifest_sha=self.manifest,
                    notes_sha=record["notes_sha256"], approved_review_sha=review_sha(record),
                    env=PUB_ENV, rc_release_id=None)
        args.update(overrides)
        # Each approval invocation has an independent scratch runner.
        with tempfile.TemporaryDirectory(dir=self.root) as temp:
            old = Path.cwd()
            os.chdir(temp)
            try:
                return publish_existing(**args)
            finally:
                os.chdir(old)

    def reject_publish(self, record, **overrides):
        before = list(self.api.mutations)
        with self.assertRaises((ValueError, KeyError)):
            self.publish(record, **overrides)
        self.assertEqual(self.api.mutations, before)

    def test_rc_persistent_draft_exact_review_record_and_no_publication(self):
        result = self.draft()
        self.assertTrue(self.api.releases["2"]["draft"])
        self.assertTrue(self.api.releases["2"]["prerelease"])
        self.assertEqual(self.api.tags[TAG], CANDIDATE)
        self.assertEqual(result["candidate"], CANDIDATE)
        self.assertEqual(result["manifest_sha256"], self.manifest)
        self.assertEqual(result["notes_sha256"], text_sha(NOTES))
        self.assertEqual(len(result["assets"]), 16)
        self.assertEqual(set(x["name"] for x in result["assets"]), public_names() | {"release-manifest.json"})
        self.assertEqual(len({x["id"] for x in result["assets"]}), 16)
        self.assertNotIn(("/releases/2", "PATCH"), self.api.mutations)
        write_review(result)
        self.assertEqual(hashlib.sha256(Path("draft-review.json").read_bytes()).hexdigest(), review_sha(result))
        self.assertEqual(json.loads(Path("draft-review.json").read_text()), result)

    def test_draft_approval_and_source_manifest_required_before_any_write(self):
        for args in ({"env": dict(DRAFT_ENV, DRAFT_ENABLED="")}, {"env": PUB_ENV},
                     {"manifest_sha": "f"*64}, {"staging_run": "101"}, {"candidate": "b"*40}):
            with self.subTest(args=args), self.assertRaises((ValueError, KeyError)):
                self.draft(**args)
            self.assertFalse(self.api.mutations)
        self.api.sources.artifacts[101][0]["expired"] = True
        with self.assertRaises(ValueError):
            self.draft()
        self.assertFalse(self.api.mutations)

    def test_publication_only_patch_and_no_ci_or_upload_needed_after_verified_draft(self):
        result = self.draft()
        self.api.sources = None  # old CI runs/artifacts no longer accessible
        before = list(self.api.mutations)
        self.publish(result)
        self.assertEqual(self.api.mutations[len(before):], [("/releases/2", "PATCH")])
        self.assertFalse(self.api.releases["2"]["draft"])
        self.assertTrue(self.api.releases["2"]["prerelease"])
        self.reject_publish(result)  # already published is not a retry target

    def test_unapproved_wrong_draft_manifest_notes_hash_id_status_ref_or_tag(self):
        result = self.draft()
        for overrides in ({"approved_review_sha":"0"*64}, {"approved_review_sha":""}, {"notes_sha":"f"*64},
                          {"manifest_sha":"f"*64}, {"release_id":"999"}, {"target_tag":"v2.0.0.0"},
                          {"candidate":"b"*40}, {"env": dict(PUB_ENV, PUBLICATION_ENABLED="")},
                          {"env": dict(PUB_ENV, GITHUB_REF="refs/heads/feature")}, {"env": DRAFT_ENV}):
            with self.subTest(overrides=overrides):
                self.reject_publish(result, **overrides)

    def test_draft_metadata_edits_prevent_publish(self):
        result = self.draft()
        release = self.api.releases["2"]
        for key, value in (("name","Edited title"), ("body","Edited notes"),
                           ("target_commitish","development"), ("prerelease",False), ("draft",False),
                           ("html_url","https://evil.invalid/"), ("tag_name","v2.0.0.0-rc1")):
            old = release[key]
            release[key] = value
            self.reject_publish(result)
            release[key] = old
        self.api.tags[TAG] = "b"*40
        self.reject_publish(result)
        self.api.tags[TAG] = CANDIDATE
        self.api.releases["3"] = dict(release, id=3)
        self.reject_publish(result)

    def test_missing_extra_tampered_and_replaced_same_bytes_asset_refused(self):
        result = self.draft()
        original = copy.deepcopy(self.api.assets["2"])
        for kind in ("missing", "extra", "tampered", "replaced", "duplicate"):
            with self.subTest(kind=kind):
                self.api.assets["2"] = copy.deepcopy(original)
                name, raw = self.api.assets["2"][1]
                if kind == "missing":
                    self.api.assets["2"].pop(1)
                elif kind == "extra":
                    self.api.assets["2"][99] = ("extra", b"x")
                elif kind == "tampered":
                    self.api.assets["2"][1] = (name, raw+b"x")
                elif kind == "replaced":
                    self.api.assets["2"][99] = self.api.assets["2"].pop(1)
                else:
                    self.api.assets["2"][99] = (name, raw)
                self.reject_publish(result)

    def test_asset_api_digest_mismatch_prevents_publish(self):
        result = self.draft()
        pages = self.api.pages
        def wrong_digest(path, key=None):
            rows = pages(path, key)
            if path == "/releases/2/assets":
                rows[0]["digest"] = "sha256:" + "0"*64
            return rows
        self.api.pages = wrong_digest
        self.reject_publish(result)

    def test_asset_replacement_during_download_prevents_transition(self):
        result = self.draft()
        original = self.api.download
        changed = False
        def replace_after_read(asset_id, path):
            nonlocal changed
            original(asset_id, path)
            if not changed:
                self.api.assets["2"][99] = self.api.assets["2"].pop(1)
                changed = True
        self.api.download = replace_after_read
        self.reject_publish(result)
        self.assertTrue(self.api.releases["2"]["draft"])

    def test_post_transition_readback_failure_reports_failure_without_retry(self):
        result = self.draft()
        before = list(self.api.mutations)
        original = self.api.download
        def corrupt_after_patch(asset_id, path):
            original(asset_id, path)
            if not self.api.releases["2"]["draft"]:
                path.write_bytes(b"wrong published readback")
        self.api.download = corrupt_after_patch
        with self.assertRaises(ValueError):
            self.publish(result)
        self.assertEqual(self.api.mutations[len(before):], [("/releases/2", "PATCH")])
        self.assertFalse(self.api.releases["2"]["draft"])

    def test_tag_only_failure_retained_and_repeated_draft_refused(self):
        self.api.fail_method = ("POST", "/releases")
        with self.assertRaises(ValueError):
            self.draft()
        self.assertEqual(self.api.tags[TAG], CANDIDATE)
        self.assertFalse(self.api.releases)
        self.assertFalse(any(m == "PATCH" for _, m in self.api.mutations))
        before = list(self.api.mutations)
        self.api.fail_method = None
        with self.assertRaises(ValueError):
            # Direct core function in fresh working dir exercises existing-tag refusal.
            create_draft(self.api, Path("public"), CANDIDATE, TAG, TAG, self.manifest, NOTES)
        self.assertEqual(self.api.mutations, before)

    def test_upload_failure_leaves_unpublished_draft_no_automatic_repair(self):
        self.api.fail_method = ("POST", "upload")
        with self.assertRaises(ValueError):
            self.draft()
        self.assertTrue(self.api.releases["2"]["draft"])
        self.assertNotIn(("/releases/2", "PATCH"), self.api.mutations)
        self.assertFalse(Path("draft-review.json").exists())

    def test_lost_patch_response_no_retry_or_cleanup(self):
        result = self.draft()
        self.api.patch_after_failure = True
        before = list(self.api.mutations)
        with self.assertRaises(ValueError):
            self.publish(result)
        self.assertFalse(self.api.releases["2"]["draft"])
        self.assertEqual(self.api.mutations[len(before):], [("/releases/2", "PATCH")])
        self.reject_publish(result)

    def test_stable_draft_then_publish_identical_16_bytes_and_no_rc_mutation(self):
        self.api = DraftAPI(Path("public"), existing_rc=True)
        rc = copy.deepcopy(self.api.releases["1"])
        assets = copy.deepcopy(self.api.assets["1"])
        result = promote(self.api, "1", TAG, STABLE, CANDIDATE, self.manifest, "Stable reviewed", ENV)
        self.assertTrue(self.api.releases["2"]["draft"])
        self.assertFalse(self.api.releases["2"]["prerelease"])
        self.assertEqual(dict(assets.values()), dict(self.api.assets["2"].values()))
        self.assertEqual(self.api.tags[STABLE], CANDIDATE)
        self.reject_publish(result)  # missing accepted RC identity
        self.publish(result, rc_release_id="1")
        self.assertFalse(self.api.releases["2"]["draft"])
        self.assertEqual(self.api.releases["1"], rc)
        self.assertEqual(self.api.assets["1"], assets)
        self.assertEqual(dict(assets.values()), dict(self.api.assets["2"].values()))
        self.assertTrue(all("/releases/1" not in path for path,_ in self.api.mutations))

    def test_stable_rc_asset_identity_drift_prevents_publication_even_same_bytes(self):
        self.api = DraftAPI(Path("public"), existing_rc=True)
        result = promote(self.api, "1", TAG, STABLE, CANDIDATE, self.manifest, "Stable reviewed", ENV)
        self.api.assets["1"][99] = self.api.assets["1"].pop(1)
        self.reject_publish(result, rc_release_id="1")
        self.assertTrue(self.api.releases["2"]["draft"])


class ReleaseAssetTransportTest(unittest.TestCase):
    class Response(io.BytesIO):
        def __init__(self, data, code=200):
            super().__init__(data)
            self.code, self.headers = code, {}
        def getcode(self):
            return self.code

    def test_exact_id_direct_and_token_free_signed_redirect(self):
        with tempfile.TemporaryDirectory() as temp:
            api = GitHub("fixture-token-never-used")
            with patch.object(api, "request", return_value=self.Response(b"bytes")) as req:
                output = Path(temp) / "direct"
                api.download(123, output)
                req.assert_called_once_with("/releases/assets/123", accept="application/octet-stream")
                self.assertEqual(output.read_bytes(), b"bytes")
            headers = Message()
            headers["Location"] = "https://example.invalid/signed?secret=fixture"
            error = HTTPError("https://api.github.com", 302, "redirect", headers, io.BytesIO())
            with patch.object(api, "request", side_effect=error), patch.object(api.opener, "open", return_value=self.Response(b"bytes")) as redirect:
                output = Path(temp) / "redirect"
                api.download(123, output)
                request = redirect.call_args.args[0]
                self.assertNotIn("Authorization", request.headers)
                self.assertNotIn("Cookie", request.headers)
                self.assertEqual(output.read_bytes(), b"bytes")

    def test_unsafe_redirect_404_and_bad_status_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            api = GitHub("fixture-token-never-used")
            for location, status in (("http://example.invalid", 302),
                                     ("https://user:pass@example.invalid", 302),
                                     ("https://example.invalid", 404)):
                headers = Message()
                headers["Location"] = location
                error = HTTPError("https://api.github.com", status, "mock", headers, io.BytesIO())
                with patch.object(api, "request", side_effect=error), patch.object(api.opener, "open") as redirect:
                    with self.assertRaises(ValueError):
                        api.download(123, Path(temp) / "not-created")
                    redirect.assert_not_called()
            with patch.object(api, "request", return_value=self.Response(b"bad", 206)):
                with self.assertRaises(ValueError):
                    api.download(123, Path(temp) / "bad-status")


class WorkflowBoundaryTest(unittest.TestCase):
    def test_preparation_two_inputs_and_pin_before_after(self):
        path = Path(__file__).resolve().parents[2] / ".github/workflows/release-preparation.yml"
        text = path.read_text()
        self.assertNotIn("linux_run_id:", text)
        self.assertNotIn("windows_run_id:", text)
        self.assertNotIn("macos_run_id:", text)
        self.assertIn("candidate_sha:", text)
        self.assertIn("release_tag:", text)
        self.assertNotIn("contents: write", text.split("  create-draft:")[0])
        self.assertNotIn("workflow run", text)
        self.assertEqual(text.count("release_remote.py resolve"), 1)
        self.assertEqual(text.count("release_remote.py revalidate"), 2)
        self.assertLess(text.index("source-runs-before.json"), text.index("download_source_artifacts.py"))
        self.assertLess(text.index("download_source_artifacts.py"), text.index("source-runs-after.json"))

    def test_write_lanes_separate_environment_and_only_publication_uses_publish_existing(self):
        root = Path(__file__).resolve().parents[2] / ".github/workflows"
        for filename in ("release-draft.yml", "release-promotion.yml"):
            text = (root / filename).read_text()
            self.assertIn("environment: release-draft", text)
            self.assertIn("BADCOIN_RELEASE_DRAFT_ENABLED", text)
            self.assertIn("draft-review.json", text)
            self.assertNotIn("publish-existing", text)
            self.assertNotIn("PUBLICATION_ENABLED", text)
        text = (root / "release-publication.yml").read_text()
        self.assertIn("environment: release-publication", text)
        self.assertIn("BADCOIN_RELEASE_PUBLICATION_ENABLED", text)
        self.assertIn("publish-existing", text)
        self.assertNotIn("DRAFT_ENABLED", text)
        self.assertNotIn("download-artifact", text)
        self.assertNotIn("staging_run_id:", text)
        self.assertNotIn("public_notes:", text)
        self.assertNotIn("actions: read", text)
        for key in ("draft_release_id", "candidate_sha", "release_tag", "rc_tag",
                    "manifest_sha256", "notes_sha256", "review_sha256", "rc_release_id"):
            self.assertIn(key + ":", text)


if __name__ == "__main__":
    unittest.main()
