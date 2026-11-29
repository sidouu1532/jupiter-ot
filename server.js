import http from "node:http";
import crypto from "node:crypto";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import express from "express";
import rateLimit from "express-rate-limit";
import helmet from "helmet";
import { Server as SocketIOServer } from "socket.io";

import { JupiterServer } from "./src/ot/jupiterServer.js";
import { DocumentStore } from "./src/storage/documentStore.js";
import {
  MAX_DOC_LENGTH,
  SocketRateLimiter,
  isValidDocId,
  sanitizeUsername,
  validateAndNormalizeOp,
} from "./src/security/validation.js";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const PUBLIC_DIR = path.join(__dirname, "public");

export async function createApp({
  store = new DocumentStore(),
  allowedOrigins = parseAllowedOrigins(process.env.ALLOWED_ORIGINS),
} = {}) {
  await store.init();

  const app = express();
  app.set("trust proxy", 1);

  app.use(
    helmet({
      contentSecurityPolicy: {
        directives: {
          defaultSrc: ["'self'"],
          scriptSrc: ["'self'"],
          styleSrc: ["'self'", "'unsafe-inline'"],
          connectSrc: ["'self'", "ws:", "wss:"],
        },
      },
    })
  );

  app.use(express.json({ limit: "32kb" }));

  const apiLimiter = rateLimit({
    windowMs: 60 * 1000,
    max: 120,
    standardHeaders: true,
    legacyHeaders: false,
    message: { error: "Trop de requêtes, veuillez réessayer dans une minute." },
  });
  app.use("/api/", apiLimiter);

  app.use(express.static(PUBLIC_DIR));

  // Sessions actives en mémoire : docId -> { otServer, participants, nextSiteId, saveTimer }
  const sessions = new Map();
  const loadingSessions = new Map();

  async function getOrLoadSession(docId) {
    if (sessions.has(docId)) {
      return sessions.get(docId);
    }
    if (loadingSessions.has(docId)) {
      return loadingSessions.get(docId);
    }

    const promise = (async () => {
      const record = await store.getOrCreateDocument(docId);
      const otServer = new JupiterServer(record.content, record.history);
      const session = {
        docId,
        otServer,
        participants: new Map(), // socket.id -> { socketId, siteId, username }
        nextSiteId: 1,
        saveTimer: null,
      };
      sessions.set(docId, session);
      return session;
    })();

    loadingSessions.set(docId, promise);
    try {
      return await promise;
    } finally {
      loadingSessions.delete(docId);
    }
  }

  async function flushSave(session) {
    if (session.saveTimer) {
      clearTimeout(session.saveTimer);
      session.saveTimer = null;
    }
    try {
      await store.saveDocument(
        session.docId,
        session.otServer.doc,
        session.otServer.history
      );
    } catch (err) {
      console.error(`[Storage] Erreur sauvegarde ${session.docId}:`, err.message);
    }
  }

  function scheduleSave(session) {
    if (session.saveTimer) {
      clearTimeout(session.saveTimer);
    }
    session.saveTimer = setTimeout(() => {
      flushSave(session);
    }, 400);
  }

  function getParticipantsList(session) {
    return Array.from(session.participants.values()).map((p) => ({
      siteId: p.siteId,
      username: p.username,
    }));
  }

  // ── Routes HTTP ──────────────────────────────────────────────────────────

  app.get("/health", (_req, res) => {
    res.json({
      status: "ok",
      storage: store.mode,
      activeDocuments: sessions.size,
      uptimeSeconds: Math.round(process.uptime()),
    });
  });

  app.post("/api/documents", async (_req, res) => {
    try {
      const id = crypto.randomBytes(4).toString("hex");
      await store.createDocument(id, "");
      res.status(201).json({ id, url: `/document/${id}` });
    } catch (err) {
      console.error("[API] Erreur création document:", err);
      res.status(500).json({ error: "Impossible de créer le document." });
    }
  });

  app.get("/api/documents/:id", async (req, res) => {
    const { id } = req.params;
    if (!isValidDocId(id)) {
      return res.status(400).json({ error: "Identifiant de document invalide." });
    }
    try {
      const doc = await store.getDocument(id);
      if (!doc) {
        return res.status(404).json({ error: "Document introuvable." });
      }
      return res.json({
        id: doc.id,
        revision: doc.history.length,
        length: doc.content.length,
        updatedAt: doc.updatedAt,
      });
    } catch (err) {
      console.error("[API] Erreur lecture document:", err);
      return res.status(500).json({ error: "Erreur serveur." });
    }
  });

  app.get("/", (_req, res) => {
    res.sendFile(path.join(PUBLIC_DIR, "index.html"));
  });

  app.get("/document/:id", (req, res) => {
    const { id } = req.params;
    if (!isValidDocId(id)) {
      return res
        .status(400)
        .send("Identifiant de document invalide (3 à 64 caractères alphanumériques, - ou _).");
    }
    return res.sendFile(path.join(PUBLIC_DIR, "document.html"));
  });

  // ── Serveur HTTP + Socket.IO ─────────────────────────────────────────────

  const httpServer = http.createServer(app);

  const io = new SocketIOServer(httpServer, {
    cors: {
      origin: (origin, callback) => {
        if (!origin || allowedOrigins.length === 0 || allowedOrigins.includes(origin)) {
          return callback(null, true);
        }
        return callback(new Error("Origine non autorisée par CORS."));
      },
      methods: ["GET", "POST"],
    },
    pingTimeout: 20_000,
    pingInterval: 10_000,
  });

  io.on("connection", (socket) => {
    const rateLimiter = new SocketRateLimiter(500);
    let currentDocId = null;
    let currentSiteId = null;
    let currentUsername = "Anonyme";

    async function leaveCurrentDocument() {
      if (!currentDocId) return;
      const session = sessions.get(currentDocId);
      socket.leave(`doc:${currentDocId}`);
      if (session) {
        session.participants.delete(socket.id);
        if (currentSiteId !== null) {
          session.otServer.removeClient(currentSiteId);
        }
        io.to(`doc:${currentDocId}`).emit("participants_update", {
          participants: getParticipantsList(session),
        });
        if (session.participants.size === 0) {
          await flushSave(session);
        }
      }
      currentDocId = null;
      currentSiteId = null;
    }

    socket.on("join_document", async (payload = {}) => {
      try {
        const { docId, username } = payload;
        if (!isValidDocId(docId)) {
          socket.emit("ot_error", { message: "Identifiant de document invalide." });
          return;
        }

        if (currentDocId && currentDocId !== docId) {
          await leaveCurrentDocument();
        }

        const session = await getOrLoadSession(docId);

        if (currentDocId !== docId) {
          currentDocId = docId;
          currentSiteId = session.nextSiteId++;
          currentUsername = sanitizeUsername(username);
          session.participants.set(socket.id, {
            socketId: socket.id,
            siteId: currentSiteId,
            username: currentUsername,
          });
          session.otServer.addClient(currentSiteId);
          socket.join(`doc:${docId}`);
        }

        socket.emit("init", {
          docId,
          doc: session.otServer.doc,
          revision: session.otServer.revision,
          siteId: currentSiteId,
          clientId: socket.id,
          participants: getParticipantsList(session),
        });

        io.to(`doc:${docId}`).emit("participants_update", {
          participants: getParticipantsList(session),
        });
      } catch (err) {
        console.error("[Socket.IO] Erreur join_document:", err);
        socket.emit("ot_error", { message: "Impossible de rejoindre le document." });
      }
    });

    socket.on("op", (payload = {}) => {
      if (!rateLimiter.allow()) {
        socket.emit("ot_error", { message: "Débit d'opérations trop élevé." });
        return;
      }

      if (!currentDocId || currentSiteId === null) {
        socket.emit("ot_error", { message: "Vous n'êtes connecté à aucun document." });
        return;
      }

      const session = sessions.get(currentDocId);
      if (!session) {
        socket.emit("ot_error", { message: "Session document introuvable." });
        return;
      }

      try {
        const revision = Number(payload.revision);
        if (!Number.isInteger(revision)) {
          throw new Error("Numéro de révision invalide.");
        }

        const normalizedOp = validateAndNormalizeOp(payload.op, currentSiteId);

        if (
          normalizedOp.type === "insert" &&
          session.otServer.doc.length >= MAX_DOC_LENGTH
        ) {
          throw new Error("Taille maximale du document atteinte.");
        }

        const transformedOp = session.otServer.receiveOp(
          normalizedOp,
          revision,
          currentSiteId
        );
        const newRevision = session.otServer.revision;

        socket.emit("ack", { revision: newRevision });

        socket.to(`doc:${currentDocId}`).emit("remote_op", {
          op: transformedOp,
          revision: newRevision,
          siteId: currentSiteId,
          username: currentUsername,
        });

        scheduleSave(session);
      } catch (err) {
        socket.emit("ot_error", {
          message: err.message || "Opération rejetée.",
          requiresResync: true,
        });
      }
    });

    socket.on("resync", () => {
      if (!currentDocId || currentSiteId === null) return;
      const session = sessions.get(currentDocId);
      if (!session) return;
      socket.emit("init", {
        docId: currentDocId,
        doc: session.otServer.doc,
        revision: session.otServer.revision,
        siteId: currentSiteId,
        clientId: socket.id,
        participants: getParticipantsList(session),
      });
    });

    socket.on("disconnect", () => {
      leaveCurrentDocument();
    });
  });

  async function shutdown() {
    for (const session of sessions.values()) {
      await flushSave(session);
    }
    await new Promise((resolve) => io.close(resolve));
    await store.close();
  }

  return { app, httpServer, io, store, sessions, shutdown };
}

function parseAllowedOrigins(raw) {
  if (!raw || typeof raw !== "string") return [];
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

// Démarrage direct lorsque exécuté via `node server.js` / `npm start`
const isDirectRun =
  process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;

if (isDirectRun) {
  const PORT = Number(process.env.PORT) || 3000;
  const HOST = "0.0.0.0";

  createApp()
    .then(({ httpServer, store, shutdown }) => {
      httpServer.listen(PORT, HOST, () => {
        console.log(
          `[Jupiter OT] Serveur démarré sur http://${HOST}:${PORT} (stockage: ${store.mode})`
        );
      });

      const handleSignal = async (signal) => {
        console.log(`[Jupiter OT] Signal ${signal} reçu, arrêt propre...`);
        await shutdown();
        process.exit(0);
      };

      process.on("SIGINT", () => handleSignal("SIGINT"));
      process.on("SIGTERM", () => handleSignal("SIGTERM"));
    })
    .catch((err) => {
      console.error("[Jupiter OT] Échec du démarrage :", err);
      process.exit(1);
    });
}
