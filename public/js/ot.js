/**
 * Moteur Jupiter OT côté client (Navigateur).
 * Miroir exact de src/ot/operations.js et src/ot/transform.js.
 */

export function applyOp(doc, op) {
  if (op.type === "insert") {
    return doc.slice(0, op.pos) + op.char + doc.slice(op.pos);
  }
  if (op.type === "delete") {
    return doc.slice(0, op.pos) + doc.slice(op.pos + 1);
  }
  return doc;
}

export function transform(a, b) {
  if (a.type === "noop" || b.type === "noop") {
    return [a, b];
  }
  if (a.type === "insert" && b.type === "insert") {
    if (a.pos < b.pos) return [a, { ...b, pos: b.pos + 1 }];
    if (a.pos > b.pos) return [{ ...a, pos: a.pos + 1 }, b];
    if (a.site_id < b.site_id) return [a, { ...b, pos: b.pos + 1 }];
    return [{ ...a, pos: a.pos + 1 }, b];
  }
  if (a.type === "insert" && b.type === "delete") {
    if (a.pos <= b.pos) return [a, { ...b, pos: b.pos + 1 }];
    return [{ ...a, pos: a.pos - 1 }, b];
  }
  if (a.type === "delete" && b.type === "insert") {
    const [bPrime, aPrime] = transform(b, a);
    return [aPrime, bPrime];
  }
  if (a.type === "delete" && b.type === "delete") {
    if (a.pos < b.pos) return [a, { ...b, pos: b.pos - 1 }];
    if (a.pos > b.pos) return [{ ...a, pos: a.pos - 1 }, b];
    return [{ type: "noop" }, { type: "noop" }];
  }
  throw new Error(`Types d'opérations inconnus : ${a.type}, ${b.type}`);
}

export function adjustSelection(selStart, selEnd, op) {
  if (op.type === "insert") {
    return [
      op.pos <= selStart ? selStart + 1 : selStart,
      op.pos <= selEnd ? selEnd + 1 : selEnd,
    ];
  }
  if (op.type === "delete") {
    return [
      op.pos < selStart ? Math.max(0, selStart - 1) : selStart,
      op.pos < selEnd ? Math.max(0, selEnd - 1) : selEnd,
    ];
  }
  return [selStart, selEnd];
}

export function computeOpsFromDiff(oldText, newText, siteId) {
  let prefix = 0;
  const minLen = Math.min(oldText.length, newText.length);
  while (prefix < minLen && oldText[prefix] === newText[prefix]) {
    prefix++;
  }

  let oldSuffix = oldText.length;
  let newSuffix = newText.length;
  while (
    oldSuffix > prefix &&
    newSuffix > prefix &&
    oldText[oldSuffix - 1] === newText[newSuffix - 1]
  ) {
    oldSuffix--;
    newSuffix--;
  }

  const ops = [];
  const delCount = oldSuffix - prefix;
  for (let i = 0; i < delCount; i++) {
    ops.push({ type: "delete", pos: prefix, site_id: siteId });
  }
  const inserted = newText.slice(prefix, newSuffix);
  for (let i = 0; i < inserted.length; i++) {
    ops.push({
      type: "insert",
      pos: prefix + i,
      char: inserted[i],
      site_id: siteId,
    });
  }
  return ops;
}

/**
 * Machine à états Jupiter côté client :
 *   SYNCED -> AWAITING_ACK -> AWAITING_WITH_BUFFER
 */
export class JupiterClientState {
  constructor() {
    this.siteId = null;
    this.doc = "";
    this.revision = 0;
    this.pending = null;
    this.buffer = [];
  }

  get stateName() {
    if (this.pending === null) return "SYNCED";
    if (this.buffer.length === 0) return "AWAITING_ACK";
    return "AWAITING_WITH_BUFFER";
  }

  applyInit({ doc, revision, siteId }) {
    this.siteId = siteId;
    this.doc = doc;
    this.revision = revision;
    this.pending = null;
    this.buffer = [];
  }

  /**
   * Génère une opération locale et retourne l'opération à envoyer immédiatement
   * (ou null si elle est mise en tampon).
   */
  generateLocal(op) {
    this.doc = applyOp(this.doc, op);
    if (this.pending === null) {
      this.pending = op;
      return { op, revision: this.revision };
    }
    this.buffer.push(op);
    return null;
  }

  /**
   * Traite un ACK du serveur et retourne la prochaine opération du tampon à envoyer (ou null).
   */
  receiveAck() {
    this.revision += 1;
    if (this.buffer.length > 0) {
      this.pending = this.buffer.shift();
      return { op: this.pending, revision: this.revision };
    }
    this.pending = null;
    return null;
  }

  /**
   * Transforme une opération distante contre `pending` puis `buffer`,
   * l'applique à `doc` et incrémente `revision`.
   */
  receiveRemote(remoteOp) {
    let op = remoteOp;
    if (this.pending !== null) {
      [this.pending, op] = transform(this.pending, op);
    }
    const nextBuffer = [];
    for (const bufOp of this.buffer) {
      const [bPrime, opPrime] = transform(bufOp, op);
      nextBuffer.push(bPrime);
      op = opPrime;
    }
    this.buffer = nextBuffer;
    this.doc = applyOp(this.doc, op);
    this.revision += 1;
    return op;
  }
}
