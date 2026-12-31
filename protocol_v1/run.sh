set -eu
. ./fwi/environment.sh
export PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
python -I -S -B protocol_v1/verify.py protocol_v1/export.json
python -B -S -m unittest protocol_v1.test_projection
python -B -S - <<'PY'
from pathlib import Path
import os,ledgerroom,storeroom.core
root=Path(os.environ["FLOWROOM_PEERS"])
assert Path(ledgerroom.__file__).resolve()==root / Path('fwi-ledger/ledgerroom/__init__.py')
assert Path(storeroom.core.__file__).resolve()==root / Path('fwi-store/storeroom/core/__init__.py')
PY
timeout 20 python -B -S -m unittest -v protocol_v1.integration_tests
timeout 28 python -B -S -m unittest -v protocol_v1.process_tests
timeout 20 python -B -S - <<'PY'
from pathlib import Path
from protocol_v1.export import generate
from protocol_v1.verify import check
from hashlib import sha256
data=generate()
check(data)
assert data == Path("protocol_v1/export.json").read_bytes()
print(len(data),sha256(data).hexdigest())
PY
