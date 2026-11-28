/**
 * Logique serveur Jupiter pour l'OT.
 * Miroir exact de ot/server.py :
 *   1. Réception d'une opération avec un numéro de révision r.
 *   2. Transformation contre toutes les opérations de l'historique depuis r.
 *   3. Application au document serveur.
 *   4. Ajout à l'historique.
 */

import { applyOp } from "./operations.js";
import { transform } from "./transform.js";

export class JupiterServer {
  constructor(doc = "", history = []) {
    this.doc = doc;
    this.history = Array.isArray(history) ? [...history] : [];
    this._clientIds = new Set();
  }

  get revision() {
    return this.history.length;
  }

  addClient(clientId) {
    this._clientIds.add(clientId);
  }

  removeClient(clientId) {
    this._clientIds.delete(clientId);
  }

  get clientIds() {
    return new Set(this._clientIds);
  }

  /**
   * Traite une opération reçue d'un client à la révision `revision`.
   * Retourne l'opération transformée prête à être diffusée aux autres clients.
   */
  receiveOp(op, revision, _clientId) {
    if (!Number.isInteger(revision) || revision < 0 || revision > this.history.length) {
      throw new RangeError(
        `Révision invalide : ${revision} (historique de taille ${this.history.length})`
      );
    }

    let transformedOp = op;
    for (let i = revision; i < this.history.length; i++) {
      const [nextOp] = transform(transformedOp, this.history[i]);
      transformedOp = nextOp;
    }

    this.doc = applyOp(this.doc, transformedOp);
    this.history.push(transformedOp);

    return transformedOp;
  }
}
