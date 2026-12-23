# Badcoin Core

Badcoin Core is the reference implementation of the Badcoin multi-algorithm
blockchain. It connects to the peer-to-peer network to validate blocks and
transactions and provides command-line tools and an optional graphical wallet.

- Project website: [badcoin.dev](https://badcoin.dev)
- Source code: [badcoin-project/badcoin](https://github.com/badcoin-project/badcoin)
- Downloads: [GitHub Releases](https://github.com/badcoin-project/badcoin/releases)
- Documentation: [doc/README.md](doc/README.md)

## Downloads and release status

Use the GitHub Releases page to find published versions, read their release notes,
and select the assets for your operating system and architecture. Tags ending in
`-rcN` identify release candidates for testing, not stable releases. A version
printed by an executable does not by itself identify the release candidate or
establish that it is a published stable build.

The release-validation workflows target Linux x64 (core), Windows x64 (core
and Qt), and Apple Silicon macOS arm64 (core and Qt). A platform listed in the
build workflows is not necessarily available in every published release.
Check the actual release assets; do not assume that Linux Qt, Intel macOS,
32-bit Windows, or other architectures have qualified release packages.

The core variant provides `badcoind` (headless node), `badcoin-cli` (RPC client),
and `badcoin-tx` (transaction utility). The Qt variant also includes
`badcoin-qt` (graphical node and wallet). Windows executables use the `.exe`
extension.

Development builds and GitHub Actions artifacts are not public releases.
Verify the published checksums before running any downloaded executable.
See the [download verification and wallet upgrade guide](doc/README.md#downloads-and-wallet-upgrades)
and [versioned release notes](doc/release-notes.md).

## Background

Badcoin has existed in two prior forms:

- **Badcoin (2017)** – A BitShares-issued token, not a standalone blockchain.
- **Badcoin (2018)** – A multi-algorithm Proof-of-Work blockchain launched as part
  of a promotional project by the Bad Crypto Podcast. Although development
  and chain activity later declined, the community preserved the source code
  and existing blockchain.

## Original Developer Acknowledgment

The 2018 Badcoin blockchain implementation was originally developed by an
independent contributor known as ScriptProdigy. Although the original maintainer
is no longer active in the ecosystem, their work remains the foundation on which
the current modernized implementation is built. This project continues forward
as a community-maintained effort.

## Badcoin Core Modernization

This repository contains the independently maintained modernization of the
existing Badcoin blockchain implementation. The project is not affiliated with
the original podcast creators or the original developer. Their initial
contributions remain part of Badcoin’s history, while current development
focuses on maintaining and improving the existing network and software.

The modernized Core release line continues the existing Badcoin blockchain; it
is not a new chain launch or a replacement for existing chain history or
balances. The implementation also incorporates inherited open-source work
from the Bitcoin and Myriadcoin projects. See [COPYING](COPYING) for attribution
and licensing information.

## Mining Algorithms

Badcoin uses five proof-of-work algorithms:

- SHA256d
- Scrypt
- Groestl
- Skein
- Yescrypt

The algorithm identifier is encoded in the block header's `nVersion` bits;
see [src/primitives/pureheader.h](src/primitives/pureheader.h).

## Building and testing

See [INSTALL.md](INSTALL.md) and the platform-specific build guides:

- [Linux / Unix](doc/build-unix.md)
- [Windows x64](doc/build-windows.md)
- [macOS arm64](doc/build-osx.md)

Use the instructions and dependencies from the source revision you intend to
build. Wallet-enabled builds require Berkeley DB 4.8 for compatibility with the
maintained wallet packages; do not substitute an incompatible database library
when using an existing wallet.

After a successful native build with tests enabled, run:

```bash
make check
test/functional/test_runner.py feature_datacarrier.py p2p_message_size.py
```

These are the unit suite and the maintained focused functional tests used by
the Linux and macOS artifact workflows. Windows cross-builds use their own
artifact smoke tests. Passing these checks is not a guarantee that all inherited
tests, operating systems, or wallet upgrade paths are qualified.

To run a locally built daemon on testnet instead of mainnet:

```bash
./src/badcoind -testnet
```

Testnet is a separate network. Do not use a valuable mainnet wallet for testing;
use a fresh, separate wallet and data directory.

## Development

Development is coordinated through [GitHub issues](https://github.com/badcoin-project/badcoin/issues)
and pull requests targeting `development`, the integration branch.
The `main` branch and published release tags are distinct from development
builds. Build from the exact published tag when release source is required.

Contributions should include appropriate tests and preserve verified
Badcoin-specific behavior rather than assuming upstream Bitcoin defaults.
See [CONTRIBUTING.md](CONTRIBUTING.md), the [release process](doc/release-process.md)
and the [security reporting policy](SECURITY.md). For translations, coordinate
with maintainers before starting translation work.

## License

Badcoin Core is distributed under the [MIT License](COPYING).
