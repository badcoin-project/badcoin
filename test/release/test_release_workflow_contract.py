#!/usr/bin/env python3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ReleaseWorkflowContractTest(unittest.TestCase):
    def text(self, name):
        return (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")

    def test_ordinary_workflows_keep_required_check_names_fail_closed_and_isolate_concurrency(self):
        for family, required in [("linux", "Linux x64 core"), ("windows", "Windows x64 ${{ matrix.variant }}"),
                                 ("macos", "macOS arm64 core and Qt")]:
            text = self.text(family + "-artifacts.yml")
            self.assertIn("name: " + required, text)
            self.assertIn("fetch-depth: 0", text)
            self.assertIn("always() && !cancelled() && !(needs.classify.result == 'success'", text)
            self.assertIn("github.event_name == 'pull_request' && github.ref || github.run_id", text)
            self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", text)
            self.assertIn("workflow_dispatch:", text)
            self.assertNotIn("paths-ignore", text)
            self.assertIn("contents: read", text)
            self.assertNotIn("contents: write", text)
            self.assertIn("GITHUB_RUN_ATTEMPT", text)

    def test_release_workflows_manual_only_and_protected(self):
        for name in ("release-preparation.yml", "release-publication.yml", "release-promotion.yml"):
            workflow = self.text(name)
            self.assertIn("workflow_dispatch:", workflow)
            self.assertNotIn("pull_request:", workflow)
            self.assertNotIn("push:", workflow)
            self.assertIn("refs/heads/development", workflow)
            self.assertIn("refs/heads/main", workflow)
            if name == "release-preparation.yml":
                self.assertNotIn("contents: write", workflow)
                self.assertNotIn("pattern:", workflow)
            else:
                self.assertIn("environment: release-publication", workflow)
                self.assertIn("contents: write", workflow)
                self.assertIn("group: badcoin-release-write", workflow)
                self.assertIn("cancel-in-progress: false", workflow)
                self.assertIn("public_notes:", workflow)
                self.assertIn("notes_sha256:", workflow)
                self.assertNotIn("VALIDATION-REPORT.txt", workflow)

    def test_windows_qt_smoke_test_bounds_and_terminates_gui_help(self):
        windows = self.text("windows-artifacts.yml")
        self.assertIn("$timeoutMilliseconds = 15000", windows)
        self.assertIn("Start-Process", windows)
        self.assertIn("WaitForExit($timeoutMilliseconds)", windows)
        self.assertIn("taskkill.exe", windows)
        self.assertIn("OriginalFilename -ne 'badcoin-qt.exe'", windows)
        self.assertNotIn("(& .\\badcoin-qt.exe -help 2>&1 | Out-String)", windows)
