Dependencies
============

For maintained builds, use the pinned package recipes under [depends/packages](../depends/packages) and the platform-specific workflows under [`.github/workflows`](../.github/workflows). The table below is an inherited dependency/version reference, not a verified current platform minimum or vulnerability assessment. Check the recipes and toolchain at the exact source revision, including Berkeley DB 4.8 for wallet compatibility. Legacy versions and links may be obsolete; absence of a listed vulnerability does not establish security.

| Dependency | Historical version | Historical minimum | Shared | [Bundled Qt library](https://doc.qt.io/qt-5/configure-options.html) |
| --- | --- | --- | --- | --- |
| Berkeley DB | [4.8.30](http://www.oracle.com/technetwork/database/database-technologies/berkeleydb/downloads/index.html) | 4.8.x |  |  |
| Boost | [1.64.0](http://www.boost.org/users/download/) | [1.47.0](https://github.com/bitcoin/bitcoin/pull/8920) |  |  |
| ccache | [3.3.4](https://ccache.samba.org/download.html) |  |  |  |
| Clang |  | [3.3+](http://llvm.org/releases/download.html) (C++11 support) |  |  |
| D-Bus | [1.10.18](https://cgit.freedesktop.org/dbus/dbus/tree/NEWS?h=dbus-1.10) |  | Yes |  |
| Expat | [2.2.1](https://libexpat.github.io/) |  | Yes |  |
| fontconfig | [2.12.1](https://www.freedesktop.org/software/fontconfig/release/) |  | Yes |  |
| FreeType | [2.7.1](http://download.savannah.gnu.org/releases/freetype) |  |  |  |
| GCC |  | [4.8+](https://gcc.gnu.org/) |  |  |
| HarfBuzz-NG |  |  |  |  |
| libevent | [2.1.8-stable](https://github.com/libevent/libevent/releases) | 2.0.22 |  |  |
| libjpeg |  |  |  | [Yes](https://github.com/bitcoin/bitcoin/blob/master/depends/packages/qt.mk#L75) |
| libpng |  |  |  | [Yes](https://github.com/bitcoin/bitcoin/blob/master/depends/packages/qt.mk#L74) |
| MiniUPnPc | [2.0.20170509](http://miniupnp.free.fr/files) |  |  |  |
| OpenSSL | [1.0.1k](https://www.openssl.org/source) |  |  |  |
| PCRE |  |  |  | [Yes](https://github.com/bitcoin/bitcoin/blob/master/depends/packages/qt.mk#L76) |
| protobuf | [2.6.1](https://github.com/google/protobuf/releases) |  |  |  |
| Python (tests) |  | [3.4](https://www.python.org/downloads) |  |  |
| qrencode | [3.4.4](https://fukuchi.org/works/qrencode) |  |  |  |
| Qt | [5.7.1](https://download.qt.io/official_releases/qt/) | 4.7+ |  |  |
| XCB |  |  |  | [Yes](https://github.com/bitcoin/bitcoin/blob/master/depends/packages/qt.mk#L94) (Linux only) |
| xkbcommon |  |  |  | [Yes](https://github.com/bitcoin/bitcoin/blob/master/depends/packages/qt.mk#L93) (Linux only) |
| ZeroMQ | [4.2.2](https://github.com/zeromq/libzmq/releases) |  |  |  |
| zlib | [1.2.11](http://zlib.net/) |  |  | No |
