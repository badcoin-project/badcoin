# Badcoin Core Release Process

Badcoin Core releases continue the existing Badcoin blockchain. They are not a
new chain launch and must not reset chain history, balances, consensus rules or
network identity without a separately reviewed consensus change.

## Maintained validation workflows

The workflow definitions in `.github/workflows/` are the release-validation
reference at the source revision being built:

| Workflow | Build targets | Checks implemented |
| --- | --- | --- |
| `linux-artifacts.yml` | Linux x64 core | Build, unit suite, focused functional tests, checksums, smoke test |
| `windows-artifacts.yml` | Windows x64 core and Qt | Cross-build, checksums, core and Qt smoke tests |
| `macos-artifacts.yml` | macOS arm64 core and Qt | Build, unit suite, focused functional tests, checksums, smoke tests |

The artifact workflows are configured for pull requests, pushes to
`development` and `main`, and manual dispatch. Workflow availability and
success depend on the actual ref and runner. A pull request result, successful
build on a different commit, or previous release does not qualify a new
candidate. CI artifacts are not public releases.

Gitian files and `contrib/gitian-build.sh` are legacy/optional, not the
authoritative release path. `contrib/verifybinaries/verify.sh` is an inherited
Bitcoin verification tool, not a Badcoin release verifier.

## Before freezing a candidate

- Finish intended source and documentation changes through reviewed integration
  into the appropriate protected branch; `development` is the integration branch.
- Confirm the version fields in `configure.ac`, including
  `CLIENT_VERSION_IS_RELEASE`, and distinguish that compiled version from the
  candidate's tag and exact source commit.
- Confirm branding, versioned notes and the [release-note index](release-notes.md).
- Record the exact immutable candidate commit and the unused RC tag
  (`vX.Y.Z.W-rcN`).
- Qualify Linux, Windows and macOS artifact workflows for that same commit.
  Review the actual jobs, checks, smoke-test results, platform/variant
  inventory, checksums and provenance; do not mix artifacts from different SHAs.
- Confirm hands-on GUI and wallet compatibility/upgrade acceptance separately
  from automated smoke checks, using safe isolated test wallets.
- Review chain parameters only if there is evidence and separate authorization
  for a chain-parameter change.

A release candidate is an immutable source/build/package identity. Integrate
documentation changes before the final SHA freeze. If the candidate source
changes after qualification (even a documentation-only commit), the old workflow
runs cannot prove qualification of the new SHA. Revalidate the new identity.
Never retag a published RC or silently replace its files. Changed published
source or package contents require a new release candidate designation.

## Release notes

Maintain versioned notes under
`doc/release-notes/release-notes-X.Y.Z.W.md` and link them from
[release-notes.md](release-notes.md). Keep release-line notes distinct from the
notes for the exact published candidate, including its available assets,
known limitations, signing status and upgrade guidance.

## Implemented RC preparation and publication workflows

The preparation and publication workflow definitions are implemented on
`development`. They are separate manually dispatched workflows, not steps that
automatically run when an artifact workflow finishes or a pull request merges.
Their end-to-end use for RC publication requires separate validation and
maintainer approval.

GitHub requires a manual-dispatch workflow to exist on the default branch.
If either definition is absent there, first resolve safe workflow availability
through a separately reviewed change; do not promote unqualified source
merely to enable dispatch. Verify that both workflows are available and
that the publication environment is protected before attempting the process.

### 1. Nonpublishing preparation

[Release preparation](../.github/workflows/release-preparation.yml) requires:

- `candidate_sha`: the immutable 40-character lowercase commit SHA.
- `release_tag`: an unused `vX.Y.Z.W-rcN` designation.
- `linux_run_id`, `windows_run_id`, `macos_run_id`: distinct successful
  artifact workflow run IDs for that SHA, on `development` or `main`, from
  trusted push or manual-dispatch events (not pull request runs).

The workflow rejects mismatched source SHA, event, workflow, branch, failed
runs, tag/branch/release collisions, missing artifacts, invalid checksums and
missing or incorrect provenance. The recorded JSON provenance is workflow
metadata, not a cryptographic attestation.

Preparation verifies executable inventories and checksums, including macOS
outer tarball and inner executable checksums, and produces
`badcoin-release-ready-staging` containing the platform package directories,
`release-manifest.json` and `VALIDATION-REPORT.txt`. It does not create a
tag, release or public assets. An approved maintainer may run it as a
nonpublishing staging check once all prerequisites are met.

Independently review the candidate SHA, tag, source run IDs, complete file
inventory, every file checksum, manifest SHA-256, validation report and
unsigned status. Verify that the intended public asset names will be unique
across platform directories and that the download format/checksum files are
usable for each platform. GitHub release assets are not a nested directory
tree; do not assume that copying staging directories or globbing their files
will preserve unique names or reproduce older ZIP packaging. Resolve any
collision or package-format mismatch before publication. A successful
preparation run is review evidence, not permission to publish.

### 2. Separately approved RC publication

[Release publication](../.github/workflows/release-publication.yml) requires
the exact reviewed `staging_run_id`, `release_tag` and
`manifest_sha256`. It rechecks staging-run identity, tag and release
collisions, the manifest digest, candidate identity, unsigned status and
staged file hashes. The protected job has `contents: write`; preparation
and ordinary build CI do not.

Before dispatch, a repository administrator must verify in **Settings →
Environments → release-publication** that required reviewers and the necessary
approval protections are actually configured. The native environment gate is
the approval mechanism; a workflow input or a successful build does not
substitute for it. The workflow does not itself inspect administrative
environment configuration.

The implementation accepts only RC-form tags and creates a GitHub
**prerelease** with the staged files. It does not implement stable
publication. Signing and notarization infrastructure are not configured by
these workflows; the staging manifest labels the packages unsigned. A
separate explicit signing/publication decision is required.

Once separately approved publication has completed, verify the exact
tag-target commit, prerelease status, asset list, manifest and all checksums
against reviewed staging. The validation report is a staging report, not evidence of
completed publication. Treat an incomplete or failed publication as an
incident requiring review, not as permission to overwrite assets or retry
blindly. Do not advertise a release until this readback passes.

## Stable release

Stable release promotion is a separate maintainer decision after candidate
qualification and community/GUI/wallet acceptance. The present RC-only
publication workflow and manifest verifier do not accept a plain
`vX.Y.Z.W` stable tag. A stable-publication and exact accepted-candidate
promotion procedure must be implemented and validated before relying on
automation for a final release.

Preserve the accepted source commit and package identity; do not silently
rebuild from newer development source or repackage into different contents
under the same acceptance. Any necessary source/package change requires a
new candidate and qualification. Review the stable tag, release metadata,
asset inventory and integration into `main` separately; merging a branch or
publishing an RC does not automatically perform stable promotion. No manual
repackaging is intended as the normal release path.

## Announcement and post-release

After verified publication, link the exact
[GitHub release](https://github.com/badcoin-project/badcoin/releases) and state
its available platforms, candidate/stable status, signing status, and
[wallet backup and upgrade precautions](README.md#downloads-and-wallet-upgrades).
Keep published artifacts immutable and preserve their provenance.
