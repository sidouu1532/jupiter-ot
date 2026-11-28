/**
 * Fonctions de transformation opérationnelle (OT) — propriété TP1.
 * Miroir exact de ot/transform.py : transform(a, b) -> [a', b']
 * tel que applyOp(applyOp(S, a), b') === applyOp(applyOp(S, b), a').
 */

export function transform(a, b) {
  if (a.type === "noop" || b.type === "noop") {
    return [a, b];
  }

  if (a.type === "insert" && b.type === "insert") {
    return transformInsertInsert(a, b);
  }

  if (a.type === "insert" && b.type === "delete") {
    return transformInsertDelete(a, b);
  }

  if (a.type === "delete" && b.type === "insert") {
    const [bPrime, aPrime] = transformInsertDelete(b, a);
    return [aPrime, bPrime];
  }

  if (a.type === "delete" && b.type === "delete") {
    return transformDeleteDelete(a, b);
  }

  throw new TypeError(`Types d'opérations non supportés : ${a.type}, ${b.type}`);
}

function transformInsertInsert(a, b) {
  if (a.pos < b.pos) {
    return [a, { ...b, pos: b.pos + 1 }];
  }
  if (a.pos > b.pos) {
    return [{ ...a, pos: a.pos + 1 }, b];
  }
  // Égalité de position : départage déterministe par site_id
  if (a.site_id < b.site_id) {
    return [a, { ...b, pos: b.pos + 1 }];
  }
  return [{ ...a, pos: a.pos + 1 }, b];
}

function transformInsertDelete(a, b) {
  if (a.pos <= b.pos) {
    return [a, { ...b, pos: b.pos + 1 }];
  }
  return [{ ...a, pos: a.pos - 1 }, b];
}

function transformDeleteDelete(a, b) {
  if (a.pos < b.pos) {
    return [a, { ...b, pos: b.pos - 1 }];
  }
  if (a.pos > b.pos) {
    return [{ ...a, pos: a.pos - 1 }, b];
  }
  // Même position : les deux deviennent NoOp
  return [{ type: "noop" }, { type: "noop" }];
}
