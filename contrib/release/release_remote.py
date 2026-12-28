#!/usr/bin/env python3
"""GitHub release orchestration. Mutating commands are for protected dispatch jobs only."""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from release_contract import (DIGEST, EXPECTED, FAMILIES, WORKFLOWS, POSITIVE, RC, REPO, SHA,
                              exact_tree, matches, public_names, read_json, require, sha256, source_runs)
from verify_release_manifest import verify, verify_public

TRUSTED_REFS = {"refs/heads/development", "refs/heads/main"}
API = "https://api.github.com/repos/" + REPO
UPLOAD = "https://uploads.github.com/repos/" + REPO
EXPECTED_JOBS = {
    "linux": {"Linux x64 core", "Linux x64 core smoke test"},
    "windows": {"Windows x64 core", "Windows x64 qt", "Windows x64 core smoke test", "Windows x64 Qt smoke test"},
    "macos": {"macOS arm64 core and Qt", "macOS arm64 smoke test"},
    "arm64": {"Linux ARM64 core", "Linux ARM64 core smoke test"},
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GitHub:
    def __init__(self, token):
        require(bool(token), "missing GitHub token")
        self.token = token
        self.opener = build_opener(NoRedirect())

    def request(self, path, method="GET", data=None, upload=False, accept="application/vnd.github+json"):
        url = (UPLOAD if upload else API) + path
        headers = {"Authorization": "Bearer " + self.token, "Accept": accept,
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "badcoin-release-v2"}
        if isinstance(data, dict):
            data = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        elif data is not None:
            headers["Content-Type"] = "application/octet-stream"
        return self.opener.open(Request(url, data=data, headers=headers, method=method), timeout=180)

    def json(self, path, method="GET", data=None, upload=False):
        with self.request(path, method, data, upload) as response:
            return json.load(response)

    def absent(self, path):
        try:
            self.json(path)
        except HTTPError as error:
            if error.code == 404:
                return
            raise
        raise ValueError("existing GitHub object: " + path)

    def pages(self, path, key=None):
        items, seen, total = [], set(), None
        for n in range(1, 101):
            data = self.json(path + ("&" if "?" in path else "?") + urlencode({"per_page": 100, "page": n}))
            if key:
                count = data.get("total_count")
                require(type(count) is int and count >= 0, "missing/invalid API total")
                require(total is None or total == count, "API inventory changed during pagination")
                total = count
                # GitHub caps filtered workflow-run queries at 1,000 results.
                require(key != "workflow_runs" or total < 1000, "workflow search may be truncated")
            page = data[key] if key else data
            require(isinstance(page, list) and len(page) <= 100, "invalid paginated API response")
            for item in page:
                ident = item.get("id")
                require(type(ident) is int and ident > 0 and ident not in seen,
                        "invalid/duplicate API object ID")
                seen.add(ident)
            items.extend(page)
            require(total is None or len(items) <= total, "API inventory exceeds reported total")
            if len(page) < 100:
                require(total is None or len(items) == total, "incomplete API inventory")
                return items
        raise ValueError("API inventory exceeds safe pagination bound")

    def download(self, asset_id, path):
        require(type(asset_id) is int and asset_id > 0, "invalid asset ID")
        try:
            response = self.request("/releases/assets/" + str(asset_id), accept="application/octet-stream")
        except HTTPError as error:
            if error.code != 302:
                error.close()
                raise ValueError("release asset API download failed") from None
            with error:
                location = error.headers.get("Location", "")
            try:
                target = urlsplit(location)
                safe = (target.scheme == "https" and bool(target.hostname) and target.username is None
                        and target.password is None and target.port in (None, 443) and not target.fragment
                        and not any(ord(c) <= 32 or ord(c) == 127 for c in location))
            except ValueError:
                safe = False
            require(safe, "unsafe release asset redirect")
            try:
                response = self.opener.open(Request(location, headers={"User-Agent": "badcoin-release-v2",
                                                                       "Accept-Encoding": "identity"}), timeout=180)
            except (OSError, ValueError):
                raise ValueError("signed release asset download failed") from None
        with response, path.open("xb") as output:
            require(response.getcode() == 200 and response.headers.get("Content-Encoding", "identity").lower() == "identity",
                    "invalid release asset response")
            for block in iter(lambda: response.read(1024 * 1024), b""):
                output.write(block)


def dispatch_context(workflow, env):
    require(env.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and env.get("GITHUB_REF") in TRUSTED_REFS
            and env.get("GITHUB_REPOSITORY") == REPO
            and env.get("GITHUB_WORKFLOW_REF") == REPO + "/.github/workflows/" + workflow + "@" + env["GITHUB_REF"],
            "untrusted dispatch context (native protected environment is also mandatory for publication)")


def require_draft(env, workflow):
    dispatch_context(workflow, env)
    require(env.get("DRAFT_ENABLED") == "v2-owner-reviewed", "draft enable latch absent")


def require_publication(env, workflow):
    dispatch_context(workflow, env)
    # An independently configured enable latch is fail-closed if the environment
    # is absent/unconfigured. It does NOT replace native required reviewers.
    require(env.get("PUBLICATION_ENABLED") == "v2-owner-reviewed", "publication enable latch absent")


def source_run(api, run_id, family, candidate):
    require(matches(POSITIVE, run_id), "invalid source run ID")
    path = "/actions/runs/" + run_id
    run = api.json(path)
    require(str(run.get("id")) == run_id and run.get("status") == "completed" and run.get("conclusion") == "success"
            and run.get("head_sha") == candidate and run.get("head_branch") in ("development", "main")
            and run.get("event") in ("push", "workflow_dispatch") and run.get("path") == ".github/workflows/" + WORKFLOWS[family]
            and run.get("repository", {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO
            and type(run.get("run_attempt")) is int and run["run_attempt"] > 0, "untrusted source run: " + run_id)
    jobs = api.pages(path + "/attempts/" + str(run["run_attempt"]) + "/jobs", "jobs")
    for required in EXPECTED_JOBS[family]:
        found = [job for job in jobs if job.get("name") == required]
        require(len(found) == 1 and found[0].get("conclusion") == "success", "missing/nonexecuted required job: " + required)
    artifacts = api.pages(path + "/artifacts", "artifacts")
    records = {}
    for platform in EXPECTED:
        if platform.startswith(family + "-"):
            found = [asset for asset in artifacts if asset.get("name") == "badcoin-" + platform]
            require(len(found) == 1 and found[0].get("expired") is False and
                    type(found[0].get("size_in_bytes")) is int and found[0]["size_in_bytes"] > 0 and
                    type(found[0].get("id")) is int and found[0]["id"] > 0 and
                    matches(r"sha256:[0-9a-f]{64}", found[0].get("digest")) and
                    str((found[0].get("workflow_run") or {}).get("id")) == run_id and
                    (found[0].get("workflow_run") or {}).get("head_sha") == candidate,
                    "missing/expired/duplicate or invalid artifact: " + platform)
            records[platform] = {"id": str(found[0]["id"]), "digest": found[0]["digest"],
                                 "size": found[0]["size_in_bytes"]}
    require(api.json(path) == run, "source run changed during qualification: " + run_id)
    return {"run_id": run_id, "run_attempt": str(run["run_attempt"]), "head_sha": candidate,
            "head_branch": run["head_branch"], "event": run["event"],
            "workflow": WORKFLOWS[family], "repository": REPO, "artifacts": records}


def ensure_unused(api, tag):
    for ref in ("tags/", "heads/"):
        api.absent("/git/ref/" + ref + quote(tag, safe=""))
    # Include draft releases (by-tag endpoint may not expose drafts).
    require(not any(r.get("tag_name") == tag for r in api.pages("/releases")), "release already exists")


def validate_sources(api, candidate, tag, ids):
    require(matches(SHA, candidate) and matches(RC, tag), "invalid candidate or release tag")
    require(len(ids) == 4 and len(set(ids)) == 4, "source run IDs must be distinct")
    runs = {family: source_run(api, run_id, family, candidate) for family, run_id in zip(FAMILIES, ids)}
    ensure_unused(api, tag)
    return runs


def run_diagnostic(run):
    return {**{key: run.get(key) for key in ("id", "head_sha", "head_branch", "event", "path", "run_attempt", "status", "conclusion")},
            "repository": (run.get("repository") or {}).get("full_name"),
            "head_repository": (run.get("head_repository") or {}).get("full_name")}


def source_inventory(api, candidate):
    """Complete exact-SHA listing, including nontrusted diagnostic rows."""
    require(matches(SHA, candidate), "invalid candidate")
    inventory = {}
    for family in FAMILIES:
        path = "/actions/workflows/" + WORKFLOWS[family] + "/runs?" + urlencode({"head_sha": candidate})
        listed = api.pages(path, "workflow_runs")
        seen, rows = set(), []
        for run in listed:
            ident = run.get("id")
            require(type(ident) is int and ident > 0 and ident not in seen
                    and run.get("head_sha") == candidate, "invalid/duplicate exact-SHA run search result")
            seen.add(ident)
            trusted = (run.get("head_branch") in ("development", "main")
                    and run.get("event") in ("push", "workflow_dispatch")
                    and run.get("path") == ".github/workflows/" + WORKFLOWS[family]
                    and (run.get("repository") or {}).get("full_name") == REPO
                    and (run.get("head_repository") or {}).get("full_name") == REPO)
            rows.append({**run_diagnostic(run), "trusted": trusted})
        inventory[family] = sorted(rows, key=lambda row: row["id"])
    return inventory


def unique_source_runs(api, candidate):
    selected = {}
    for family, rows in source_inventory(api, candidate).items():
        eligible = [row for row in rows if row["trusted"]]
        require(len(eligible) == 1, "HOLD: " + family + " has " + str(len(eligible)) + " trusted exact-SHA runs")
        run = eligible[0]
        require(run.get("status") == "completed" and run.get("conclusion") == "success"
                and type(run.get("run_attempt")) is int and run["run_attempt"] > 0,
                "HOLD: " + family + " run not successful/current")
        selected[family] = (str(run["id"]), str(run["run_attempt"]))
    return selected


def exception_snapshot(api, candidate, tag, ids):
    """Read-only evidence for L2's explicit exceptional selection; never a fallback."""
    inventory = source_inventory(api, candidate)
    require(len(ids) == 4 and len(set(ids)) == 4, "four distinct run IDs required")
    ambiguous = False
    for family, rid in zip(FAMILIES, ids):
        trusted = [row for row in inventory[family] if row["trusted"]]
        require(len([row for row in trusted if str(row["id"]) == rid]) == 1, "selected run not trusted/listed")
        ambiguous |= len(trusted) > 1
        for row in trusted:
            require(row["status"] == "completed" and type(row["run_attempt"]) is int and row["run_attempt"] > 0,
                    "exception does not override active or unknown attempts")
            path = "/actions/runs/" + str(row["id"])
            diagnostic = {k: v for k, v in row.items() if k != "trusted"}
            require(run_diagnostic(api.json(path)) == diagnostic, "diagnostic run changed before inspection")
            jobs = api.pages(path + "/attempts/" + str(row["run_attempt"]) + "/jobs", "jobs")
            row["jobs"] = sorted([{k: job.get(k) for k in ("id", "name", "conclusion")} for job in jobs], key=lambda j: j["id"])
            artifacts = api.pages(path + "/artifacts", "artifacts")
            row["artifacts"] = sorted([{k: asset.get(k) for k in ("id", "name", "expired", "size_in_bytes", "digest", "workflow_run")}
                                       for asset in artifacts], key=lambda a: a["id"])
            require(run_diagnostic(api.json(path)) == diagnostic, "diagnostic run changed during inspection")
            if str(row["id"]) != rid:
                # A docs-only push can conclude success although required builds were skipped.
                skipped = any(j["name"] in EXPECTED_JOBS[family] and j["conclusion"] == "skipped" for j in row["jobs"])
                require(row["conclusion"] in ("failure", "cancelled", "skipped", "timed_out")
                        or (row["conclusion"] == "success" and skipped),
                        "exception cannot choose between successful full or unknown alternative runs")
    require(ambiguous, "exception is only for actual ambiguity")
    runs = source_runs(validate_sources(api, candidate, tag, ids), candidate)
    for family, selected in runs.items():
        row = next(r for r in inventory[family] if str(r["id"]) == selected["run_id"])
        require(str(row["run_attempt"]) == selected["run_attempt"] and row["conclusion"] == "success",
                "selected attempt changed during review")
        for platform, record in selected["artifacts"].items():
            found = [a for a in row["artifacts"] if a["name"] == "badcoin-" + platform]
            require(len(found) == 1 and str(found[0]["id"]) == record["id"] and found[0]["digest"] == record["digest"]
                    and found[0]["size_in_bytes"] == record["size"] and found[0]["expired"] is False,
                    "selected artifact changed during review")
    return {"candidate": candidate, "tag": tag, "source_runs": runs, "inventory": inventory}


def exceptional_sources(api, candidate, tag, record, approved_sha, now=None):
    require(isinstance(record, dict) and set(record) == {"candidate", "tag", "source_runs", "inventory", "approval_ref", "expires_utc"},
            "invalid exception review fields")
    require(matches(DIGEST, approved_sha) and review_sha(record) == approved_sha, "exception review hash mismatch")
    require(record["candidate"] == candidate and record["tag"] == tag, "exception candidate/tag mismatch")
    require(isinstance(record["approval_ref"], str) and bool(record["approval_ref"].strip()), "missing durable approval reference")
    now = int(time.time()) if now is None else now
    require(type(record["expires_utc"]) is int and now < record["expires_utc"] <= now + 86400,
            "exception expired or validity exceeds 24 hours")
    pinned = source_runs(record["source_runs"], candidate)
    actual = exception_snapshot(api, candidate, tag, [pinned[f]["run_id"] for f in FAMILIES])
    require(actual == {k: record[k] for k in ("candidate", "tag", "source_runs", "inventory")},
            "HOLD: approved diagnostic inventory or source identity changed")
    return pinned


def selected_sources(api, candidate, tag, env, pinned=None):
    raw, digest = env.get("EXCEPTION_REVIEW", ""), env.get("APPROVED_EXCEPTION_SHA", "")
    if not raw and not digest:
        return resolve_sources(api, candidate, tag) if pinned is None else revalidate_sources(api, candidate, tag, pinned)
    require(bool(raw) and bool(digest), "exception review requires independent approval")
    from release_contract import unique_object
    record = json.loads(raw, object_pairs_hook=unique_object)
    runs = exceptional_sources(api, candidate, tag, record, digest)
    require(pinned is None or runs == pinned, "exception differs from pinned sources")
    return runs


def resolve_sources(api, candidate, tag):
    require(matches(RC, tag), "invalid release tag")
    selected = unique_source_runs(api, candidate)
    runs = validate_sources(api, candidate, tag, [selected[f][0] for f in FAMILIES])
    require(all((runs[f]["run_id"], runs[f]["run_attempt"]) == selected[f] for f in FAMILIES),
            "HOLD: source attempt changed during selection")
    return source_runs(runs, candidate)


def revalidate_sources(api, candidate, tag, pinned):
    """Check uniqueness without substituting; qualify only the pinned IDs."""
    source_runs(pinned, candidate)
    selected = unique_source_runs(api, candidate)
    require(all((pinned[f]["run_id"], pinned[f]["run_attempt"]) == selected[f] for f in FAMILIES),
            "HOLD: pinned source selection changed")
    actual = validate_sources(api, candidate, tag, [pinned[f]["run_id"] for f in FAMILIES])
    require(actual == pinned, "HOLD: pinned source identity changed")
    return actual


def verify_staging_run(api, run_id, workflow_sha, candidate, tag):
    require(matches(POSITIVE, run_id), "invalid staging run ID")
    run = api.json("/actions/runs/" + run_id)
    require(str(run.get("id")) == run_id and run.get("status") == "completed" and run.get("conclusion") == "success"
            and run.get("path") == ".github/workflows/release-preparation.yml" and run.get("event") == "workflow_dispatch"
            and run.get("head_branch") in ("development", "main")
            and (run.get("head_repository") or {}).get("full_name") == REPO
            and run.get("repository", {}).get("full_name") == REPO and run.get("head_sha") == workflow_sha,
            "untrusted staging run")
    artifacts = api.pages("/actions/runs/" + run_id + "/artifacts", "artifacts")
    found = [x for x in artifacts if x.get("name") == "badcoin-release-ready-staging"]
    require(len(found) == 1 and found[0].get("expired") is False and found[0].get("size_in_bytes", 0) > 0,
            "missing/expired/duplicate staging artifact")
    require(matches(SHA, candidate) and matches(RC, tag), "invalid publication identity")
    ensure_unused(api, tag)


def tag_commit(api, tag):
    obj = api.json("/git/ref/tags/" + quote(tag, safe=""))["object"]
    # New workflow creates lightweight tags; reject anything not a commit.
    require(obj.get("type") == "commit" and matches(SHA, obj.get("sha")), "invalid/annotated tag")
    return obj["sha"]


def release_info(api, release_id, tag, draft, prerelease):
    require(matches(POSITIVE, release_id), "invalid release ID")
    release = api.json("/releases/" + release_id)
    require(str(release.get("id")) == release_id and release.get("tag_name") == tag
            and release.get("draft") is draft and release.get("prerelease") is prerelease,
            "release identity or status mismatch")
    return release


def asset_inventory(api, release_id):
    assets = api.pages("/releases/" + release_id + "/assets")
    names = [asset.get("name") for asset in assets]
    require(len(names) == len(set(names)) and set(names) == public_names() | {"release-manifest.json"},
            "public release asset inventory mismatch")
    inventory, ids = [], set()
    for asset in assets:
        require(type(asset.get("id")) is int and asset["id"] > 0 and asset["id"] not in ids
                and asset.get("state") == "uploaded" and type(asset.get("size")) is int and asset["size"] > 0
                and matches(r"sha256:[0-9a-f]{64}", asset.get("digest")), "invalid uploaded asset identity")
        ids.add(asset["id"])
        inventory.append({"id": asset["id"], "name": asset["name"], "size": asset["size"],
                          "digest": asset["digest"]})
    return sorted(inventory, key=lambda item: item["name"])


def download_exact(api, release_id, directory):
    inventory = asset_inventory(api, release_id)
    directory.mkdir()
    for asset in inventory:
        path = directory / asset["name"]
        api.download(asset["id"], path)
        require(path.stat().st_size == asset["size"] and "sha256:" + sha256(path) == asset["digest"],
                "downloaded release asset size/digest mismatch")
    require(asset_inventory(api, release_id) == inventory, "release assets changed during readback")
    return inventory


def approved_notes(text, expected_sha, rc_tag, stable=False):
    require(isinstance(text, str) and bool(text.strip()) and matches(DIGEST, expected_sha)
            and hashlib.sha256(text.encode("utf-8")).hexdigest() == expected_sha, "reviewed public notes checksum mismatch")
    return text + "\n\nPackages are unsigned. " + (
        "Promoted without rebuilding or repackaging from " + rc_tag + ".\n" if stable else
        "This is a release candidate, not the stable release.\n")


def text_sha(text):
    require(isinstance(text, str), "missing release notes")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def review_sha(review):
    return hashlib.sha256((json.dumps(review, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                           + "\n").encode("utf-8")).hexdigest()


def release_identity(api, release_id, target_tag, candidate, stable, draft, notes_sha):
    release = release_info(api, release_id, target_tag, draft, not stable)
    title = "Badcoin Core " + target_tag + " (unsigned)"
    require(release.get("target_commitish") == candidate and release.get("name") == title
            and text_sha(release.get("body")) == notes_sha, "release target/title/notes mismatch")
    url = release.get("html_url")
    # Drafts use an opaque /releases/edit/<tag or id> URL on some API versions.
    require(isinstance(url, str) and url.startswith("https://github.com/" + REPO + "/releases/")
            and not any(c in url for c in "\r\n?#"), "invalid release review URL")
    require(tag_commit(api, target_tag) == candidate, "tag target changed")
    # A branch with the same name, or another release with the same tag, is not permissible.
    api.absent("/git/ref/heads/" + quote(target_tag, safe=""))
    selected = [r for r in api.pages("/releases") if r.get("tag_name") == target_tag]
    require(len(selected) == 1 and str(selected[0].get("id")) == release_id, "ambiguous/conflicting release")
    # Exclude volatile counters and timestamps (downloads may increment them).
    return {key: release[key] for key in ("id", "tag_name", "draft", "prerelease", "target_commitish",
                                         "name", "body", "html_url")}


def accepted_rc(api, release_id, rc_tag, candidate, manifest_sha, directory):
    release = release_info(api, release_id, rc_tag, False, True)
    require(tag_commit(api, rc_tag) == candidate, "accepted RC tag target mismatch")
    selected = [r for r in api.pages("/releases") if r.get("tag_name") == rc_tag]
    require(len(selected) == 1 and str(selected[0].get("id")) == release_id, "ambiguous accepted RC")
    inventory = download_exact(api, release_id, directory)
    verify_public(directory, rc_tag, manifest_sha, candidate)
    after = release_info(api, release_id, rc_tag, False, True)
    require(all(after.get(k) == release.get(k) for k in ("id", "tag_name", "draft", "prerelease", "target_commitish", "name", "body"))
            and tag_commit(api, rc_tag) == candidate, "accepted RC changed")
    return {"release_id": release_id, "assets": inventory}


def validate_target(candidate, rc_tag, target_tag, manifest_sha, rc_release_id=None):
    require(matches(RC, rc_tag) and matches(SHA, candidate) and matches(DIGEST, manifest_sha),
            "invalid release identity")
    stable = target_tag != rc_tag
    require(target_tag == (rc_tag.rsplit("-rc", 1)[0] if stable else rc_tag), "invalid target tag")
    require(matches(POSITIVE, rc_release_id) if stable else rc_release_id is None,
            "stable requires exact accepted RC release ID; RC draft must not specify one")
    return stable


def draft_record(api, release_id, candidate, rc_tag, target_tag, manifest_sha, notes_sha,
                 directory, rc_source=None):
    stable = validate_target(candidate, rc_tag, target_tag, manifest_sha,
                             rc_source["release_id"] if rc_source else None)
    release = release_identity(api, release_id, target_tag, candidate, stable, True, notes_sha)
    inventory = download_exact(api, release_id, directory)
    verify_public(directory, rc_tag, manifest_sha, candidate)
    require(release_identity(api, release_id, target_tag, candidate, stable, True, notes_sha) == release,
            "draft changed during verification")
    if stable:
        # Compare names/sizes/digests of both independently verified complete inventories.
        require([dict(a, id=None) for a in inventory] == [dict(a, id=None) for a in rc_source["assets"]],
                "stable asset bytes differ from accepted RC")
    return {"schema": "badcoin.release.draft-review.v1", "repository": REPO,
            "draft_id": release_id, "url": release["html_url"], "draft": True,
            "candidate": candidate, "rc_tag": rc_tag, "target_tag": target_tag,
            "prerelease": not stable, "title": release["name"], "target_commitish": release["target_commitish"],
            "manifest_sha256": manifest_sha, "notes_sha256": notes_sha,
            "assets": inventory, "source_rc": rc_source}


def create_draft(api, directory, candidate, rc_tag, target_tag, manifest_sha, notes, rc_source=None):
    stable = validate_target(candidate, rc_tag, target_tag, manifest_sha,
                             rc_source["release_id"] if rc_source else None)
    verify_public(directory, rc_tag, manifest_sha, candidate)
    ensure_unused(api, target_tag)
    # Consequential write lane: explicit lightweight tag first, no mutable branch.
    # Any failure leaves objects for separate owner-reviewed recovery; never retry/delete.
    api.json("/git/refs", "POST", {"ref": "refs/tags/" + target_tag, "sha": candidate})
    require(tag_commit(api, target_tag) == candidate, "created tag target mismatch")
    release = api.json("/releases", "POST", {"tag_name": target_tag, "target_commitish": candidate,
                       "draft": True, "prerelease": not stable, "name": "Badcoin Core " + target_tag + " (unsigned)",
                       "body": notes, "generate_release_notes": False})
    release_id = str(release["id"])
    notes_sha = text_sha(notes)
    release_identity(api, release_id, target_tag, candidate, stable, True, notes_sha)
    for name in sorted(public_names() | {"release-manifest.json"}):
        result = api.json("/releases/" + release_id + "/assets?" + urlencode({"name": name}), "POST",
                          (directory / name).read_bytes(), upload=True)
        require(result.get("name") == name and result.get("state") == "uploaded", "upload failed")
    review = draft_record(api, release_id, candidate, rc_tag, target_tag, manifest_sha, notes_sha,
                          Path("draft-readback"), rc_source)
    for item in review["assets"]:
        require(item["digest"] == "sha256:" + sha256(directory / item["name"]), "draft differs from selected bytes")
    # This function has no publication transition or call path.
    return review


def verify_same_run(api, env, candidate, tag, handoff):
    dispatch_context("release-preparation.yml", env)
    run_id, attempt = env.get("GITHUB_RUN_ID"), env.get("GITHUB_RUN_ATTEMPT")
    require(matches(POSITIVE, run_id) and matches(POSITIVE, attempt) and handoff["attempt"] == attempt
            and matches(POSITIVE, handoff["artifact_id"]) and matches(DIGEST, handoff["artifact_sha"]),
            "same-run handoff identity invalid")
    path = "/actions/runs/" + run_id
    run = api.json(path)
    require(str(run.get("id")) == run_id and str(run.get("run_attempt")) == attempt
            and run.get("status") == "in_progress" and run.get("head_sha") == env["GITHUB_SHA"]
            and run.get("event") == "workflow_dispatch" and run.get("path") == ".github/workflows/release-preparation.yml"
            and run.get("head_branch") == env["GITHUB_REF"].removeprefix("refs/heads/")
            and (run.get("repository") or {}).get("full_name") == REPO
            and (run.get("head_repository") or {}).get("full_name") == REPO, "untrusted same-run preparation")
    jobs = api.pages(path + "/attempts/" + attempt + "/jobs", "jobs")
    stage = [j for j in jobs if j.get("name") == "Verify and stage release candidate"]
    require(len(stage) == 1 and stage[0].get("conclusion") == "success", "preparation job not successful")
    assets = [a for a in api.pages(path + "/artifacts", "artifacts") if a.get("name") == "badcoin-release-ready-staging"]
    require(len(assets) == 1 and str(assets[0].get("id")) == handoff["artifact_id"]
            and assets[0].get("digest") == "sha256:" + handoff["artifact_sha"]
            and assets[0].get("expired") is False and type(assets[0].get("size_in_bytes")) is int
            and assets[0]["size_in_bytes"] > 0, "same-run staging artifact changed")
    require(matches(SHA, candidate) and matches(RC, tag), "invalid candidate/tag")
    ensure_unused(api, tag)


def create_rc_draft(api, staging, candidate, tag, manifest_sha, notes, env, staging_run, handoff=None):
    require_draft(env, "release-preparation.yml" if handoff is not None else "release-draft.yml")
    if handoff is None:
        verify_staging_run(api, staging_run, env["GITHUB_SHA"], candidate, tag)
    else:
        require(staging_run == env.get("GITHUB_RUN_ID"), "same-run ID mismatch")
        verify_same_run(api, env, candidate, tag, handoff)
    verify(staging, tag, manifest_sha, candidate)
    manifest = read_json(staging / "release-manifest.json")
    current = (revalidate_sources(api, candidate, tag, manifest["source_runs"]) if handoff is None
               else selected_sources(api, candidate, tag, env, manifest["source_runs"]))
    if handoff is not None:
        verify_same_run(api, env, candidate, tag, handoff)
    verify(staging, tag, manifest_sha, candidate, current)
    target = Path("draft-assets")
    target.mkdir()
    for path in [staging / "release-manifest.json", *(staging / "packages").iterdir()]:
        (target / path.name).write_bytes(path.read_bytes())
    return create_draft(api, target, candidate, tag, tag, manifest_sha, notes)


def promote(api, rc_release_id, rc_tag, stable_tag, candidate, manifest_sha, notes, env):
    require_draft(env, "release-promotion.yml")
    require(validate_target(candidate, rc_tag, stable_tag, manifest_sha, rc_release_id), "stable target required")
    ensure_unused(api, stable_tag)
    source = accepted_rc(api, rc_release_id, rc_tag, candidate, manifest_sha, Path("accepted-rc"))
    return create_draft(api, Path("accepted-rc"), candidate, rc_tag, stable_tag, manifest_sha, notes, source)


def publish_existing(api, release_id, candidate, rc_tag, target_tag, manifest_sha, notes_sha,
                     approved_review_sha, env, rc_release_id=None):
    require_publication(env, "release-publication.yml")
    stable = validate_target(candidate, rc_tag, target_tag, manifest_sha, rc_release_id)
    require(matches(DIGEST, notes_sha) and matches(DIGEST, approved_review_sha), "invalid review approval hashes")
    source = (accepted_rc(api, rc_release_id, rc_tag, candidate, manifest_sha, Path("accepted-rc"))
              if stable else None)
    review = draft_record(api, release_id, candidate, rc_tag, target_tag, manifest_sha, notes_sha,
                          Path("draft-readback"), source)
    require(review_sha(review) == approved_review_sha, "HOLD: draft does not match approved review")
    # Last metadata read immediately before the sole permitted write. The REST API
    # has no atomic conditional publish covering all asset/ref metadata; admin must
    # exclude concurrent external writers. No retry or repair on failure.
    current = release_identity(api, release_id, target_tag, candidate, stable, True, notes_sha)
    require(current["html_url"] == review["url"], "draft review URL changed")
    require(asset_inventory(api, release_id) == review["assets"], "draft inventory changed before publication")
    if stable:
        release_info(api, rc_release_id, rc_tag, False, True)
        require(tag_commit(api, rc_tag) == candidate and asset_inventory(api, rc_release_id) == source["assets"],
                "accepted RC changed before publication")
    api.json("/releases/" + release_id, "PATCH", {"draft": False, "make_latest": "true" if stable else "false"})
    release_identity(api, release_id, target_tag, candidate, stable, False, notes_sha)
    require(download_exact(api, release_id, Path("published-readback")) == review["assets"],
            "published asset identity mismatch")
    verify_public(Path("published-readback"), rc_tag, manifest_sha, candidate)
    release_identity(api, release_id, target_tag, candidate, stable, False, notes_sha)
    return review


def write_review(review):
    path = Path("draft-review.json")
    with path.open("x", encoding="utf-8") as f:
        f.write(json.dumps(review, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
    print("Verified persistent unpublished draft:", review["draft_id"], review["url"])
    print("Review SHA-256:", review_sha(review))
    print("Manifest SHA-256:", review["manifest_sha256"])
    print("Final notes SHA-256:", review["notes_sha256"])
    print("Do not publish until the Human Owner has reviewed the exact draft and review record.")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("resolve", "revalidate", "staging-run", "draft", "draft-handoff", "exception-snapshot", "approve-exception", "promote", "publish-existing"):
        p = sub.add_parser(cmd)
        p.add_argument("--candidate", required=True)
        p.add_argument("--tag", required=True, help="RC tag recorded in the unchanged manifest")
        if cmd == "revalidate":
            p.add_argument("--source-runs", required=True, type=Path)
        if cmd in ("staging-run", "draft", "draft-handoff"):
            p.add_argument("--staging-run", required=True)
        if cmd in ("promote", "publish-existing"):
            p.add_argument("--rc-release-id", required=cmd == "promote")
            p.add_argument("--target-tag", required=True)
        if cmd == "publish-existing":
            p.add_argument("--draft-id", required=True)
            p.add_argument("--review-sha", required=True)
        if cmd in ("draft", "draft-handoff", "promote", "publish-existing"):
            p.add_argument("--manifest-sha", required=True)
            p.add_argument("--notes-sha", required=True)
        if cmd == "exception-snapshot":
            p.add_argument("--run-ids", nargs=3, required=True)
        if cmd == "draft-handoff":
            p.add_argument("--artifact-id", required=True)
            p.add_argument("--artifact-sha", required=True)
            p.add_argument("--attempt", required=True)
    args = parser.parse_args()
    env = os.environ
    api = GitHub(env.get("GH_TOKEN"))
    if args.command in ("resolve", "revalidate"):
        dispatch_context("release-preparation.yml", env)
        runs = selected_sources(api, args.candidate, args.tag, env,
                                None if args.command == "resolve" else read_json(args.source_runs))
        print(json.dumps(runs, sort_keys=True))
    elif args.command == "exception-snapshot":
        print(json.dumps(exception_snapshot(api, args.candidate, args.tag, args.run_ids), sort_keys=True))
    elif args.command == "approve-exception":
        dispatch_context("release-preparation.yml", env)
        require(env.get("SELECTION_ENABLED") == "v2-owner-reviewed", "selection enable latch absent")
        selected_sources(api, args.candidate, args.tag, env)
        require(matches(DIGEST, env.get("APPROVED_EXCEPTION_SHA")), "missing reviewed exception digest")
        from release_contract import unique_object
        record = json.loads(env["EXCEPTION_REVIEW"], object_pairs_hook=unique_object)
        with Path("exception-review.json").open("x", encoding="utf-8") as f:
            f.write(json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
        print("approved_sha=" + env["APPROVED_EXCEPTION_SHA"])
    elif args.command == "staging-run":
        dispatch_context("release-draft.yml", env)
        verify_staging_run(api, args.staging_run, env["GITHUB_SHA"], args.candidate, args.tag)
    elif args.command in ("draft", "draft-handoff"):
        notes = approved_notes(env["PUBLIC_NOTES"], args.notes_sha, args.tag)
        write_review(create_rc_draft(api, Path("staging"), args.candidate, args.tag,
                                    args.manifest_sha, notes, env, args.staging_run,
                                    None if args.command == "draft" else {"artifact_id": args.artifact_id,
                                    "artifact_sha": args.artifact_sha, "attempt": args.attempt}))
    elif args.command == "promote":
        notes = approved_notes(env["PUBLIC_NOTES"], args.notes_sha, args.tag, True)
        write_review(promote(api, args.rc_release_id, args.tag, args.target_tag, args.candidate,
                             args.manifest_sha, notes, env))
    else:
        review = publish_existing(api, args.draft_id, args.candidate, args.tag, args.target_tag,
                                  args.manifest_sha, args.notes_sha, args.review_sha, env, args.rc_release_id)
        print("Published and read back exact reviewed release ID", review["draft_id"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        print("Release operation stopped:", type(error).__name__, file=sys.stderr)
        if isinstance(error, ValueError):
            print(str(error), file=sys.stderr)
        sys.exit(1)
