# -*- coding: utf-8 -*-
"""
Simulateur de délai réseau configurable (fixe ou aléatoire) par client.

Important : le protocole Jupiter suppose des canaux FIFO (comme TCP/WebSocket).
Si deux messages successifs sur le même canal recevaient des délais aléatoires
indépendants, le second pourrait arriver avant le premier et corrompre les
numéros de révision. Ce proxy garantit donc le respect de l'ordre FIFO par
client via une file séquentielle ou un horodatage monotone de livraison.
"""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from typing import Awaitable, Callable


@dataclass
class DelayConfig:
    """Configuration de latence (en millisecondes) pour un client.

    Si ``min_ms == max_ms``, le délai est fixe.
    Si ``min_ms < max_ms``, le délai est tiré uniformément dans ``[min_ms, max_ms]``.
    """
    min_ms: float = 50.0
    max_ms: float = 500.0

    def __post_init__(self) -> None:
        if self.min_ms < 0 or self.max_ms < self.min_ms:
            raise ValueError(
                f"Plage de délai invalide : [{self.min_ms}, {self.max_ms}]"
            )

    def sample_seconds(self, rng: random.Random) -> float:
        """Retourne un délai en secondes."""
        if self.min_ms == self.max_ms:
            return self.min_ms / 1000.0
        return rng.uniform(self.min_ms, self.max_ms) / 1000.0


class DelayProxy:
    """Couche de délai asynchrone FIFO par client.

    Chaque client dispose de sa propre file d'envoi asynchrone : les messages
    sont retardés selon la ``DelayConfig`` du client tout en préservant
    strictement l'ordre d'émission (FIFO).
    """

    def __init__(
        self,
        default_config: DelayConfig | None = None,
        seed: int | None = None,
    ) -> None:
        self._default = default_config or DelayConfig(0.0, 0.0)
        self._configs: dict[str, DelayConfig] = {}
        self._rng = random.Random(seed)
        self._queues: dict[str, asyncio.Queue[tuple[float, Callable[[], Awaitable[None]]]]] = {}
        self._workers: dict[str, asyncio.Task[None]] = {}

    def set_client_delay(self, client_id: str, min_ms: float, max_ms: float) -> None:
        """Configure la plage de délai (en ms) pour un client donné."""
        self._configs[client_id] = DelayConfig(min_ms=min_ms, max_ms=max_ms)

    def get_client_delay(self, client_id: str) -> DelayConfig:
        """Retourne la configuration de délai applicable au client."""
        return self._configs.get(client_id, self._default)

    async def schedule(
        self, client_id: str, action: Callable[[], Awaitable[None]]
    ) -> None:
        """Planifie *action* après un délai simulé, dans l'ordre FIFO pour *client_id*."""
        cfg = self.get_client_delay(client_id)
        delay_s = cfg.sample_seconds(self._rng)
        if delay_s <= 0 and client_id not in self._queues:
            await action()
            return

        if client_id not in self._queues:
            self._queues[client_id] = asyncio.Queue()
            self._workers[client_id] = asyncio.create_task(
                self._worker_loop(client_id)
            )

        loop = asyncio.get_running_loop()
        deliver_at = loop.time() + delay_s
        await self._queues[client_id].put((deliver_at, action))

    async def _worker_loop(self, client_id: str) -> None:
        """Consomme les actions d'un client en respectant *deliver_at* et l'ordre FIFO."""
        queue = self._queues[client_id]
        loop = asyncio.get_running_loop()
        while True:
            deliver_at, action = await queue.get()
            try:
                remaining = deliver_at - loop.time()
                if remaining > 0:
                    await asyncio.sleep(remaining)
                await action()
            except asyncio.CancelledError:
                raise
            except Exception:
                # Ne pas tuer le worker en cas d'erreur sur une connexion fermée
                pass
            finally:
                queue.task_done()

    async def flush(self) -> None:
        """Attend que tous les messages en transit soient délivrés."""
        for queue in self._queues.values():
            await queue.join()

    async def close(self) -> None:
        """Annule proprement toutes les tâches de livraison."""
        for task in self._workers.values():
            task.cancel()
        if self._workers:
            await asyncio.gather(*self._workers.values(), return_exceptions=True)
        self._workers.clear()
        self._queues.clear()
