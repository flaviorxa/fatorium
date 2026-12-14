"""Leitura de carteiras teóricas de índices da B3 (ex.: Ibovespa)."""

from __future__ import annotations

import base64
import json
import time
import urllib.request
from pathlib import Path

from app import config

URL_IBOV = "https://sistemaswebb3-listados.b3.com.br/indexProxy/indexCall/GetPortfolioDay/"
CACHE = Path(config.RAIZ) / "data" / "ibovespa.json"
VALIDADE_S = 24 * 3600
USER_AGENT = "FATORIUM/1.0 (+github.com/flaviorxa/fatorium)"
MINIMO_TICKERS = 50


def _ler_cache() -> tuple[list[str], float] | None:
    if not CACHE.exists():
        return None
    try:
        dados = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(dados, dict):
        return None
    bruto = dados.get("tickers")
    atualizado_em = dados.get("atualizado_em")
    if not isinstance(bruto, list) or not isinstance(atualizado_em, (int, float)):
        return None
    tickers = [str(t).strip().upper() for t in bruto if str(t).strip()]
    if not tickers:
        return None
    return tickers, float(atualizado_em)


def _baixar_ibovespa() -> list[str]:
    payload = base64.b64encode(
        json.dumps({"index": "IBOV", "language": "pt-br"}).encode("utf-8")
    ).decode("ascii")
    requisicao = urllib.request.Request(
        URL_IBOV + payload,
        headers={"User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(requisicao, timeout=30) as resposta:
        dados = json.loads(resposta.read().decode("utf-8"))

    resultados = dados.get("results") if isinstance(dados, dict) else None
    if not isinstance(resultados, list):
        raise ValueError("Resposta da B3 sem lista de ativos do IBOV")

    vistos: set[str] = set()
    tickers: list[str] = []
    for item in resultados:
        if not isinstance(item, dict):
            continue
        codigo = str(item.get("cod") or "").strip().upper()
        if not codigo or codigo in vistos:
            continue
        vistos.add(codigo)
        tickers.append(codigo)

    if len(tickers) < MINIMO_TICKERS:
        raise ValueError(
            f"Carteira IBOV incompleta: apenas {len(tickers)} ativo(s)"
        )

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(
        json.dumps(
            {"tickers": tickers, "atualizado_em": time.time()},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return tickers


def ibovespa(forcar: bool = False) -> list[str]:
    """Devolve os tickers da carteira teórica do Ibovespa, com cache de 24h."""

    cache = _ler_cache()
    if not forcar and cache is not None and (time.time() - cache[1]) < VALIDADE_S:
        return list(cache[0])

    try:
        return _baixar_ibovespa()
    except Exception:
        if cache is not None:
            return list(cache[0])
        raise
