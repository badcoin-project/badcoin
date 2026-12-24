# Badcoin Core Documentation

Badcoin Core is the reference implementation of the existing Badcoin
multi-algorithm blockchain. Official release downloads and individual release
notes are available on [GitHub Releases](https://github.com/badcoin-project/badcoin/releases).

## Downloads and wallet upgrades

### Choose and verify a download

1. Open the specific release page and read its release notes. A tag ending in
   `-rcN` is a release candidate, intended for testing; a CI artifact or a
   development checkout is not a published release.
2. Choose the core or Qt package/files matching your operating system and CPU
   architecture. Only the assets actually listed on that release are available.
   Do not confuse GitHub-generated source archives with executable packages.
3. Download the matching checksum file and, when supplied, the release manifest.
   Where an archive checksum is provided, check it before extraction. Inspect
   the archive contents and extract into a new directory rather than
   overwriting an existing installation.
4. Check every executable against the matching published SHA-256 values before
   running it. The checksum filename and the filenames *inside* it matter:
   some checksum files cover extracted binaries, not the outer download.

On Linux, run the following from the directory containing the files named in
the matching checksum list:

```bash
sha256sum -c SHA256SUMS.txt
```

On macOS, the corresponding command is:

```bash
shasum -a 256 -c SHA256SUMS.txt
```

On Windows PowerShell, compute each executable's hash, for example:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\badcoin-qt.exe
```

Compare the complete 64-character hash with the entry for that exact file
in the published checksum list. Repeat for each downloaded executable (use
the actual filename for core packages). Likewise, use the actual archive
filename and its matching entry when verifying an outer archive checksum.
Stop if a checksum is missing, mismatched, or names a different file.

Checksums detect discrepancies from the published files; they do not replace
cryptographic signatures or establish publisher identity on their own. Do not
assume code signing or macOS notarization is available. Check the specific
release's signing status; if your operating system warns about the software,
do not disable protections globally or run an unverified file.

### Back up before upgrading

1. Identify the data directory and all wallets used by the existing node.
   Defaults for mainnet are:

   | Operating system | Default data directory |
   | --- | --- |
   | Linux / Unix | `~/.badcoin` |
   | Windows | `%APPDATA%\Badcoin` |
   | macOS | `~/Library/Application Support/Badcoin` |

   A custom `-datadir`, `-walletdir`, or network selection can change these
   locations. Older wallets may be in `wallet.dat` at the data-directory root;
   newer installations may use `wallets/wallet.dat` or additional wallet files.
2. Use the existing compatible wallet's Backup Wallet function or
   `backupwallet` RPC to create a backup for each wallet, if available.
   Save it to a separate secure location. Never send wallet backups, private
   keys, passphrases or RPC credentials to anyone.
3. Shut down Badcoin Core cleanly and wait for the process to stop. Preserve
   a separate offline copy of the actual wallet directory/files and necessary
   configuration (including any custom wallet paths). Keep the pre-upgrade
   backup unchanged, verify that the copies are present and readable, and
   ensure you know the passphrase if the wallet is encrypted. Do not copy
   a live Berkeley DB wallet file as the only backup.
4. Extract the verified new software into a separate application directory.
   For release-candidate testing, use a fresh isolated data directory and a
   fresh test wallet on testnet or regtest; do not expose a valuable wallet.
   For an intended mainnet upgrade, keep the original data directory and
   wallet in place unless the release notes explicitly require a change.
   Do not run two instances against the same data directory.
5. Allow the node to synchronize and validate its data. Confirm the expected
   network, wallet addresses, and transaction history. If a wallet fails to
   load or the expected data is missing, stop and seek assistance before
   making transactions or deleting/reindexing data.

Wallet files use Berkeley DB. Do not assume that every older wallet format or
downgrade is qualified. Do not open a wallet modified by a newer version with an
older executable unless that path is explicitly supported. Retain the
pre-upgrade backups and consult the release notes if a rollback is needed.
See [data files](files.md) for more information.

## Running Badcoin Core

After verifying the downloaded files, use the appropriate executable:

- `badcoin-qt` — graphical wallet and node (Qt package only).
- `badcoind` — headless node; wallet support depends on the build.
- `badcoin-cli` — RPC command-line client.
- `badcoin-tx` — transaction utility.

Windows executables have the `.exe` extension. The first synchronization can
take time as the node downloads and validates the existing blockchain.

## Building

Maintained workflow targets (not a statement of published availability):

- [Linux x64 core / Unix Build Notes](build-unix.md)
- [Windows x64 core and Qt](build-windows.md)
- [macOS arm64 core and Qt](build-osx.md)
- [Dependencies](dependencies.md)

Other inherited [NetBSD](build-netbsd.md) and [OpenBSD](build-openbsd.md) guides
describe historical development paths, not qualified release platforms.

## Development and Release Documentation

- [Developer Notes](developer-notes.md)
- [Release Notes](release-notes.md)
- [Release Process](release-process.md)
- [Unauthenticated REST Interface](REST-interface.md)
- [Shared Libraries](shared-libraries.md)
- [DNS Seed Policy](dnsseed-policy.md)
- [Benchmarking](benchmarking.md)
- [Fuzz Testing](fuzzing.md)
- [Translation Process (inherited reference)](translation_process.md)
- [Translation Strings Policy](translation_strings_policy.md)

Some documents retain upstream names or links where they describe inherited
code and tooling. Verify older procedures against the actual source and
maintained workflows before relying on them.

Additional project information: [badcoin.dev](https://badcoin.dev).
Report ordinary software bugs through the [issue tracker](https://github.com/badcoin-project/badcoin/issues);
for security issues follow the [security policy](../SECURITY.md).

## License

Badcoin Core is distributed under the [MIT software license](../COPYING).
