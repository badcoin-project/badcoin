Windows x64 Build Notes
=======================

The maintained Windows x64 build targets are defined by
`.github/workflows/windows-artifacts.yml`. The maintained workflow cross-builds
both core and Qt variants on Ubuntu 22.04 with the x86_64 mingw-w64 POSIX
toolchain, generates SHA-256 checksums, and smoke-tests both variants on Windows runners.

The workflow is the release-validation reference. Other Windows build methods
may work for development, but they are not release-qualified paths unless
separately validated.

Cross-compilation on Ubuntu 22.04 or WSL
----------------------------------------

Install the required host and mingw-w64 tools:

    sudo apt update
    sudo apt install build-essential libtool autotools-dev automake pkg-config \
      bsdmainutils curl ca-certificates git python3 \
      g++-mingw-w64-x86-64 mingw-w64-x86-64-dev

Select the POSIX mingw-w64 compilers:

    sudo update-alternatives --set x86_64-w64-mingw32-g++ /usr/bin/x86_64-w64-mingw32-g++-posix
    sudo update-alternatives --set x86_64-w64-mingw32-gcc /usr/bin/x86_64-w64-mingw32-gcc-posix

When using WSL, keep the source tree in the Linux filesystem rather than under
`/mnt/<drive>/`, because inherited dependency configure scripts can fail on
mounted Windows paths.

Use a clean checkout per variant so that a prior configure or build cannot contaminate the next one. These examples build locally; they do not publish or install a release.

Core build
----------

    make -C depends HOST=x86_64-w64-mingw32 -j2 NO_QT=1
    ./autogen.sh
    CONFIG_SITE="$PWD/depends/x86_64-w64-mingw32/share/config.site" ./configure \
      --prefix=/ \
      --disable-ccache \
      --disable-maintainer-mode \
      --disable-dependency-tracking \
      --disable-tests \
      --disable-bench \
      --without-gui
    make -j2

Qt build
--------

    make -C depends HOST=x86_64-w64-mingw32 -j2
    ./autogen.sh
    CONFIG_SITE="$PWD/depends/x86_64-w64-mingw32/share/config.site" ./configure \
      --prefix=/ \
      --disable-ccache \
      --disable-maintainer-mode \
      --disable-dependency-tracking \
      --disable-tests \
      --disable-bench \
      --with-gui=qt5
    make -j2

Expected Windows x64 binaries are `badcoind.exe`, `badcoin-cli.exe`,
`badcoin-tx.exe`, and, for the Qt variant, `badcoin-qt.exe`.

The core smoke job verifies checksums, version/metadata identity and daemon/RPC startup; the Qt smoke job checks its inventory, checksums and bounded GUI startup/help behavior. Cross-builds disable the native test suite; smoke tests do not establish full wallet/GUI compatibility. Use the workflow at the exact release candidate revision and check published assets separately.

The inherited 32-bit, Cygwin, MSYS2, and native Visual Studio instructions are
not release-qualified and are intentionally not presented as supported build
paths here.
