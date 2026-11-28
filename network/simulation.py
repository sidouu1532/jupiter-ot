# -*- coding: utf-8 -*-
"""
Script de simulation et de fuzzing multi-clients avec délais aléatoires (P5).

Lance un serveur WebSocket avec ``DelayProxy``, connecte N clients headless
``OTWebSocketClient``, leur fait générer des opérations concurrentes avec
latence simulée (50 à 500 ms par défaut), vérifie la convergence et affiche
les statistiques issues du journal horodaté.

Exemple :
    python -m network.simulation --clients 3 --ops 20 --min-delay 50 --max-delay 500
"""

from __future__ import annotations

import argparse
import asyncio
import random
import statistics
import string
from dataclasses import dataclass

from network.delay_proxy import DelayConfig, DelayProxy
from network.ws_client import OpLogEntry, OTWebSocketClient
from network.ws_server import OTWebSocketServer
from ot.operations import Delete, Insert, Operation


@dataclass
class SimulationStats:
    """Statistiques agrégées d'une exécution réseau."""
    num_clients: int
    ops_per_client: int
    converged: bool
    final_doc: str
    mean_ack_latency_ms: float
    p95_ack_latency_ms: float
    logs: list[OpLogEntry]


def _random_op(rng: random.Random, doc: str, site_id: int) -> Operation:
    """Génère une opération aléatoire valide pour *doc*."""
    if not doc:
        return Insert(0, rng.choice(string.ascii_lowercase), site_id)
    if rng.choice(("insert", "delete")) == "insert":
        pos = rng.randint(0, len(doc))
        return Insert(pos, rng.choice(string.ascii_lowercase), site_id)
    return Delete(rng.randint(0, len(doc) - 1), site_id)


async def run_network_simulation(
    num_clients: int = 3,
    ops_per_client: int = 15,
    min_delay_ms: float = 50.0,
    max_delay_ms: float = 500.0,
    initial_doc: str = "",
    seed: int = 42,
    op_interval_ms: float = 25.0,
) -> SimulationStats:
    """Exécute une simulation complète sur WebSocket avec délais aléatoires."""
    proxy = DelayProxy(
        default_config=DelayConfig(min_delay_ms, max_delay_ms),
        seed=seed,
    )
    server = OTWebSocketServer(initial_doc=initial_doc, delay_proxy=proxy)
    port = await server.start("127.0.0.1", 0)
    uri = f"ws://127.0.0.1:{port}"

    clients: list[OTWebSocketClient] = []
    for i in range(num_clients):
        client = OTWebSocketClient(
            uri=uri,
            client_id=f"C{i}",
            send_delay=DelayConfig(min_delay_ms / 2.0, max_delay_ms / 2.0),
            seed=seed + i + 1,
        )
        await client.connect()
        clients.append(client)

    async def _drive_client(idx: int, client: OTWebSocketClient) -> None:
        rng = random.Random(seed * 100 + idx)
        for _ in range(ops_per_client):
            op = _random_op(rng, client.doc, client.site_id)
            await client.apply_local_op(op)
            if op_interval_ms > 0:
                await asyncio.sleep(rng.uniform(0.0, op_interval_ms / 1000.0))

    try:
        await asyncio.gather(
            *(_drive_client(i, c) for i, c in enumerate(clients))
        )
        # Attendre que tous les tampons locaux soient acquittés et que le proxy vide ses files
        await asyncio.gather(*(c.wait_synced(timeout=30.0) for c in clients))
        await proxy.flush()
        # Laisser une courte fenêtre aux derniers messages diffusés pour être traités
        await asyncio.sleep(0.05)

        docs = [server.ot_server.doc] + [c.doc for c in clients]
        converged = all(d == server.ot_server.doc for d in docs)

        all_logs = [entry for c in clients for entry in c.logs]
        latencies = [
            e.ack_latency_ms for e in all_logs if e.ack_latency_ms is not None
        ]
        mean_lat = statistics.mean(latencies) if latencies else 0.0
        if len(latencies) >= 2:
            p95_lat = statistics.quantiles(latencies, n=20)[18]
        elif latencies:
            p95_lat = latencies[0]
        else:
            p95_lat = 0.0

        return SimulationStats(
            num_clients=num_clients,
            ops_per_client=ops_per_client,
            converged=converged,
            final_doc=server.ot_server.doc,
            mean_ack_latency_ms=mean_lat,
            p95_ack_latency_ms=p95_lat,
            logs=all_logs,
        )
    finally:
        await asyncio.gather(*(c.close() for c in clients), return_exceptions=True)
        await server.stop()


def main() -> None:
    """Point d'entrée CLI."""
    parser = argparse.ArgumentParser(
        description="Simulation multi-clients OT sur WebSocket avec délais aléatoires."
    )
    parser.add_argument("--clients", type=int, default=3, help="Nombre de clients")
    parser.add_argument("--ops", type=int, default=15, help="Opérations par client")
    parser.add_argument("--min-delay", type=float, default=50.0, help="Délai min (ms)")
    parser.add_argument("--max-delay", type=float, default=500.0, help="Délai max (ms)")
    parser.add_argument("--seed", type=int, default=42, help="Graine aléatoire")
    args = parser.parse_args()

    stats = asyncio.run(
        run_network_simulation(
            num_clients=args.clients,
            ops_per_client=args.ops,
            min_delay_ms=args.min_delay,
            max_delay_ms=args.max_delay,
            seed=args.seed,
        )
    )
    print(f"Clients         : {stats.num_clients}")
    print(f"Ops / client    : {stats.ops_per_client}")
    print(f"Convergence     : {'OUI' if stats.converged else 'NON'}")
    print(f"Doc final ({len(stats.final_doc)} car.) : {stats.final_doc!r}")
    print(f"Latence ACK moy : {stats.mean_ack_latency_ms:.1f} ms")
    print(f"Latence ACK p95 : {stats.p95_ack_latency_ms:.1f} ms")
    print(f"Entrées journal : {len(stats.logs)}")


if __name__ == "__main__":
    main()
