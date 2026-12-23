# Badcoin Core v1.0.0.0 Release Notes

The v1.0.0.0 release line is the first modernized Core series maintained by the badcoin-project community. These notes describe the release line, not a declaration that a stable build or any particular candidate has been published.

This release line continues the existing Badcoin blockchain. It is not a new chain launch and does not replace the existing chain history or balances.

For individual candidate notes, published assets and stable release status, see:

https://github.com/badcoin-project/badcoin/releases

Please report bugs through the repository’s issue tracker:

https://github.com/badcoin-project/badcoin/issues

## How to Upgrade

Follow the [download verification and wallet upgrade guide](../README.md#downloads-and-wallet-upgrades).
Preserve a verified offline pre-upgrade backup of every wallet and configuration,
stop the old software cleanly, and verify the exact downloaded files. Use an
isolated fresh test wallet for release-candidate testing.

## Compatibility and availability

The v1.0.0.0 line is intended to continue the existing Badcoin blockchain and
wallet data. Wallets use Berkeley DB 4.8 in the maintained wallet-enabled build
path. Compatibility with every older wallet and downgrading after a newer
version has modified wallet data have not been established.

The workflows target Linux x64 core, Windows x64 core and Qt, and macOS arm64
core and Qt. Windows uses build and smoke checks; Linux and macOS also implement
unit and focused functional test checks. Actual qualified platforms and
available packages are determined per release. Previously successful CI on
another commit does not establish qualification of a new candidate. Signing
and stable publication must not be assumed from successful CI.

## Notable Changes

### Core modernization

This release line follows months of modernization of the inherited Badcoin Core codebase.

- Replaced inherited OpenSSL `BIGNUM` / `CBigNum` arithmetic paths with explicit fixed-width internal arithmetic where appropriate.
- Reworked related hashing, proof-of-work, and block-work code to avoid legacy big-number interfaces.
- Removed obsolete Bitcoin/Myriad-era assumptions and corrected Badcoin-specific identity throughout the codebase.
- Modernized build and dependency configuration while preserving Badcoin’s existing chain behavior and compatibility requirements.
- Rebuilt project documentation and development hygiene around the maintained Badcoin Core repository.

These changes were foundational work, completed before release qualification, testing restoration, and artifact workflows.

### Release foundations

- Established Badcoin Core `v1.0.0.0` as the first modernized community-maintained release line.
- Added maintained Linux x64, Windows x64, and macOS arm64 build workflows.
- Implemented artifact build targets for Linux x64 core, Windows x64 core/Qt, and macOS arm64 core/Qt.
- Added per-platform checksum generation and smoke-test validation for maintained v1 artifacts.
- Updated project, build, and release documentation.
- Corrected inherited Bitcoin branding in public-facing Windows metadata.

### Test baseline

- Restored and qualified the inherited unit-test baseline.
- Adapted tests for Badcoin-specific address formats, key formats, rewards, mining behavior, and activation parameters.
- Added deterministic multi-algorithm regtest block generation.
- Added focused functional tests for data-carrier policy and P2P message-size limits.
- Added unit and focused functional checks to the native Linux and macOS artifact workflows; Windows uses cross-build and smoke checks.

### P2P message-size limit

`MAX_PROTOCOL_MESSAGE_LENGTH` has been lowered from **32 MiB** to **8 MiB**.

This closes the long-standing Namecoin-inherited FIXME tracked in issue #1.

A measurement of Badcoin mainnet active-chain headers through height 1,865,375 found that the largest real 2,000-header message was approximately **0.1704 MiB**. The 8 MiB ceiling still accommodates a conservative synthetic batch of 2,000 headers at 4 KiB each while reducing the receive and denial-of-service ceiling by 75 percent.

Bitcoin Core’s 4 MiB value has not been adopted because AuxPoW parent-coinbase size remains unbounded. A lower limit should wait for byte-budget header batching or an appropriate AuxPoW size rule.

### Data-carrier policy

The default `-datacarriersize` and `MAX_OP_RETURN_RELAY` value is now **516 script bytes**.

This permits a single canonical push containing **512 metadata bytes**:

- `OP_RETURN`
- `OP_PUSHDATA2`
- two-byte payload length
- 512-byte payload

This is a transaction relay and mining-policy change. It is not a consensus soft fork or hard fork. Blocks containing larger data-carrier outputs remain valid to older nodes.

Operational notes:

- Older nodes using the previous default may reject these transactions from their mempool and decline to relay them.
- Once an upgraded miner confirms such a transaction, older nodes still accept the containing block.
- Operators can retain the historical limit with `-datacarriersize=83`.
- Operators can disable data carriers with `-datacarrier=0`.
- Only one `OP_RETURN` output per transaction remains standard.
- `OP_RETURN` outputs are unspendable and do not enlarge the spendable UTXO set.

The larger policy limit supports general on-chain metadata payloads without adding application-specific consensus rules to Badcoin Core.

### Candidate-specific changes

The [published RC3 notes](https://github.com/badcoin-project/badcoin/releases/tag/v1.0.0.0-rc3)
record an arm64 subsidy-calculation portability fix and describe the packages
made available for that candidate. Consult each candidate's published notes
for its exact changes. RC4 and stable release availability are determined by
the publication of their own release entries, not this source document.

## Credits

Badcoin Core v1.0.0.0 builds on the original 2018 Badcoin implementation developed by ScriptProdigy and inherited open-source work from its upstream projects.

Thanks to everyone who tested builds, reported defects, operated network infrastructure, mined blocks, and helped preserve and revive the existing Badcoin network.
