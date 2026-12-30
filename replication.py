"""Only for cluster.py. Physical streaming replica on a second local port."""

import json
import os
import socket
import subprocess
import time
from pathlib import Path

import psycopg

from flowroom import PostgresStore
from flowroom.samples import example

root = Path(os.environ["FLOW_LAB"])
bin_dir = Path(os.environ["FLOW_BIN"])
standby = root / "standby"
assert (
    __debug__
    and os.environ["PGHOST"] == "127.0.0.1"
    and (root / "pg" / "postmaster.pid").exists()
)


def call(tool, *args):
    subprocess.run([bin_dir / tool, *args], check=True, timeout=60)


with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
with PostgresStore("", install=True) as db:
    db.start("existing", example(), high=False)
call("pg_basebackup", "-D", standby, "-R", "-X", "stream", "-c", "fast", "-w")
opts = ["-D", standby, "-w"]
try:
    call(
        "pg_ctl",
        *opts,
        "-l",
        root / "standby.log",
        "-o",
        f"-c listen_addresses=127.0.0.1 -p {port} -c unix_socket_directories='' -c shared_buffers=32MB",
        "start",
    )
    vote = {
        "path": "routine",
        "actor": "A",
        "seat": "safety",
        "now": 1,
        "key": "first",
        "expected": 1,
    }
    with PostgresStore("") as sender, PostgresStore("") as admin:
        assert admin.connection.execute("SHOW data_directory").fetchone()[0] == str(root / "pg")
        pid = sender.connection.info.backend_pid
        try:
            with sender.connection.transaction():
                sender.send("existing", "vote", **vote)
                admin.connection.execute("SELECT pg_terminate_backend(%s)", (pid,))
                sender.connection.execute("SELECT 1")
        except psycopg.OperationalError:
            pass
        else:
            raise AssertionError("Connection survived backend termination")
        assert admin.get("existing").revision == 1
        with PostgresStore("") as cut:
            try:
                with cut.connection.transaction():
                    cut.send("existing", "vote", **vote)
                    import os as _os

                    with socket.socket(fileno=_os.dup(cut.connection.fileno())) as transport:
                        transport.shutdown(socket.SHUT_RDWR)
                    cut.connection.execute("SELECT 1")
            except psycopg.OperationalError:
                pass
            else:
                raise AssertionError("TCP connection survived shutdown")
        assert admin.get("existing").revision == 1
        receipt = admin.send("existing", "vote", **vote)
        admin.start("new", example("procurement"), high=True)
        point = admin.connection.execute("SELECT pg_current_wal_flush_lsn()").fetchone()[0]
    dsn = f"port={port}"
    with psycopg.connect(dsn, autocommit=True) as replica:
        deadline = time.monotonic() + 30
        while not replica.execute(
            "SELECT pg_is_in_recovery() AND pg_last_wal_replay_lsn()>=%s::pg_lsn", (point,)
        ).fetchone()[0]:
            assert time.monotonic() < deadline, "Replica did not catch up"
            time.sleep(0.1)
    start = time.monotonic()
    call("pg_ctl", "-D", root / "pg", "-w", "-m", "immediate", "stop")
    call("pg_ctl", *opts, "promote")
    with PostgresStore(dsn) as promoted:
        assert (
            promoted.replay("existing") == receipt == promoted.send("existing", "vote", **vote)
        )
        assert promoted.replay("new").revision == 1
        promoted.start("post", example(), high=True)
        elapsed = time.monotonic() - start
        Path("replication.json").write_text(
            json.dumps(
                {
                    "tcp_disconnect_rollback": True,
                    "caught_up": True,
                    "replay": True,
                    "lost_connection_rollback": True,
                    "promotion_and_write_seconds": elapsed,
                },
                indent=2,
            )
        )
finally:
    if (standby / "postmaster.pid").exists():
        call("pg_ctl", *opts, "-m", "fast", "stop")
