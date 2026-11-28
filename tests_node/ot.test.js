import test from "node:test";
import assert from "node:assert/strict";

import { applyOp, createDelete, createInsert, createNoOp } from "../src/ot/operations.js";
import { transform } from "../src/ot/transform.js";
import { JupiterServer } from "../src/ot/jupiterServer.js";
import { JupiterClientState } from "../public/js/ot.js";

test("applyOp gère insert, delete, noop et les bornes", () => {
  assert.equal(applyOp("abc", createInsert(1, "X", 1)), "aXbc");
  assert.equal(applyOp("abc", createDelete(1, 1)), "ac");
  assert.equal(applyOp("abc", createNoOp()), "abc");
  assert.throws(() => applyOp("abc", createInsert(4, "X", 1)), RangeError);
  assert.throws(() => applyOp("abc", createDelete(3, 1)), RangeError);
});

test("transform satisfait TP1 pour toutes les paires de base", () => {
  const doc = "abcd";
  const cases = [
    [createInsert(1, "X", 1), createInsert(3, "Y", 2)],
    [createInsert(2, "X", 1), createInsert(2, "Y", 2)],
    [createInsert(1, "X", 1), createDelete(2, 2)],
    [createInsert(3, "X", 1), createDelete(0, 2)],
    [createDelete(1, 1), createInsert(1, "Y", 2)],
    [createDelete(0, 1), createDelete(2, 2)],
    [createDelete(1, 1), createDelete(1, 2)],
  ];

  for (const [a, b] of cases) {
    const [aPrime, bPrime] = transform(a, b);
    const left = applyOp(applyOp(doc, a), bPrime);
    const right = applyOp(applyOp(doc, b), aPrime);
    assert.equal(left, right);
  }
});

test("TP1 fuzzing sur 1000 paires aléatoires", () => {
  const chars = "abcdefghijklmnopqrstuvwxyz";
  for (let i = 0; i < 1000; i++) {
    const len = 5 + (i % 15);
    let doc = "";
    for (let k = 0; k < len; k++) {
      doc += chars[(i + k) % chars.length];
    }

    const makeRandomOp = (siteId) => {
      if (doc.length === 0 || (i + siteId) % 2 === 0) {
        const pos = Math.floor(Math.random() * (doc.length + 1));
        const ch = chars[Math.floor(Math.random() * chars.length)];
        return createInsert(pos, ch, siteId);
      }
      const pos = Math.floor(Math.random() * doc.length);
      return createDelete(pos, siteId);
    };

    const a = makeRandomOp(1);
    const b = makeRandomOp(2);
    const [aPrime, bPrime] = transform(a, b);

    const left = applyOp(applyOp(doc, a), bPrime);
    const right = applyOp(applyOp(doc, b), aPrime);
    assert.equal(left, right);
  }
});

test("JupiterClientState transitions SYNCED -> AWAITING_ACK -> AWAITING_WITH_BUFFER", () => {
  const client = new JupiterClientState();
  client.applyInit({ doc: "hi", revision: 0, siteId: 1 });
  assert.equal(client.stateName, "SYNCED");

  const first = client.generateLocal(createInsert(2, "!", 1));
  assert.ok(first);
  assert.equal(client.stateName, "AWAITING_ACK");

  const second = client.generateLocal(createInsert(3, "?", 1));
  assert.equal(second, null);
  assert.equal(client.stateName, "AWAITING_WITH_BUFFER");

  // Réception d'une opération distante pendant l'attente
  const applied = client.receiveRemote(createInsert(0, ">", 2));
  assert.equal(applied.pos, 0);
  assert.equal(client.doc, ">hi!?");
  assert.equal(client.revision, 1);

  // ACK de la première op -> envoi de la seconde
  const nextToSend = client.receiveAck();
  assert.ok(nextToSend);
  assert.equal(nextToSend.revision, 2);
  assert.equal(client.stateName, "AWAITING_ACK");

  const done = client.receiveAck();
  assert.equal(done, null);
  assert.equal(client.stateName, "SYNCED");
});

test("JupiterServer ordonne et transforme les opérations concurrentes", () => {
  const server = new JupiterServer("abc");
  const op1 = server.receiveOp(createInsert(0, "1", 1), 0, 1);
  const op2 = server.receiveOp(createInsert(3, "2", 2), 0, 2);
  assert.equal(op1.pos, 0);
  assert.equal(op2.pos, 4);
  assert.equal(server.doc, "1abc2");
  assert.equal(server.revision, 2);
});
