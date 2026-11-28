# -*- coding: utf-8 -*-
"""
Serveur WebSocket Jupiter pour l'éditeur collaboratif OT.

Gère les connexions des clients (navigateur web ou headless), attribue
un ``site_id`` unique à chaque client, maintient l'état canonique via
``JupiterServer``, et applique un éventuel ``DelayProxy`` sur les envois.
"""

from __future__ import annotations

import asyncio
import logging
from http import HTTPStatus
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

import websockets
from websockets.asyncio.server import Server, ServerConnection, serve

from network.delay_proxy import DelayProxy
from network.protocol import (
    decode_message,
    dict_to_op,
    encode_ack,
    encode_init,
    encode_op,
)
from ot.server import JupiterServer

logger = logging.getLogger("ot.ws_server")

# Chemin vers la page web embarquée
_HTML_PATH = Path(__file__).resolve().parent.parent / "web" / "index.html"


class OTWebSocketServer:
    """Serveur WebSocket + HTTP encapsulant ``JupiterServer``.

    Sert à la fois :
      - les connexions WebSocket (protocole Jupiter OT) ;
      - la page ``index.html`` via HTTP sur le **même port**,
        ce qui permet d'exposer un seul port via un tunnel (ngrok, etc.).
    """

    def __init__(
        self,
        initial_doc: str = "",
        delay_proxy: Optional[DelayProxy] = None,
    ) -> None:
        self.ot_server = JupiterServer(initial_doc)
        self.delay_proxy = delay_proxy
        self._next_site_id: int = 0
        self._connections: dict[str, ServerConnection] = {}
        self._site_ids: dict[str, int] = {}
        self._lock = asyncio.Lock()
        self._ws_server: Optional[Server] = None
        self._html_bytes: bytes = self._load_html()

    # ── Serveur HTTP embarqué (même port que le WebSocket) ───────────

    @staticmethod
    def _load_html() -> bytes:
        """Charge ``web/index.html`` au démarrage."""
        if _HTML_PATH.exists():
            return _HTML_PATH.read_bytes()
        return b"<html><body><h1>index.html introuvable</h1></body></html>"

    def _process_http_request(self, connection: ServerConnection, request: object) -> object:
        """Intercepte les requêtes HTTP non-WebSocket pour servir la page web.

        Appelé par ``websockets.serve(process_request=...)`` avant le handshake.
        Retourne un tuple ``(status, headers, body)`` pour les requêtes HTTP
        classiques, ou ``None`` pour laisser passer le handshake WebSocket.
        """
        # Laisser passer les requêtes WebSocket (Upgrade: websocket)
        headers = getattr(request, "headers", None)
        if headers and str(headers.get("Upgrade", "")).lower() == "websocket":
            return None

        path = getattr(request, "path", "/")
        clean_path = path.split("?")[0]

        if clean_path in ("/", "/index.html"):
            return (
                HTTPStatus.OK,
                [("Content-Type", "text/html; charset=utf-8")],
                self._html_bytes,
            )
        if clean_path == "/favicon.ico":
            return HTTPStatus.NO_CONTENT, [], b""

        return (
            HTTPStatus.NOT_FOUND,
            [("Content-Type", "text/plain")],
            b"404 Not Found",
        )

    def _extract_client_id(self, ws: ServerConnection) -> str:
        """Extrait le paramètre ``client_id`` de l'URL ou en génère un."""
        path = ws.request.path if ws.request else "/"
        qs = parse_qs(urlparse(path).query)
        if "client_id" in qs and qs["client_id"]:
            return qs["client_id"][0]
        return f"C{self._next_site_id}"

    async def _send_raw(self, client_id: str, payload: str) -> None:
        """Envoie un message texte à un client (via le proxy de délai si actif)."""
        ws = self._connections.get(client_id)
        if ws is None:
            return

        async def _do_send() -> None:
            try:
                await ws.send(payload)
            except websockets.ConnectionClosed:
                pass

        if self.delay_proxy is not None:
            await self.delay_proxy.schedule(client_id, _do_send)
        else:
            await _do_send()

    async def handle_client(self, ws: ServerConnection) -> None:
        """Boucle de gestion d'un client WebSocket connecté."""
        async with self._lock:
            client_id = self._extract_client_id(ws)
            # Éviter les collisions si un client reconnecte avec le même nom
            if client_id in self._connections:
                client_id = f"{client_id}_{self._next_site_id}"
            site_id = self._next_site_id
            self._next_site_id += 1
            self._connections[client_id] = ws
            self._site_ids[client_id] = site_id
            self.ot_server.add_client(site_id)

            init_msg = encode_init(
                doc=self.ot_server.doc,
                revision=self.ot_server.revision,
                site_id=site_id,
                client_id=client_id,
            )

        logger.info("Client connecté : %s (site_id=%d)", client_id, site_id)
        await ws.send(init_msg)

        try:
            async for raw in ws:
                if not isinstance(raw, str):
                    continue
                msg = decode_message(raw)
                if msg["type"] != "op":
                    continue

                op = dict_to_op(msg["op"])
                revision = int(msg["revision"])

                async with self._lock:
                    transformed = self.ot_server.receive_op(
                        op=op, revision=revision, client_id=site_id
                    )
                    new_rev = self.ot_server.revision
                    peers = [cid for cid in self._connections if cid != client_id]

                ack_payload = encode_ack()
                broadcast_payload = encode_op(transformed, new_rev, client_id)

                # ACK à l'émetteur, diffusion aux autres clients
                await self._send_raw(client_id, ack_payload)
                for peer_id in peers:
                    await self._send_raw(peer_id, broadcast_payload)

        except websockets.ConnectionClosed:
            pass
        finally:
            async with self._lock:
                self._connections.pop(client_id, None)
                removed_sid = self._site_ids.pop(client_id, None)
                if removed_sid is not None:
                    self.ot_server.remove_client(removed_sid)
            logger.info("Client déconnecté : %s", client_id)

    async def start(self, host: str = "127.0.0.1", port: int = 8765) -> int:
        """Démarre le serveur WebSocket + HTTP et retourne le port effectif."""
        self._ws_server = await serve(
            self.handle_client,
            host,
            port,
            process_request=self._process_http_request,
        )
        sockets = self._ws_server.sockets
        if sockets:
            return int(sockets[0].getsockname()[1])
        return port

    async def stop(self) -> None:
        """Arrête proprement le serveur WebSocket et le proxy de délai."""
        if self._ws_server is not None:
            self._ws_server.close()
            await self._ws_server.wait_closed()
            self._ws_server = None
        if self.delay_proxy is not None:
            await self.delay_proxy.close()


async def main() -> None:
    """Point d'entrée CLI pour lancer le serveur WebSocket."""
    import argparse

    parser = argparse.ArgumentParser(description="Serveur WebSocket OT (Jupiter)")
    parser.add_argument("--host", default="0.0.0.0", help="Adresse d'écoute (défaut: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="Port WebSocket (défaut: 8765)")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    server = OTWebSocketServer(initial_doc="")
    port = await server.start(args.host, args.port)
    logger.info("Serveur OT WebSocket démarré sur ws://%s:%d", args.host, port)
    try:
        await asyncio.Future()  # Attendre indéfiniment
    except asyncio.CancelledError:
        pass
    finally:
        await server.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
