/**
 * Moteur d'opérations pour l'éditeur collaboratif OT (Jupiter).
 * Miroir exact de ot/operations.py : Insert, Delete, NoOp et applyOp().
 */

export function createInsert(pos, char, siteId) {
  if (typeof char !== "string" || char.length !== 1) {
    throw new Error(`Insert attend un seul caractère, reçu : ${JSON.stringify(char)}`);
  }
  if (!Number.isInteger(pos) || pos < 0) {
    throw new Error(`Position négative ou invalide interdite : ${pos}`);
  }
  return { type: "insert", pos, char, site_id: siteId };
}

export function createDelete(pos, siteId) {
  if (!Number.isInteger(pos) || pos < 0) {
    throw new Error(`Position négative ou invalide interdite : ${pos}`);
  }
  return { type: "delete", pos, site_id: siteId };
}

export function createNoOp() {
  return { type: "noop" };
}

/**
 * Applique une opération OT au document `doc` et renvoie le document résultant.
 */
export function applyOp(doc, op) {
  if (!op || typeof op !== "object") {
    throw new TypeError(`Opération invalide : ${op}`);
  }

  if (op.type === "insert") {
    if (op.pos < 0 || op.pos > doc.length) {
      throw new RangeError(
        `Position d'insertion ${op.pos} hors limites (document de longueur ${doc.length})`
      );
    }
    return doc.slice(0, op.pos) + op.char + doc.slice(op.pos);
  }

  if (op.type === "delete") {
    if (op.pos < 0 || op.pos >= doc.length) {
      throw new RangeError(
        `Position de suppression ${op.pos} hors limites (document de longueur ${doc.length})`
      );
    }
    return doc.slice(0, op.pos) + doc.slice(op.pos + 1);
  }

  if (op.type === "noop") {
    return doc;
  }

  throw new TypeError(`Type d'opération inconnu : ${op.type}`);
}
