"""Optional test integration only. SQLite owns persistence, peers validate values."""

import sqlite3
from collections.abc import Callable

from ledgerroom import Event, MemoryStore, Store
from storeroom.core import Document

from .model import Intent, need


class Peers:
    def __init__(self, factory: Callable[[], Store] = MemoryStore):
        self.factory = factory

    def validate(self, db: sqlite3.Connection, intent: Intent, kind: str, write: bool) -> None:
        doc = Document(intent.tenant, intent.key)
        log = self.factory()
        rows = list(
            db.execute(
                "select n,receipt,content from pins where tenant=? and k=? order by n",
                (intent.tenant, intent.key),
            )
        )
        if write:
            rows.append(
                (
                    intent.revision,
                    intent.bound,
                    intent.data if kind == "artifact" else intent.bound.encode(),
                )
            )
        for index, (n, text, data) in enumerate(rows, 1):
            need(type(n) is int and type(data) is bytes and type(text) is str)
            item = Intent.parse(text)
            need(
                (item.tenant, item.key, item.revision) == (intent.tenant, intent.key, n)
                and index == n
            )
            if kind == "artifact":
                doc, pin = doc.publish(data, request=item.op, expected=n - 1)
                need(pin == n and doc.read(n) == item.data)
            else:
                # The host writes canonical bytes. Decoding first could discard duplicate keys.
                need(data == text.encode())
                e = Event(item.tenant, item.key, n, item.op, "published", data.decode())
                need(
                    e.body == text
                    and log.append(e) == e
                    and log.read(item.tenant, item.key)[-1] == e
                )
