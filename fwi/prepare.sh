#!/bin/sh
# Run once from Flowroom. Only fetch source files from fixed public revisions.
set -eu
: "${FLOWROOM_PEERS:?Set FLOWROOM_PEERS to an empty temporary directory}"
case "$FLOWROOM_PEERS" in /*) ;; *) exit 2;; esac
fetch_peer() {
  target="$FLOWROOM_PEERS/$1"
  mkdir "$target"
  git -C "$target" init -q
  git -C "$target" fetch --quiet --depth=1 "https://github.com/vvangelovski/$2.git" "$3"
  test "$(git -C "$target" rev-parse FETCH_HEAD)" = "$3"
  while read -r digest file; do
    case "$file" in "$1"/*) git -C "$target" restore --source=FETCH_HEAD --worktree -- "${file#*/}";; esac
  done < fwi/INPUTS.sha256
}
fetch_peer fwi-store storeroom 9c536ad9dddb100650270ef68ebbba7e7d69cee6
fetch_peer fwi-ledger ledgerroom 2241cb1a1995d33ea606086cd1c9631f1d8bba0f
. ./fwi/environment.sh
