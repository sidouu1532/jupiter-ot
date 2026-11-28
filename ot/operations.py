# -*- coding: utf-8 -*-
"""
Moteur d'opérations pour l'éditeur collaboratif OT.

Définit les trois types d'opérations (Insert, Delete, NoOp)
et la fonction apply_op() pour les appliquer à un document.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Union


# ---------------------------------------------------------------------------
# Types d'opérations
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Insert:
    """Insertion d'un caractère *char* à la position *pos*.

    Attributs :
        pos      – indice d'insertion (0 = début du document).
        char     – caractère unique à insérer.
        site_id  – identifiant du site émetteur (pour le départage).
    """
    pos: int
    char: str
    site_id: int

    def __post_init__(self) -> None:
        if len(self.char) != 1:
            raise ValueError(
                f"Insert attend un seul caractère, reçu : {self.char!r}"
            )
        if self.pos < 0:
            raise ValueError(f"Position négative interdite : {self.pos}")


@dataclass(frozen=True, slots=True)
class Delete:
    """Suppression du caractère situé à la position *pos*.

    Attributs :
        pos      – indice du caractère à supprimer.
        site_id  – identifiant du site émetteur.
    """
    pos: int
    site_id: int

    def __post_init__(self) -> None:
        if self.pos < 0:
            raise ValueError(f"Position négative interdite : {self.pos}")


@dataclass(frozen=True, slots=True)
class NoOp:
    """Opération neutre — aucun effet sur le document."""


# Type union regroupant toutes les opérations possibles
Operation = Union[Insert, Delete, NoOp]


# ---------------------------------------------------------------------------
# Application d'une opération à un document
# ---------------------------------------------------------------------------

def apply_op(doc: str, op: Operation) -> str:
    """Applique *op* au document *doc* et renvoie le document résultant.

    Args:
        doc : chaîne de caractères représentant le document courant.
        op  : opération à appliquer.

    Returns:
        Le document après application de l'opération.

    Raises:
        ValueError : position hors limites pour le document.
        TypeError  : type d'opération inconnu.
    """
    if isinstance(op, Insert):
        if op.pos > len(doc):
            raise ValueError(
                f"Position d'insertion {op.pos} hors limites "
                f"(document de longueur {len(doc)})"
            )
        return doc[:op.pos] + op.char + doc[op.pos:]

    if isinstance(op, Delete):
        if op.pos >= len(doc):
            raise ValueError(
                f"Position de suppression {op.pos} hors limites "
                f"(document de longueur {len(doc)})"
            )
        return doc[:op.pos] + doc[op.pos + 1:]

    if isinstance(op, NoOp):
        return doc

    raise TypeError(f"Type d'opération inconnu : {type(op)}")
