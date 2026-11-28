# -*- coding: utf-8 -*-
"""
Tests d'intégration réseau (P3) et de simulation multi-clients (P5).

Vérifie :
  - la sérialisation/désérialisation du protocole JSON ;
  - le respect de l'ordre FIFO par le DelayProxy même avec délais aléatoires ;
  - la convergence réelle via WebSocket pour 2, 3 et 5 clients avec délais ;
  - la journalisation horodatée des opérations.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from network.delay_proxy import DelayConfig, DelayProxy
from network.protocol import (
    decode_message,
    dict_to_op,
    encode_ack,
    encode_init,
    encode_op,
)
from network.simulation import run_network_simulation
from network.ws_client import OTWebSocketClient
from network.ws_server import OTWebSocketServer
from ot.operations import Delete, Insert, NoOp


# ======================================================================
# Tests du protocole JSON
# ======================================================================

class TestProtocol:
    """Tests de sérialisation JSON."""

    def test_roundtrip_insert(self) -> None:
        op = Insert(3, "z", site_id=1)
        raw = encode_op(op, revision=5, client_id="A")
        msg = decode_message(raw)
        assert msg["type"] == "op"
        assert msg["revision"] == 5
        assert msg["client_id"] == "A"
        assert dict_to_op(msg["op"]) == op

    def test_roundtrip_delete(self) -> None:
        op = Delete(2, site_id=0)
        raw = encode_op(op, revision=1, client_id="B")
        msg = decode_message(raw)
        assert dict_to_op(msg["op"]) == op

    def test_roundtrip_noop(self) -> None:
        raw = encode_op(NoOp(), revision=0, client_id="C")
        msg = decode_message(raw)
        assert isinstance(dict_to_op(msg["op"]), NoOp)

    def test_init_and_ack(self) -> None:
        init_msg = json.loads(encode_init("abc", 4, 2, "C"))
        assert init_msg == {
            "type": "init",
            "doc": "abc",
            "revision": 4,
            "site_id": 2,
            "client_id": "C",
        }
        assert json.loads(encode_ack()) == {"type": "ack"}


# ======================================================================
# Tests du DelayProxy (FIFO)
# ======================================================================

class TestDelayProxy:
    """Vérifie que le proxy applique un délai tout en préservant l'ordre FIFO."""

    def test_fifo_order_preserved_with_random_delays(self) -> None:
        async def _run() -> list[int]:
            proxy = DelayProxy(seed=123)
            proxy.set_client_delay("A", 5.0, 40.0)
            received: list[int] = []

            for i in range(15):
                async def _deliver(val: int = i) -> None:
                    received.append(val)
                await proxy.schedule("A", _deliver)

            await proxy.flush()
            await proxy.close()
            return received

        result = asyncio.run(_run())
        assert result == list(range(15))


# ======================================================================
# Tests WebSocket end-to-end & simulation multi-clients
# ======================================================================

class TestWebSocketEndToEnd:
    """Tests d'intégration serveur/client WebSocket."""

    def test_two_clients_concurrent_ws(self) -> None:
        async def _run() -> tuple[str, str, str]:
            server = OTWebSocketServer(initial_doc="abc")
            port = await server.start("127.0.0.1", 0)
            uri = f"ws://127.0.0.1:{port}"
            c1 = OTWebSocketClient(uri, "A")
            c2 = OTWebSocketClient(uri, "B")
            try:
                await c1.connect()
                await c2.connect()
                await asyncio.gather(
                    c1.apply_local_op(Insert(0, "X", c1.site_id)),
                    c2.apply_local_op(Delete(2, c2.site_id)),
                )
                await asyncio.gather(c1.wait_synced(), c2.wait_synced())
                await asyncio.sleep(0.05)
                return server.ot_server.doc, c1.doc, c2.doc
            finally:
                await c1.close()
                await c2.close()
                await server.stop()

        s_doc, d1, d2 = asyncio.run(_run())
        assert s_doc == d1 == d2 == "Xab"

    @pytest.mark.parametrize(
        "num_clients,ops_per_client,seed",
        [
            (2, 15, 1),
            (3, 12, 2),
            (3, 15, 3),
            (5, 8, 4),
        ],
    )
    def test_network_fuzzing_convergence(
        self, num_clients: int, ops_per_client: int, seed: int
    ) -> None:
        """Fuzzing multi-clients sur WebSocket avec délais aléatoires (20-120 ms)."""
        stats = asyncio.run(
            run_network_simulation(
                num_clients=num_clients,
                ops_per_client=ops_per_client,
                min_delay_ms=20.0,
                max_delay_ms=120.0,
                initial_doc="debut",
                seed=seed,
                op_interval_ms=10.0,
            )
        )
        assert stats.converged, "Les clients n'ont pas convergé sur le réseau !"
        assert stats.mean_ack_latency_ms > 0.0
        assert len(stats.logs) >= num_clients * ops_per_client
