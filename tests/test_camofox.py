"""O resgate pelo Camofox precisa abrir e fechar a aba e não derrubar a coleta."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.fontes import camofox


class _Servidor(BaseHTTPRequestHandler):
    rotas: list[tuple[str, str]] = []

    def _responder(self, corpo: dict, status: int = 200) -> None:
        dados = json.dumps(corpo).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_POST(self) -> None:  # noqa: N802 - API do http.server
        tamanho = int(self.headers.get("content-length") or 0)
        self.rfile.read(tamanho)
        self.rotas.append(("POST", self.path))
        if self.path == "/tabs":
            self._responder({"tabId": "t1", "httpStatus": 200, "url": "https://site.com/"})
        elif self.path == "/tabs/t1/evaluate":
            self._responder({"result": "<html>ok</html>"})
        else:
            self._responder({"error": "rota"}, 404)

    def do_DELETE(self) -> None:  # noqa: N802 - API do http.server
        self.rotas.append(("DELETE", self.path))
        self._responder({})

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - assinatura da stdlib
        return


@pytest.fixture()
def servidor(monkeypatch):
    _Servidor.rotas = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Servidor)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(camofox, "BASE", f"http://127.0.0.1:{srv.server_port}")
    yield _Servidor.rotas
    srv.shutdown()


def test_html_de_abre_le_e_fecha(servidor):
    assert camofox.html_de("https://site.com") == "<html>ok</html>"
    assert servidor == [
        ("POST", "/tabs"),
        ("POST", "/tabs/t1/evaluate"),
        ("DELETE", "/tabs/t1?userId=invest"),
    ]


def test_camofox_fora_do_ar_devolve_none(monkeypatch):
    monkeypatch.setattr(camofox, "TIMEOUT_S", 1.0)
    monkeypatch.setattr(camofox, "BASE", "http://127.0.0.1:1")
    assert camofox.html_de("https://site.com") is None
