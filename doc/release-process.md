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

## Release preparation and publication

Preparation and publication are separate operations. Use the reviewed workflow
definitions at the selected ref and verify their availability, inputs,
permissions and approval controls before dispatch. GitHub requires a
manual-dispatch workflow to exist on the default branch. A build or pull
request merge does not authorize publication.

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

Preparation validates executable inventories, archive and executable checksums
as applicable, and produces `badcoin-release-ready-staging` with packages,
`release-manifest.json` and `VALIDATION-REPORT.txt`. It does not create a tag,
release or public assets.

Independently review the candidate SHA, tag, source run IDs, complete file
inventory, every file checksum, manifest SHA-256, validation report and
signing status. Verify that every public asset has a unique filename and
that the package inventory and checksum files match the advertised download
format. Reject staging with collisions, missing files or mismatched checksums. A successful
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

Use the RC publication path for RC-form tags and publish them as GitHub
prereleases. Verify the signing status recorded in the reviewed manifest;
never infer signing or notarization from a successful build or upload.
Unsigned publication requires explicit approval. Use a separately reviewed
stable-promotion procedure for stable tags.

Once separately approved publication has completed, verify the exact
tag-target commit, prerelease status, asset list, manifest and all checksums
against reviewed staging. The validation report records staging evidence; publish release-specific
notes and verify the actual publication separately. Treat an incomplete or failed publication as an
incident requiring review, not as permission to overwrite assets or retry
blindly. Do not advertise a release until this readback passes.

## Stable release

Stable release promotion is a separate maintainer decision after candidate
qualification and community/GUI/wallet acceptance. Use only a reviewed and
validated promotion procedure that supports the stable `vX.Y.Z.W` tag.
Do not submit a stable tag to an RC-only workflow or manifest validator.

Preserve the accepted source commit and package identity; do not silently
rebuild from newer development source or repackage into different contents
under the same acceptance. Any necessary source/package change requires a
new candidate and qualification. Review the stable tag, release metadata,
asset inventory and integration into `main` separately; merging a branch or
publishing an RC does not automatically perform stable promotion. The stable
release may have distinct titles, notes and other publication metadata without
altering accepted source or package bytes. Verify byte-for-byte equality of
the accepted packages and their checksums; preserve the original RC tag and
assets. Do not manually repackage accepted binaries.

## Announcement and post-release

After verified publication, link the exact
[GitHub release](https://github.com/badcoin-project/badcoin/releases) and state
its available platforms, candidate/stable status, signing status, and
[wallet backup and upgrade precautions](README.md#downloads-and-wallet-upgrades).
Keep published artifacts immutable and preserve their provenance.
