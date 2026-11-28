# -*- coding: utf-8 -*-
"""
Logique serveur Jupiter pour l'OT.

Le serveur centralise l'ordonnancement des opérations :

    1. Réception d'une opération avec un numéro de révision ``r``.
    2. Transformation contre toutes les opérations de l'historique depuis ``r``.
    3. Application au document serveur.
    4. Ajout à l'historique.
    5. Diffusion aux autres clients ; ACK à l'émetteur.

L'étape 5 (réseau) est gérée par la couche supérieure (``ws_server`` ou
la simulation en mémoire) ; ici on ne s'occupe que de la logique pure.
"""

from __future__ import annotations

from ot.operations import Operation, apply_op
from ot.transform import transform


class JupiterServer:
    """Serveur Jupiter pour l'édition collaborative OT.

    Attributs :
        doc      : état canonique du document.
        history  : liste ordonnée de toutes les opérations appliquées.
    """

    def __init__(self, doc: str = "") -> None:
        self.doc: str = doc
        self.history: list[Operation] = []
        self._client_ids: set[int] = set()

    # ── Propriétés ───────────────────────────────────────────────────

    @property
    def revision(self) -> int:
        """Numéro de révision courant (= longueur de l'historique)."""
        return len(self.history)

    # ── Gestion des clients ──────────────────────────────────────────

    def add_client(self, client_id: int) -> None:
        """Enregistre un nouveau client."""
        self._client_ids.add(client_id)

    def remove_client(self, client_id: int) -> None:
        """Retire un client."""
        self._client_ids.discard(client_id)

    @property
    def client_ids(self) -> set[int]:
        """Ensemble des identifiants de clients connectés."""
        return set(self._client_ids)

    # ── Traitement des opérations ────────────────────────────────────

    def receive_op(
        self, op: Operation, revision: int, client_id: int
    ) -> Operation:
        """Traite une opération reçue d'un client.

        L'opération est transformée contre l'historique, appliquée au
        document serveur et ajoutée à l'historique.

        Args:
            op        : opération envoyée par le client.
            revision  : révision que le client connaissait au moment de l'envoi.
            client_id : identifiant du client émetteur.

        Returns:
            L'opération transformée, prête à être diffusée aux autres clients.

        Raises:
            ValueError : si la révision est invalide.
        """
        if revision < 0 or revision > len(self.history):
            raise ValueError(
                f"Révision invalide : {revision} "
                f"(historique de taille {len(self.history)})"
            )

        # Transformer contre toutes les ops depuis la révision du client
        for i in range(revision, len(self.history)):
            op, _ = transform(op, self.history[i])

        # Appliquer au document serveur
        self.doc = apply_op(self.doc, op)

        # Ajouter à l'historique
        self.history.append(op)

        return op
