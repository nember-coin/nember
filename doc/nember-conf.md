# `nember.conf` configuration file

`nemberd`, `nember-qt` and `nember-cli` read their settings from `nember.conf`.
Every command-line option (except `-?`, `-help`, `-version` and `-conf`) can
also be written in this file. `nemberd -help` lists all options.

The file is not created automatically. Create it with any text editor. Keep it
readable only by your own user (`chmod 600 nember.conf`), because it can hold
the RPC password.

## Where the file is

The file lives in the data folder. Testnet and regtest keep their block chain
in a subfolder, but they read `nember.conf` from the main data folder too.

| Operating system | Data folder | Configuration file |
| --- | --- | --- |
| Windows | `%APPDATA%\Nember\` | `C:\Users\username\AppData\Roaming\Nember\nember.conf` |
| Linux | `$HOME/.nember/` | `/home/username/.nember/nember.conf` |
| macOS | `$HOME/Library/Application Support/Nember/` | `/Users/username/Library/Application Support/Nember/nember.conf` |
| Docker image | `/data/` | `/data/nember.conf` |

| Network | Block chain subfolder | P2P port | RPC port |
| --- | --- | --- | --- |
| Mainnet | (the data folder itself) | 6362 | 6361 |
| Testnet | `testnet1/` | 16362 | 16361 |
| Regtest | `regtest/` | 26362 | 26361 |

`-datadir=<folder>` uses another data folder, and `-conf=<file>` another
configuration file.

## Format

- One `option=value` per line, without the leading `-` used on the command
  line: `server=1`, not `-server=1`.
- A value is always needed: `testnet=1`, not just `testnet`.
- `no` in front of an option turns it off: `nolisten=1` is the same as
  `listen=0`.
- A line starting with `#` is a comment. Blank lines are ignored.
- Options that can be given more than once, such as `addnode` or
  `rpcallowip`, are written once per line.
- Options on the command line win over the same option in the file.

### What this version does not support

Nember Core is based on Ravencoin Core 4.8.0, whose configuration reader is
older than the one in current Bitcoin Core. Checked with Nember Core 4.8.9:

- **No network sections.** Lines such as `[regtest]` or `regtest.rpcport=3000`
  are ignored without a warning. To use different settings per network, give
  each network its own data folder or its own file with `-conf=<file>`.
- **No `includeconf`.** The option is ignored without a warning; put all
  settings in one file.

## Examples

A home node that only takes part in the network needs no file at all. The RPC
port then accepts commands only from the same computer, using the `.cookie`
file in the data folder, so no password has to be written down.

A node for a service, pool or exchange, with a fixed RPC user:

```ini
server=1
# RPC only on this computer; never open the RPC port to the internet
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcuser=CHOOSE_A_USER
rpcpassword=CHOOSE_A_LONG_PASSWORD
# optional: run your own script on every new block and wallet transaction
# %s is replaced by the block hash or the transaction id
blocknotify=/path/to/script block %s
walletnotify=/path/to/script wallet %s
```

A private test network on your own machine:

```ini
regtest=1
server=1
```

More: [exchange-integration.md](exchange-integration.md) for services that
hold NEMB, and <https://nember.org/docs/node/> for running a node.
