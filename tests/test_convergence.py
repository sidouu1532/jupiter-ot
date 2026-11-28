# -*- coding: utf-8 -*-
"""
Tests de convergence par fuzzing en mémoire.

Simule le protocole Jupiter complet (N clients + 1 serveur) sans réseau,
avec un ordonnancement aléatoire des messages pour vérifier que :
  - tous les clients convergent vers le même document ;
  - le document final est identique à celui du serveur ;
  - tous les clients terminent en état SYNCED.

Configurations testées :
  - 2 clients × 15 ops  (300 simulations)
  - 3 clients × 10 ops  (300 simulations)
  - 2 clients × 30 ops  (200 simulations)
  - 3 clients × 20 ops  (100 simulations)
  - 5 clients × 5 ops   (100 simulations)
  Total : 1 000 simulations
"""

from __future__ import annotations

import random
import string
from dataclasses import dataclass, field

import pytest

from ot.client import ClientState, JupiterClient
from ot.operations import Delete, Insert, NoOp, Operation
from ot.server import JupiterServer
from ot.transform import transform


# ======================================================================
# Générateur d'opérations aléatoires
# ======================================================================

def _random_op(rng: random.Random, doc: str, site_id: int) -> Operation:
    """Génère une opération aléatoire valide pour *doc*."""
    if len(doc) == 0:
        # Document vide : seule une insertion est possible
        char = rng.choice(string.ascii_lowercase)
        return Insert(0, char, site_id)

    if rng.choice(("insert", "delete")) == "insert":
        pos = rng.randint(0, len(doc))
        char = rng.choice(string.ascii_lowercase)
        return Insert(pos, char, site_id)
    else:
        pos = rng.randint(0, len(doc) - 1)
        return Delete(pos, site_id)


# ======================================================================
# Simulateur en mémoire
# ======================================================================

@dataclass
class _Message:
    """Message en transit dans la simulation."""
    kind: str                # "op_to_server" | "ack" | "remote"
    client_id: int           # destinataire ou émetteur selon le contexte
    op: Operation | None = None
    revision: int = 0


class InMemorySimulation:
    """Simulation en mémoire du protocole Jupiter avec N clients.

    L'ordonnancement des messages est aléatoire (contrôlé par *seed*)
    pour maximiser la couverture des cas concurrents.
    """

    def __init__(
        self,
        num_clients: int,
        initial_doc: str,
        ops_per_client: int,
        seed: int,
    ) -> None:
        self.rng = random.Random(seed)
        self.server = JupiterServer(initial_doc)
        self.clients: dict[int, JupiterClient] = {}
        for cid in range(num_clients):
            self.clients[cid] = JupiterClient(cid, initial_doc, 0)
            self.server.add_client(cid)

        # Files de messages
        self._to_server: list[_Message] = []
        self._to_client: dict[int, list[_Message]] = {
            cid: [] for cid in range(num_clients)
        }

        # Opérations restantes à générer par client
        self._remaining: dict[int, int] = {
            cid: ops_per_client for cid in range(num_clients)
        }

        # Compteurs pour le diagnostic
        self.total_ops_generated: int = 0
        self.total_server_processed: int = 0

    # ── Boucle de simulation ─────────────────────────────────────────

    def _possible_actions(self) -> list[tuple[str, int]]:
        """Énumère les actions réalisables à cet instant."""
        actions: list[tuple[str, int]] = []

        # Un client peut générer une opération locale
        for cid, remaining in self._remaining.items():
            if remaining > 0:
                actions.append(("generate", cid))

        # Le serveur peut recevoir un message
        if self._to_server:
            actions.append(("deliver_server", -1))

        # Un client peut recevoir un message
        for cid, queue in self._to_client.items():
            if queue:
                actions.append(("deliver_client", cid))

        return actions

    def step(self) -> bool:
        """Exécute une étape aléatoire.

        Returns:
            ``True`` si une action a été réalisée, ``False`` si la simulation
            est terminée (plus aucune action possible).
        """
        actions = self._possible_actions()
        if not actions:
            return False

        action_type, cid = self.rng.choice(actions)

        if action_type == "generate":
            self._do_generate(cid)
        elif action_type == "deliver_server":
            self._do_deliver_to_server()
        elif action_type == "deliver_client":
            self._do_deliver_to_client(cid)

        return True

    def run(self) -> None:
        """Exécute la simulation jusqu'à épuisement des actions."""
        while self.step():
            pass

    # ── Actions internes ─────────────────────────────────────────────

    def _do_generate(self, cid: int) -> None:
        """Le client *cid* génère une opération locale aléatoire."""
        client = self.clients[cid]
        op = _random_op(self.rng, client.doc, cid)
        result = client.generate_local(op)
        if result is not None:
            op_to_send, rev = result
            self._to_server.append(
                _Message("op_to_server", cid, op_to_send, rev)
            )
        self._remaining[cid] -= 1
        self.total_ops_generated += 1

    def _do_deliver_to_server(self) -> None:
        """Le serveur traite le prochain message de sa file (FIFO)."""
        msg = self._to_server.pop(0)
        assert msg.op is not None

        transformed = self.server.receive_op(msg.op, msg.revision, msg.client_id)
        self.total_server_processed += 1

        # ACK à l'émetteur
        self._to_client[msg.client_id].append(
            _Message("ack", msg.client_id)
        )
        # Diffusion aux autres clients
        for cid in self.clients:
            if cid != msg.client_id:
                self._to_client[cid].append(
                    _Message("remote", cid, transformed)
                )

    def _do_deliver_to_client(self, cid: int) -> None:
        """Le client *cid* traite le prochain message de sa file (FIFO)."""
        msg = self._to_client[cid].pop(0)
        client = self.clients[cid]

        if msg.kind == "ack":
            result = client.receive_ack()
            if result is not None:
                op_to_send, rev = result
                self._to_server.append(
                    _Message("op_to_server", cid, op_to_send, rev)
                )
        elif msg.kind == "remote":
            assert msg.op is not None
            client.receive_remote(msg.op)

    # ── Vérifications ────────────────────────────────────────────────

    def assert_converged(self) -> None:
        """Vérifie la convergence : même document partout, tous SYNCED."""
        # Toutes les files doivent être vides
        assert not self._to_server, (
            f"File serveur non vide : {len(self._to_server)} messages restants"
        )
        for cid, queue in self._to_client.items():
            assert not queue, (
                f"File client {cid} non vide : {len(queue)} messages restants"
            )

        # Tous les clients doivent être synchronisés
        for cid, client in self.clients.items():
            assert client.state == ClientState.SYNCED, (
                f"Client {cid} en état {client.state.name}, "
                f"pending={client.pending}, buffer={client.buffer}"
            )

        # Tous doivent avoir le même document
        docs = {f"serveur": self.server.doc}
        for cid, client in self.clients.items():
            docs[f"client_{cid}"] = client.doc

        ref = self.server.doc
        for name, doc in docs.items():
            assert doc == ref, (
                f"Divergence ! {name}={doc!r} ≠ serveur={ref!r}\n"
                f"Tous les docs : {docs}"
            )


# ======================================================================
# Tests unitaires du client Jupiter
# ======================================================================

class TestJupiterClient:
    """Tests de la machine à états du client Jupiter."""

    def test_initial_state_is_synced(self) -> None:
        c = JupiterClient(0, "abc", 0)
        assert c.state == ClientState.SYNCED

    def test_local_op_in_synced_sends(self) -> None:
        """En SYNCED, une op locale est envoyée immédiatement."""
        c = JupiterClient(0, "abc", 0)
        result = c.generate_local(Insert(0, 'X', 0))
        assert result is not None
        op_sent, rev = result
        assert op_sent == Insert(0, 'X', 0)
        assert rev == 0
        assert c.state == ClientState.AWAITING_ACK
        assert c.doc == "Xabc"

    def test_local_op_in_awaiting_buffers(self) -> None:
        """En AWAITING_ACK, une op locale est mise en tampon."""
        c = JupiterClient(0, "abc", 0)
        c.generate_local(Insert(0, 'X', 0))  # → AWAITING_ACK
        result = c.generate_local(Insert(1, 'Y', 0))
        assert result is None
        assert c.state == ClientState.AWAITING_WITH_BUFFER
        assert len(c.buffer) == 1
        assert c.doc == "XYabc"

    def test_ack_with_empty_buffer_syncs(self) -> None:
        """ACK avec tampon vide → SYNCED."""
        c = JupiterClient(0, "abc", 0)
        c.generate_local(Insert(0, 'X', 0))
        result = c.receive_ack()
        assert result is None
        assert c.state == ClientState.SYNCED
        assert c.revision == 1

    def test_ack_with_buffer_sends_next(self) -> None:
        """ACK avec tampon non vide → envoie l'op suivante."""
        c = JupiterClient(0, "abc", 0)
        c.generate_local(Insert(0, 'X', 0))
        c.generate_local(Insert(1, 'Y', 0))
        result = c.receive_ack()
        assert result is not None
        assert c.state == ClientState.AWAITING_ACK
        assert c.revision == 1
        assert len(c.buffer) == 0

    def test_remote_op_in_synced(self) -> None:
        """Op distante en SYNCED : appliquée directement."""
        c = JupiterClient(0, "abc", 0)
        c.receive_remote(Insert(0, 'Z', 1))
        assert c.doc == "Zabc"
        assert c.revision == 1

    def test_remote_op_transforms_against_pending(self) -> None:
        """Op distante en AWAITING_ACK : transformée contre pending."""
        c = JupiterClient(0, "abc", 0)
        c.generate_local(Insert(0, 'X', 0))  # doc="Xabc", pending=Insert(0,'X',0)

        # Op distante : Insert(0, 'Z', 1) depuis un autre site
        c.receive_remote(Insert(0, 'Z', 1))

        # pending=Insert(0,'X',0), remote=Insert(0,'Z',1)
        # site_id 0 < 1 → pending garde pos 0, remote décalé à 1
        # → doc = "Xabc" + Insert(1,'Z') = "XZabc"
        assert c.doc == "XZabc"
        assert c.revision == 1

    def test_remote_op_transforms_against_buffer(self) -> None:
        """Op distante transformée contre pending ET buffer."""
        c = JupiterClient(0, "ab", 0)
        c.generate_local(Insert(0, 'X', 0))  # doc="Xab", pending=Insert(0,'X',0)
        c.generate_local(Insert(1, 'Y', 0))  # doc="XYab", buffer=[Insert(1,'Y',0)]

        # Op distante : Insert(0, 'Z', 1)
        c.receive_remote(Insert(0, 'Z', 1))

        # Transformation contre pending Insert(0,'X',0) :
        #   site 0 < 1 → pending garde 0, remote décalé à 1
        #   → remote = Insert(1, 'Z', 1)
        # Transformation contre buffer[0] Insert(1,'Y',0) :
        #   pos égale (1), site 0 < 1 → buffer garde 1, remote décalé à 2
        #   → remote = Insert(2, 'Z', 1)
        # Appliquer : "XYab" + Insert(2,'Z') = "XYZab"

        assert c.doc == "XYZab"


# ======================================================================
# Tests unitaires du serveur Jupiter
# ======================================================================

class TestJupiterServer:
    """Tests de la logique serveur."""

    def test_initial_state(self) -> None:
        s = JupiterServer("abc")
        assert s.doc == "abc"
        assert s.revision == 0
        assert s.history == []

    def test_receive_single_op(self) -> None:
        s = JupiterServer("abc")
        result = s.receive_op(Insert(0, 'X', 0), revision=0, client_id=0)
        assert s.doc == "Xabc"
        assert s.revision == 1
        assert result == Insert(0, 'X', 0)

    def test_receive_concurrent_ops(self) -> None:
        """Deux ops concurrentes (même révision) sont correctement transformées."""
        s = JupiterServer("abc")

        # Client 0 insère 'X' au début (rev=0)
        s.receive_op(Insert(0, 'X', 0), revision=0, client_id=0)
        assert s.doc == "Xabc"

        # Client 1 insère 'Y' au début (rev=0 aussi, concurrent)
        result = s.receive_op(Insert(0, 'Y', 1), revision=0, client_id=1)
        # Transformation de Insert(0,'Y',1) contre Insert(0,'X',0) :
        #   site 1 > 0 → Y décalé à pos 1
        assert result == Insert(1, 'Y', 1)
        assert s.doc == "XYabc"

    def test_receive_sequential_ops(self) -> None:
        """Ops séquentielles (révisions croissantes) ne sont pas transformées."""
        s = JupiterServer("abc")
        s.receive_op(Insert(0, 'X', 0), revision=0, client_id=0)
        # Client 1 a vu la première op (rev=1)
        result = s.receive_op(Insert(0, 'Y', 1), revision=1, client_id=1)
        assert result == Insert(0, 'Y', 1)  # Pas de transformation nécessaire
        assert s.doc == "YXabc"

    def test_invalid_revision(self) -> None:
        s = JupiterServer("abc")
        with pytest.raises(ValueError):
            s.receive_op(Insert(0, 'X', 0), revision=5, client_id=0)


# ======================================================================
# Test d'intégration : scénario complet en mémoire
# ======================================================================

class TestIntegrationManual:
    """Scénario pas-à-pas pour vérifier le protocole Jupiter complet."""

    def test_two_clients_concurrent_inserts(self) -> None:
        """
        Scénario :
            S = ""
            Client A insère 'a' à pos 0
            Client B insère 'b' à pos 0
            → résultat attendu : "ab" (site_id 0 < 1 → 'a' avant 'b')
        """
        server = JupiterServer("")
        client_a = JupiterClient(0, "", 0)
        client_b = JupiterClient(1, "", 0)

        # Les deux génèrent une op locale
        msg_a = client_a.generate_local(Insert(0, 'a', 0))
        msg_b = client_b.generate_local(Insert(0, 'b', 1))
        assert msg_a is not None
        assert msg_b is not None

        # Le serveur traite A en premier
        op_a_transformed = server.receive_op(msg_a[0], msg_a[1], 0)
        # ACK à A
        client_a.receive_ack()
        # Diffuser à B
        client_b.receive_remote(op_a_transformed)

        # Le serveur traite B
        op_b_transformed = server.receive_op(msg_b[0], msg_b[1], 1)
        # ACK à B
        client_b.receive_ack()
        # Diffuser à A
        client_a.receive_remote(op_b_transformed)

        # Vérification de convergence
        assert server.doc == client_a.doc == client_b.doc
        assert server.doc == "ab"

    def test_insert_delete_concurrent(self) -> None:
        """
        Scénario :
            S = "abc"
            Client A insère 'X' à pos 1  →  "aXbc"
            Client B supprime pos 0      →  "bc"
            → résultat attendu : "Xbc"
        """
        server = JupiterServer("abc")
        client_a = JupiterClient(0, "abc", 0)
        client_b = JupiterClient(1, "abc", 0)

        msg_a = client_a.generate_local(Insert(1, 'X', 0))
        msg_b = client_b.generate_local(Delete(0, 1))
        assert msg_a is not None
        assert msg_b is not None

        # Serveur traite A
        op_a_t = server.receive_op(msg_a[0], msg_a[1], 0)
        client_a.receive_ack()
        client_b.receive_remote(op_a_t)

        # Serveur traite B
        op_b_t = server.receive_op(msg_b[0], msg_b[1], 1)
        client_b.receive_ack()
        client_a.receive_remote(op_b_t)

        assert server.doc == client_a.doc == client_b.doc
        assert server.doc == "Xbc"

    def test_three_clients_concurrent(self) -> None:
        """3 clients insèrent simultanément sur un document vide."""
        server = JupiterServer("")
        clients = {
            i: JupiterClient(i, "", 0) for i in range(3)
        }

        # Chaque client insère un caractère à pos 0
        msgs = {}
        for cid, client in clients.items():
            char = chr(ord('a') + cid)  # 'a', 'b', 'c'
            result = client.generate_local(Insert(0, char, cid))
            assert result is not None
            msgs[cid] = result

        # Le serveur traite dans l'ordre 0, 1, 2
        for sender_id in range(3):
            op, rev = msgs[sender_id]
            transformed = server.receive_op(op, rev, sender_id)

            # ACK à l'émetteur
            next_msg = clients[sender_id].receive_ack()
            # Si le tampon a une op, elle serait envoyée (pas ici)

            # Diffuser aux autres
            for cid in range(3):
                if cid != sender_id:
                    clients[cid].receive_remote(transformed)

        # Vérification
        docs = [server.doc] + [c.doc for c in clients.values()]
        assert all(d == docs[0] for d in docs)


# ======================================================================
# Fuzzing de convergence — 1 000 simulations
# ======================================================================

def _make_params() -> list[tuple[int, int, int]]:
    """Génère les paramètres (num_clients, ops_per_client, seed)."""
    params: list[tuple[int, int, int]] = []
    params.extend((2, 15, s) for s in range(300))
    params.extend((3, 10, s) for s in range(300))
    params.extend((2, 30, s) for s in range(200))
    params.extend((3, 20, s) for s in range(100))
    params.extend((5, 5, s) for s in range(100))
    return params


@pytest.mark.parametrize(
    "num_clients,ops_per_client,seed",
    _make_params(),
    ids=lambda val: "",  # identifiants courts pour la sortie
)
def test_convergence_fuzzing(
    num_clients: int, ops_per_client: int, seed: int
) -> None:
    """Vérifie la convergence sur une simulation aléatoire.

    Chaque test :
      1. Génère un document initial aléatoire.
      2. Fait générer *ops_per_client* opérations par chaque client.
      3. Livre les messages dans un ordre aléatoire (seed fixe).
      4. Vérifie que tous les documents convergent.
    """
    rng = random.Random(seed)
    initial_doc = "".join(
        rng.choices(string.ascii_lowercase, k=rng.randint(0, 10))
    )

    sim = InMemorySimulation(num_clients, initial_doc, ops_per_client, seed)
    sim.run()
    sim.assert_converged()
