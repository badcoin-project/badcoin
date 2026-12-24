# Building Badcoin Core

The platform build guides under `doc/` describe the maintained
GitHub Actions build targets:

- Linux x64 core: [doc/build-unix.md](doc/build-unix.md),
  `.github/workflows/linux-artifacts.yml`.
- Windows x64 core and Qt: [doc/build-windows.md](doc/build-windows.md),
  `.github/workflows/windows-artifacts.yml`.
- macOS arm64 core and Qt: [doc/build-osx.md](doc/build-osx.md),
  `.github/workflows/macos-artifacts.yml`.

Use the workflow and dependency recipes at the exact source revision being
built. These are build targets, not a guarantee that all platform packages
have passed release qualification or are published. See
[GitHub Releases](https://github.com/badcoin-project/badcoin/releases)
for available downloads and the [release process](doc/release-process.md)
for qualification requirements.

Other platform instructions and legacy build methods are retained as
development references, not release-authoritative methods unless separately
validated. Before using an existing wallet, read the
[wallet upgrade guidance](doc/README.md#downloads-and-wallet-upgrades).
