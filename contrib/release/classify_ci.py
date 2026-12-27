#!/usr/bin/env python3
"""Fail closed to full binary CI. Only exact, ordinary prose modifications qualify."""
import json
import os
import re
import subprocess
from pathlib import Path

# Reviewed against the maintained binary artifact workflows (not make dist,
# installers, Gitian, or source distribution). Never glob all of doc/.
DOCS = frozenset({
    "README.md", "INSTALL.md", "SECURITY.md", "depends/README.md",
    "doc/README.md", "doc/README_osx.md", "doc/build-osx.md",
    "doc/build-unix.md", "doc/build-windows.md", "doc/dependencies.md",
    "doc/gitian-building.md", "doc/release-notes.md",
    "doc/release-notes/release-notes-1.0.0.0.md", "doc/release-process.md",
})


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.PIPE, timeout=120)


def commit(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise ValueError("invalid commit")
    if git("rev-parse", "--verify", value + "^{commit}").decode().strip() != value:
        raise ValueError("commit absent")
    return value


def docs_between(old, new):
    # Raw NUL protocol preserves unusual names, mode/type changes and deletions.
    # Do not use the event's truncated list or the paginated compare-files API.
    data = git("diff", "--raw", "-z", "--no-renames", "--no-abbrev", old, new, "--")
    if not data or not data.endswith(b"\0"):
        return False
    parts = data[:-1].split(b"\0")
    if len(parts) % 2:
        return False
    for header, name in zip(parts[::2], parts[1::2]):
        if not re.fullmatch(rb":100644 100644 [0-9a-f]{40} [0-9a-f]{40} M", header):
            return False
        if name.decode("utf-8") not in DOCS:
            return False
    return True


def classify(event_name, event, sha):
    if event_name not in ("push", "pull_request"):
        return False
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        return False
    sha = commit(sha)
    if git("rev-parse", "HEAD").decode().strip() != sha:
        return False
    if event_name == "push":
        if event.get("forced") is not False or event.get("created") is not False or event.get("deleted") is not False:
            return False
        if event.get("after") != sha or event.get("ref") not in ("refs/heads/main", "refs/heads/development"):
            return False
        before = commit(event["before"])
        git("merge-base", "--is-ancestor", before, sha)
        return docs_between(before, sha)
    pr = event["pull_request"]
    base, head = commit(pr["base"]["sha"]), commit(pr["head"]["sha"])
    # PR checkout must be the exact synthetic test merge, with both event parents.
    parents = git("show", "-s", "--format=%P", sha).decode().split()
    if parents != [base, head]:
        return False
    mb = git("merge-base", "--all", base, head).decode().split()
    if len(mb) != 1:
        return False
    return docs_between(base, sha) and docs_between(commit(mb[0]), head)


def main():
    docs_only = False
    try:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        docs_only = classify(os.environ["GITHUB_EVENT_NAME"], event, os.environ["GITHUB_SHA"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print("Classification uncertain; full build:", type(error).__name__)
    print("Documentation-only binary-CI skip" if docs_only else "Full binary CI required")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write("docs_only=%s\n" % str(docs_only).lower())


if __name__ == "__main__":
    main()
