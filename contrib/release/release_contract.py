"""Release package v2 contract. No API calls, credentials or live mutations."""
import hashlib
import json
import re
import stat
import tarfile
import zipfile
from pathlib import Path

REPO = "badcoin-project/badcoin"
SCHEMA = "badcoin.release.staging.v2"
EXPECTED = {
    "linux-x64-core": ("badcoind", "badcoin-cli", "badcoin-tx"),
    "windows-x64-core": ("badcoind.exe", "badcoin-cli.exe", "badcoin-tx.exe"),
    "windows-x64-qt": ("badcoind.exe", "badcoin-cli.exe", "badcoin-tx.exe", "badcoin-qt.exe"),
    "macos-arm64-core": ("badcoind", "badcoin-cli", "badcoin-tx"),
    "macos-arm64-qt": ("badcoind", "badcoin-cli", "badcoin-tx", "badcoin-qt"),
}
FAMILIES = ("linux", "windows", "macos", "arm64")
WORKFLOWS = {"linux": "linux-artifacts.yml", "windows": "windows-artifacts.yml",
             "macos": "macos-artifacts.yml", "arm64": "arm64-ci.yml"}
RC = r"v[0-9]+(?:\.[0-9]+){3}-rc[1-9][0-9]*"
SHA = r"[0-9a-f]{40}"
DIGEST = r"[0-9a-f]{64}"
POSITIVE = r"[1-9][0-9]*"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key: " + key)
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)


def digest_stream(source):
    h = hashlib.sha256()
    for block in iter(lambda: source.read(1024 * 1024), b""):
        h.update(block)
    return h.hexdigest()


def sha256(path):
    with path.open("rb") as source:
        return digest_stream(source)


def exact_tree(directory, files=(), dirs=()):
    """Reject extra files, directories, symlinks, special types and nested paths."""
    require(directory.is_dir() and not directory.is_symlink(), "missing/unsafe directory: %s" % directory)
    expected = set(files) | set(dirs)
    entries = {p.name: p for p in directory.iterdir()}
    require(set(entries) == expected, "inventory mismatch in %s: %s" % (directory, sorted(set(entries) ^ expected)))
    for name, p in entries.items():
        mode = p.lstat().st_mode
        require(stat.S_ISREG(mode) if name in files else stat.S_ISDIR(mode), "unsafe entry: %s" % p)


def checksum_map(text, expected):
    result = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
        require(m is not None, "invalid checksum line")
        name = m.group(2)
        require(name in expected and name not in result, "unexpected or duplicate checksum name: " + name)
        result[name] = m.group(1).lower()
    require(set(result) == set(expected), "checksum inventory mismatch")
    return result


def verify_binary_checksums(directory, expected):
    sums = checksum_map((directory / "SHA256SUMS.txt").read_text(encoding="utf-8"), expected)
    for name, checksum in sums.items():
        require(sha256(directory / name) == checksum, "checksum mismatch: " + name)


def names(platform):
    stem = "badcoin-" + platform
    archive = stem + (".zip" if platform.startswith("windows") else ".tar.gz")
    return (archive, stem + ".SHA256SUMS.txt", stem + ".provenance.json")


def public_names():
    all_names = [name for platform in EXPECTED for name in names(platform)]
    require(len({name.casefold() for name in all_names}) == len(all_names), "flat asset name collision")
    return set(all_names)


def source_runs(data, candidate):
    require(matches(SHA, candidate), "invalid candidate SHA")
    require(isinstance(data, dict) and set(data) == set(FAMILIES), "invalid source-run inventory")
    ids, artifact_ids = set(), set()
    for family, run in data.items():
        require(isinstance(run, dict) and set(run) == {"run_id", "run_attempt", "head_sha", "head_branch", "event", "workflow", "repository", "artifacts"},
                "invalid source-run record")
        require(matches(POSITIVE, run["run_id"]) and matches(POSITIVE, run["run_attempt"]), "invalid run identity")
        require(run["run_id"] not in ids, "duplicate source run")
        ids.add(run["run_id"])
        require(run["head_sha"] == candidate and run["repository"] == REPO and run["workflow"] == WORKFLOWS[family]
                and run["head_branch"] in ("development", "main") and run["event"] in ("push", "workflow_dispatch"),
                "invalid source run provenance: " + family)
        artifacts = run["artifacts"]
        wanted = {platform for platform in EXPECTED if platform.startswith(family + "-")}
        require(isinstance(artifacts, dict) and set(artifacts) == wanted, "invalid source artifact inventory")
        for record in artifacts.values():
            require(isinstance(record, dict) and set(record) == {"id", "digest", "size"} and
                    matches(POSITIVE, record["id"]) and record["id"] not in artifact_ids and
                    matches(r"sha256:[0-9a-f]{64}", record["digest"]) and
                    type(record["size"]) is int and record["size"] > 0, "invalid source artifact identity")
            artifact_ids.add(record["id"])
    return data


def provenance_for(platform, candidate, runs):
    run = runs[platform.split("-")[0]]
    return {"commit": candidate, "platform": platform, "workflow": run["workflow"],
            "run_id": run["run_id"], "run_attempt": run["run_attempt"], "repository": run["repository"]}


def verify_archive(path, platform):
    """Validate every archive member without extracting or executing anything."""
    binaries = EXPECTED[platform]
    expected = set(binaries) | {"SHA256SUMS.txt"}
    actual, sums = {}, None

    def consume(name, source):
        nonlocal sums
        require(name in expected and name not in actual, "unexpected/duplicate archive member: " + name)
        if name == "SHA256SUMS.txt":
            raw = source.read(16385)
            require(len(raw) <= 16384, "oversized checksum file")
            sums = checksum_map(raw.decode("utf-8"), binaries)
            actual[name] = None
        else:
            actual[name] = digest_stream(source)

    if platform.startswith("windows"):
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                require(not member.is_dir() and stat.S_IFMT(member.external_attr >> 16) in (0, stat.S_IFREG),
                        "unsafe ZIP member")
                with archive.open(member) as source:
                    consume(member.filename, source)
    else:
        with tarfile.open(path, "r:gz") as archive:
            root_seen = False
            for member in archive:
                if member.isdir() and member.name in (".", "./") and not root_seen:
                    root_seen = True
                    continue
                require(member.isfile() and not member.issparse(), "unsafe tar member: " + member.name)
                name = member.name[2:] if member.name.startswith("./") else member.name
                require(name not in binaries or member.mode & 0o111, "nonexecutable tar binary")
                with archive.extractfile(member) as source:
                    consume(name, source)
    require(set(actual) == expected and sums is not None, "archive inventory mismatch")
    for name in binaries:
        require(actual[name] == sums[name], "inner checksum mismatch: " + name)


def verify_platform_assets(directory, platform, candidate, runs):
    archive, checksum, provenance = names(platform)
    sums = checksum_map((directory / checksum).read_text(encoding="utf-8"), [archive])
    require(sha256(directory / archive) == sums[archive], "outer checksum mismatch: " + archive)
    require(read_json(directory / provenance) == provenance_for(platform, candidate, runs),
            "invalid provenance: " + platform)
    verify_archive(directory / archive, platform)


def report_text(manifest, manifest_sha):
    return "\n".join([
        "Badcoin release staging validation report",
        "candidate_commit: " + manifest["candidate_commit"],
        "release_tag: " + manifest["release_tag"],
        "manifest_sha256: " + manifest_sha,
        "signing: unsigned; no signing infrastructure was used",
        "validation: PASS (inventory, checksums, and source run provenance verified)",
        "publication: not performed by staging",
        "",
    ])
