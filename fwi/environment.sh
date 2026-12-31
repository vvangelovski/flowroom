: "${FLOWROOM_PEERS:?Run sh fwi/prepare.sh with FLOWROOM_PEERS set first}"
FLOWROOM_PEERS=$(cd "$FLOWROOM_PEERS" && pwd -P)
export FLOWROOM_PEERS
manifest="$PWD/fwi/INPUTS.sha256"
(cd "$FLOWROOM_PEERS" && sha256sum -c "$manifest" >/dev/null)
export PYTHONPATH="$FLOWROOM_PEERS/fwi-store:$FLOWROOM_PEERS/fwi-ledger"
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
