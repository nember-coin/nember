#!/usr/bin/env bash

TOPDIR=${TOPDIR:-$(git rev-parse --show-toplevel)}
SRCDIR=${SRCDIR:-$TOPDIR/src}
MANDIR=${MANDIR:-$TOPDIR/doc/man}

NEMBERD=${NEMBERD:-$SRCDIR/nemberd}
NEMBERCLI=${NEMBERCLI:-$SRCDIR/nember-cli}
NEMBERTX=${NEMBERTX:-$SRCDIR/nember-tx}
NEMBERQT=${NEMBERQT:-$SRCDIR/qt/nember-qt}

[ ! -x $NEMBERD ] && echo "$NEMBERD not found or not executable." && exit 1

# The autodetected version git tag can screw up manpage output a little bit
NEMBVER=($($NEMBERCLI --version | head -n1 | awk -F'[ -]' '{ print $6, $7 }'))

# Create a footer file with copyright content.
# This gets autodetected fine for nemberd if --version-string is not set,
# but has different outcomes for nember-qt and nember-cli.
echo "[COPYRIGHT]" > footer.h2m
$NEMBERD --version | sed -n '1!p' >> footer.h2m

for cmd in $NEMBERD $NEMBERCLI $NEMBERTX $NEMBERQT; do
  cmdname="${cmd##*/}"
  # nember-tx and nember-qt are optional build targets.
  [ ! -x "$cmd" ] && echo "Skipping $cmdname (not built)." && continue
  help2man -N --version-string=${NEMBVER[0]} --include=footer.h2m -o ${MANDIR}/${cmdname}.1 ${cmd}
  sed -i "s/\\\-${NEMBVER[1]}//g" ${MANDIR}/${cmdname}.1
done

rm -f footer.h2m
