/**
 * Validation des entrées et protection contre les abus.
 */

export const MAX_DOC_LENGTH = 500_000; // 500k caractères max par document (adaptation Render Free)
const DOC_ID_REGEX = /^[a-zA-Z0-9_-]{3,64}$/;

export function isValidDocId(docId) {
  return typeof docId === "string" && DOC_ID_REGEX.test(docId);
}

export function sanitizeUsername(raw) {
  if (typeof raw !== "string") return "Anonyme";
  const cleaned = raw.trim().replace(/[<>]/g, "").slice(0, 32);
  return cleaned || "Anonyme";
}

/**
 * Valide et normalise une opération OT reçue du client.
 * Force `site_id` à celui attribué par le serveur (anti-spoofing).
 */
export function validateAndNormalizeOp(rawOp, assignedSiteId) {
  if (!rawOp || typeof rawOp !== "object") {
    throw new Error("Opération manquante ou invalide.");
  }

  const { type } = rawOp;
  if (type === "noop") {
    return { type: "noop" };
  }

  const pos = Number(rawOp.pos);
  if (!Number.isInteger(pos) || pos < 0 || pos > MAX_DOC_LENGTH) {
    throw new Error(`Position invalide : ${rawOp.pos}`);
  }

  if (type === "insert") {
    if (typeof rawOp.char !== "string" || rawOp.char.length !== 1) {
      throw new Error("Insert requiert un caractère unique.");
    }
    return {
      type: "insert",
      pos,
      char: rawOp.char,
      site_id: assignedSiteId,
    };
  }

  if (type === "delete") {
    return {
      type: "delete",
      pos,
      site_id: assignedSiteId,
    };
  }

  throw new Error(`Type d'opération inconnu : ${type}`);
}

/**
 * Limiteur de débit simple par socket (fenêtre glissante 1 seconde).
 */
export class SocketRateLimiter {
  constructor(maxEventsPerSecond = 80) {
    this.maxEventsPerSecond = maxEventsPerSecond;
    this.timestamps = [];
  }

  allow() {
    const now = Date.now();
    const cutoff = now - 1000;
    while (this.timestamps.length > 0 && this.timestamps[0] < cutoff) {
      this.timestamps.shift();
    }
    if (this.timestamps.length >= this.maxEventsPerSecond) {
      return false;
    }
    this.timestamps.push(now);
    return true;
  }
}
