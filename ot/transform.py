# -*- coding: utf-8 -*-
"""
Fonctions de transformation opérationnelle (OT).

Implémente ``transform(a, b) → (a', b')`` garantissant la propriété TP1 :

    apply(apply(S, a), b') == apply(apply(S, b), a')

Autrement dit, quel que soit l'ordre d'application des deux opérations
concurrentes, l'état final du document est identique.
"""

from __future__ import annotations

from ot.operations import Delete, Insert, NoOp, Operation


def transform(a: Operation, b: Operation) -> tuple[Operation, Operation]:
    """Transforme deux opérations concurrentes *a* et *b*.

    Renvoie ``(a', b')`` tel que la propriété TP1 est satisfaite.
    """
    # ── Cas impliquant NoOp ──────────────────────────────────────────
    if isinstance(a, NoOp) or isinstance(b, NoOp):
        return (a, b)

    # ── Insert / Insert ──────────────────────────────────────────────
    if isinstance(a, Insert) and isinstance(b, Insert):
        return _transform_insert_insert(a, b)

    # ── Insert / Delete ──────────────────────────────────────────────
    if isinstance(a, Insert) and isinstance(b, Delete):
        return _transform_insert_delete(a, b)

    # ── Delete / Insert  (symétrique d'Insert / Delete) ──────────────
    if isinstance(a, Delete) and isinstance(b, Insert):
        # On réutilise la fonction Insert/Delete en inversant les rôles,
        # puis on inverse le résultat pour conserver l'ordre (a', b').
        b_prime, a_prime = _transform_insert_delete(b, a)
        return (a_prime, b_prime)

    # ── Delete / Delete ──────────────────────────────────────────────
    if isinstance(a, Delete) and isinstance(b, Delete):
        return _transform_delete_delete(a, b)

    raise TypeError(
        f"Types d'opérations non supportés : {type(a)}, {type(b)}"
    )


# ======================================================================
# Fonctions internes de transformation par paire
# ======================================================================

def _transform_insert_insert(a: Insert, b: Insert) -> tuple[Insert, Insert]:
    """Insert / Insert.

    Règles :
    ┌────────────────────────────────────────────────────────┐
    │ a.pos < b.pos  → a inchangé,  b.pos += 1             │
    │ a.pos > b.pos  → a.pos += 1,  b inchangé             │
    │ a.pos == b.pos → départage déterministe par site_id : │
    │      site_id le plus petit garde la position,         │
    │      l'autre se décale de +1.                         │
    └────────────────────────────────────────────────────────┘

    Exemple (a.pos < b.pos) :
        S = "abc"
        a = Insert(1, 'X', 1)  →  "aXbc"
        b = Insert(2, 'Y', 2)  →  "abYc"
        → a' = Insert(1,'X',1),  b' = Insert(3,'Y',2)
        Vérif : S→a→b' = "aXbYc",  S→b→a' = "aXbYc"  ✓

    Exemple (a.pos == b.pos, départage) :
        S = "abc"
        a = Insert(1, 'X', 1)  →  "aXbc"
        b = Insert(1, 'Y', 2)  →  "aYbc"
        site_id 1 < 2  → X s'insère en premier
        → a' = Insert(1,'X',1),  b' = Insert(2,'Y',2)
        Vérif : S→a→b' = "aXYbc",  S→b→a' = "aXYbc"  ✓
    """
    if a.pos < b.pos:
        return (a, Insert(b.pos + 1, b.char, b.site_id))

    if a.pos > b.pos:
        return (Insert(a.pos + 1, a.char, a.site_id), b)

    # Égalité de position : départage par site_id
    if a.site_id < b.site_id:
        # a « gagne » la position, b se décale
        return (a, Insert(b.pos + 1, b.char, b.site_id))
    else:
        # b « gagne » la position, a se décale
        return (Insert(a.pos + 1, a.char, a.site_id), b)


def _transform_insert_delete(
    a: Insert, b: Delete
) -> tuple[Operation, Operation]:
    """Insert / Delete.

    Règles :
    ┌──────────────────────────────────────────────────────────┐
    │ a.pos <= b.pos  → insertion avant/au niveau de la       │
    │                   suppression → b.pos += 1              │
    │ a.pos >  b.pos  → insertion après la suppression        │
    │                   → a.pos -= 1                          │
    └──────────────────────────────────────────────────────────┘

    Exemple (a.pos <= b.pos) :
        S = "abc"
        a = Insert(1, 'X', 1)   →  "aXbc"
        b = Delete(2, 2)        →  "ab"      (supprime 'c')
        → a' = Insert(1,'X',1),  b' = Delete(3, 2)
        Vérif : S→a→b' = "aXbc"→del(3)= "aXb"
                S→b→a' = "ab"→ins(1,'X')= "aXb"  ✓

    Exemple (a.pos > b.pos) :
        S = "abc"
        a = Insert(2, 'X', 1)   →  "abXc"
        b = Delete(0, 2)        →  "bc"      (supprime 'a')
        → a' = Insert(1,'X',1),  b' = Delete(0, 2)
        Vérif : S→a→b' = "abXc"→del(0)= "bXc"
                S→b→a' = "bc"→ins(1,'X')= "bXc"  ✓
    """
    if a.pos <= b.pos:
        return (a, Delete(b.pos + 1, b.site_id))
    else:
        return (Insert(a.pos - 1, a.char, a.site_id), b)


def _transform_delete_delete(
    a: Delete, b: Delete
) -> tuple[Operation, Operation]:
    """Delete / Delete.

    Règles :
    ┌──────────────────────────────────────────────────────────┐
    │ a.pos <  b.pos  → a inchangé,  b.pos -= 1              │
    │ a.pos >  b.pos  → a.pos -= 1,  b inchangé              │
    │ a.pos == b.pos  → même caractère : les deux → NoOp     │
    └──────────────────────────────────────────────────────────┘

    Exemple (a.pos < b.pos) :
        S = "abc"
        a = Delete(0, 1)  →  "bc"
        b = Delete(2, 2)  →  "ab"
        → a' = Delete(0,1),  b' = Delete(1,2)
        Vérif : S→a→b' = "bc"→del(1)= "b"
                S→b→a' = "ab"→del(0)= "b"  ✓

    Exemple (a.pos == b.pos) :
        S = "abc"
        a = Delete(1, 1)  →  "ac"
        b = Delete(1, 2)  →  "ac"
        → a' = NoOp,  b' = NoOp
        Vérif : S→a→b' = "ac"→NoOp= "ac"
                S→b→a' = "ac"→NoOp= "ac"  ✓
    """
    if a.pos < b.pos:
        return (a, Delete(b.pos - 1, b.site_id))

    if a.pos > b.pos:
        return (Delete(a.pos - 1, a.site_id), b)

    # Même position : même caractère supprimé → les deux deviennent NoOp
    return (NoOp(), NoOp())
