# -*- coding: utf-8 -*-
"""
Tests unitaires pour chaque paire de transformation OT.

Chaque test vérifie à la fois :
 - que la transformation produit les opérations attendues ;
 - que la propriété TP1 est satisfaite sur le document donné.
"""

import pytest

from ot.operations import Delete, Insert, NoOp, apply_op
from ot.transform import transform


# ======================================================================
# Utilitaire : vérification TP1 sur un exemple concret
# ======================================================================

def _assert_tp1(doc: str, a, b) -> None:
    """Vérifie TP1 : apply(apply(S,a),b') == apply(apply(S,b),a')."""
    a_prime, b_prime = transform(a, b)
    left = apply_op(apply_op(doc, a), b_prime)
    right = apply_op(apply_op(doc, b), a_prime)
    assert left == right, (
        f"TP1 violée !\n"
        f"  Doc   : {doc!r}\n"
        f"  a     : {a}\n"
        f"  b     : {b}\n"
        f"  a'    : {a_prime}\n"
        f"  b'    : {b_prime}\n"
        f"  S→a→b': {left!r}\n"
        f"  S→b→a': {right!r}"
    )


# ======================================================================
# Insert / Insert
# ======================================================================

class TestInsertInsert:
    """Tests de transform(Insert, Insert)."""

    def test_a_before_b(self) -> None:
        """a.pos(1) < b.pos(2) → a inchangé, b décalé à pos 3."""
        doc = "abc"
        a = Insert(1, 'X', site_id=1)
        b = Insert(2, 'Y', site_id=2)
        a_p, b_p = transform(a, b)

        assert a_p == Insert(1, 'X', 1)
        assert b_p == Insert(3, 'Y', 2)
        _assert_tp1(doc, a, b)
        # Résultat : "aXbYc"

    def test_a_after_b(self) -> None:
        """a.pos(2) > b.pos(0) → a décalé à pos 3, b inchangé."""
        doc = "abc"
        a = Insert(2, 'X', site_id=1)
        b = Insert(0, 'Y', site_id=2)
        a_p, b_p = transform(a, b)

        assert a_p == Insert(3, 'X', 1)
        assert b_p == Insert(0, 'Y', 2)
        _assert_tp1(doc, a, b)
        # Résultat : "YabXc"

    def test_same_pos_lower_site_wins(self) -> None:
        """pos égale (1) : site_id 1 < 2 → X s'insère avant Y."""
        doc = "abc"
        a = Insert(1, 'X', site_id=1)
        b = Insert(1, 'Y', site_id=2)
        a_p, b_p = transform(a, b)

        assert a_p == Insert(1, 'X', 1)
        assert b_p == Insert(2, 'Y', 2)
        _assert_tp1(doc, a, b)
        result = apply_op(apply_op(doc, a), b_p)
        assert result == "aXYbc"

    def test_same_pos_higher_site_shifts(self) -> None:
        """pos égale (1) : site_id 2 > 1 → X se décale, Y garde la pos."""
        doc = "abc"
        a = Insert(1, 'X', site_id=2)
        b = Insert(1, 'Y', site_id=1)
        a_p, b_p = transform(a, b)

        assert a_p == Insert(2, 'X', 2)
        assert b_p == Insert(1, 'Y', 1)
        _assert_tp1(doc, a, b)
        result = apply_op(apply_op(doc, a), b_p)
        assert result == "aYXbc"

    def test_beginning_of_doc(self) -> None:
        """Les deux insèrent au début : départage par site_id."""
        doc = "ab"
        a = Insert(0, 'X', site_id=1)
        b = Insert(0, 'Y', site_id=2)
        _assert_tp1(doc, a, b)

    def test_end_of_doc(self) -> None:
        """Les deux insèrent à la fin."""
        doc = "ab"
        a = Insert(2, 'X', site_id=1)
        b = Insert(2, 'Y', site_id=2)
        _assert_tp1(doc, a, b)

    def test_empty_doc(self) -> None:
        """Document vide : les deux insèrent à la position 0."""
        doc = ""
        a = Insert(0, 'A', site_id=1)
        b = Insert(0, 'B', site_id=2)
        _assert_tp1(doc, a, b)


# ======================================================================
# Insert / Delete
# ======================================================================

class TestInsertDelete:
    """Tests de transform(Insert, Delete)."""

    def test_insert_before_delete(self) -> None:
        """Insert(1) <= Delete(2) → delete décalé à 3."""
        doc = "abc"
        a = Insert(1, 'X', site_id=1)
        b = Delete(2, site_id=2)
        a_p, b_p = transform(a, b)

        assert a_p == Insert(1, 'X', 1)
        assert b_p == Delete(3, 2)
        _assert_tp1(doc, a, b)
        # Résultat : "aXb" (c supprimé)

    def test_insert_at_delete_pos(self) -> None:
        """Insert(1) <= Delete(1) → delete décalé à 2."""
        doc = "abc"
        a = Insert(1, 'X', site_id=1)
        b = Delete(1, site_id=2)
        a_p, b_p = transform(a, b)

        assert a_p == Insert(1, 'X', 1)
        assert b_p == Delete(2, 2)
        _assert_tp1(doc, a, b)
        # Résultat : "aXc" (b supprimé)

    def test_insert_after_delete(self) -> None:
        """Insert(2) > Delete(0) → insert décalé à 1."""
        doc = "abc"
        a = Insert(2, 'X', site_id=1)
        b = Delete(0, site_id=2)
        a_p, b_p = transform(a, b)

        assert a_p == Insert(1, 'X', 1)
        assert b_p == Delete(0, 2)
        _assert_tp1(doc, a, b)
        # Résultat : "bXc" (a supprimé)

    def test_insert_end_delete_last(self) -> None:
        """Insert en fin, delete du dernier caractère."""
        doc = "ab"
        a = Insert(2, 'X', site_id=1)
        b = Delete(1, site_id=2)
        _assert_tp1(doc, a, b)


# ======================================================================
# Delete / Insert  (symétrique)
# ======================================================================

class TestDeleteInsert:
    """Tests de transform(Delete, Insert)."""

    def test_delete_before_insert(self) -> None:
        """Delete(0) et Insert(2) : positions distantes."""
        doc = "abc"
        a = Delete(0, site_id=1)
        b = Insert(2, 'X', site_id=2)
        a_p, b_p = transform(a, b)

        # Après del(0), 'X' doit aller à pos 1 (décalé de -1)
        assert a_p == Delete(0, 1)
        assert b_p == Insert(1, 'X', 2)
        _assert_tp1(doc, a, b)
        # Résultat : "bXc"

    def test_delete_after_insert(self) -> None:
        """Delete(3) > Insert(1) : delete décalé à +1."""
        doc = "abcd"
        a = Delete(3, site_id=1)
        b = Insert(1, 'X', site_id=2)
        a_p, b_p = transform(a, b)

        assert a_p == Delete(4, 1)
        assert b_p == Insert(1, 'X', 2)
        _assert_tp1(doc, a, b)

    def test_delete_at_insert_pos(self) -> None:
        """Delete(1) et Insert(1) : même position."""
        doc = "abc"
        a = Delete(1, site_id=1)
        b = Insert(1, 'X', site_id=2)
        a_p, b_p = transform(a, b)

        # Insert est <= delete pos dans le cas symétrique
        # Après insert(1,'X'), delete cible est décalé à 2
        assert a_p == Delete(2, 1)
        assert b_p == Insert(1, 'X', 2)
        _assert_tp1(doc, a, b)


# ======================================================================
# Delete / Delete
# ======================================================================

class TestDeleteDelete:
    """Tests de transform(Delete, Delete)."""

    def test_a_before_b(self) -> None:
        """Delete(0) < Delete(2) → b décalé à 1."""
        doc = "abc"
        a = Delete(0, site_id=1)
        b = Delete(2, site_id=2)
        a_p, b_p = transform(a, b)

        assert a_p == Delete(0, 1)
        assert b_p == Delete(1, 2)
        _assert_tp1(doc, a, b)
        # Résultat : "b"

    def test_a_after_b(self) -> None:
        """Delete(2) > Delete(0) → a décalé à 1."""
        doc = "abc"
        a = Delete(2, site_id=1)
        b = Delete(0, site_id=2)
        a_p, b_p = transform(a, b)

        assert a_p == Delete(1, 1)
        assert b_p == Delete(0, 2)
        _assert_tp1(doc, a, b)
        # Résultat : "b"

    def test_same_position_becomes_noop(self) -> None:
        """Même position → les deux deviennent NoOp."""
        doc = "abc"
        a = Delete(1, site_id=1)
        b = Delete(1, site_id=2)
        a_p, b_p = transform(a, b)

        assert isinstance(a_p, NoOp)
        assert isinstance(b_p, NoOp)
        _assert_tp1(doc, a, b)
        # Résultat : "ac"

    def test_adjacent_positions(self) -> None:
        """Positions adjacentes (0 et 1)."""
        doc = "abc"
        a = Delete(0, site_id=1)
        b = Delete(1, site_id=2)
        _assert_tp1(doc, a, b)
        # Résultat : "c"


# ======================================================================
# NoOp
# ======================================================================

class TestNoOp:
    """Tests impliquant NoOp."""

    def test_noop_with_insert(self) -> None:
        a, b = NoOp(), Insert(1, 'X', 2)
        a_p, b_p = transform(a, b)
        assert isinstance(a_p, NoOp)
        assert b_p == b

    def test_insert_with_noop(self) -> None:
        a, b = Insert(1, 'X', 1), NoOp()
        a_p, b_p = transform(a, b)
        assert a_p == a
        assert isinstance(b_p, NoOp)

    def test_noop_with_delete(self) -> None:
        a, b = NoOp(), Delete(0, 2)
        a_p, b_p = transform(a, b)
        assert isinstance(a_p, NoOp)
        assert b_p == b

    def test_noop_noop(self) -> None:
        a, b = NoOp(), NoOp()
        a_p, b_p = transform(a, b)
        assert isinstance(a_p, NoOp)
        assert isinstance(b_p, NoOp)

    def test_noop_tp1(self) -> None:
        """TP1 avec NoOp sur un document réel."""
        doc = "hello"
        _assert_tp1(doc, NoOp(), Insert(3, 'X', 1))
        _assert_tp1(doc, Delete(2, 1), NoOp())


# ======================================================================
# apply_op — cas limites
# ======================================================================

class TestApplyOp:
    """Tests de la fonction apply_op."""

    def test_insert_at_start(self) -> None:
        assert apply_op("abc", Insert(0, 'Z', 1)) == "Zabc"

    def test_insert_at_end(self) -> None:
        assert apply_op("abc", Insert(3, 'Z', 1)) == "abcZ"

    def test_insert_in_empty_doc(self) -> None:
        assert apply_op("", Insert(0, 'A', 1)) == "A"

    def test_delete_first(self) -> None:
        assert apply_op("abc", Delete(0, 1)) == "bc"

    def test_delete_last(self) -> None:
        assert apply_op("abc", Delete(2, 1)) == "ab"

    def test_delete_single_char(self) -> None:
        assert apply_op("X", Delete(0, 1)) == ""

    def test_noop_unchanged(self) -> None:
        assert apply_op("abc", NoOp()) == "abc"

    def test_insert_pos_out_of_bounds(self) -> None:
        with pytest.raises(ValueError):
            apply_op("ab", Insert(5, 'X', 1))

    def test_delete_pos_out_of_bounds(self) -> None:
        with pytest.raises(ValueError):
            apply_op("ab", Delete(5, 1))

    def test_delete_on_empty_doc(self) -> None:
        with pytest.raises(ValueError):
            apply_op("", Delete(0, 1))

    def test_insert_negative_pos(self) -> None:
        with pytest.raises(ValueError):
            Insert(-1, 'X', 1)

    def test_insert_multi_char(self) -> None:
        with pytest.raises(ValueError):
            Insert(0, 'AB', 1)
