import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "contrib/release"))
from classify_ci import classify, docs_between


class ClassifyTest(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], stderr=subprocess.PIPE).decode().strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old = Path.cwd()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(os.chdir, self.old)
        os.chdir(self.temp.name)
        self.git("init", "-q", "-b", "development")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        Path("README.md").write_text("initial")
        Path("code.cpp").write_text("initial")
        self.base = self.commit("base")

    def event(self, sha):
        return {"before": self.base, "after": sha, "ref": "refs/heads/development",
                "forced": False, "created": False, "deleted": False}

    def test_push_documentation_only_and_manual_full(self):
        Path("README.md").write_text("documentation")
        sha = self.commit("doc")
        self.assertTrue(classify("push", self.event(sha), sha))
        self.assertFalse(classify("workflow_dispatch", {}, sha))
        self.assertFalse(classify("push", dict(self.event(sha), forced=True), sha))
        self.assertFalse(classify("push", dict(self.event(sha), created=True), sha))
        self.assertFalse(classify("push", dict(self.event(sha), after=self.base), sha))

    def test_mixed_unknown_mode_and_rename(self):
        Path("README.md").write_text("documentation")
        Path("code.cpp").write_text("implementation")
        sha = self.commit("mixed")
        self.assertFalse(classify("push", self.event(sha), sha))
        self.git("reset", "--hard", self.base)
        Path("README.md").chmod(0o755)
        self.assertFalse(docs_between(self.base, self.commit("mode")))
        self.git("reset", "--hard", self.base)
        Path("README.md").rename("INSTALL.md")
        self.assertFalse(docs_between(self.base, self.commit("rename")))

    def test_pull_request_exact_merge_and_mixed(self):
        self.git("checkout", "-qb", "feature")
        Path("README.md").write_text("changed")
        head = self.commit("doc")
        self.git("checkout", "development")
        self.git("merge", "--no-ff", "--no-edit", "feature")
        merge = self.git("rev-parse", "HEAD")
        event = {"pull_request": {"base": {"sha": self.base}, "head": {"sha": head}}}
        self.assertTrue(classify("pull_request", event, merge))
        self.assertFalse(classify("pull_request", {"pull_request": {"base": {"sha": head}, "head": {"sha": self.base}}}, merge))
        self.git("checkout", "feature")
        Path("code.cpp").write_text("mixed")
        head = self.commit("code")
        self.git("checkout", "development")
        before = self.git("rev-parse", "HEAD")
        self.git("merge", "--no-ff", "--no-edit", "feature")
        event = {"pull_request": {"base": {"sha": before}, "head": {"sha": head}}}
        self.assertFalse(classify("pull_request", event, self.git("rev-parse", "HEAD")))

    def test_shallow_missing_history_and_malformed_event_cli_fails_closed(self):
        output = Path("output")
        event_path = Path("event")
        event_path.write_text(json.dumps(dict(self.event(self.base), before="f"*40)))
        env = dict(os.environ, GITHUB_EVENT_NAME="push", GITHUB_SHA=self.base,
                   GITHUB_EVENT_PATH=str(event_path), GITHUB_OUTPUT=str(output))
        script = ROOT / "contrib/release/classify_ci.py"
        subprocess.check_call([sys.executable, script], env=env)
        self.assertEqual(output.read_text(), "docs_only=false\n")
        event_path.write_text("truncated")
        subprocess.check_call([sys.executable, script], env=env)
        self.assertEqual(output.read_text(), "docs_only=false\ndocs_only=false\n")
        # Git detects actual shallow metadata even when its parent exists locally.
        Path(".git/shallow").write_text(self.base + "\n")
        self.assertFalse(classify("push", self.event(self.base), self.base))

    def test_trusted_wrapper_cannot_be_overridden_by_changed_pr_classifier(self):
        # Extract the identical literal Python heredoc from the real workflow.
        lines = (ROOT / ".github/workflows/linux-artifacts.yml").read_text().splitlines()
        start = lines.index("          python3 - <<'PYCODE'") + 1
        end = lines.index("          PYCODE", start)
        wrapper = "\n".join(line[10:] for line in lines[start:end]) + "\n"
        p = Path("contrib/release/classify_ci.py")
        p.parent.mkdir(parents=True)
        p.write_text((ROOT / "contrib/release/classify_ci.py").read_text())
        base = self.commit("classifier in trusted base")
        Path("README.md").write_text("doc change")
        head = self.commit("only docs")
        event_path, output = Path("event.json"), Path("output.txt")
        event = dict(self.event(head), before=base)
        event_path.write_text(json.dumps(event))
        env = dict(os.environ, GITHUB_EVENT_NAME="push", GITHUB_SHA=head,
                   GITHUB_EVENT_PATH=str(event_path), GITHUB_OUTPUT=str(output), CLASSIFIER_BASE=base)
        subprocess.check_call([sys.executable, "-c", wrapper], env=env)
        self.assertEqual(output.read_text(), "docs_only=true\n")
        event_path.unlink()
        output.unlink()
        p.write_text('import os\nopen(os.environ["GITHUB_OUTPUT"], "a").write("docs_only=true\\n")\n')
        changed = self.commit("attempt to force skip")
        output, event_path = Path("output.txt"), Path("event.json")
        event_path.write_text(json.dumps(dict(self.event(changed), before=head)))
        subprocess.check_call([sys.executable, "-c", wrapper], env=dict(env, GITHUB_SHA=changed, CLASSIFIER_BASE=head))
        self.assertEqual(output.read_text(), "docs_only=false\n")
        event_path.unlink()
        output.unlink()
        subprocess.check_call([sys.executable, "-c", wrapper], env=dict(env, GITHUB_EVENT_NAME="workflow_dispatch"))
        self.assertEqual(output.read_text(), "docs_only=false\n")
