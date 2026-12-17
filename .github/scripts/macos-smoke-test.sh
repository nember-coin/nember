#!/usr/bin/env bash
# Smoke test of the macOS release on a real Mac (a GitHub macOS runner).
# Usage: macos-smoke-test.sh <directory with the osx release files>
#
# 1. checksums match
# 2. the DMG mounts and holds Nember-Qt.app and the Applications link
# 3. the app, copied out of the DMG the way a user would, runs:
#    nemberd mines and spends on regtest, Nember-Qt starts and answers RPC
# 4. nemberd finds mainnet peers through seed.nember.org and downloads blocks
#
# macOS ships bash 3.2: no bash 4 features here.
set -euo pipefail

REL=$(cd "$1" && pwd)
WORK=$(mktemp -d)
echo "machine: $(uname -m), macOS $(sw_vers -productVersion)"

step() { echo; echo "=== $*"; }

# Waits until "nember-cli <args>" answers, at most $1 seconds.
wait_rpc() {
  local secs=$1; shift
  local i=0
  until "$CLI" "$@" getblockcount >/dev/null 2>&1; do
    i=$((i + 1))
    if [ "$i" -gt "$secs" ]; then echo "no RPC answer after ${secs}s"; return 1; fi
    sleep 1
  done
}

step "Checksums"
cd "$REL"
for f in *.sha256sum; do shasum -a 256 -c "$f"; done

step "Mount the DMG"
DMG=$(ls "$REL"/*-osx-unsigned.dmg)
hdiutil attach -nobrowse -readonly -mountpoint "$WORK/mnt" "$DMG"
ls -la "$WORK/mnt"
test -d "$WORK/mnt/Nember-Qt.app"
test -L "$WORK/mnt/Applications"
# Install as a user would: drag the app out of the DMG.
cp -R "$WORK/mnt/Nember-Qt.app" "$WORK/"
hdiutil detach "$WORK/mnt"

APP="$WORK/Nember-Qt.app/Contents"
BIN="$APP/MacOS"
CLI="$BIN/nember-cli"

step "Bundle"
plutil -p "$APP/Info.plist" | grep -E 'CFBundle(Executable|Identifier|Name)'
test "$(plutil -extract CFBundleExecutable raw "$APP/Info.plist")" = "Nember-Qt"
test "$(plutil -extract CFBundleIdentifier raw "$APP/Info.plist")" = "org.nember.Nember-Qt"
for b in Nember-Qt nemberd nember-cli; do
  file "$BIN/$b"
  file "$BIN/$b" | grep -q x86_64
done
"$BIN/nemberd" -version | head -1
"$BIN/nemberd" -version | head -1 | grep -q Nember

step "nemberd on regtest: mine, send, mine"
RT="$WORK/regtest-node"
mkdir -p "$RT"
"$BIN/nemberd" -regtest -datadir="$RT" -daemon -listen=0
REG="-regtest -datadir=$RT"
# shellcheck disable=SC2086
wait_rpc 60 $REG
# shellcheck disable=SC2086
"$CLI" $REG generate 101 >/dev/null
# shellcheck disable=SC2086
ADDR=$("$CLI" $REG getnewaddress)
# shellcheck disable=SC2086
TXID=$("$CLI" $REG sendtoaddress "$ADDR" 1.5)
# shellcheck disable=SC2086
"$CLI" $REG generate 1 >/dev/null
# shellcheck disable=SC2086
CONF=$("$CLI" $REG gettransaction "$TXID" | python3 -c 'import json,sys; print(json.load(sys.stdin)["confirmations"])')
# shellcheck disable=SC2086
echo "height $("$CLI" $REG getblockcount), test transaction confirmations: $CONF"
test "$CONF" -ge 1
# shellcheck disable=SC2086
"$CLI" $REG stop

step "Nember-Qt on regtest: the app starts and answers RPC"
QT="$WORK/regtest-qt"
mkdir -p "$QT"
# -bip44=0: a new 12-word wallet opens a modal dialog that waits for a click.
"$BIN/Nember-Qt" -regtest -datadir="$QT" -server -listen=0 -bip44=0 > "$WORK/qt.log" 2>&1 &
QTPID=$!
QREG="-regtest -datadir=$QT"
# shellcheck disable=SC2086
if ! wait_rpc 120 $QREG; then cat "$WORK/qt.log"; tail -40 "$QT/regtest/debug.log" || true; exit 1; fi
# A picture of the main window for people to look at (not checked).
mkdir -p "$REL/../screenshots"
sleep 5
screencapture -x "$REL/../screenshots/nember-qt-$(uname -m).png" || echo "no screenshot"
# shellcheck disable=SC2086
"$CLI" $QREG getnetworkinfo | grep '"subversion"'
# shellcheck disable=SC2086
"$CLI" $QREG getwalletinfo | grep '"walletname"\|"balance"'
# shellcheck disable=SC2086
"$CLI" $QREG stop
i=0
while kill -0 "$QTPID" 2>/dev/null; do
  i=$((i + 1))
  if [ "$i" -gt 60 ]; then echo "Nember-Qt did not exit"; cat "$WORK/qt.log"; exit 1; fi
  sleep 1
done

step "nemberd on mainnet: peers and blocks"
MN="$WORK/mainnet"
mkdir -p "$MN"
"$BIN/nemberd" -datadir="$MN" -daemon -listen=0 -disablewallet
wait_rpc 60 -datadir="$MN"
OK=0
i=0
while [ "$i" -lt 60 ]; do
  PEERS=$("$CLI" -datadir="$MN" getconnectioncount)
  HEIGHT=$("$CLI" -datadir="$MN" getblockcount)
  echo "after $((i * 10))s: peers $PEERS, blocks $HEIGHT"
  if [ "$PEERS" -ge 1 ] && [ "$HEIGHT" -ge 100 ]; then OK=1; break; fi
  i=$((i + 1))
  sleep 10
done
"$CLI" -datadir="$MN" stop
test "$OK" = 1

echo
echo "macOS smoke test passed on $(uname -m)"
