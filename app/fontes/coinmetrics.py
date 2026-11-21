"""MVRV do Bitcoin (CoinMetrics Community API, gratuita e sem chave).

MVRV = valor de mercado / realized cap: quantas vezes o preço atual está acima
do custo agregado dos holders. É contexto de ciclo, não preço. A série é diária
em UTC e a API publica com cerca de um dia de atraso. A razão é adimensional,
então não fere a regra de moeda do site.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

import requests

from app import config, db
from app.fontes.base import com_prazo, com_retry

BASE = "https://community-api.coinmetrics.io/v4"
_CABECALHOS = {"User-Agent": "invest/1.0 (analise pessoal)"}
_DIAS = 7


def moeda(ticker: str) -> str:
    """``BTC`` ou ``BTC-BRL`` -> ``btc``."""

    return (ticker or "").strip().upper().split("-")[0].lower()


def _get(caminho: str, **params: Any) -> dict[str, Any]:
    resposta = requests.get(
        f"{BASE}/{caminho}",
        params=params,
        headers=_CABECALHOS,
        timeout=config.TIMEOUT_S,
    )
    resposta.raise_for_status()
    return resposta.json()


def mvrv(ticker: str = "BTC-BRL") -> tuple[dict[str, Any], list[str]]:
    """Campos ``mvrv``/``data_cotacao`` (data do próprio dado) e avisos.

    Nunca levanta: em falha registra em ``falhas`` e devolve campos vazios.
    """

    inicio = (dt.date.today() - dt.timedelta(days=_DIAS)).isoformat()
    try:
        dados = com_retry(
            lambda: com_prazo(
                lambda: _get(
                    "timeseries/asset-metrics",
                    assets=moeda(ticker),
                    metrics="CapMVRVCur",
                    frequency="1d",
                    start_time=inicio,
                    page_size=100,
                )
            )
        )
    except Exception as exc:  # noqa: BLE001
        mensagem = f"{type(exc).__name__}: {exc}"
        try:
            db.registrar_falha("coinmetrics", ticker, "mvrv", mensagem)
        except Exception:  # pragma: no cover
            pass
        return {}, [f"MVRV: {mensagem}"]

    linhas = [linha for linha in (dados.get("data") or []) if linha.get("CapMVRVCur")]
    if not linhas:
        return {}, ["MVRV: CoinMetrics não devolveu valor"]
    ultima = linhas[-1]
    return (
        {
            "mvrv": float(ultima["CapMVRVCur"]),
            "data_cotacao": str(ultima["time"])[:10],
        },
        [],
    )
