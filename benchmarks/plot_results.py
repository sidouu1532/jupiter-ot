# -*- coding: utf-8 -*-
"""
Génération des graphiques matplotlib à partir des résultats de benchmark (P6).

Produit trois figures dans ``benchmarks/plots/`` :
  1. ``buffer_transform_time.png`` : temps de transformation vs taille du buffer
  2. ``scalability_latency.png``   : latence moyenne & p95 vs nombre de clients
  3. ``scalability_throughput.png``: débit (ops/s) vs nombre de clients

Exécution :
    python -m benchmarks.plot_results
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def plot_all(base_dir: Path | None = None) -> list[Path]:
    """Génère tous les graphiques et retourne la liste des fichiers créés."""
    if base_dir is None:
        base_dir = Path(__file__).parent

    plots_dir = base_dir / "plots"
    plots_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    lat_file = base_dir / "results_latency.json"
    if lat_file.exists():
        data = json.loads(lat_file.read_text(encoding="utf-8"))
        buf = data["transform_vs_buffer"]
        sizes = [r["buffer_size"] for r in buf]
        means = [r["mean_us"] for r in buf]
        p95s = [r["p95_us"] for r in buf]

        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.plot(sizes, means, marker="o", label="Moyenne (µs)", linewidth=2)
        ax.plot(sizes, p95s, marker="s", linestyle="--", label="p95 (µs)", linewidth=1.8)
        ax.set_title("Temps de transformation vs taille du buffer client")
        ax.set_xlabel("Taille du buffer (opérations en attente)")
        ax.set_ylabel("Temps d'exécution (µs)")
        ax.grid(True, alpha=0.3)
        ax.legend()
        fig.tight_layout()
        p1 = plots_dir / "buffer_transform_time.png"
        fig.savefig(p1, dpi=150)
        plt.close(fig)
        created.append(p1)

    scal_file = base_dir / "results_scalability.json"
    if scal_file.exists():
        scal = json.loads(scal_file.read_text(encoding="utf-8"))
        clients = [r["num_clients"] for r in scal]
        mean_ms = [r["mean_ack_ms"] for r in scal]
        p95_ms = [r["p95_ack_ms"] for r in scal]
        throughput = [r["throughput_ops_s"] for r in scal]

        # Graphique 2 : Latence vs nombre de clients
        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.plot(clients, mean_ms, marker="o", label="Latence ACK moyenne (ms)", linewidth=2)
        ax.plot(clients, p95_ms, marker="^", linestyle="--", label="Latence ACK p95 (ms)", linewidth=1.8)
        ax.set_title("Latence d'acquittement vs nombre de clients")
        ax.set_xlabel("Nombre de clients simultanés")
        ax.set_ylabel("Latence (ms)")
        ax.set_xticks(clients)
        ax.grid(True, alpha=0.3)
        ax.legend()
        fig.tight_layout()
        p2 = plots_dir / "scalability_latency.png"
        fig.savefig(p2, dpi=150)
        plt.close(fig)
        created.append(p2)

        # Graphique 3 : Débit vs nombre de clients
        fig, ax = plt.subplots(figsize=(7, 4.5))
        ax.bar([str(c) for c in clients], throughput, color="#0284c7", width=0.55)
        ax.set_title("Débit global du serveur vs nombre de clients")
        ax.set_xlabel("Nombre de clients simultanés")
        ax.set_ylabel("Débit (opérations / seconde)")
        ax.grid(True, axis="y", alpha=0.3)
        fig.tight_layout()
        p3 = plots_dir / "scalability_throughput.png"
        fig.savefig(p3, dpi=150)
        plt.close(fig)
        created.append(p3)

    return created


def main() -> None:
    paths = plot_all()
    for p in paths:
        print(f"Graphique généré : {p}")


if __name__ == "__main__":
    main()
