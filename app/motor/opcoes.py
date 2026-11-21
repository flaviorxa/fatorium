"""Cálculo de opções: Black-Scholes, volatilidade implícita e estratégias.

Convenções do site:
- preço, strike e prêmio em R$ por ação; 1 contrato = 100 ações;
- taxa (Selic) em decimal ao ano; prazo em dias corridos / 365;
- opções da B3 são americanas, mas o IV é estimado pelo modelo europeu —
  é a convenção do mercado para comparar séries, não um preço justo.
"""

from __future__ import annotations

import math
from datetime import date
from statistics import median
from typing import Any

VOLUME_MIN = 300_000.0
DIAS_MIN = 5


def bs(preco: float, strike: float, anos: float, taxa: float, vol: float, call: bool) -> float:
    """Preço Black-Scholes sem dividendos."""

    if anos <= 0 or vol <= 0 or preco <= 0 or strike <= 0:
        return 0.0
    raiz = vol * math.sqrt(anos)
    d1 = (math.log(preco / strike) + (taxa + vol * vol / 2) * anos) / raiz
    d2 = d1 - raiz
    nd1 = 0.5 * (1 + math.erf(d1 / math.sqrt(2)))
    nd2 = 0.5 * (1 + math.erf(d2 / math.sqrt(2)))
    if call:
        return preco * nd1 - strike * math.exp(-taxa * anos) * nd2
    return strike * math.exp(-taxa * anos) * (1 - nd2) - preco * (1 - nd1)


def volatilidade_implicita(
    premio: float, preco: float, strike: float, anos: float, taxa: float, call: bool
) -> float | None:
    """Vol. implícita por bissecção; ``None`` quando o prêmio não tem solução."""

    if premio <= 0 or anos <= 0 or preco <= 0 or strike <= 0:
        return None
    baixo, alto = 0.01, 4.0
    if bs(preco, strike, anos, taxa, alto, call) < premio:
        return None
    for _ in range(70):
        meio = (baixo + alto) / 2
        if bs(preco, strike, anos, taxa, meio, call) > premio:
            alto = meio
        else:
            baixo = meio
    return (baixo + alto) / 2


def volatilidade_realizada(fechamentos: list[float], janela: int = 21) -> float | None:
    """Vol. realizada anualizada (%) a partir dos fechamentos, em ordem crescente."""

    precos = [p for p in fechamentos if p and p > 0][-(janela + 1) :]
    if len(precos) < janela + 1:
        return None
    retornos = [math.log(precos[i] / precos[i - 1]) for i in range(1, len(precos))]
    media = sum(retornos) / len(retornos)
    variancia = sum((r - media) ** 2 for r in retornos) / (len(retornos) - 1)
    return math.sqrt(variancia * 252) * 100


def _dias(vencimento: str, referencia: date) -> int:
    try:
        return (date.fromisoformat(f"{vencimento[:4]}-{vencimento[4:6]}-{vencimento[6:]}") - referencia).days
    except ValueError:
        return -1


def _premio(linha: dict[str, Any]) -> float:
    """Último negócio; meio do book só quando o spread é apertado."""

    ultimo = float(linha.get("ultimo") or 0)
    bid = float(linha.get("bid") or 0)
    ask = float(linha.get("ask") or 0)
    if ultimo > 0 and bid > 0 and ask > 0 and (ask - bid) / ultimo <= 0.10:
        return (bid + ask) / 2
    return ultimo


def avaliar(
    preco: float,
    linhas: list[dict[str, Any]],
    referencia: date,
    taxa: float = 0.15,
    volume_min: float = VOLUME_MIN,
) -> dict[str, Any]:
    """Monta a cadeia e as oportunidades para um ativo."""

    cadeia: list[dict[str, Any]] = []
    for linha in linhas:
        dias = _dias(linha["vencimento"], referencia)
        premio = _premio(linha)
        if dias < DIAS_MIN or premio < 0.10 or float(linha.get("volume") or 0) < volume_min:
            continue
        # Séries ajustadas (ex.: PETRK429W4) negociam pouco e distorcem o prêmio.
        if len(linha["ticker"]) > 9 or int(linha.get("quantidade") or 0) < 100:
            continue
        call = linha["tipo"] == "call"
        strike = float(linha["strike"])
        item = {
            "ticker": linha["ticker"],
            "tipo": linha["tipo"],
            "strike": strike,
            "vencimento": linha["vencimento"],
            "dias": dias,
            "premio": premio,
            "volume": float(linha.get("volume") or 0),
            "itm": strike < preco if call else strike > preco,
            "moneyness": (strike / preco - 1) * 100,
        }
        # IV só nas opções fora do dinheiro: no ITM o preço embute muito valor
        # intrínseco e o centavo de arredondamento distorce a volatilidade.
        item["iv"] = (
            None
            if item["itm"]
            else volatilidade_implicita(premio, preco, strike, dias / 365, taxa, call)
        )
        cadeia.append(item)

    cadeia.sort(key=lambda x: -x["volume"])
    proximas = [c for c in cadeia if not c["itm"] and c["iv"]]
    iv_mediana = median(c["iv"] for c in proximas) if proximas else None

    cobertas = _venda_coberta(preco, cadeia)
    puts = _put_caixa(preco, cadeia)
    travas_alta = _travas(preco, cadeia, "call")
    travas_baixa = _travas(preco, cadeia, "put")

    return {
        "preco": preco,
        "taxa": taxa,
        "cadeia": cadeia,
        "iv_mediana": iv_mediana,
        "venda_coberta": cobertas,
        "put_caixa": puts,
        "trava_alta": travas_alta,
        "trava_baixa": travas_baixa,
        "vencimentos": sorted({c["vencimento"] for c in cadeia}),
    }


def _venda_coberta(preco: float, cadeia: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Double call: vender call sobre ação que já se tem (dividendo sintético)."""

    itens = []
    for c in cadeia:
        if c["tipo"] != "call" or c["strike"] < preco:
            continue
        periodo = c["premio"] / preco
        ano = periodo * 365 / c["dias"]
        exercido = (c["premio"] + c["strike"] - preco) / preco * 365 / c["dias"]
        itens.append(
            {
                **c,
                "otm_pct": (c["strike"] / preco - 1) * 100,
                "pct_periodo": periodo * 100,
                "pct_ano": ano * 100,
                "pct_ano_exercido": exercido * 100,
                "capital": preco * 100,
            }
        )
    itens.sort(key=lambda x: -x["pct_ano"])
    return itens[:8]


def _put_caixa(preco: float, cadeia: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Double put: vender put com o caixa reservado (comprar mais barato)."""

    itens = []
    for c in cadeia:
        if c["tipo"] != "put" or c["strike"] > preco:
            continue
        periodo = c["premio"] / c["strike"]
        itens.append(
            {
                **c,
                "otm_pct": (1 - c["strike"] / preco) * 100,
                "pct_periodo": periodo * 100,
                "pct_ano": periodo * 365 / c["dias"] * 100,
                "preco_efetivo": c["strike"] - c["premio"],
                "capital": c["strike"] * 100,
            }
        )
    itens.sort(key=lambda x: -x["pct_ano"])
    return itens[:8]


def _travas(
    preco: float, cadeia: list[dict[str, Any]], tipo: str
) -> list[dict[str, Any]]:
    """Trava de débito: compra o strike perto, vende o strike mais longe."""

    itens = []
    for venc in sorted({c["vencimento"] for c in cadeia if c["tipo"] == tipo}):
        grupo = sorted(
            [c for c in cadeia if c["tipo"] == tipo and c["vencimento"] == venc],
            key=lambda x: x["strike"],
        )
        for i, k1 in enumerate(grupo):
            for k2 in grupo[i + 1 :]:
                if k1["tipo"] == "call":
                    custo = k1["premio"] - k2["premio"]
                    # trava de alta: compra K1 (baixo) e vende K2 (alto)
                    if k1["strike"] < preco * 0.98 or k2["strike"] > preco * 1.30:
                        continue
                else:
                    custo = k2["premio"] - k1["premio"]
                    # trava de baixa: compra K2 (alto) e vende K1 (baixo)
                    if k2["strike"] > preco * 1.10 or k1["strike"] < preco * 0.80:
                        continue
                largura = k2["strike"] - k1["strike"]
                if custo < 0.30 or largura <= custo:
                    continue
                itens.append(
                    {
                        "k1": k1,
                        "k2": k2,
                        "vencimento": venc,
                        "dias": k1["dias"],
                        "custo": custo,
                        "ganho_max": largura - custo,
                        "perda_max": custo,
                        "break_even": (k1["strike"] + custo) if tipo == "call" else (k2["strike"] - custo),
                        "retorno": (largura - custo) / custo * 100,
                        "capital": custo * 100,
                    }
                )
    itens.sort(key=lambda x: -x["retorno"])
    return itens[:6]
