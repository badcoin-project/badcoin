"""C1/C2 narrow closure; network/API writes are entirely mocked."""
import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from test_release_refinement import MockSourceAPI, DraftAPI, DRAFT_ENV, NOTES
from test_prepare_release_package import CANDIDATE, TAG, RUNS, create_input
from release_contract import FAMILIES, REPO
from release_remote import (exception_snapshot, exceptional_sources, selected_sources, review_sha,
                            create_rc_draft, verify_same_run, approved_notes, text_sha)
from prepare_release_package import prepare


def alternative(api, conclusion="success", skipped=True, rid=901):
    run = dict(api.runs[101], id=rid, event="push", conclusion=conclusion)
    api.runs[rid] = run
    api.listed["linux"].append(run)
    api.jobs[rid] = [dict(j, id=j["id"]+100000, conclusion="skipped" if skipped else "success") for j in api.jobs[101]]
    api.artifacts[rid] = []


def record(api):
    r = exception_snapshot(api, CANDIDATE, TAG, [RUNS[f]["run_id"] for f in FAMILIES])
    r.update(approval_ref="mock L2/owner immutable approval record", expires_utc=int(time.time())+3600)
    return r


def selection_env(r):
    return {"EXCEPTION_REVIEW": json.dumps(r), "APPROVED_EXCEPTION_SHA": review_sha(r)}


class ExceptionTest(unittest.TestCase):
    def setUp(self):
        self.api = MockSourceAPI()

    def test_docs_skipped_push_plus_manual_without_approval_holds_then_exact_approval_passes(self):
        alternative(self.api)
        with self.assertRaises(ValueError):
            selected_sources(self.api, CANDIDATE, TAG, {})
        r = record(self.api)
        self.assertEqual(selected_sources(self.api, CANDIDATE, TAG, selection_env(r)), RUNS)
        self.assertEqual(selected_sources(self.api, CANDIDATE, TAG, selection_env(r), RUNS), RUNS)
        self.assertEqual(len(r["inventory"]["linux"]), 2)
        self.assertFalse(self.api.mutations)

    def test_failed_cancelled_distinct_runs_exception_only(self):
        alternative(self.api, "failure", False)
        alternative(self.api, "cancelled", False, 902)
        r = record(self.api)
        self.assertEqual(exceptional_sources(self.api, CANDIDATE, TAG, r, review_sha(r)), RUNS)
        self.assertFalse(self.api.mutations)

    def test_missing_approval_hash_or_wrong_hash_refused(self):
        alternative(self.api)
        r = record(self.api)
        for env in ({"EXCEPTION_REVIEW": json.dumps(r)}, {"APPROVED_EXCEPTION_SHA": review_sha(r)},
                    {"EXCEPTION_REVIEW": json.dumps(r), "APPROVED_EXCEPTION_SHA": "f"*64}):
            with self.assertRaises(ValueError):
                selected_sources(self.api, CANDIDATE, TAG, env)

    def test_wrong_sha_tag_expired_or_overlong_approval(self):
        alternative(self.api)
        r = record(self.api)
        for changes in ({"candidate":"b"*40}, {"tag":"v9.0.0.0-rc1"}, {"expires_utc":int(time.time())-1},
                        {"expires_utc":int(time.time())+86401}, {"approval_ref":""}):
            bad = dict(r, **changes)
            with self.assertRaises(ValueError):
                exceptional_sources(self.api, CANDIDATE, TAG, bad, review_sha(bad))

    def test_selected_attempt_artifact_id_digest_expiry_missing_drift(self):
        alternative(self.api)
        r = record(self.api)
        original = copy.deepcopy(self.api.artifacts[101])
        for change in ({"id":99999}, {"digest":"sha256:"+"e"*64}, {"expired":True}):
            self.api.artifacts[101] = [dict(original[0], **change)]
            with self.assertRaises(ValueError):
                selected_sources(self.api, CANDIDATE, TAG, selection_env(r))
        self.api.artifacts[101] = []
        with self.assertRaises(ValueError):
            selected_sources(self.api, CANDIDATE, TAG, selection_env(r))
        self.api.artifacts[101] = original
        self.api.runs[101]["run_attempt"] = 3
        with self.assertRaises(ValueError):
            selected_sources(self.api, CANDIDATE, TAG, selection_env(r))
        self.assertFalse(self.api.mutations)

    def test_competitor_inventory_drift_and_new_run_hold(self):
        alternative(self.api)
        r = record(self.api)
        self.api.jobs[901][0]["conclusion"] = "failure"
        with self.assertRaises(ValueError):
            selected_sources(self.api, CANDIDATE, TAG, selection_env(r))
        self.api.jobs[901][0]["conclusion"] = "skipped"
        alternative(self.api, "cancelled", False, 902)
        with self.assertRaises(ValueError):
            selected_sources(self.api, CANDIDATE, TAG, selection_env(r))

    def test_failed_or_skipped_selected_run_refused_even_explicit(self):
        alternative(self.api, "failure", False)
        for status in ("failure", "cancelled", "skipped"):
            self.api.runs[101]["conclusion"] = status
            with self.assertRaises(ValueError):
                record(self.api)

    def test_two_full_successes_or_active_alternative_refused(self):
        alternative(self.api, "success", False)
        with self.assertRaises(ValueError):
            record(self.api)
        self.api.runs[901]["status"] = "in_progress"
        with self.assertRaises(ValueError):
            record(self.api)

    def test_pagination_failure_in_exception_snapshot(self):
        alternative(self.api)
        self.api.adjust_total[("workflow_runs", 1)] = 10
        with self.assertRaises(ValueError):
            record(self.api)


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        old = Path.cwd()
        self.addCleanup(os.chdir, old)
        os.chdir(self.temp.name)
        create_input(Path("input"))
        self.manifest = prepare(Path("input"), Path("staging"), CANDIDATE, TAG, RUNS)
        public = Path("public")
        public.mkdir()
        for f in [Path("staging/release-manifest.json"), *Path("staging/packages").iterdir()]:
            (public/f.name).write_bytes(f.read_bytes())
        self.api = DraftAPI(public)
        self.api.sources.runs[500]["status"] = "in_progress"
        self.api.sources.jobs[500] = [{"id":50001, "name":"Verify and stage release candidate", "conclusion":"success"}]
        self.env = dict(DRAFT_ENV, GITHUB_WORKFLOW_REF=REPO+"/.github/workflows/release-preparation.yml@refs/heads/development",
                        GITHUB_RUN_ID="500", GITHUB_RUN_ATTEMPT="2")
        self.handoff = {"attempt":"2", "artifact_id":"10000", "artifact_sha":"c"*64}

    def draft(self, **kwargs):
        args = dict(api=self.api, staging=Path("staging"), candidate=CANDIDATE, tag=TAG,
                    manifest_sha=self.manifest, notes=NOTES, env=self.env, staging_run="500", handoff=self.handoff)
        args.update(kwargs)
        return create_rc_draft(**args)

    def test_exact_same_run_approved_draft_is_persistent_not_published(self):
        result = self.draft()
        self.assertTrue(self.api.releases["2"]["draft"])
        self.assertEqual(len(result["assets"]), 16)
        self.assertNotIn(("/releases/2", "PATCH"), self.api.mutations)

    def test_same_run_exception_approval_creates_only_draft(self):
        alternative(self.api.sources)
        self.env.update(selection_env(record(self.api.sources)))
        result = self.draft()
        self.assertTrue(self.api.releases["2"]["draft"])
        self.assertEqual(len(result["assets"]), 16)
        self.assertNotIn(("/releases/2", "PATCH"), self.api.mutations)

    def test_wrong_manifest_attempt_artifact_id_digest_run_or_latch_before_write(self):
        cases = [{"manifest_sha":"f"*64}, {"staging_run":"501"}, {"env":dict(self.env,DRAFT_ENABLED="")},
                 {"handoff":dict(self.handoff,attempt="1")}, {"handoff":dict(self.handoff,artifact_id="999")},
                 {"handoff":dict(self.handoff,artifact_sha="f"*64)}]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.draft(**case)
            self.assertFalse(self.api.mutations)

    def test_stage_job_not_successful_or_artifact_expired_holds(self):
        self.api.sources.jobs[500][0]["conclusion"] = "failure"
        with self.assertRaises(ValueError):
            self.draft()
        self.api.sources.jobs[500][0]["conclusion"] = "success"
        self.api.sources.artifacts[500][0]["expired"] = True
        with self.assertRaises(ValueError):
            self.draft()
        self.assertFalse(self.api.mutations)

    def test_exception_missing_or_expired_at_draft_gate_holds(self):
        alternative(self.api.sources)
        with self.assertRaises(ValueError):
            self.draft()
        r = record(self.api.sources)
        r["expires_utc"] = int(time.time())-1
        self.env.update(selection_env(r))
        with self.assertRaises(ValueError):
            self.draft()
        self.assertFalse(self.api.mutations)

    def test_staging_metadata_drift_on_second_check_prevents_write(self):
        original = self.api.pages
        count = 0
        def drift(path, key=None):
            nonlocal count
            rows = original(path, key)
            if path == "/actions/runs/500/artifacts":
                count += 1
                if count == 2:
                    rows[0]["id"] = 99999
            return rows
        self.api.pages = drift
        with self.assertRaises(ValueError):
            self.draft()
        self.assertFalse(self.api.mutations)

    def test_notes_hash_validation(self):
        text = "Reviewed exact notes"
        self.assertIn(text, approved_notes(text, text_sha(text), TAG))
        with self.assertRaises(ValueError):
            approved_notes(text+"changed", text_sha(text), TAG)


class WorkflowTest(unittest.TestCase):
    def test_protected_jobs_and_default_prepare_only(self):
        import yaml
        path = Path(__file__).resolve().parents[2]/".github/workflows/release-preparation.yml"
        text = path.read_text()
        doc = yaml.safe_load(text)
        inputs = doc["on"]["workflow_dispatch"]["inputs"]
        self.assertEqual({k for k,v in inputs.items() if v.get("required")}, {"candidate_sha","release_tag"})
        self.assertFalse(inputs["create_draft"]["default"])
        jobs = doc["jobs"]
        self.assertEqual(jobs["approve-selection"]["environment"], "release-selection")
        self.assertEqual(jobs["create-draft"]["environment"], "release-draft")
        self.assertEqual(doc["permissions"], {"actions":"read","contents":"read"})
        self.assertEqual(jobs["create-draft"]["permissions"]["contents"], "write")
        self.assertIn("needs.stage.result == 'success'", jobs["create-draft"]["if"])
        self.assertIn("inputs.create_draft", jobs["create-draft"]["if"])
        self.assertIn("needs.approve-selection.outputs.approved_sha", text)
        self.assertIn("artifact-ids: ${{ needs.stage.outputs.artifact_id }}", text)
        self.assertNotIn("publish-existing", text)
        self.assertNotIn("release-publication", text)
