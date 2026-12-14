"""Adaptador Yahoo Finance (yfinance)."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

import pandas as pd
import yfinance as yf

from app import config, db
from app.fontes import cotahist_b3
from app.fontes.base import Resultado, com_prazo, com_retry, validar_cotacoes

_TICKER_B3 = re.compile(r"^[A-Z][A-Z0-9]{3}\d{1,2}$")
_COLUNAS = [
    "data",
    "abertura",
    "maxima",
    "minima",
    "fechamento",
    "fechamento_ajustado",
    "volume",
]


def normalizar_ticker(ticker: str) -> str:
    """Adiciona ``.SA`` aos tickers da B3 e mantém símbolos globais intactos."""

    t = (ticker or "").strip()
    if any(marca in t for marca in ("^", "=", "-USD")):
        return t
    if _TICKER_B3.match(t):
        return f"{t}.SA"
    return t


def _falha(ticker: str, etapa: str, exc: BaseException) -> Resultado:
    mensagem = f"{type(exc).__name__}: {exc}"
    try:
        db.registrar_falha("yahoo", ticker, etapa, mensagem)
    except Exception:  # pragma: no cover - nunca deixar o log derrubar a coleta
        pass
    return Resultado(ok=False, linhas=0, avisos=[], erro=mensagem)


def _data_texto(indice: Any) -> str:
    ts = pd.Timestamp(indice)
    if ts.tzinfo is not None:
        ts = ts.tz_localize(None)
    return ts.strftime("%Y-%m-%d")


def _barra_atrasada(df: pd.DataFrame) -> bool:
    """True quando a última barra tem mais de 2 dias úteis de atraso."""
    if df is None or df.empty:
        return True
    try:
        ultima = date.fromisoformat(str(df.iloc[-1]["data"])[:10])
    except (TypeError, ValueError):
        return True
    hoje = date.today()
    atraso = 0
    cursor = ultima + timedelta(days=1)
    while cursor <= hoje:
        if cursor.weekday() < 5:
            atraso += 1
        cursor += timedelta(days=1)
    return atraso > 2


def _cotacoes_cotahist(ticker: str, aviso: str) -> pd.DataFrame | Resultado:
    """Usa o COTAHIST da B3 (só ações) como fallback; nunca levanta."""
    if not _TICKER_B3.match(ticker):
        return Resultado(ok=False, linhas=0, avisos=[], erro=aviso)
    try:
        bruto = cotahist_b3.historico(ticker, anos=2)
    except Exception as exc:  # noqa: BLE001
        return Resultado(
            ok=False,
            linhas=0,
            avisos=[],
            erro=f"{aviso}; COTAHIST: {type(exc).__name__}: {exc}",
        )
    if bruto is None or bruto.empty:
        return Resultado(ok=False, linhas=0, avisos=[], erro=aviso)
    limpo, avisos = validar_cotacoes(bruto)
    if limpo.empty:
        return Resultado(ok=False, linhas=0, avisos=avis, erro=aviso)
    limpo.attrs["avisos"] = [aviso] + avisos
    return limpo


def historico(ticker: str, periodo: str = config.PERIODO_PADRAO) -> pd.DataFrame | Resultado:
    """Histórico diário de cotações, já validado.

    Em sucesso devolve ``DataFrame``; em falha devolve ``Resultado(ok=False)``
    e registra a falha, sem propagar exceção.
    """

    simbolo = normalizar_ticker(ticker)

    def baixar() -> pd.DataFrame:
        return yf.Ticker(simbolo).history(
            period=periodo,
            auto_adjust=False,
            timeout=config.TIMEOUT_S,
        )

    try:
        bruto = com_retry(baixar)
    except Exception as exc:  # noqa: BLE001
        fallback = _cotacoes_cotahist(
            ticker,
            f"Yahoo falhou ({type(exc).__name__}: {exc}); usando COTAHIST da B3",
        )
        if isinstance(fallback, pd.DataFrame):
            return fallback
        return _falha(ticker, "historico", exc)

    if bruto is None or len(bruto) == 0:
        exc = RuntimeError("Yahoo não devolveu cotações")
        fallback = _cotacoes_cotahist(
            ticker,
            f"Yahoo falhou ({type(exc).__name__}: {exc}); usando COTAHIST da B3",
        )
        if isinstance(fallback, pd.DataFrame):
            return fallback
        return _falha(ticker, "historico", exc)

    registros: list[dict[str, Any]] = []
    for indice, linha in bruto.iterrows():
        registros.append(
            {
                "data": _data_texto(indice),
                "abertura": linha.get("Open"),
                "maxima": linha.get("High"),
                "minima": linha.get("Low"),
                "fechamento": linha.get("Close"),
                "fechamento_ajustado": linha.get("Adj Close"),
                "volume": linha.get("Volume"),
            }
        )

    df = pd.DataFrame(registros, columns=_COLUNAS)
    limpo, avisos = validar_cotacoes(df)
    if limpo.empty:
        return Resultado(
            ok=False,
            linhas=0,
            avisos=avisos,
            erro="nenhuma cotação válida após validação",
        )

    limpo.attrs["avisos"] = avisos
    if _barra_atrasada(limpo) and _TICKER_B3.match(ticker):
        try:
            extra = cotahist_b3.historico(ticker, anos=2)
        except Exception:  # noqa: BLE001 - fallback opcional
            extra = None
        if extra is not None and not extra.empty:
            ultima = str(limpo.iloc[-1]["data"])[:10]
            extra = extra[extra["data"].astype(str) > ultima]
            if not extra.empty:
                combinado = pd.concat([limpo, extra], ignore_index=True)
                limpo_combinado, avisos_extra = validar_cotacoes(combinado)
                if not limpo_combinado.empty:
                    limpo = limpo_combinado
                    limpo.attrs["avisos"] = (
                        avisos
                        + [f"{len(extra)} barra(s) do COTAHIST completaram o histórico"]
                        + avisos_extra
                    )
    return limpo


def fundamentos_basicos(ticker: str) -> dict[str, Any]:
    """Dados básicos de ``Ticker(t).info``, tolerantes a falha.

    Lê o ``info`` uma única vez e devolve apenas o que interessa ao motor:
    ``price_to_book`` (razão P/VP), ``book_value``, ``market_cap``,
    ``nome_longo`` e ``moeda``. Qualquer campo ausente ou falha de rede vira
    ``None``; a função nunca levanta exceção.
    """

    vazio: dict[str, Any] = {
        "price_to_book": None,
        "book_value": None,
        "market_cap": None,
        "nome_longo": None,
        "moeda": None,
    }
    simbolo = normalizar_ticker(ticker)
    try:
        info = com_prazo(lambda: yf.Ticker(simbolo).info)
    except Exception:  # noqa: BLE001 - fonte opcional nunca derruba a coleta
        return vazio
    if not isinstance(info, dict):
        return vazio

    def numero(chave: str) -> float | None:
        valor = info.get(chave)
        if valor is None or isinstance(valor, bool):
            return None
        try:
            convertido = float(valor)
        except (TypeError, ValueError):
            return None
        return None if pd.isna(convertido) else convertido

    def texto(chave: str) -> str | None:
        valor = info.get(chave)
        if valor is None:
            return None
        convertido = str(valor).strip()
        return convertido or None

    return {
        "price_to_book": numero("priceToBook"),
        "book_value": numero("bookValue"),
        "market_cap": numero("marketCap"),
        "nome_longo": texto("longName"),
        "moeda": texto("currency"),
    }


def proventos(ticker: str) -> pd.DataFrame | Resultado:
    """Proventos (``data_ex``, ``valor``) a partir de ``Ticker.dividends``."""

    simbolo = normalizar_ticker(ticker)

    def baixar() -> pd.Series:
        return yf.Ticker(simbolo).dividends

    try:
        serie = com_retry(lambda: com_prazo(baixar))
    except Exception as exc:  # noqa: BLE001
        return _falha(ticker, "proventos", exc)

    if serie is None or len(serie) == 0:
        return pd.DataFrame(columns=["data_ex", "valor"])

    registros: list[dict[str, Any]] = []
    for indice, valor in serie.items():
        try:
            numero = float(valor)
        except (TypeError, ValueError):
            continue
        if pd.isna(numero) or numero <= 0:
            continue
        registros.append(
            {
                "data_ex": _data_texto(indice),
                "valor": numero,
            }
        )

    return pd.DataFrame(registros, columns=["data_ex", "valor"])
