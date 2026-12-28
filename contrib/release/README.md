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

Normal preparation-only initiation still requires only **candidate_sha**
and **release_tag**. Complete exact-SHA pagination, trust checks and unique
successful run selection remain unchanged by default. An ambiguous, missing,
failed/skipped/cancelled, expired or drifting source selection is HOLD; no
newest-success selection or automatic build/retry.

### Exception-only ambiguity recovery (C1)

A separately authorized full run on the same SHA may follow a skipped
documentation push, cancelled or failed run. L2 may propose an exact selection
in this narrow case; the ordinary resolver must still HOLD. The read-only
`release_remote.py exception-snapshot --candidate SHA --tag RC --run-ids L W M`
command (authorized read-only credential only) generates candidate/tag, exact
qualified source runs (IDs/attempts/artifact IDs/sizes/digests), and complete
paginated diagnostic inventory: all listed run identities/trust/status plus
current-attempt jobs and artifact metadata for all trusted runs. No write
or build dispatch. Only terminal unsuccessful alternatives or successful
workflows with a skipped required build/smoke job are eligible for the
exception; active/unknown alternatives or two fully successful alternatives
HOLD. The selected runs still pass every ordinary source qualification check.

L2 records the independently approved selection with nonempty durable
`approval_ref` (exact governance approval locator) and `expires_utc` (integer
Unix UTC seconds, at most 24 hours ahead at verification). Compute the hash
of canonical JSON (sort keys, separators comma/colon, UTF-8, ensure_ascii=False,
one final newline, as `review_sha`). Preserve record/hash and approval identity
in durable L2 evidence. The operator supplies `exception_review` JSON and
`exception_sha256` only for this exception. A read-only job in the separately
protected `release-selection` environment has named required owner-approved
reviewers, no self-review/bypass where supported, restricted trusted branch
and independently administered environment latch
`BADCOIN_RELEASE_SELECTION_ENABLED=v2-owner-reviewed`. Reviewer must verify the
actual durable approval, record/hash/expiry and exact dispatch identity;
the string approval_ref is not a credential or a signature. Only after the
native approval and complete revalidation does that job emit the exact
approved hash and archive the canonical exception record. Retain the record,
hash, native approval/run identity and reference beyond artifact expiry.
Both fields are required together, and the stage consumes the approval job's
output, never a caller-supplied hash alone. Revalidate the entire approved
diagnostic inventory and selected identities before/after download and before
same-run draft creation. Changed inventory, attempt, SHA, artifact, hash,
expiry or approval failure = HOLD; no substitution. A too-large or
unverifiable record is HOLD. Renewed/revised selection requires fresh
explicit review and protected approval. This is not a normal run-ID input.

The resolved run ID, attempt, artifact IDs, digest and sizes are recorded in
the unchanged manifest. Before and after the R1 raw ZIP download, re-enumerate
only to prove uniqueness and unchanged identity; revalidate the originally
pinned IDs, never substitute another result. A new competing run, changed
attempt, digest, artifact or missing record stops. The filtered GitHub search
has a 1,000-result cap; reaching the cap, an inconsistent total, duplicate ID
or incomplete pagination stops. Qualification gaps are returned to L2 for
separately authorized exact-ref builds, not an automatic retry.

Preparation uses the workflow revision checked out from the trusted dispatch
ref, not arbitrary candidate code. The selected committed source workflow runs
must be successful push or manual runs on main/development in this repository,
with explicit successful build and smoke jobs (never skipped). The API
validates run ID, current attempt, SHA, path, repository, event, branch, artifact
IDs, digest metadata and complete named artifact selection before and after
download. Preparation downloads each raw Actions ZIP by its exact recorded
artifact ID, verifies its full byte count and SHA-256 digest before opening
any ZIP member, then extracts only the exact expected regular files into a
private temporary directory (1 GiB maximum unpacked per artifact). All five
verified payloads must succeed before the input directory becomes visible. Artifact provenance records include commit, platform, workflow,
repository, run ID and attempt. Old artifacts without these fields cannot
qualify this version. API artifact digests describe Actions ZIP containers
(not the flat public assets); the verified digest binds the downloaded
container to the recorded API identity, not an independent signature or
attestation. The package validator independently verifies the downloaded
payload and inner/outer checksums. No manifest schema or public asset bytes
are changed by this transport check.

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
`.github/workflows/release-draft.yml`,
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

## Persistent release draft and independent publication

### Optional automated same-run handoff (C2)

Preparation-only remains the default. To request the integrated happy path,
also choose `create_draft=true` and supply the P-reviewed exact public notes
and independently approved notes SHA once. Read-only preparation remains
a distinct job; it verifies and uploads the exact staging package, emits
manifest hash, staging artifact ID/digest, run attempt and reviewed notes
hash, and leaves a job summary for the next reviewer. No manual copying of
staging run ID or manifest hash is necessary. Only after successful stage
and any required exception selection approval does a distinct write job
wait on native `release-draft` environment approval. Same noncancelling
`badcoin-release-write` concurrency group as existing write jobs, job-local
contents:write privilege and unchanged draft latch; no publication route.
The reviewer inspects exact preparation summary, verified artifact and
notes/approval evidence, then independently approves draft creation.

The protected job downloads the same-run exact staging artifact ID,
rejects missing/mismatched outputs, and verifies current run/attempt,
workflow/ref/repository/SHA, successful preparation job, unique staging
artifact ID/digest/expiry, exact manifest/contents, approved final notes
and pinned source qualification again before tag creation. No cross-run
substitution or partial rerun fallback. R1 raw source ZIP checks are
unchanged; the staging transfer is bound by immutable ID, API digest
metadata and every approved manifest byte/inventory (not an independent
hash of the staging ZIP container). The original manual R2 draft workflow
remains a fallback for ordinary uniquely qualified completed preparation
runs. An exceptional prep-only result cannot use that standalone path to
bypass selection approval; initiate the same-run draft request under a new
explicit, still-valid exception approval without platform rebuilds. After
verified persistent draft creation, publication remains exactly the R2
separate existing-draft approval/verification route. No draft or publication
is automatically started merely by a successful source build.

These are **separate authority lanes**, not a green PR release trigger.

| Workflow | Required inputs | Result |
| --- | --- | --- |
| Release preparation | candidate_sha, release_tag; optional create_draft + approved notes/hash; optional exceptional record/hash | Read-only staging by default; separately protected persistent draft if requested |
| Release draft creation | staging_run_id, candidate_sha, release_tag, manifest_sha256, public_notes, notes_sha256 | Owner-authorized write: tag, persistent unpublished RC draft, 16 assets and review record |
| Release publication | draft_release_id, candidate_sha, rc_tag, release_tag, manifest_sha256, notes_sha256, review_sha256; rc_release_id only for stable | Separate Human Owner approval, reverify existing exact draft, transition only that release |
| Stable release draft promotion | rc_release_id, rc_tag, stable_tag, candidate_sha, manifest_sha256, public_notes, notes_sha256 | Owner-authorized write: exact accepted RC copied to persistent unpublished stable draft; publication still separate |

For draft creation, the staging run must be the exact successful preparation
run using the same reviewed workflow revision; its staging artifact and
approved manifest hash must match. Revalidate the pinned source selection
and current artifact provenance again before the first GitHub write. Do not
substitute a different staging run or source. Draft creation is thus possible
only while original qualification artifacts remain valid. Public notes are
P-owned reviewed exact UTF-8 text, supplied with the independently reviewed
SHA-256. The script adds the fixed unsigned/RC or stable footer. The
downloaded validation report is staging-only, never public notes.

Draft creation requires an unused tag/ref/release. The script creates the
new lightweight tag explicitly on the approved immutable commit **at draft
creation**, then creates a release with draft=true, target_commitish equal
to the same SHA, correct name and prerelease flag. It uploads exactly the
five archives, five outer checksums, five provenance files and original
manifest. It reads back and independently verifies tag, target, release ID,
status, title, body hash and all sixteen asset IDs, sizes, API SHA-256 digests
and actual bytes, including inner checksums and provenance. Missing API
digest, unknown target/identity, or mismatch is HOLD, not fallback. The
workflow ends unpublished; there is no publication transition in either
draft-creation command.

Successful creation prints the draft ID and URL, manifest SHA, full final
notes SHA and canonical review SHA. Preserve the verified `draft-review.json`
artifact and hash durably with the trusted draft run ID, workflow revision,
approval identity, staging run/manifest and exact reviewed notes. The JSON
binds the full sorted asset inventory (IDs, names, sizes, digests), tag,
candidate, status/title/URL and final notes SHA. The Human Owner inspects the
actual draft and evidence and separately approves that exact record, not
merely a supplied arbitrary hash. For publication notes_sha256 refers to the
**full final draft body**, not the initial pre-footer notes input.
review_sha256 is the SHA-256 of the exact canonical JSON file. RC publication
uses rc_tag = release_tag and leaves rc_release_id blank; stable publication
uses the accepted original RC tag and ID plus the stable draft tag.

Publication uses **only** the approved existing draft and reviewed record
hash: independently download the same sixteen release asset IDs, compare
size/digest and all manifest-defined bytes, verify exact tag/commit and
metadata, reconstruct the review record and compare its hash. A same-byte
asset replacement with a different ID fails. No creation, upload, rebuild,
repack or old-artifact download occurs. Historic CI artifact or review-artifact
expiry after VERIFIED draft creation does not invalidate publication,
provided the original review record/hash, approval and manifest/source
provenance were durably retained and can be verified by L2; absent durable
evidence is HOLD. An expired source before verified draft creation is HOLD.
The publication job performs one PATCH to the approved release ID to set
draft=false (latest for stable only); then re-downloads and verifies the
published asset IDs/bytes and release/tag/status/notes. Any post-PATCH
failure leaves the public state uncertain until read-only reconciliation.

## Stable promotion

Stable draft creation requires separate acceptance of the published RC
release ID, RC tag, candidate, original manifest hash, matching stable tag
(remove only the RC suffix) and approved stable notes/hash. It downloads the
complete accepted public RC inventory and verifies tag, manifest and assets;
copies the identical sixteen bytes (including the unchanged RC manifest)
to a persistent stable draft on the same source SHA. No rebuild, repack,
manifest rewrite, RC tag movement, RC asset replacement or checksum change.
The stable draft review additionally binds the accepted RC release ID and
its source asset IDs/digests. Independent publication verifies the public RC
and stable draft inventories again, then changes only the stable draft.
Title/notes, tag and prerelease/latest metadata may differ. GitHub-managed
source snapshots are not part of the sixteen uploaded assets. Any change to
the accepted source or asset bytes requires a new RC.

## Administration, signing and protected write gates (external HOLD)

Owner/admin must verify both native write environments before enabling any
write, and the separate read-only release-selection environment before
permitting exceptional resolution. `release-draft` protects RC draft creation and stable draft creation;
`release-publication` separately protects publication of either reviewed
draft. Require named owner-approved required reviewers and distinct approval
for each operation, prevent self-review where supported, disallow
administrator bypass, restrict to approved development branch initially
(main only after reviewed real workflow replaces stubs). Exclude tags,
forks, pull refs and arbitrary branches. Keep ordinary CI and preparation
read-only; only protected write jobs get contents:write, and only draft
creation needs actions:read for staging. No workflow-wide release write token.
After independent administrative verification, set environment-scoped
`BADCOIN_RELEASE_DRAFT_ENABLED` and
`BADCOIN_RELEASE_PUBLICATION_ENABLED` each to `v2-owner-reviewed` in its own
environment, never repository/org-global. Latches do not replace required
reviewers. No authorization inferred from a green test or dispatch input.

GitHub documented workflow-file permissions can prevent creating a release
for a commit whose workflow files differ from default branch: the normal
Actions GITHUB_TOKEN cannot be assigned Workflows write. Confirm tag and
release-create permission for the actual approved commit/ref and the existing
tag-first sequence, and whether a separately approved, least-privilege
credential/administrative path is needed. Do not substitute a PAT or other
credential automatically. Verify tag rules, release immutability, Actions
allowlist, runner availability and exact unsigned-or-signing decision.
Current proposal produces unsigned bytes; no signing or permission mutation.

All write jobs (including the same-run draft job) share noncancelling badcoin-release-write
concurrency. REST does not provide an atomic compare-and-publish operation
over the draft, tag and all assets. Before publication, require owner/admin
exclusion of concurrent external writers and tag/asset replacement; final
metadata and inventory recheck is not a transaction. Verify accepted RC
immutability. Admin/settings, hosted API digest and draft target/readback
semantics are not verified by synthetic tests. F03 and live release HOLD.

## Partial write and recovery

- No tag or release: HOLD and diagnose; only separately authorized retry.
- Tag only: retain exact tag SHA, do not recreate, delete or move it; owner
  read-only reconciles releases and tag, then separately authorizes recovery.
- Draft or partial asset upload: retain draft ID and inventory; no automatic
  replacement, upload retry, delete or publication. No verified review record
  means no approval. Recover only through a separately reviewed procedure.
- Complete verified draft: keep exact immutable review record and initial
  staging evidence; inspect it before separately authorized publication.
- PATCH response lost or published readback failure: public status may have
  changed. Stop announcement; read-only reconcile exact release ID, bytes,
  tag and notes. No blind retry, unpublish, rollback or delete.
- Changed reviewed draft, tag, source RC or assets: HOLD, new verification and
  new owner authorization; no silent correction or automatic rebuild.

## Validation and rollback

Run `python3 -m unittest discover -s test/release -v` in an isolated source
checkout. This uses local Git fixtures, synthetic archive bytes and mocked
GitHub API reads/writes only. PR CI executes the same tests without release
credentials. Native environment and hosted required-check behavior require
independent review; no live dry run until the owner separately authorizes the applicable write gate. A merged inert bootstrap may need a separately authorized no-write registration run if dispatch availability cannot be verified; never probe with a real release workflow.

Before merge, reject the draft PR or revert only Q's candidate commits on its
own branch if necessary; never reset a shared branch. Q and O both touch the
macOS workflow. During L2-integrated review preserve O's tested runner/toolchain
repair and Q's classification/provenance changes; P's release-process
documentation remains under P and must be reconciled with this runbook.
After merge, use a reviewed revert PR targeting the affected exact commit,
not a force push. A published release is immutable; resolve a defect through
new candidate identity and separately authorized action.
