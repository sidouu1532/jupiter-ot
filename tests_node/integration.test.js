import test from "node:test";
import assert from "node:assert/strict";
import { io as ioClient } from "socket.io-client";

import { createApp } from "../server.js";
import { DocumentStore } from "../src/storage/documentStore.js";
import { JupiterClientState, computeOpsFromDiff } from "../public/js/ot.js";

function waitForEvent(socket, event) {
  return new Promise((resolve) => {
    socket.once(event, resolve);
  });
}

async function connectTestClient(baseUrl, docId, username) {
  const socket = ioClient(baseUrl, {
    transports: ["websocket"],
    forceNew: true,
    reconnection: false,
  });

  const state = new JupiterClientState();
  await waitForEvent(socket, "connect");

  const initPromise = waitForEvent(socket, "init");
  socket.emit("join_document", { docId, username });
  const initData = await initPromise;
  state.applyInit({
    doc: initData.doc,
    revision: initData.revision,
    siteId: initData.siteId,
  });

  socket.on("ack", () => {
    const next = state.receiveAck();
    if (next) {
      socket.emit("op", { docId, op: next.op, revision: next.revision });
    }
  });

  socket.on("remote_op", (data) => {
    state.receiveRemote(data.op);
  });

  const sendLocalOp = (op) => {
    const toSend = state.generateLocal(op);
    if (toSend) {
      socket.emit("op", { docId, op: toSend.op, revision: toSend.revision });
    }
  };

  return { socket, state, sendLocalOp };
}

test("Intégration : 3 clients distants convergent sur insertions et suppressions concurrentes", async () => {
  const store = new DocumentStore({ databaseUrl: "" });
  const { httpServer, sessions, shutdown } = await createApp({ store });

  await new Promise((resolve) => httpServer.listen(0, "127.0.0.1", resolve));
  const { port } = httpServer.address();
  const baseUrl = `http://127.0.0.1:${port}`;

  try {
    // 1. Création du document via API REST
    const createRes = await fetch(`${baseUrl}/api/documents`, { method: "POST" });
    assert.equal(createRes.status, 201);
    const { id: docId, url } = await createRes.json();
    assert.ok(url.endsWith(`/document/${docId}`));

    // 2. Connexion de 3 utilisateurs simultanés
    const c1 = await connectTestClient(baseUrl, docId, "Alice");
    const c2 = await connectTestClient(baseUrl, docId, "Bob");
    const c3 = await connectTestClient(baseUrl, docId, "Charlie");

    const session = sessions.get(docId);
    assert.equal(session.participants.size, 3);

    // 3. Insertions concurrentes depuis les 3 clients
    for (const [i, ch] of [..."ABC"].entries()) {
      c1.sendLocalOp({ type: "insert", pos: i, char: ch, site_id: c1.state.siteId });
    }
    for (const [i, ch] of [..."123"].entries()) {
      c2.sendLocalOp({ type: "insert", pos: i, char: ch, site_id: c2.state.siteId });
    }
    for (const [i, ch] of [..."xyz"].entries()) {
      c3.sendLocalOp({ type: "insert", pos: i, char: ch, site_id: c3.state.siteId });
    }

    // Attendre que toutes les opérations et ACK soient traités
    await new Promise((r) => setTimeout(r, 250));

    assert.equal(c1.state.stateName, "SYNCED");
    assert.equal(c2.state.stateName, "SYNCED");
    assert.equal(c3.state.stateName, "SYNCED");

    // Vérifier la convergence exacte des 3 clients et du serveur
    assert.equal(c1.state.doc, session.otServer.doc);
    assert.equal(c2.state.doc, session.otServer.doc);
    assert.equal(c3.state.doc, session.otServer.doc);
    assert.equal(session.otServer.doc.length, 9);

    // 4. Suppressions concurrentes sur le même texte
    c1.sendLocalOp({ type: "delete", pos: 0, site_id: c1.state.siteId });
    c2.sendLocalOp({ type: "delete", pos: 0, site_id: c2.state.siteId });
    c3.sendLocalOp({ type: "delete", pos: 4, site_id: c3.state.siteId });

    await new Promise((r) => setTimeout(r, 250));

    assert.equal(c1.state.doc, session.otServer.doc);
    assert.equal(c2.state.doc, session.otServer.doc);
    assert.equal(c3.state.doc, session.otServer.doc);
    // pos 0 supprimé par c1 et c2 -> compte pour 1 suppression, pos 4 par c3 -> 1 suppression => 9 - 2 = 7
    assert.equal(session.otServer.doc.length, 7);

    // 5. Déconnexion de c3 pendant que c1 édite, puis reconnexion de c3
    c3.socket.disconnect();
    await new Promise((r) => setTimeout(r, 100));
    assert.equal(session.participants.size, 2);

    c1.sendLocalOp({ type: "insert", pos: 0, char: "!", site_id: c1.state.siteId });
    await new Promise((r) => setTimeout(r, 150));

    const c3Reconnected = await connectTestClient(baseUrl, docId, "Charlie");
    assert.equal(c3Reconnected.state.doc, session.otServer.doc);
    assert.equal(c3Reconnected.state.doc[0], "!");

    c1.socket.disconnect();
    c2.socket.disconnect();
    c3Reconnected.socket.disconnect();
  } finally {
    await shutdown();
    httpServer.close();
  }
});

test("Persistance après redémarrage simulé avec DocumentStore partagé", async () => {
  const sharedStore = new DocumentStore({ databaseUrl: "" });

  // Premier serveur : création + édition
  const app1 = await createApp({ store: sharedStore });
  await new Promise((r) => app1.httpServer.listen(0, "127.0.0.1", r));
  const url1 = `http://127.0.0.1:${app1.httpServer.address().port}`;

  const res = await fetch(`${url1}/api/documents`, { method: "POST" });
  const { id: docId } = await res.json();

  const c1 = await connectTestClient(url1, docId, "Alice");
  c1.sendLocalOp({ type: "insert", pos: 0, char: "O", site_id: c1.state.siteId });
  c1.sendLocalOp({ type: "insert", pos: 1, char: "K", site_id: c1.state.siteId });
  await new Promise((r) => setTimeout(r, 150));
  c1.socket.disconnect();

  await app1.shutdown();
  app1.httpServer.close();

  // Second serveur : redémarrage avec le même store
  const app2 = await createApp({ store: sharedStore });
  await new Promise((r) => app2.httpServer.listen(0, "127.0.0.1", r));
  const url2 = `http://127.0.0.1:${app2.httpServer.address().port}`;

  const c2 = await connectTestClient(url2, docId, "Bob");
  assert.equal(c2.state.doc, "OK");
  assert.equal(c2.state.revision, 2);

  c2.socket.disconnect();
  await app2.shutdown();
  app2.httpServer.close();
});

test("Import de document via computeOpsFromDiff converge vers tous les clients", async () => {
  const store = new DocumentStore({ databaseUrl: "" });
  const { httpServer, sessions, shutdown } = await createApp({ store });

  await new Promise((r) => httpServer.listen(0, "127.0.0.1", r));
  const baseUrl = `http://127.0.0.1:${httpServer.address().port}`;

  try {
    const res = await fetch(`${baseUrl}/api/documents`, { method: "POST" });
    const { id: docId } = await res.json();

    const c1 = await connectTestClient(baseUrl, docId, "Alice");
    const c2 = await connectTestClient(baseUrl, docId, "Bob");

    const importedContent = "Bonjour Jupiter OT!\nLigne 2 du fichier importe.";
    const ops = computeOpsFromDiff(c1.state.doc, importedContent, c1.state.siteId);
    for (const op of ops) {
      c1.sendLocalOp(op);
    }

    await new Promise((r) => setTimeout(r, 300));

    const session = sessions.get(docId);
    assert.equal(c1.state.doc, importedContent);
    assert.equal(c2.state.doc, importedContent);
    assert.equal(session.otServer.doc, importedContent);

    c1.socket.disconnect();
    c2.socket.disconnect();
  } finally {
    await shutdown();
    httpServer.close();
  }
});
