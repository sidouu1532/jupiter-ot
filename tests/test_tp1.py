# -*- coding: utf-8 -*-
"""
Test de la propriété TP1 par fuzzing aléatoire.

Génère 10 000 paires d'opérations aléatoires sur des documents aléatoires
et vérifie systématiquement que :

    apply(apply(S, a), b') == apply(apply(S, b), a')

Chaque test utilise un seed fixe (l'indice du paramètre) pour garantir
la reproductibilité en cas d'échec.
"""

import random
import string

import pytest

from ot.operations import Delete, Insert, Operation, apply_op
from ot.transform import transform


# ======================================================================
# Générateurs aléatoires
# ======================================================================

def _random_doc(rng: random.Random, min_len: int = 1, max_len: int = 20) -> str:
    """Génère un document aléatoire de longueur [min_len, max_len]."""
    length = rng.randint(min_len, max_len)
    return ''.join(rng.choices(string.ascii_lowercase, k=length))


def _random_op(rng: random.Random, doc: str, site_id: int) -> Operation:
    """Génère une opération aléatoire valide pour *doc*.

    Sur un document vide, seule une insertion à la position 0 est possible.
    """
    if len(doc) == 0:
        char = rng.choice(string.ascii_lowercase)
        return Insert(0, char, site_id)

    if rng.choice(('insert', 'delete')) == 'insert':
        pos = rng.randint(0, len(doc))
        char = rng.choice(string.ascii_lowercase)
        return Insert(pos, char, site_id)
    else:
        pos = rng.randint(0, len(doc) - 1)
        return Delete(pos, site_id)


# ======================================================================
# Test paramétré : 10 000 paires
# ======================================================================

@pytest.mark.parametrize("seed", range(10_000))
def test_tp1_property(seed: int) -> None:
    """Vérifie TP1 sur une paire aléatoire (reproductible via *seed*)."""
    rng = random.Random(seed)

    doc = _random_doc(rng)
    a = _random_op(rng, doc, site_id=1)
    b = _random_op(rng, doc, site_id=2)

    a_prime, b_prime = transform(a, b)

    # Chemin 1 : S → a → b'
    s_ab = apply_op(apply_op(doc, a), b_prime)

    # Chemin 2 : S → b → a'
    s_ba = apply_op(apply_op(doc, b), a_prime)

    assert s_ab == s_ba, (
        f"TP1 violée ! (seed={seed})\n"
        f"  Doc   : {doc!r}\n"
        f"  a     : {a}\n"
        f"  b     : {b}\n"
        f"  a'    : {a_prime}\n"
        f"  b'    : {b_prime}\n"
        f"  S→a→b': {s_ab!r}\n"
        f"  S→b→a': {s_ba!r}"
    )
