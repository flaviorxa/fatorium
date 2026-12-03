"""HTML renderizado pelo Camofox, para fonte que bloqueia HTTP puro.

O servidor Camofox (127.0.0.1:9377) abre a URL num Firefox com fingerprint
trocado e devolve o HTML que o navegador montou. É reserva: a fonte tenta o
caminho normal primeiro e só cai aqui em 403/429. Sem login e sem payload.
"""

from __future__ import annotations

import json
import os
import urllib.request

BASE = os.environ.get("CAMOFOX_URL", "http://127.0.0.1:9377").rstrip("/")
USUARIO = "invest"
TIMEOUT_S = float(os.environ.get("CAMOFOX_TIMEOUT", "90"))


def _json(metodo: str, caminho: str, corpo: dict | None = None) -> dict:
    dados = json.dumps(corpo).encode() if corpo is not None else None
    pedido = urllib.request.Request(
        BASE + caminho,
        data=dados,
        method=metodo,
        headers={"content-type": "application/json"},
    )
    with urllib.request.urlopen(pedido, timeout=TIMEOUT_S) as resposta:
        bruto = resposta.read()
    return json.loads(bruto) if bruto else {}


def html_de(url: str) -> str | None:
    """HTML completo da página, ou None se o Camofox não estiver de pé."""
    try:
        aba = _json("POST", "/tabs", {"userId": USUARIO, "sessionKey": "invest", "url": url})
        tab_id = aba.get("tabId")
        if not tab_id:
            return None
        try:
            resposta = _json(
                "POST",
                f"/tabs/{tab_id}/evaluate",
                {"userId": USUARIO, "expression": "document.documentElement.outerHTML"},
            )
            return resposta.get("result") or None
        finally:
            try:
                _json("DELETE", f"/tabs/{tab_id}?userId={USUARIO}")
            except Exception:  # noqa: BLE001 - fechar aba é higiene, não resultado
                pass
    except Exception:  # noqa: BLE001 - reserva indisponível não derruba a coleta
        return None
