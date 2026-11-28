# -*- coding: utf-8 -*-
"""
Logique client Jupiter pour l'OT.

Le client maintient trois états :

    SYNCED ──(op locale)──▶ AWAITING_ACK ──(op locale)──▶ AWAITING_WITH_BUFFER
       ▲                        │                               │
       │         (ACK, buffer   │  (ACK, buffer                 │
       │          vide)         │   non vide)                   │
       └────────────────────────┘◀──────────────────────────────┘

Transitions sur réception d'une **opération distante** (quel que soit l'état) :
  1. Transformer l'op distante contre ``pending`` (s'il existe).
  2. Transformer l'op distante contre chaque op du ``buffer`` (dans l'ordre).
  3. Appliquer l'op distante transformée au document local.
  4. Incrémenter la révision.
"""

from __future__ import annotations

from enum import Enum, auto
from typing import Optional

from ot.operations import Operation, apply_op
from ot.transform import transform


class ClientState(Enum):
    """États possibles du client Jupiter."""
    SYNCED = auto()               # Pas d'opération en attente
    AWAITING_ACK = auto()         # Une opération envoyée, ACK attendu
    AWAITING_WITH_BUFFER = auto() # Op envoyée + ops en tampon


class JupiterClient:
    """Client Jupiter pour l'édition collaborative OT.

    Attributs :
        client_id : identifiant unique du client (= site_id des opérations).
        doc       : état local du document.
        revision  : numéro de révision serveur connu par le client.
    """

    def __init__(self, client_id: int, doc: str, revision: int) -> None:
        self.client_id: int = client_id
        self.doc: str = doc
        self.revision: int = revision
        self._pending: Optional[Operation] = None
        self._buffer: list[Operation] = []

    # ── Propriétés ───────────────────────────────────────────────────

    @property
    def state(self) -> ClientState:
        """État courant du client."""
        if self._pending is None:
            return ClientState.SYNCED
        if not self._buffer:
            return ClientState.AWAITING_ACK
        return ClientState.AWAITING_WITH_BUFFER

    @property
    def pending(self) -> Optional[Operation]:
        """Opération en attente d'ACK (lecture seule, pour les tests)."""
        return self._pending

    @property
    def buffer(self) -> list[Operation]:
        """Tampon d'opérations (lecture seule, pour les tests)."""
        return list(self._buffer)

    # ── Actions ──────────────────────────────────────────────────────

    def generate_local(self, op: Operation) -> Optional[tuple[Operation, int]]:
        """L'utilisateur génère une opération locale.

        L'opération est immédiatement appliquée au document local.

        Returns:
            ``(op, revision)`` si l'opération doit être envoyée au serveur
            maintenant (état SYNCED), ``None`` si elle est mise en tampon
            (état AWAITING_*).
        """
        # Appliquer immédiatement au document local
        self.doc = apply_op(self.doc, op)

        if self._pending is None:
            # État SYNCED → envoyer immédiatement
            self._pending = op
            return (op, self.revision)

        # État AWAITING_ACK ou AWAITING_WITH_BUFFER → tamponner
        self._buffer.append(op)
        return None

    def receive_ack(self) -> Optional[tuple[Operation, int]]:
        """Le serveur a acquitté l'opération en attente.

        La révision est incrémentée. Si le tampon n'est pas vide,
        la première opération tamponnée est envoyée.

        Returns:
            ``(op, revision)`` si une opération tamponnée doit être envoyée,
            ``None`` si le client passe en état SYNCED.
        """
        self.revision += 1

        if self._buffer:
            # Envoyer la première opération du tampon
            self._pending = self._buffer.pop(0)
            return (self._pending, self.revision)

        # Tampon vide → état SYNCED
        self._pending = None
        return None

    def receive_remote(self, op: Operation) -> Operation:
        """Reçoit une opération distante du serveur (provenant d'un autre client).

        L'opération est transformée contre ``pending`` puis contre chaque
        opération du tampon avant d'être appliquée localement.

        Returns:
            L'opération transformée effectivement appliquée au document local.
        """
        # 1. Transformer contre l'opération en attente d'ACK
        if self._pending is not None:
            self._pending, op = transform(self._pending, op)

        # 2. Transformer contre chaque opération du tampon (dans l'ordre)
        new_buffer: list[Operation] = []
        for buf_op in self._buffer:
            buf_op, op = transform(buf_op, op)
            new_buffer.append(buf_op)
        self._buffer = new_buffer

        # 3. Appliquer l'opération transformée au document local
        self.doc = apply_op(self.doc, op)
        self.revision += 1

        return op
