# -*- coding: utf-8 -*-
"""
Benchmark de latence et coût de transformation vs taille du buffer (P6).

Mesure :
  1. Temps de transformation côté client (``receive_remote``) en fonction
     de la taille du buffer local (1 à 500 opérations en attente).
  2. Latence ACK (moyenne et p95) et débit sur WebSocket sous différents
     profils de délai réseau (0 ms, 50-150 ms, 50-500 ms).

Exécution :
    python -m benchmarks.bench_latency
"""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from pathlib import Path

from network.simulation import run_network_simulation
from ot.client import JupiterClient
from ot.operations import Insert


def bench_transform_vs_buffer(
    buffer_sizes: list[int] | None = None,
    repeats: int = 30,
) -> list[dict[str, float | int]]:
    """Mesure le temps de ``receive_remote`` selon la taille du buffer."""
    if buffer_sizes is None:
        buffer_sizes = [1, 5, 10, 25, 50, 100, 200, 500]

    results: list[dict[str, float | int]] = []
    for size in buffer_sizes:
        samples_us: list[float] = []
        for r in range(repeats):
            client = JupiterClient(client_id=0, doc="initial", revision=0)
            # 1 op pending + (size - 1) ops dans le buffer
            for i in range(size):
                client.generate_local(Insert(0, "a", 0))

            remote_op = Insert(0, "Z", 1)
            t0 = time.perf_counter_ns()
            client.receive_remote(remote_op)
            t1 = time.perf_counter_ns()
            samples_us.append((t1 - t0) / 1000.0)

        mean_us = statistics.mean(samples_us)
        p95_us = statistics.quantiles(samples_us, n=20)[18] if len(samples_us) >= 2 else mean_us
        results.append({
            "buffer_size": size,
            "mean_us": round(mean_us, 3),
            "p95_us": round(p95_us, 3),
        })
    return results


async def bench_network_profiles() -> list[dict[str, float | str | bool]]:
    """Mesure latence et débit pour 3 clients sous différents délais."""
    profiles = [
        ("0 ms (local)", 0.0, 0.0, 40),
        ("50-150 ms", 50.0, 150.0, 20),
        ("50-500 ms", 50.0, 500.0, 15),
    ]
    results: list[dict[str, float | str | bool]] = []
    for label, d_min, d_max, ops in profiles:
        t0 = time.perf_counter()
        stats = await run_network_simulation(
            num_clients=3,
            ops_per_client=ops,
            min_delay_ms=d_min,
            max_delay_ms=d_max,
            initial_doc="base",
            seed=42,
            op_interval_ms=10.0,
        )
        elapsed = time.perf_counter() - t0
        total_ops = 3 * ops
        results.append({
            "profile": label,
            "converged": stats.converged,
            "mean_ack_ms": round(stats.mean_ack_latency_ms, 2),
            "p95_ack_ms": round(stats.p95_ack_latency_ms, 2),
            "throughput_ops_s": round(total_ops / elapsed, 2),
        })
    return results


def main() -> None:
    buf_res = bench_transform_vs_buffer()
    net_res = asyncio.run(bench_network_profiles())

    out = {
        "transform_vs_buffer": buf_res,
        "network_profiles": net_res,
    }
    out_path = Path(__file__).parent / "results_latency.json"
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== Transformation vs taille du buffer ===")
    for row in buf_res:
        print(
            f"  buffer={row['buffer_size']:>3} | "
            f"moy={row['mean_us']:>8.2f} µs | p95={row['p95_us']:>8.2f} µs"
        )
    print("\n=== Profils réseau (3 clients) ===")
    for row in net_res:
        print(
            f"  {row['profile']:<14} | conv={row['converged']} | "
            f"moy={row['mean_ack_ms']:>6.1f} ms | p95={row['p95_ack_ms']:>6.1f} ms | "
            f"débit={row['throughput_ops_s']:>6.1f} ops/s"
        )


if __name__ == "__main__":
    main()
