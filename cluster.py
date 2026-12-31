"""Only creates disposable local databases. No remote connection settings accepted."""

import os
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

root = Path(__file__).resolve().parent
bin_dir = Path(find_spec("pgserver").origin).parent / "pginstall" / "bin"
with tempfile.TemporaryDirectory(prefix="flow30-", dir="/tmp") as base:
    data = Path(base) / "pg"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    import secrets
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    password = secrets.token_hex(24)
    pwfile = Path(base) / "pass"
    pwfile.write_text(password + "\n")
    env.update(
        ROOMS_PORT=str(port),
        ROOMS_PASS=password,
        DJANGO_SETTINGS_MODULE="desk_settings",
    )

    def call(*args):
        subprocess.run(args, cwd=root, env=env, check=True)

    call(
        bin_dir / "initdb",
        "-D",
        data,
        "-U",
        "lab",
        "--auth-local=trust",
        "--auth-host=scram-sha-256",
        "--pwfile",
        pwfile,
        "-E",
        "UTF8",
        "--no-locale",
    )
    ctl = [bin_dir / "pg_ctl", "-D", data, "-w"]
    try:
        call(
            *ctl,
            "-l",
            Path(base) / "log",
            "-o",
            f"-c listen_addresses=127.0.0.1 -p {port} -c unix_socket_directories='' -c shared_buffers=32MB -c max_connections={12 if sys.argv[1] == 'resilience' else 100}",
            "start",
        )
    except Exception:
        print((Path(base) / "log").read_text())
        raise
    try:
        env.update(
            PGHOST="127.0.0.1",
            PGPORT=str(port),
            PGUSER="lab",
            PGPASSWORD=password,
            PGDATABASE="postgres",
        )
        mode = sys.argv[1]
        assert mode in (
            "resilience",
            "soak",
            "compat_lab",
            "faults",
            "paired",
            "race",
            "pg_boundaries",
            "comparison",
            "replication",
        )
        env["FLOW_LAB"] = base
        env["FLOW_BIN"] = str(bin_dir)
        if mode == "comparison":
            call(sys.executable, "-m", "comparison", "--cluster")
        else:
            call(sys.executable, mode + ".py", *sys.argv[2:])
    finally:
        if (data / "postmaster.pid").exists():
            call(*ctl, "-m", "fast", "stop")
