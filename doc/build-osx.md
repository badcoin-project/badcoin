macOS arm64 Build Instructions and Notes
========================================

The native Apple Silicon build target is defined by
`.github/workflows/macos-artifacts.yml`. The workflow is intended to build core
and Qt variants, run unit and focused functional tests, generate SHA-256
checksums, and smoke-test the artifacts. Refer to the exact source revision's
workflow for current runner and compatibility steps. A CI target is not a
promise of a qualified or published macOS package.

The workflow is the release-validation reference. Local builds are useful for
development, but a local build does not replace the workflow result.

Preparation
-----------

Install the Xcode command line tools:

    xcode-select --install

Install Homebrew, then the host tools used by the maintained workflow:

    brew install automake libtool pkg-config cmake

The maintained workflow also uses Python 3.11 with setuptools.

Build using depends
-------------------

From a clean repository checkout, follow the exact workflow at the chosen
revision. The following outlines its native depends/configure sequence;
apply the revision-specific test compatibility steps from the workflow before
configuration when required. Do not modify release source to hide dirty build
provenance. A failing step means the build is not qualified.

    make -C depends -j2
    ./autogen.sh
    HOST="$(./depends/config.guess)"
    CXXFLAGS="-D_LIBCPP_ENABLE_CXX17_REMOVED_UNARY_BINARY_FUNCTION" \
      CONFIG_SITE="$PWD/depends/$HOST/share/config.site" ./configure \
      --prefix=/ \
      --disable-ccache \
      --disable-maintainer-mode \
      --disable-dependency-tracking \
      --disable-bench \
      --with-gui=qt5
    make -j2
    make check

The workflow includes architecture-specific test toolchain checks, runs the
unit suite with its configured test timeout, and runs:

    test/functional/test_runner.py feature_datacarrier.py p2p_message_size.py

Artifacts
---------

The workflow is configured to produce two unsigned, checksummed tarball artifacts (when successful):

- `badcoin-macos-arm64-core`: `badcoind`, `badcoin-cli`, and `badcoin-tx`.
- `badcoin-macos-arm64-qt`: the core binaries plus `badcoin-qt`.

The smoke job verifies archive and per-binary checksums, executable permissions,
core version/help output, Qt launch/help behavior, and daemon/RPC startup.

Running
-------

The daemon is built at:

    ./src/badcoind

The Qt wallet is built at:

    ./src/qt/badcoin-qt

The default configuration file is:

    ~/Library/Application Support/Badcoin/badcoin.conf

Check the [GitHub Releases page](https://github.com/badcoin-project/badcoin/releases)
for actual downloadable macOS packages. This guide does not claim Intel macOS
qualification, a signed or notarized installer, or full hands-on wallet/GUI acceptance.
