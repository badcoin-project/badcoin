#!/usr/bin/env python3
"""GitHub release orchestration. Mutating commands are for protected dispatch jobs only."""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from release_contract import (DIGEST, EXPECTED, FAMILIES, POSITIVE, RC, REPO, SHA,
                              exact_tree, matches, public_names, read_json, require, sha256)
from verify_release_manifest import verify, verify_public

TRUSTED_REFS = {"refs/heads/development", "refs/heads/main"}
API = "https://api.github.com/repos/" + REPO
UPLOAD = "https://uploads.github.com/repos/" + REPO
EXPECTED_JOBS = {
    "linux": {"Linux x64 core", "Linux x64 core smoke test"},
    "windows": {"Windows x64 core", "Windows x64 qt", "Windows x64 core smoke test", "Windows x64 Qt smoke test"},
    "macos": {"macOS arm64 core and Qt", "macOS arm64 smoke test"},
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
        items = []
        for n in range(1, 101):
            data = self.json(path + ("&" if "?" in path else "?") + urlencode({"per_page": 100, "page": n}))
            page = data[key] if key else data
            require(isinstance(page, list), "invalid paginated API response")
            items.extend(page)
            if len(page) < 100:
                if key and "total_count" in data:
                    require(len(items) == data["total_count"], "incomplete API inventory")
                return items
        raise ValueError("API inventory exceeds safe pagination bound")

    def download(self, asset_id, path):
        require(type(asset_id) is int and asset_id > 0, "invalid asset ID")
        try:
            response = self.request("/releases/assets/" + str(asset_id), accept="application/octet-stream")
        except HTTPError as error:
            if error.code != 302:
                raise
            location = error.headers.get("Location", "")
            require(urlsplit(location).scheme == "https" and bool(urlsplit(location).hostname),
                    "unsafe asset redirect")
            # Signed asset URL: deliberately never forward the GitHub token.
            response = self.opener.open(Request(location, headers={"User-Agent": "badcoin-release-v2"}), timeout=180)
        with response, path.open("xb") as output:
            for block in iter(lambda: response.read(1024 * 1024), b""):
                output.write(block)


def dispatch_context(workflow, env):
    require(env.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and env.get("GITHUB_REF") in TRUSTED_REFS
            and env.get("GITHUB_REPOSITORY") == REPO
            and env.get("GITHUB_WORKFLOW_REF") == REPO + "/.github/workflows/" + workflow + "@" + env["GITHUB_REF"],
            "untrusted dispatch context (native protected environment is also mandatory for publication)")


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
            and run.get("event") in ("push", "workflow_dispatch") and run.get("path") == ".github/workflows/" + family + "-artifacts.yml"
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
    return {"run_id": run_id, "run_attempt": str(run["run_attempt"]), "head_sha": candidate,
            "head_branch": run["head_branch"], "event": run["event"],
            "workflow": family + "-artifacts.yml", "repository": REPO, "artifacts": records}


def ensure_unused(api, tag):
    for ref in ("tags/", "heads/"):
        api.absent("/git/ref/" + ref + quote(tag, safe=""))
    # Include draft releases (by-tag endpoint may not expose drafts).
    require(not any(r.get("tag_name") == tag for r in api.pages("/releases")), "release already exists")


def validate_sources(api, candidate, tag, ids):
    require(matches(SHA, candidate) and matches(RC, tag), "invalid candidate or release tag")
    require(len(ids) == 3 and len(set(ids)) == 3, "source run IDs must be distinct")
    runs = {family: source_run(api, run_id, family, candidate) for family, run_id in zip(FAMILIES, ids)}
    ensure_unused(api, tag)
    return runs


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


def download_exact(api, release_id, directory):
    assets = api.pages("/releases/" + release_id + "/assets")
    names = [asset.get("name") for asset in assets]
    require(len(names) == len(set(names)) and set(names) == public_names() | {"release-manifest.json"},
            "public release asset inventory mismatch")
    directory.mkdir()
    for asset in assets:
        require(asset.get("state") == "uploaded" and type(asset.get("size")) is int and asset["size"] > 0,
                "invalid uploaded asset")
        path = directory / asset["name"]
        api.download(asset["id"], path)
        require(path.stat().st_size == asset["size"], "downloaded asset size mismatch")


def approved_notes(text, expected_sha, rc_tag, stable=False):
    require(isinstance(text, str) and bool(text.strip()) and matches(DIGEST, expected_sha)
            and hashlib.sha256(text.encode("utf-8")).hexdigest() == expected_sha, "reviewed public notes checksum mismatch")
    return text + "\n\nPackages are unsigned. " + (
        "Promoted without rebuilding or repackaging from " + rc_tag + ".\n" if stable else
        "This is a release candidate, not the stable release.\n")


def publish_exact(api, directory, candidate, rc_tag, target_tag, manifest_sha, notes, stable):
    require(matches(RC, rc_tag) and matches(SHA, candidate) and matches(DIGEST, manifest_sha),
            "invalid release identity")
    require(target_tag == (rc_tag.rsplit("-rc", 1)[0] if stable else rc_tag), "invalid target tag")
    verify_public(directory, rc_tag, manifest_sha, candidate)
    ensure_unused(api, target_tag)
    # First consequential action; never overwrite an existing ref, asset or release.
    api.json("/git/refs", "POST", {"ref": "refs/tags/" + target_tag, "sha": candidate})
    require(tag_commit(api, target_tag) == candidate, "created tag target mismatch")
    release = api.json("/releases", "POST", {"tag_name": target_tag, "target_commitish": candidate,
                       "draft": True, "prerelease": not stable, "name": "Badcoin Core " + target_tag + " (unsigned)",
                       "body": notes})
    release_id = str(release["id"])
    require(release_info(api, release_id, target_tag, True, not stable).get("body") == notes, "draft public notes mismatch")
    for name in sorted(public_names() | {"release-manifest.json"}):
        result = api.json("/releases/" + release_id + "/assets?" + urlencode({"name": name}), "POST",
                          (directory / name).read_bytes(), upload=True)
        require(result.get("name") == name and result.get("state") == "uploaded", "upload failed")
    # Compare the complete downloaded draft byte-for-byte before publishing.
    download_exact(api, release_id, Path("draft-readback"))
    verify_public(Path("draft-readback"), rc_tag, manifest_sha, candidate)
    require(release_info(api, release_id, target_tag, True, not stable).get("body") == notes, "draft public notes changed")
    require(tag_commit(api, target_tag) == candidate, "tag target changed")
    api.json("/releases/" + release_id, "PATCH", {"draft": False, "make_latest": "true" if stable else "false"})
    require(release_info(api, release_id, target_tag, False, not stable).get("body") == notes, "published notes mismatch")
    require(tag_commit(api, target_tag) == candidate, "published tag target mismatch")
    download_exact(api, release_id, Path("published-readback"))
    verify_public(Path("published-readback"), rc_tag, manifest_sha, candidate)
    print("Published and read back release ID", release_id)


def promote(api, rc_release_id, rc_tag, stable_tag, candidate, manifest_sha, notes, env):
    require_publication(env, "release-promotion.yml")
    require(matches(RC, rc_tag) and stable_tag == rc_tag.rsplit("-rc", 1)[0], "stable tag mismatch")
    require(matches(SHA, candidate) and matches(DIGEST, manifest_sha), "invalid reviewed candidate/manifest")
    release_info(api, rc_release_id, rc_tag, False, True)
    require(tag_commit(api, rc_tag) == candidate, "accepted RC tag target mismatch")
    ensure_unused(api, stable_tag)
    directory = Path("accepted-rc")
    download_exact(api, rc_release_id, directory)
    verify_public(directory, rc_tag, manifest_sha, candidate)
    # Recheck identity before any mutation; stable assets use the bytes just verified.
    release_info(api, rc_release_id, rc_tag, False, True)
    require(tag_commit(api, rc_tag) == candidate, "accepted RC tag changed")
    publish_exact(api, directory, candidate, rc_tag, stable_tag, manifest_sha, notes, True)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("sources", "staging-run", "publish", "promote"):
        p = sub.add_parser(cmd)
        p.add_argument("--candidate", required=True)
        p.add_argument("--tag", required=True)
        if cmd == "sources":
            for family in FAMILIES:
                p.add_argument("--" + family, required=True)
        elif cmd in ("staging-run", "publish"):
            p.add_argument("--staging-run", required=True)
        else:
            p.add_argument("--rc-release-id", required=True)
            p.add_argument("--stable-tag", required=True)
        if cmd in ("publish", "promote"):
            p.add_argument("--manifest-sha", required=True)
            p.add_argument("--notes-sha", required=True)
    args = parser.parse_args()
    env = os.environ
    api = GitHub(env.get("GH_TOKEN"))
    if args.command == "sources":
        dispatch_context("release-preparation.yml", env)
        print(json.dumps(validate_sources(api, args.candidate, args.tag, [getattr(args, f) for f in FAMILIES])))
    elif args.command == "staging-run":
        dispatch_context("release-publication.yml", env)
        verify_staging_run(api, args.staging_run, env["GITHUB_SHA"], args.candidate, args.tag)
    elif args.command == "publish":
        require_publication(env, "release-publication.yml")
        verify_staging_run(api, args.staging_run, env["GITHUB_SHA"], args.candidate, args.tag)
        notes = approved_notes(env["PUBLIC_NOTES"], args.notes_sha, args.tag)
        verify(Path("staging"), args.tag, args.manifest_sha, args.candidate)
        manifest = read_json(Path("staging/release-manifest.json"))
        # Revalidate selected source runs, job evidence and run attempt at publication.
        current = validate_sources(api, args.candidate, args.tag, [manifest["source_runs"][f]["run_id"] for f in FAMILIES])
        verify(Path("staging"), args.tag, args.manifest_sha, args.candidate, current)
        target = Path("publish-assets")
        target.mkdir()
        for path in [Path("staging/release-manifest.json"), *Path("staging/packages").iterdir()]:
            (target / path.name).write_bytes(path.read_bytes())
        publish_exact(api, target, args.candidate, args.tag, args.tag, args.manifest_sha, notes, False)
    else:
        notes = approved_notes(env["PUBLIC_NOTES"], args.notes_sha, args.tag, True)
        promote(api, args.rc_release_id, args.tag, args.stable_tag, args.candidate, args.manifest_sha, notes, env)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        print("Release operation stopped:", type(error).__name__, file=sys.stderr)
        # Do not disclose signed redirect URLs or tokens from HTTP exceptions.
        if isinstance(error, ValueError):
            print(str(error), file=sys.stderr)
        sys.exit(1)
