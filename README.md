# Éditeur Collaboratif Temps Réel — Jupiter Operational Transformation (OT)

Application web collaborative permettant à plusieurs utilisateurs (sur des ordinateurs et réseaux différents) d'éditer simultanément le même document en temps réel grâce à l'algorithme **Jupiter Operational Transformation (OT)**, prête pour un déploiement gratuit sur **Render**.

Le dépôt conserve également l'implémentation académique Python (`ot/`, `network/`, `tests/`, `benchmarks/`).

---

## 1. Architecture

```text
Clients (PC 1, PC 2, PC 3)
  │  HTTPS / WSS
  ▼
URL publique Render (https://<app>.onrender.com)
  │
  ▼
Serveur Node.js + Express (server.js)
  ├── Routes HTTP : /, /document/:id, /api/documents, /health
  ├── Socket.IO   : rooms par document (doc:<id>), init, op, ack, remote_op, resync
  ├── Jupiter OT  : src/ot/ (operations.js, transform.js, jupiterServer.js)
  ├── Sécurité    : Helmet, rate-limiting HTTP & Socket.IO, validation des ops
  └── Persistance : src/storage/documentStore.js (PostgreSQL via DATABASE_URL ou mémoire)
```

---

## 2. Technologies

- **Backend :** Node.js (≥ 18), Express 4, Socket.IO 4
- **Frontend :** HTML5, CSS3, JavaScript ES Modules (`public/`)
- **Synchronisation :** Jupiter Operational Transformation (propriété TP1)
- **Persistance :** PostgreSQL (`pg`) via `DATABASE_URL` (avec repli automatique en mémoire en local)
- **Sécurité :** `helmet`, `express-rate-limit`, validation stricte des opérations, CORS configurable
- **Tests :** `node --test` + `socket.io-client` (et `pytest` pour la partie Python)

---

## 3. Fonctionnement de Jupiter OT

1. **Opérations supportées :** `Insert(pos, char, site_id)`, `Delete(pos, site_id)` et `NoOp`.
2. **Transformation (TP1) :** `transform(a, b) -> [a', b']` garantit la convergence :
   `apply(apply(S, a), b') == apply(apply(S, b), a')`.
   En cas d'insertions concurrentes à la même position, le départage est déterministe via `site_id`. Deux suppressions concurrentes au même indice deviennent `NoOp`.
3. **Machine à états client (`public/js/ot.js`) :**
   - `SYNCED` : aucune opération en attente ; la prochaine opération est envoyée immédiatement.
   - `AWAITING_ACK` : une opération (`pending`) est en attente d'acquittement serveur.
   - `AWAITING_WITH_BUFFER` : les nouvelles saisies locales sont mises en file (`buffer`) jusqu'à réception de `ack`.
   - Toute opération distante (`remote_op`) est transformée contre `pending` puis contre chaque élément de `buffer` avant d'être appliquée au document local (avec ajustement de la position du curseur).
4. **Serveur (`src/ot/jupiterServer.js`) :**
   - Maintient le document canonique et l'historique ordonné des opérations.
   - Transforme chaque opération entrante contre `history[revision:]`, l'applique, l'ajoute à l'historique, renvoie `ack` à l'émetteur et diffuse `remote_op` aux autres participants de la room.

---

## 4. Installation locale

### Prérequis
- Node.js ≥ 18 (`npm` inclus)

### Démarrage
```powershell
npm install
npm start
```
Ouvrez ensuite **http://localhost:3000** dans votre navigateur.

Pour tester la collaboration à 3 utilisateurs en local :
1. Cliquez sur **Créer un nouveau document**.
2. Copiez le lien `/document/<id>` et ouvrez-le dans 2 autres onglets.

### Variables d'environnement (`.env`)
Voir [.env.example](file:///c:/Users/ENPEI/Desktop/ot/.env.example) :
- `PORT` : port d'écoute (défaut `3000`, fourni automatiquement par Render).
- `DATABASE_URL` : URL PostgreSQL externe (laisser vide en local pour le stockage en mémoire).
- `ALLOWED_ORIGINS` : origines autorisées pour Socket.IO séparées par des virgules (ex: `https://jupiter-ot.onrender.com`).

---

## 5. Tests

### Tests Node.js (moteur OT + TP1 fuzzing + intégration 3 clients Socket.IO)
```powershell
npm test
```
Vérifie :
- `applyOp` et `transform` (propriété TP1 sur 1 000 paires aléatoires).
- Machine à états client Jupiter et serveur Jupiter.
- Convergence de 3 clients Socket.IO sur insertions et suppressions concurrentes.
- Reconnexion après coupure et persistance après redémarrage simulé.

### Tests Python (implémentation académique d'origine)
```powershell
python -m pytest tests/test_transform.py tests/test_convergence.py tests/test_network.py -v
```

---

## 6. Configuration GitHub

1. Créez un dépôt vide sur GitHub (ex: `jupiter-ot`).
2. Liez le dépôt local et poussez la branche `main` :
   ```powershell
   git remote add origin https://github.com/<VOTRE_COMPTE>/jupiter-ot.git
   git push -u origin main
   ```

---

## 7. Déploiement sur Render (offre gratuite)

1. **Base de données gratuite (recommandé pour la persistance) :**
   Créez une base PostgreSQL gratuite sur **Neon** (`neon.tech`) ou **Render Postgres** et copiez sa chaîne de connexion (`DATABASE_URL`).
2. **Web Service sur Render :**
   - **New +** → **Web Service** → sélectionnez votre dépôt GitHub.
   - **Runtime :** `Node`
   - **Build Command :** `npm install`
   - **Start Command :** `npm start`
   - **Instance Type :** `Free`
3. **Variables d'environnement sur Render :**
   - `DATABASE_URL` : votre URL PostgreSQL
   - `ALLOWED_ORIGINS` : `https://<votre-service>.onrender.com`
4. **Vérification :**
   - `https://<votre-service>.onrender.com/health` doit retourner `{"status":"ok",...}`.
   - Partagez `https://<votre-service>.onrender.com/document/<id>` entre 3 ordinateurs distants.

---

## 8. Limites de l'offre gratuite Render

- **Mise en veille automatique :** après ~15 minutes d'inactivité, Render met le service en veille. Le réveil suivant prend environ 30 à 50 secondes (une bannière d'information s'affiche automatiquement dans l'éditeur).
- **Disque éphémère :** le système de fichiers local est réinitialisé à chaque redéploiement ou redémarrage ; `DATABASE_URL` est donc indispensable pour conserver les documents durablement.
- **Ressources limitées :** 512 Mo de RAM et CPU partagé (taille maximale d'un document plafonnée à 500 000 caractères).
- **Disponibilité :** aucune garantie de disponibilité permanente sur l'offre gratuite.

---

## 9. Procédure de maintenance

- **Déployer une mise à jour :** poussez sur `main` (`git push`), Render redéploie automatiquement.
- **Surveiller l'état :** consultez l'endpoint `/health` et les logs dans le dashboard Render.
- **Mettre à jour les dépendances :** `npm outdated` / `npm audit` puis `npm test` avant de pousser.
