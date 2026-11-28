const usernameInput = document.getElementById("username-input");
const createBtn = document.getElementById("create-btn");
const createError = document.getElementById("create-error");
const joinForm = document.getElementById("join-form");
const joinInput = document.getElementById("join-input");
const joinError = document.getElementById("join-error");

// Restaurer le pseudo mémorisé
const savedName = localStorage.getItem("jupiter_ot_username") || "";
usernameInput.value = savedName;
usernameInput.addEventListener("input", () => {
  localStorage.setItem("jupiter_ot_username", usernameInput.value.trim());
});

createBtn.addEventListener("click", async () => {
  createError.classList.add("hidden");
  createBtn.disabled = true;
  createBtn.textContent = "Création en cours...";

  try {
    const res = await fetch("/api/documents", { method: "POST" });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || "Erreur lors de la création.");
    }
    window.location.href = data.url;
  } catch (err) {
    createError.textContent = err.message;
    createError.classList.remove("hidden");
    createBtn.disabled = false;
    createBtn.textContent = "Créer un nouveau document";
  }
});

joinForm.addEventListener("submit", (e) => {
  e.preventDefault();
  joinError.classList.add("hidden");

  const raw = joinInput.value.trim();
  if (!raw) return;

  let docId = raw;
  // Extraire l'ID si l'utilisateur a collé une URL complète
  const match = raw.match(/\/document\/([a-zA-Z0-9_-]{3,64})/);
  if (match) {
    docId = match[1];
  }

  if (!/^[a-zA-Z0-9_-]{3,64}$/.test(docId)) {
    joinError.textContent =
      "Identifiant invalide (3 à 64 caractères alphanumériques, - ou _).";
    joinError.classList.remove("hidden");
    return;
  }

  window.location.href = `/document/${encodeURIComponent(docId)}`;
});
