Security policy
===============

Reporting a problem
-------------------

If you find a bug that could put coins, wallets or nodes at risk, please
report it **privately**, not in a public issue, so it can be fixed before it
is used:

- on GitHub, open this repository's **Security** tab and choose
  **Report a vulnerability** (private vulnerability reporting);
- without a GitHub account, write to `contact@nember.org`. Please say only
  what the problem is about and leave the details for the reply.

Please include what you found, how to reproduce it, and which version you
used. A maintainer will answer as soon as they can. Once a fix is released,
the problem and the fix are described in public, and the reporter is credited
if they wish.

Severity and disclosure
-----------------------

Each problem gets one of these classes (adapted from Bitcoin Core):

- **Critical:** inflation, theft, a consensus split, or remote code execution.
- **High:** a remote crash or denial of service with default settings.
- **Medium:** needs non-default settings, or only degrades service.
- **Low:** hard to exploit, or minor impact.

Details of a problem stay private until a fixed release is out and the
project's own nodes run it. They are then published:

- **Low and Medium:** 14 days after the fixed release.
- **High and Critical:** at least 14 days after the fixed release, and only
  once most of the network runs it.

The release notes say that a release contains security fixes, so everyone
knows to update, even before the details are public.

Nember is a small volunteer project. There is no paid bug bounty at the
moment; if that changes, it will be announced here.

Supported versions
------------------

Only the latest release is supported. Security fixes are released as a new
version.

If something goes wrong
-----------------------

If a serious bug is found or the network is attacked (for example a chain
split or a deep reorganisation), this is what happens:

- A fixed release is published on GitHub as soon as it is built and tested,
  with the reason in its release notes.
- The same notice is posted on https://nember.org and in the Discord
  announcements channel. Only these places and this repository speak for the
  project; ignore files or links sent to you in private messages.
- Fixes to the network rules are announced in advance whenever the situation
  allows, as described in `doc/ALGORITHM-POLICY.md`.

Pools and exchanges should run the latest release, wait for at least 60
confirmations before crediting deposits, and pause payouts and withdrawals
during an announced incident until the notice says it is over.

Verifying releases
------------------

Every release file comes with a SHA256 checksum. Compare the checksum of your
download with the published one before running it.

Since Nember Core 4.8.6 the checksum list `SHA256SUMS` of every release in this
repository is signed with the Nember release key. The signature is the
`SHA256SUMS.asc` file next to it. A matching checksum shows that your file is
the one the project published.

    Key:         Nember Releases <contact@nember.org> (ed25519)
    Fingerprint: AA67 DC55 D447 A017 DAD4  B7F8 23C2 0160 0D6C 94C0
    Valid until: 2029-12-15 (then extended, same fingerprint)

The public key is in this repository at `contrib/verify/nember-releases.asc`
and on https://nember.org/nember-releases.asc. The same fingerprint is
published on https://nember.org/docs/security/ and in the Bitcointalk
announcement thread. If they do not agree, do not trust the key.

    gpg --import contrib/verify/nember-releases.asc
    gpg --fingerprint contact@nember.org
    gpg --verify SHA256SUMS.asc SHA256SUMS
    sha256sum -c --ignore-missing SHA256SUMS

`gpg --verify` must report `Good signature from "Nember Releases
<contact@nember.org>"`. A warning that the key is not certified with a
trusted signature is normal. Signed releases start with Nember Core 4.8.6.

Never share your wallet file, passphrase, recovery words or private keys with
anyone. Nobody from the Nember project will ever ask for them.
