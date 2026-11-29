import {
  JupiterClientState,
  adjustSelection,
  computeOpsFromDiff,
} from "/js/ot.js";

const docIdMatch = window.location.pathname.match(/\/document\/([a-zA-Z0-9_-]+)/);
const docId = docIdMatch ? docIdMatch[1] : null;

const docIdLabel = document.getElementById("doc-id-label");
const exportBtn = document.getElementById("export-btn");
const importBtn = document.getElementById("import-btn");
const importFileInput = document.getElementById("import-file-input");
const copyLinkBtn = document.getElementById("copy-link-btn");
const coldStartBanner = document.getElementById("cold-start-banner");
const errorBanner = document.getElementById("error-banner");
const statusBadge = document.getElementById("status-badge");
const revLabel = document.getElementById("rev-label");
const siteLabel = document.getElementById("site-label");
const charCount = document.getElementById("char-count");
const editorEl = document.getElementById("editor");
const logEl = document.getElementById("log");
const participantsCount = document.getElementById("participants-count");
const participantsList = document.getElementById("participants-list");
const usernameEdit = document.getElementById("username-edit");
const reconnectNameBtn = document.getElementById("reconnect-name-btn");

docIdLabel.textContent = docId || "Inconnu";

const savedName = localStorage.getItem("jupiter_ot_username") || "Anonyme";
usernameEdit.value = savedName;

const client = new JupiterClientState();
let connected = false;

function log(msg) {
  const ts = new Date().toLocaleTimeString("fr-FR", { hour12: false });
  logEl.textContent = `[${ts}] ${msg}\n` + logEl.textContent.slice(0, 2000);
}

function updateUI(overrideStatus = null) {
  const st = overrideStatus || (connected ? client.stateName : "OFFLINE");
  statusBadge.textContent = st;
  statusBadge.className = `badge ${st}`;
  revLabel.textContent = `rév: ${client.revision}`;
  siteLabel.textContent = `site_id: ${client.siteId ?? "-"}`;
  charCount.textContent = `${client.doc.length} caractères`;
}

function renderParticipants(participants) {
  participantsCount.textContent = String(participants.length);
  participantsList.innerHTML = "";
  for (const p of participants) {
    const li = document.createElement("li");
    const isMe = p.siteId === client.siteId;
    const nameSpan = document.createElement("span");
    nameSpan.textContent = isMe ? `${p.username} (vous)` : p.username;
    const idSpan = document.createElement("span");
    idSpan.style.color = "var(--muted)";
    idSpan.textContent = `#${p.siteId}`;
    li.appendChild(nameSpan);
    li.appendChild(idSpan);
    participantsList.appendChild(li);
  }
}

copyLinkBtn.addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(window.location.href);
    copyLinkBtn.textContent = "Lien copié !";
    setTimeout(() => {
      copyLinkBtn.textContent = "Copier le lien de partage";
    }, 2000);
  } catch {
    prompt("Copiez ce lien :", window.location.href);
  }
});

exportBtn.addEventListener("click", () => {
  const blob = new Blob([client.doc], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${docId || "document"}.txt`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  log(`Document exporté (${client.doc.length} caractères)`);
});

importBtn.addEventListener("click", () => {
  if (!connected || client.siteId === null) {
    errorBanner.textContent = "Connectez-vous au document avant d'importer un fichier.";
    errorBanner.classList.remove("hidden");
    return;
  }
  importFileInput.value = "";
  importFileInput.click();
});

importFileInput.addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;

  if (file.size > 500_000) {
    errorBanner.textContent = "Fichier trop volumineux (maximum 500 Ko).";
    errorBanner.classList.remove("hidden");
    return;
  }

  try {
    const rawText = await file.text();
    const normalizedText = rawText.replace(/\r\n/g, "\n");
    if (normalizedText.length > 500_000) {
      errorBanner.textContent = "Contenu trop long (maximum 500 000 caractères).";
      errorBanner.classList.remove("hidden");
      return;
    }

    errorBanner.classList.add("hidden");
    const ops = computeOpsFromDiff(client.doc, normalizedText, client.siteId);
    for (const op of ops) {
      const toSend = client.generateLocal(op);
      if (toSend) {
        socket.emit("op", {
          docId,
          op: toSend.op,
          revision: toSend.revision,
        });
      }
    }
    editorEl.value = client.doc;
    updateUI();
    log(`Importé "${file.name}" (${ops.length} opérations)`);
  } catch (err) {
    errorBanner.textContent = `Erreur lors de l'import : ${err.message}`;
    errorBanner.classList.remove("hidden");
  }
});

// Afficher un bandeau d'information si le réveil Render Free prend > 2s
const coldStartTimer = setTimeout(() => {
  if (!connected) {
    coldStartBanner.classList.remove("hidden");
  }
}, 2000);

// Connexion Socket.IO sur le même domaine (HTTPS -> WSS automatique)
const socket = io({
  transports: ["websocket", "polling"],
  reconnection: true,
  reconnectionAttempts: Infinity,
  reconnectionDelay: 1000,
  reconnectionDelayMax: 5000,
});

function joinDocument() {
  if (!docId) return;
  const username = usernameEdit.value.trim() || "Anonyme";
  localStorage.setItem("jupiter_ot_username", username);
  socket.emit("join_document", { docId, username });
}

socket.on("connect", () => {
  connected = true;
  clearTimeout(coldStartTimer);
  coldStartBanner.classList.add("hidden");
  errorBanner.classList.add("hidden");
  log("Connecté au serveur Socket.IO");
  joinDocument();
});

socket.on("disconnect", (reason) => {
  connected = false;
  editorEl.disabled = true;
  updateUI("OFFLINE");
  log(`Déconnecté (${reason})`);
});

socket.io.on("reconnect_attempt", (attempt) => {
  updateUI("RECONNECTING");
  log(`Tentative de reconnexion #${attempt}...`);
});

socket.on("init", (data) => {
  client.applyInit({
    doc: data.doc,
    revision: data.revision,
    siteId: data.siteId,
  });
  editorEl.value = client.doc;
  editorEl.disabled = false;
  editorEl.placeholder = "Commencez à écrire...";
  renderParticipants(data.participants || []);
  updateUI();
  log(`Document initialisé (rév=${client.revision}, site_id=${client.siteId})`);
});

socket.on("participants_update", (data) => {
  renderParticipants(data.participants || []);
});

socket.on("ack", () => {
  const nextToSend = client.receiveAck();
  if (nextToSend) {
    socket.emit("op", {
      docId,
      op: nextToSend.op,
      revision: nextToSend.revision,
    });
  }
  updateUI();
});

socket.on("remote_op", (data) => {
  const hadFocus = document.activeElement === editorEl;
  const selStart = editorEl.selectionStart;
  const selEnd = editorEl.selectionEnd;

  const applied = client.receiveRemote(data.op);
  editorEl.value = client.doc;

  if (hadFocus || selStart !== undefined) {
    const [newStart, newEnd] = adjustSelection(selStart, selEnd, applied);
    editorEl.setSelectionRange(newStart, newEnd);
  }

  if (applied.type !== "noop") {
    log(
      `${data.username || "Pair"}: ${applied.type}(${applied.pos}${
        applied.char ? ",'" + applied.char + "'" : ""
      })`
    );
  }
  updateUI();
});

socket.on("ot_error", (err) => {
  errorBanner.textContent = err.message || "Erreur de synchronisation.";
  errorBanner.classList.remove("hidden");
  log(`Erreur: ${err.message}`);
  if (err.requiresResync) {
    socket.emit("resync");
  }
});

editorEl.addEventListener("input", () => {
  if (!connected || client.siteId === null) return;
  const newText = editorEl.value;
  const ops = computeOpsFromDiff(client.doc, newText, client.siteId);
  for (const op of ops) {
    const toSend = client.generateLocal(op);
    if (toSend) {
      socket.emit("op", {
        docId,
        op: toSend.op,
        revision: toSend.revision,
      });
    }
  }
  updateUI();
});

reconnectNameBtn.addEventListener("click", () => {
  if (!connected) return;
  socket.disconnect();
  socket.connect();
});
