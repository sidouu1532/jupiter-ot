# -*- coding: utf-8 -*-
"""
Sérialisation et désérialisation JSON du protocole Jupiter.

Messages supportés :
  - init : {"type": "init", "doc": "...", "revision": n, "site_id": 0, "client_id": "A"}
  - op   : {"type": "op", "op": {...}, "revision": n, "client_id": "A"}
  - ack  : {"type": "ack"}
"""

from __future__ import annotations

import json
from typing import Any

from ot.operations import Delete, Insert, NoOp, Operation


def op_to_dict(op: Operation) -> dict[str, Any]:
    """Convertit une opération OT en dictionnaire sérialisable en JSON."""
    if isinstance(op, Insert):
        return {
            "type": "insert",
            "pos": op.pos,
            "char": op.char,
            "site_id": op.site_id,
        }
    if isinstance(op, Delete):
        return {
            "type": "delete",
            "pos": op.pos,
            "site_id": op.site_id,
        }
    if isinstance(op, NoOp):
        return {"type": "noop"}
    raise TypeError(f"Type d'opération inconnu : {type(op)}")


def dict_to_op(data: dict[str, Any]) -> Operation:
    """Reconstruit une opération OT depuis un dictionnaire JSON."""
    op_type = data.get("type")
    if op_type == "insert":
        return Insert(
            pos=int(data["pos"]),
            char=str(data["char"]),
            site_id=int(data["site_id"]),
        )
    if op_type == "delete":
        return Delete(
            pos=int(data["pos"]),
            site_id=int(data["site_id"]),
        )
    if op_type == "noop":
        return NoOp()
    raise ValueError(f"Type d'opération JSON inconnu : {op_type!r}")


def encode_init(
    doc: str, revision: int, site_id: int, client_id: str
) -> str:
    """Encode le message d'initialisation envoyé au client à la connexion."""
    return json.dumps({
        "type": "init",
        "doc": doc,
        "revision": revision,
        "site_id": site_id,
        "client_id": client_id,
    })


def encode_op(op: Operation, revision: int, client_id: str) -> str:
    """Encode une opération OT dans l'enveloppe du protocole JSON."""
    return json.dumps({
        "type": "op",
        "op": op_to_dict(op),
        "revision": revision,
        "client_id": client_id,
    })


def encode_ack() -> str:
    """Encode un message d'acquittement."""
    return json.dumps({"type": "ack"})


def decode_message(raw: str) -> dict[str, Any]:
    """Décode un message JSON brut et valide la présence du champ ``type``."""
    data = json.loads(raw)
    if not isinstance(data, dict) or "type" not in data:
        raise ValueError(f"Message JSON invalide : {raw!r}")
    return data
