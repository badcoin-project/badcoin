# Release automation contract v2 — CORE-L3.001Q

This is an engineering runbook, not release authorization. The maintained
binary artifact workflows, not Gitian or installer/source-distribution targets,
are the scope of this automation. The parent is MASTER COHESION CORE-L3.001,
Issue #29. RC4 remains HOLD until the integrated release candidate is separately
approved and qualified. Do not dispatch staging, publication or promotion as
part of PR validation.

## Documentation-aware binary CI

All three artifact workflows still report their original build job names:
`Linux x64 core`, `Windows x64 core`, `Windows x64 qt` (required by ruleset
19078400 at review), and `macOS arm64 core and Qt`. Workflow-level path
filters are deliberately avoided: a skipped workflow can leave required checks
pending. A positively classified prose-only change conditionally skips the
build and dependent smoke jobs; GitHub reports a skipped required job as
successful for merge checks, **not** as successful binary qualification.

The exact prose allowlist in `classify_ci.py` applies only to the maintained
binary artifacts. Some of these files are included in source-dist targets; a
source distribution, installer, Gitian or other packaging change is not
qualified by the skip. Only edits to existing regular, nonexecutable files
on the list qualify. Any workflow, script, mode, rename, addition, deletion,
mixed change, missing/truncated history or uncertainty takes the full path.
PRs compare the verified base/test-merge and unique merge-base/head trees.
Pushes compare exact before/after commits after ancestry verification. The
wrapper loads the classifier from the pre-change tree; on first introduction
or failure it defaults to full. Manual dispatch always builds. PR cancellation
is scoped to that workflow and PR ref; each push/manual run has its own group,
so a newer documentation change cannot cancel an unrelated or manual full run.
The release regression workflow is always nonpublishing.

Required-check source/integration remains GitHub Actions. Do not rename the
existing jobs or modify ruleset 19078400 in this work. A skipped PR build may
satisfy the current rule for documentation-only merge review, but **never**
qualifies RC artifacts. Before B staging, require executed successful build and
smoke jobs for all five variants from trusted main/development push or manual
runs of the **same exact SHA**. Manual full runs are mandatory when merge/push
CI was skipped. Any source change after the accepted RC or package-byte change
requires a new RC, even if a prose-only change could skip PR build CI.

## Preparation and flat public asset inventory

Preparation uses the workflow revision checked out from the trusted dispatch
ref, not arbitrary candidate code. The selected committed source workflow runs
must be successful push or manual runs on main/development in this repository,
with explicit successful build and smoke jobs (never skipped). The API
validates run ID, current attempt, SHA, path, repository, event, branch, artifact
IDs, digest metadata and complete named artifact selection before and after
download. Artifact provenance records include commit, platform, workflow,
repository, run ID and attempt. Old artifacts without these fields cannot
qualify this version. API artifact digests describe Actions ZIP containers
(not the flat public assets); they are recorded metadata, not an invented
attestation. The package validator independently verifies the downloaded
payload and inner/outer checksums.

The five platform packages become exactly fifteen flat assets:

| Variant | Bundle | Outer checksum | Provenance |
| --- | --- | --- | --- |
| Linux x64 Core | badcoin-linux-x64-core.tar.gz | badcoin-linux-x64-core.SHA256SUMS.txt | badcoin-linux-x64-core.provenance.json |
| Windows x64 Core | badcoin-windows-x64-core.zip | badcoin-windows-x64-core.SHA256SUMS.txt | badcoin-windows-x64-core.provenance.json |
| Windows x64 Qt | badcoin-windows-x64-qt.zip | badcoin-windows-x64-qt.SHA256SUMS.txt | badcoin-windows-x64-qt.provenance.json |
| macOS arm64 Core | badcoin-macos-arm64-core.tar.gz | badcoin-macos-arm64-core.SHA256SUMS.txt | badcoin-macos-arm64-core.provenance.json |
| macOS arm64 Qt | badcoin-macos-arm64-qt.tar.gz | badcoin-macos-arm64-qt.SHA256SUMS.txt | badcoin-macos-arm64-qt.provenance.json |

Linux tar/gzip and Windows ZIP packaging occurs **once, at preparation**, using
deterministic metadata (Linux executable modes restored). The original macOS
archives and outer checksum files are copied byte-for-byte, including the
existing checksum names without the extra `.tar.gz` component. The complete
staging tree is `release-manifest.json`, `VALIDATION-REPORT.txt`, and
`packages/` with the exact fifteen assets. No nested, missing, duplicate,
unexpected or unsafe files are accepted. All archive members are validated
without extraction, all checksums cover exact inventories. Manifest v2 lists
filename, variant, length and digest for every package, provenance and
checksum file plus trusted source selection; its own SHA-256 is reviewed
externally. Public release contains these fifteen assets plus the **identical**
manifest, never the staging report. No wildcard or basename-flattening upload.

## Default-branch availability (separate owner-gated integration)

At Q preflight the default branch main at
`df736fcc354d50d10458f26607bbc3105c5c618c` has only the Linux and Windows
workflows. Development at `078a9b155655adb2e87da95b155d60ca75426479` has
macOS, preparation and publication, but those dispatch files are not on
main. GitHub requires a workflow_dispatch definition on the default branch.

After independent Q review, integration of O/P and owner authorization,
use a **separate narrowly scoped main-targeted draft PR**, based on then-current
main. Do not merge development into main solely to expose dispatch.

Minimal bootstrap files: `.github/workflows/macos-artifacts.yml`,
`.github/workflows/release-preparation.yml`,
`.github/workflows/release-publication.yml`,
`.github/workflows/release-promotion.yml`. For each, copy only the exact
reviewed `name:` and `"on": workflow_dispatch:` block (including every input
key/type/required flag) from the integrated development revision. Omit all
other triggers. Append this inert default-branch definition:

```yaml
permissions:
  contents: read
jobs:
  bootstrap:
    runs-on: ubuntu-22.04
    steps:
      - name: Ref selection required
        run: python3 -c "raise SystemExit('Dispatch the separately approved integrated development ref, not this default-branch stub')"
```

No scripts, source, release write permission or development content need be
copied into main merely to make dispatch selectable. Owner reviews this
separate PR and checks existing required Linux/Windows contexts. Once merged
and read back under separate authority, verify the dispatch UI/API availability
read-only and explicitly select the approved **development** ref for real
runs. A main stub cannot qualify artifacts or perform release operations.
GitHub's exact ref availability must be confirmed before any separately
authorized dispatch. The eventual full main integration supersedes the stubs.
Do not dispatch the stub just to test it under Q.

## Publication and stable promotion (separate authority)

**External admin HOLD:** before enabling either write workflow, an authorized
administrator must verify in Settings → Environments → release-publication:

- Required reviewers (named by the owner), prevention of self-review if
  feasible, no administrator bypass; review each requested operation.
- Selected deployment **branches** development/main only (not tags, forks,
  pull refs, or other branches); use the smallest approved ref set.
- Repo/org Actions policy permits the checkout/download and scoped job token;
  only the protected publication/promotion job gets contents:write. Ensure
  ordinary CI has read-only token. Review tag creation rules and release
  immutability settings; require protection against modifying accepted RC
  tags/assets and unauthorized concurrent writes before actual publication.
- Only after these controls are independently verified and owner-approved,
  configure environment variable `BADCOIN_RELEASE_PUBLICATION_ENABLED` =
  `v2-owner-reviewed` (not an input or a repo/org-wide variable). Absence
  fails closed; the latch is **not** approval and cannot substitute for
  required reviewers. The environment cannot be proven protected by an
  ordinary job token. Q has not verified or modified these settings.
- Explicit decision to publish unsigned or HOLD until signing is separately
  approved and implemented. This implementation produces unsigned assets and
  does not sign.

Publication is manually dispatched on the same trusted workflow revision as
staging: exact successful staging run ID, candidate SHA, RC tag, reviewed
manifest SHA-256 and separately reviewed public notes text plus SHA-256 of the
exact UTF-8 input. A later workflow revision requires new reviewed staging.
The report is staging-only evidence. The script appends a fixed unsigned/RC
footer to the reviewed notes. Core L2 reconciles final notes from P after O/Q
integration; no change to P's branch is needed.

Release writes share one concurrency group, never cancel in-progress.
Publication revalidates source run records and the exact staged inventory,
creates only an unused lightweight tag on the reviewed commit, creates a
draft, uploads the fixed inventory, downloads/verifies every draft asset and
checks tag/release/notes before publishing. Read back the published release
ID, tag, prerelease flag, notes and every asset byte. Existing tags/releases
(including drafts) or a changed source/run/asset cause refusal.

Promotion is another manually dispatched, protected job. Provide exact
accepted prerelease ID/tag, candidate SHA, manifest SHA-256, matching stable
tag (remove only the RC suffix), reviewed stable public notes and their hash.
The script checks that the RC is a published prerelease, its lightweight tag
resolves to the approved source, and downloads and verifies all sixteen
public assets. The stable release receives **exact copies**, including the
unchanged v2 manifest recording the original RC identity. Title/notes and
stable/prerelease metadata may differ; no rebuild, repack, manifest rewrite,
tag movement or RC asset replacement. No historical v1 package may be silently
upgraded into stable. GitHub-generated source snapshots are platform-managed;
the immutable tag source commit is the source identity, not an uploaded
archive. Any changed source/package bytes require a new RC.

API calls are not atomic transactions. If a write fails after tag or draft
creation, stop; preserve the tag, draft and evidence, do not retry or delete
automatically. If published readback fails, stop announcement and escalate;
do not silently edit an accepted release. Admin-side immutability and
exclusive owner-controlled operation are essential against concurrent external
changes. Neither a green PR nor passing synthetic tests authorizes writes.

## Validation and rollback

Run `python3 -m unittest discover -s test/release -v` in an isolated source
checkout. This uses local Git fixtures, synthetic archive bytes and mocked
GitHub API reads/writes only. PR CI executes the same tests without release
credentials. Native environment and hosted required-check behavior require
independent review; no live dry run until the owner authorizes B.

Before merge, reject the draft PR or revert only Q's candidate commits on its
own branch if necessary; never reset a shared branch. Q and O both touch the
macOS workflow. During L2-integrated review preserve O's tested runner/toolchain
repair and Q's classification/provenance changes; P's release-process
documentation remains under P and must be reconciled with this runbook.
After merge, use a reviewed revert PR targeting the affected exact commit,
not a force push. A published release is immutable; resolve a defect through
new candidate identity and separately authorized action.
