# -*- coding: utf-8 -*-
"""
Benchmark de scalabilité multi-clients (2, 3, 5, 10, 20 clients) (P6).

Mesure pour chaque nombre de clients sur WebSocket réel (délai léger
simulé 10-30 ms pour observer la contention sans allonger démesurément) :
  - la convergence finale ;
  - la latence moyenne et p95 d'ACK (en ms) ;
  - le débit global du serveur (en opérations/seconde).

Exécution :
    python -m benchmarks.bench_scalability
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from network.simulation import run_network_simulation


async def run_scalability_bench(
    client_counts: list[int] | None = None,
    ops_per_client: int = 15,
    min_delay_ms: float = 10.0,
    max_delay_ms: float = 30.0,
) -> list[dict[str, float | int | bool]]:
    """Exécute le benchmark pour chaque palier de clients."""
    if client_counts is None:
        client_counts = [2, 3, 5, 10, 20]

    results: list[dict[str, float | int | bool]] = []
    for n in client_counts:
        t0 = time.perf_counter()
        stats = await run_network_simulation(
            num_clients=n,
            ops_per_client=ops_per_client,
            min_delay_ms=min_delay_ms,
            max_delay_ms=max_delay_ms,
            initial_doc="benchmark",
            seed=100 + n,
            op_interval_ms=5.0,
        )
        elapsed = time.perf_counter() - t0
        total_ops = n * ops_per_client
        results.append({
            "num_clients": n,
            "total_ops": total_ops,
            "converged": stats.converged,
            "elapsed_s": round(elapsed, 3),
            "throughput_ops_s": round(total_ops / elapsed, 2),
            "mean_ack_ms": round(stats.mean_ack_latency_ms, 2),
            "p95_ack_ms": round(stats.p95_ack_latency_ms, 2),
        })
    return results


def main() -> None:
    res = asyncio.run(run_scalability_bench())
    out_path = Path(__file__).parent / "results_scalability.json"
    out_path.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== Scalabilité (2, 3, 5, 10, 20 clients) ===")
    for row in res:
        print(
            f"  clients={row['num_clients']:>2} | ops={row['total_ops']:>3} | "
            f"conv={row['converged']} | moy={row['mean_ack_ms']:>6.1f} ms | "
            f"p95={row['p95_ack_ms']:>6.1f} ms | débit={row['throughput_ops_s']:>6.1f} ops/s"
        )


if __name__ == "__main__":
    main()
