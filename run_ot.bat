@echo off
REM -------------------------------------------------
REM 1️⃣ Démarrer le serveur WebSocket OT (port 8765)
REM -------------------------------------------------
start "" cmd /c "python C:\Users\ENPEI\Desktop\ot\network\ws_server.py --host 0.0.0.0 --port 8765"

REM -------------------------------------------------
REM 2️⃣ Démarrer le serveur HTTP pour index.html (port 8000)
REM -------------------------------------------------
cd /d C:\Users\ENPEI\Desktop\ot\web
start "" cmd /c "python -m http.server 8000"

REM -------------------------------------------------
REM 3️⃣ Ouvrir automatiquement le site dans le navigateur
REM -------------------------------------------------
timeout /t 2 >nul   REM petite pause le temps que les serveurs s'initialisent
start "" "http://localhost:8000"