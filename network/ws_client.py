# -*- coding: utf-8 -*-
"""
Client WebSocket headless Jupiter pour les tests et simulations.

Enregistre un journal horodaté (``OpLogEntry``) pour chaque opération :
  - t_generated : génération locale
  - t_sent      : envoi effectif sur la socket
  - t_received  : réception du message (ACK ou op distante)
  - t_applied   : application locale (pour les opérations distantes)
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Optional

import websockets
from websockets.asyncio.client import ClientConnection, connect

from network.delay_proxy import DelayConfig
from network.protocol import decode_message, dict_to_op, encode_op
from ot.client import ClientState, JupiterClient
from ot.operations import Operation


@dataclass
class OpLogEntry:
    """Journal horodaté d'une opération côté client."""
    client_id: str
    direction: str          # "local" | "remote"
    op_repr: str
    t_generated: float
    t_sent: Optional[float] = None
    t_acked: Optional[float] = None
    t_received: Optional[float] = None
    t_applied: Optional[float] = None

    @property
    def ack_latency_ms(self) -> Optional[float]:
        """Latence aller-retour jusqu'à l'ACK (en ms)."""
        if self.t_sent is not None and self.t_acked is not None:
            return (self.t_acked - self.t_sent) * 1000.0
        return None


class OTWebSocketClient:
    """Client WebSocket headless encapsulant ``JupiterClient``."""

    def __init__(
        self,
        uri: str,
        client_id: str,
        send_delay: Optional[DelayConfig] = None,
        seed: Optional[int] = None,
    ) -> None:
        self.uri = uri
        self.client_id = client_id
        self.send_delay = send_delay or DelayConfig(0.0, 0.0)
        self._rng = random.Random(seed)
        self.ot_client: Optional[JupiterClient] = None
        self._ws: Optional[ClientConnection] = None
        self._recv_task: Optional[asyncio.Task[None]] = None
        self._ready = asyncio.Event()
        self._synced_event = asyncio.Event()
        self._send_lock = asyncio.Lock()
        self.logs: list[OpLogEntry] = []
        self._pending_log: Optional[OpLogEntry] = None
        self._buffer_logs: list[OpLogEntry] = []

    @property
    def doc(self) -> str:
        """Document local courant."""
        return self.ot_client.doc if self.ot_client else ""

    @property
    def site_id(self) -> int:
        """Identifiant numérique de site attribué par le serveur."""
        if self.ot_client is None:
            raise RuntimeError("Client non initialisé")
        return self.ot_client.client_id

    @property
    def is_synced(self) -> bool:
        """True si le client n'a aucune opération en attente."""
        return (
            self.ot_client is not None
            and self.ot_client.state == ClientState.SYNCED
        )

    async def connect(self) -> None:
        """Ouvre la connexion WebSocket et attend le message ``init``."""
        sep = "&" if "?" in self.uri else "?"
        url = f"{self.uri}{sep}client_id={self.client_id}"
        self._ws = await connect(url)
        self._recv_task = asyncio.create_task(self._receive_loop())
        await self._ready.wait()

    async def _send_with_delay(self, op: Operation, revision: int, entry: OpLogEntry) -> None:
        """Simule le délai d'envoi montant (client -> serveur) en FIFO."""
        async with self._send_lock:
            delay_s = self.send_delay.sample_seconds(self._rng)
            if delay_s > 0:
                await asyncio.sleep(delay_s)
            if self._ws is None:
                return
            entry.t_sent = time.perf_counter()
            payload = encode_op(op, revision, self.client_id)
            await self._ws.send(payload)

    async def apply_local_op(self, op: Operation) -> None:
        """Génère une opération locale, l'applique et l'envoie si SYNCED."""
        if self.ot_client is None:
            raise RuntimeError("Client non connecté")

        now = time.perf_counter()
        entry = OpLogEntry(
            client_id=self.client_id,
            direction="local",
            op_repr=repr(op),
            t_generated=now,
        )
        self.logs.append(entry)

        result = self.ot_client.generate_local(op)
        self._synced_event.clear()

        if result is not None:
            op_to_send, rev = result
            self._pending_log = entry
            await self._send_with_delay(op_to_send, rev, entry)
        else:
            self._buffer_logs.append(entry)

    async def _receive_loop(self) -> None:
        """Boucle de réception des messages du serveur."""
        assert self._ws is not None
        try:
            async for raw in self._ws:
                if not isinstance(raw, str):
                    continue
                t_recv = time.perf_counter()
                msg = decode_message(raw)
                mtype = msg["type"]

                if mtype == "init":
                    self.ot_client = JupiterClient(
                        client_id=int(msg["site_id"]),
                        doc=str(msg["doc"]),
                        revision=int(msg["revision"]),
                    )
                    self._synced_event.set()
                    self._ready.set()

                elif mtype == "ack" and self.ot_client is not None:
                    if self._pending_log is not None:
                        self._pending_log.t_acked = t_recv
                    result = self.ot_client.receive_ack()
                    if result is not None:
                        next_op, next_rev = result
                        next_entry = self._buffer_logs.pop(0)
                        self._pending_log = next_entry
                        asyncio.create_task(
                            self._send_with_delay(next_op, next_rev, next_entry)
                        )
                    else:
                        self._pending_log = None
                        self._synced_event.set()

                elif mtype == "op" and self.ot_client is not None:
                    remote_op = dict_to_op(msg["op"])
                    transformed = self.ot_client.receive_remote(remote_op)
                    t_applied = time.perf_counter()
                    self.logs.append(
                        OpLogEntry(
                            client_id=self.client_id,
                            direction="remote",
                            op_repr=repr(transformed),
                            t_generated=t_recv,
                            t_received=t_recv,
                            t_applied=t_applied,
                        )
                    )
        except websockets.ConnectionClosed:
            pass

    async def wait_synced(self, timeout: float = 10.0) -> None:
        """Attend que toutes les opérations locales soient acquittées."""
        await asyncio.wait_for(self._synced_event.wait(), timeout=timeout)

    async def close(self) -> None:
        """Ferme la connexion WebSocket."""
        if self._ws is not None:
            await self._ws.close()
        if self._recv_task is not None:
            self._recv_task.cancel()
            await asyncio.gather(self._recv_task, return_exceptions=True)
