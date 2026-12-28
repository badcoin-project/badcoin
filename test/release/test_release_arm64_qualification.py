"""ARM64 CI is a mandatory fourth qualification run, never a sixth release package."""
import copy
import unittest
from pathlib import Path

from test_prepare_release_package import CANDIDATE, TAG, RUNS
from test_release_refinement import MockSourceAPI
from release_contract import EXPECTED, FAMILIES, WORKFLOWS, public_names, source_runs
from release_remote import EXPECTED_JOBS, resolve_sources, revalidate_sources, source_run, exception_snapshot

ROOT = Path(__file__).resolve().parents[2]


class ARM64QualificationTest(unittest.TestCase):
    def setUp(self):
        self.api = MockSourceAPI()

    def reject(self):
        with self.assertRaises(ValueError):
            resolve_sources(self.api, CANDIDATE, TAG)
        self.assertFalse(self.api.mutations)

    def test_exact_four_trusted_runs_qualify_without_sixth_package(self):
        self.assertEqual(FAMILIES, ("linux", "windows", "macos", "arm64"))
        self.assertEqual(len(EXPECTED), 5)
        self.assertEqual(len(public_names()), 15)
        self.assertEqual(RUNS["arm64"]["artifacts"], {})
        self.assertEqual(resolve_sources(self.api, CANDIDATE, TAG), RUNS)
        self.assertEqual(revalidate_sources(self.api, CANDIDATE, TAG, RUNS), RUNS)
        self.assertFalse(self.api.mutations)

    def test_missing_arm64_run_is_a_hard_hold(self):
        self.api.listed["arm64"] = []
        self.reject()

    def test_arm64_wrong_ref_event_repo_workflow_and_sha_hold(self):
        original = self.api.listed["arm64"][0]
        for change in ({"head_branch": "feature"}, {"event": "pull_request"},
                       {"repository": {"full_name": "other/project"}},
                       {"head_repository": {"full_name": "other/project"}},
                       {"head_sha": "b"*40},
                       {"path": ".github/workflows/linux-artifacts.yml"}):
            with self.subTest(change=change):
                self.api.listed["arm64"] = [dict(original, **change)]
                self.reject()

    def test_arm64_failed_cancelled_queued_skipped_or_ambiguous_hold(self):
        original = self.api.listed["arm64"][0]
        for status in ("failure", "cancelled", "skipped", "timed_out", None):
            self.api.listed["arm64"] = [dict(original, conclusion=status)]
            self.reject()
        self.api.listed["arm64"] = [dict(original, status="queued")]
        self.reject()
        self.api.listed["arm64"] = [original, dict(original, id=1004)]
        self.reject()

    def test_arm64_nonexecuted_or_wrong_attempt_blocks(self):
        self.api.jobs[104][0]["conclusion"] = "skipped"
        self.reject()
        self.api.jobs[104][0]["conclusion"] = "success"
        self.api.runs[104]["run_attempt"] = 3
        with self.assertRaises(ValueError):
            revalidate_sources(self.api, CANDIDATE, TAG, RUNS)
        self.assertFalse(self.api.mutations)

    def test_arm64_record_cannot_be_omitted_replaced_or_invent_artifact(self):
        for record in ({k:v for k,v in RUNS.items() if k != "arm64"},
                       dict(RUNS, arm64=dict(RUNS["arm64"], workflow="linux-artifacts.yml")),
                       dict(RUNS, arm64=dict(RUNS["arm64"], artifacts={"unexpected": {}}))):
            with self.assertRaises(ValueError):
                source_runs(record, CANDIDATE)

    def test_exception_snapshot_preserves_arm64_required_selection(self):
        snapshot = exception_snapshot
        # Exceptions require genuine ambiguity and must not bypass the ARM64 gate.
        with self.assertRaises(ValueError):
            snapshot(self.api, CANDIDATE, TAG, [RUNS[f]["run_id"] for f in FAMILIES])
        self.assertFalse(self.api.mutations)

    def test_ci_only_workflow_architecture_and_scope(self):
        yml = (ROOT / ".github/workflows/arm64-ci.yml").read_text()
        for required in ("runs-on: ubuntu-24.04-arm", "name: Linux ARM64 core",
                         "name: Linux ARM64 core smoke test", "test \"$(uname -m)\" = aarch64",
                         "grep -Ex 'TEST_SSE2_FLAGS = *'", "src/test/test_badcoin --run_test=scrypt_tests",
                         "readelf -h", "python-version: '3.11'", "sha256sum -c SHA256SUMS.txt", "getblockchaininfo"):
            self.assertIn(required, yml)
        self.assertIn('badcoin-ci-linux-arm64-binaries', yml)
        self.assertNotIn('badcoin-linux-arm64-core', yml)
        self.assertNotIn('linux-arm64-core.provenance.json', yml)
        self.assertNotIn('contents: write', yml)
        self.assertIn('workflow_dispatch:', yml)
        self.assertIn('pull_request:', yml)
        self.assertEqual(WORKFLOWS['arm64'], 'arm64-ci.yml')
        self.assertEqual(EXPECTED_JOBS['arm64'], {'Linux ARM64 core', 'Linux ARM64 core smoke test'})


if __name__ == '__main__':
    unittest.main()
