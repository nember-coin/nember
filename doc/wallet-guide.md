# Nember wallet guide

This guide shows how to use the Nember wallet (`nember-qt`): how to keep it
safe, how to receive NEMB and how to send NEMB to another wallet. Every step
and every picture comes from a real test of the wallet. The pictures were
taken on the Nember testnet, so some show a **TESTNET** badge and addresses
that start with **T**. On the main network addresses start with **N**.

> **Experimental software.** Nember is a hobby and learning project, and NEMB
> may never have any value. Never keep more in the wallet than you could
> afford to lose, and keep your recovery words offline.

## Contents

1. [Start the wallet](#1-start-the-wallet)
2. [Protect your wallet first](#2-protect-your-wallet-first)
3. [Receive NEMB](#3-receive-nemb)
4. [Send NEMB to another wallet](#4-send-nemb-to-another-wallet)
5. [Follow your transactions](#5-follow-your-transactions)
6. [Fees](#6-fees)
7. [Light or dark look](#7-light-or-dark-look)
8. [Common questions](#8-common-questions)

## 1. Start the wallet

- **Windows:** unpack the `.zip` and run `bin\nember-qt.exe`, or use the
  installer.
- **Linux:** unpack the `.tar.gz` and run `bin/nember-qt`.

The wallet finds other nodes by itself through the seed `seed.nember.org`.
Its data folder is `%APPDATA%\Nember` on Windows and `~/.nember` on Linux.

Developers can start the test network with `-testnet`, or with `testnet=1` in
`nember.conf`. The wallet then shows a **TESTNET** badge next to the page
title.

The wallet first downloads the block chain. The orange bar at the bottom shows
how far it is. The **Network** card on the Overview page shows the network,
the newest block, how long ago it was found and how many other nodes you are
connected to.

The dot on the Network card is amber and says **Up to date** when the newest
block is less than 90 minutes old. Otherwise it is grey and says **Behind**.
If nobody has found a block for a while, it can say **Behind** even though
your wallet has every block.

## 2. Protect your wallet first

Do this before you receive any coins. All three are in the **Wallet** menu.

| Menu item | What it does | Why |
| --- | --- | --- |
| **Encrypt Wallet...** | Protects the wallet with a passphrase. The wallet asks for it every time you send. | Someone who copies your wallet file still cannot spend your coins. |
| **Backup Wallet...** | Saves a copy of your wallet file. | If your computer breaks, the copy brings your coins back. Make a new backup after you encrypt. |
| **Get my words...** | Shows the 12 recovery words of your wallet. | The words can rebuild the whole wallet. Write them on paper and keep them offline. |

If the wallet is encrypted, **Get my words...** first asks for the
passphrase. The window with the words closes by itself after 5 minutes.

Never give your wallet file, your passphrase or your recovery words to anyone.
Nobody from the Nember project will ever ask for them. If you forget the
passphrase, nobody can open the wallet for you.

## 3. Receive NEMB

1. Open the **Receive** page.
2. Write a **Label** so you remember who pays you, for example
   `From my mining node`. The label stays only in your own wallet. **Amount**
   and **Message** are optional.
3. Press **Request payment**.

![Receive page with a label filled in](images/wallet-guide/01-receive-form.png)

The wallet makes a new address and shows it with a QR code. Nember addresses
start with **N** (testnet addresses, as in the pictures, with **T**).

- **Copy Address** copies only the address. Give it to the person who pays you.
- **Copy URI** copies a `nember:` payment link that can also carry the amount
  and the message.
- **Save Image...** saves the QR code.

![Payment request with the address and QR code](images/wallet-guide/02-receive-address.png)

You can use a new address for every payment. Old addresses keep working: find
them under **File → Receiving addresses...**.

As soon as the payment reaches your wallet it appears under **Pending**.
It is not spendable yet, because no block has confirmed it.

![Overview with a pending incoming payment](images/wallet-guide/03-incoming-pending.png)

When the next block includes the payment (about one minute on Nember), the
amount moves to **Available** and you can spend it.

![Overview with the confirmed balance](images/wallet-guide/05-balance-confirmed.png)

## 4. Send NEMB to another wallet

1. Ask the other person for their receiving address (see
   [Receive NEMB](#3-receive-nemb)).
2. Open the **Send** page.
3. Paste the address into **Send To**. The small buttons next to it open your
   address book, paste from the clipboard, and clear the field.
4. Optional: write a **Label**. The address is then saved in your address book
   under that name.
5. Write the **Amount**. Leave **Subtract fee from amount** off if the other
   person should receive the full amount.
6. Press **Send**.

If the address is wrong or incomplete, the **Send To** field turns red and
nothing is sent. The same happens when the amount is empty.

![Send page with address, label and amount](images/wallet-guide/06-send-form.png)

The wallet shows a summary: the amount, the receiver, the fee and the total.
**Check the address and the amount here.** A payment cannot be cancelled or
taken back once it is sent. Press **Yes** to send, or **Cancel** to go back.

![Confirmation before sending](images/wallet-guide/07-send-confirm.png)

If your wallet is encrypted, it asks for your passphrase now.

To pay several people in one transaction, press **Add Recipient** before
**Send**. **Clear All** empties the form.

## 5. Follow your transactions

The **Transactions** page lists every payment. Sent amounts are red and
include the fee; received amounts are shown in the normal colour.

![Transactions page with one sent and one received payment](images/wallet-guide/08-transactions.png)

The icon on the left shows how many blocks have confirmed the payment:

- **clock:** not confirmed yet;
- **circle filling up:** 1 to 5 confirmations;
- **check mark:** 6 or more confirmations. The payment is final for normal use.

Hold the mouse over a row to see the exact number, or double-click it for all
the details, including the transaction ID.

Coins you **mine** yourself become spendable only after **100 blocks**
(about 100 minutes). Until then they are shown as immature.

## 6. Fees

Every payment pays a small fee to the miner who puts it in a block. The fee
depends on the size of the transaction in kilobytes, not on the amount. In the
test above, sending 10 NEMB cost 0.0023165 NEMB.

The wallet suggests a fee by itself. Press **Choose...** next to
**Transaction Fee** to see or change it. Nember has no hidden fees: the fee
goes to the miner and nobody else.

On a young or quiet network the wallet may show *"Warning: Fee estimation is
currently not possible."* It then uses a safe default fee. You do not need to
do anything.

## 7. Light or dark look

The wallet starts in the dark look. If you prefer the light look, open
**Wallet → Options...**, go to the **Display** tab and untick
**Enable Dark Mode**, then press **OK**. The change takes effect after you
close and open the wallet again.

![Overview in the dark look](images/wallet-guide/09-dark-mode.png)

## 8. Common questions

**My balance is "Pending".** Wait for the next block (about a minute). If no
one is mining, no blocks come and payments stay pending.

**I sent to the wrong address.** A payment cannot be reversed. Only the owner
of that address can send the coins back. Always check the address in the
confirmation window.

**The Send button gives an error.** Check that the address is complete and
starts with **N** (T on the testnet), and
that the amount plus the fee is not more than your **Available** balance.

**Where is my wallet file?** In the data folder (`%APPDATA%\Nember` on
Windows, `~/.nember` on Linux). Testnet wallets are in the `testnet1`
sub-folder. Use
**Wallet → Backup Wallet...** instead of copying it by hand while the wallet
is running.
