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


def _normal_pdf(x: float) -> float:
    return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)


def _normal_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(preco: float, strike: float, anos: float, taxa: float, vol: float, call: bool) -> float:
    """Preço Black-Scholes sem dividendos."""

    if anos <= 0 or vol <= 0 or preco <= 0 or strike <= 0:
        return 0.0
    raiz = vol * math.sqrt(anos)
    d1 = (math.log(preco / strike) + (taxa + vol * vol / 2) * anos) / raiz
    d2 = d1 - raiz
    nd1 = _normal_cdf(d1)
    nd2 = _normal_cdf(d2)
    if call:
        return preco * nd1 - strike * math.exp(-taxa * anos) * nd2
    return strike * math.exp(-taxa * anos) * (1 - nd2) - preco * (1 - nd1)


def bs_greeks(
    preco: float, strike: float, anos: float, taxa: float, vol: float, call: bool
) -> dict[str, float]:
    """Black-Scholes + gregas (Delta, Gamma, Theta, Vega, Rho).

    Convenção: Theta em R$/dia (negativo = perda de tempo), Vega em R$/% vol,
    Rho em R$/% taxa. Delta sem unidade (0-1 call, -1-0 put).
    """

    if anos <= 0 or vol <= 0 or preco <= 0 or strike <= 0:
        return {
            "premio": 0.0,
            "delta": 0.0,
            "gamma": 0.0,
            "theta": 0.0,
            "vega": 0.0,
            "rho": 0.0,
        }

    raiz = vol * math.sqrt(anos)
    d1 = (math.log(preco / strike) + (taxa + vol * vol / 2) * anos) / raiz
    d2 = d1 - raiz
    nd1 = _normal_cdf(d1)
    nd2 = _normal_cdf(d2)
    pdf_d1 = _normal_pdf(d1)

    exp_rt = math.exp(-taxa * anos)
    premio = preco * nd1 - strike * exp_rt * nd2 if call else strike * exp_rt * (1 - nd2) - preco * (1 - nd1)

    if call:
        delta = nd1
        theta = (
            -(preco * pdf_d1 * vol) / (2 * math.sqrt(anos))
            - taxa * strike * exp_rt * nd2
        )
        rho = strike * anos * exp_rt * nd2
    else:
        delta = nd1 - 1
        theta = (
            -(preco * pdf_d1 * vol) / (2 * math.sqrt(anos))
            + taxa * strike * exp_rt * _normal_cdf(-d2)
        )
        rho = -strike * anos * exp_rt * _normal_cdf(-d2)

    gamma = pdf_d1 / (preco * vol * math.sqrt(anos))
    vega = preco * pdf_d1 * math.sqrt(anos)

    # Theta: de por ano para por dia
    theta_dia = theta / 365
    # Vega: de por unidade (0-1) para por ponto percentual (1%)
    vega_pct = vega / 100
    # Rho: de por unidade para por ponto percentual
    rho_pct = rho / 100

    return {
        "premio": premio,
        "delta": delta,
        "gamma": gamma,
        "theta": theta_dia,
        "vega": vega_pct,
        "rho": rho_pct,
    }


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


def _num_positivo(valor: Any) -> float | None:
    """Converte valor numérico finito e estritamente positivo, ou ``None``."""

    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    f = float(valor)
    return f if math.isfinite(f) and f > 0 else None


def comparar_premio(
    preco: float,
    serie: dict[str, Any],
    taxa: float = 0.15,
    vol_referencia: float | None = None,
) -> dict[str, Any]:
    """Compara o prêmio de mercado de uma série com o teórico (Black-Scholes)."""

    iv_mercado = _num_positivo(serie.get("iv")) if isinstance(serie, dict) else None
    premio_mercado = _num_positivo(serie.get("premio")) if isinstance(serie, dict) else None

    sem_ref = {
        "iv_mercado": iv_mercado,
        "premio_mercado": premio_mercado,
        "premio_teorico": None,
        "diferenca_rs": None,
        "diferenca_pct": None,
        "leitura": "sem referência",
        "vol_referencia_usada": None,
    }

    if not isinstance(serie, dict):
        return sem_ref

    preco_val = _num_positivo(preco)
    strike_val = _num_positivo(serie.get("strike"))
    dias_val = _num_positivo(serie.get("dias"))
    tipo = serie.get("tipo")
    taxa_valida = (
        not isinstance(taxa, bool)
        and isinstance(taxa, (int, float))
        and math.isfinite(float(taxa))
        and float(taxa) >= 0
    )

    if vol_referencia is not None:
        vol_usada = _num_positivo(vol_referencia)
        if vol_usada is None:
            return sem_ref
    else:
        vol_usada = iv_mercado

    if (
        preco_val is None
        or strike_val is None
        or premio_mercado is None
        or dias_val is None
        or tipo not in ("call", "put")
        or not taxa_valida
        or vol_usada is None
    ):
        return sem_ref

    premio_teorico = bs(
        preco_val, strike_val, dias_val / 365.0, float(taxa), vol_usada, tipo == "call"
    )
    if not math.isfinite(premio_teorico) or premio_teorico <= 0:
        return sem_ref

    diferenca_rs = premio_mercado - premio_teorico
    diferenca_pct = (diferenca_rs / premio_teorico) * 100.0
    if diferenca_pct >= 10.0:
        leitura = "caro"
    elif diferenca_pct <= -10.0:
        leitura = "barato"
    else:
        leitura = "na média"

    return {
        "iv_mercado": iv_mercado,
        "premio_mercado": premio_mercado,
        "premio_teorico": premio_teorico,
        "diferenca_rs": diferenca_rs,
        "diferenca_pct": diferenca_pct,
        "leitura": leitura,
        "vol_referencia_usada": vol_usada,
    }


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


def rolar_posicao(
    posicao_atual: dict[str, Any],
    nova_posicao: dict[str, Any],
    preco_ativo: float,
    taxa: float = 0.15,
) -> dict[str, Any]:
    """
    Calcula o resultado de rolar uma posição de opção.

    Args:
        posicao_atual: {tipo, strike, vencimento, premio, quantidade, dias}
        nova_posicao: {tipo, strike, vencimento, premio, quantidade, dias}
        preco_ativo: preço atual do ativo subjacente
        taxa: taxa livre de risco a.a. (default 0.15)

    Returns:
        dict com:
        - premio_liquido_por_acao: premio_nova - premio_atual (por ação, sem considerar qtd)
        - caixa_liquido: (premio_nova * qtd_nova - premio_atual * qtd_atual) * 100 (valor total em R$)
        - gregas_atual, gregas_nova, gregas_delta: Delta/Gamma/Theta/Vega/Rho
        - break_even_novo, ganho_max_novo, perda_max_nova
        - se_exercido_preco_efetivo: strike - premio (put) ou strike + premio (call)
        - alerta: avisos (ex.: mudou tipo call/put, vencimento mais curto)
    """

    # Validação básica
    for p in (posicao_atual, nova_posicao):
        for campo in ("tipo", "strike", "vencimento", "premio", "quantidade", "dias"):
            if campo not in p:
                raise ValueError(f"campo obrigatório ausente: {campo}")

    # Garante tipos
    tipo_atual = posicao_atual["tipo"]
    tipo_nova = nova_posicao["tipo"]
    strike_atual = float(posicao_atual["strike"])
    strike_nova = float(nova_posicao["strike"])
    premio_atual = float(posicao_atual["premio"])
    premio_nova = float(nova_posicao["premio"])
    qtd_atual = int(posicao_atual["quantidade"])
    qtd_nova = int(nova_posicao["quantidade"])
    dias_atual = int(posicao_atual["dias"])
    dias_nova = int(nova_posicao["dias"])

    call_atual = tipo_atual == "call"
    call_nova = tipo_nova == "call"

    anos_atual = dias_atual / 365.0
    anos_nova = dias_nova / 365.0

    # Prêmio líquido por ação (por contrato de 100 ações)
    premio_liquido_por_acao = premio_nova - premio_atual
    # Caixa líquido total: diferença de prêmio * 100 ações * quantidade
    caixa_liquido = (premio_nova * qtd_nova - premio_atual * qtd_atual) * 100

    # Gregas da posição atual e nova
    g_atual = bs_greeks(preco_ativo, strike_atual, anos_atual, taxa, 0.30, call_atual)  # vol estimada
    g_nova = bs_greeks(preco_ativo, strike_nova, anos_nova, taxa, 0.30, call_nova)

    gregas_delta = {
        "delta": g_nova["delta"] * qtd_nova - g_atual["delta"] * qtd_atual,
        "gamma": g_nova["gamma"] * qtd_nova - g_atual["gamma"] * qtd_atual,
        "theta": g_nova["theta"] * qtd_nova - g_atual["theta"] * qtd_atual,
        "vega": g_nova["vega"] * qtd_nova - g_atual["vega"] * qtd_atual,
        "rho": g_nova["rho"] * qtd_nova - g_atual["rho"] * qtd_atual,
    }

    # Break-even, ganho/perda máx da nova posição (por contrato)
    if call_nova:
        break_even_novo = strike_nova + premio_nova
        ganho_max_novo = float("inf")  # call tem ganho ilimitado
        perda_max_nova = premio_nova
        se_exercido_preco_efetivo = strike_nova + premio_nova
    else:
        break_even_novo = strike_nova - premio_nova
        ganho_max_novo = strike_nova - premio_nova  # put: ganho máx = strike - premio (se ação for a 0)
        perda_max_nova = premio_nova
        se_exercido_preco_efetivo = strike_nova - premio_nova

    # Alertas
    alertas = []
    if tipo_atual != tipo_nova:
        alertas.append(f"Tipo alterado: {tipo_atual.upper()} → {tipo_nova.upper()}")
    if dias_nova < dias_atual:
        alertas.append(f"Vencimento mais curto: {dias_atual}d → {dias_nova}d (theta mais negativo)")
    if strike_nova == strike_atual and tipo_nova == tipo_atual:
        alertas.append("Mesmo strike e tipo — apenas alongou/encurtou o vencimento")
    if qtd_nova != qtd_atual:
        alertas.append(f"Quantidade alterada: {qtd_atual} → {qtd_nova} contratos")

    return {
        "premio_liquido_por_acao": premio_liquido_por_acao,
        "caixa_liquido": caixa_liquido,
        "gregas_atual": g_atual,
        "gregas_nova": g_nova,
        "gregas_delta": gregas_delta,
        "break_even_novo": break_even_novo,
        "ganho_max_novo": ganho_max_novo if ganho_max_novo != float("inf") else None,
        "perda_max_nova": perda_max_nova,
        "se_exercido_preco_efetivo": se_exercido_preco_efetivo,
        "alertas": alertas,
        "posicao_atual": {"tipo": tipo_atual, "strike": strike_atual, "vencimento": posicao_atual["vencimento"], "premio": premio_atual, "quantidade": qtd_atual, "dias": dias_atual},
        "nova_posicao": {"tipo": tipo_nova, "strike": strike_nova, "vencimento": nova_posicao["vencimento"], "premio": premio_nova, "quantidade": qtd_nova, "dias": dias_nova},
    }


BUCKETS_IV = ("≤ -10%", "-10 a -3%", "-3 a +3%", "+3 a +10%", "≥ +10%")


def _indice_bucket(moneyness: float) -> int:
    if moneyness <= -10.0:
        return 0
    if moneyness < -3.0:
        return 1
    if moneyness <= 3.0:
        return 2
    if moneyness < 10.0:
        return 3
    return 4


def mapa_volatilidade(preco: float, cadeia: list[dict[str, Any]]) -> dict[str, Any]:
    """Monta dados do smile e do mapa de IV por vencimento e faixa de moneyness."""

    validos: list[dict[str, Any]] = []
    for item in cadeia:
        iv = _num_positivo(item.get("iv"))
        strike = _num_positivo(item.get("strike"))
        vencimento = item.get("vencimento")
        if iv is None or strike is None or not vencimento:
            continue
        mny_bruto = item.get("moneyness")
        if isinstance(mny_bruto, (int, float)) and not isinstance(mny_bruto, bool) and math.isfinite(float(mny_bruto)):
            moneyness = float(mny_bruto)
        else:
            moneyness = (strike / preco - 1) * 100 if preco > 0 else 0.0
        validos.append(
            {
                "vencimento": str(vencimento),
                "dias": int(item.get("dias") or 0),
                "strike": strike,
                "iv": iv,
                "tipo": str(item.get("tipo") or ""),
                "moneyness": moneyness,
            }
        )

    if not validos:
        return {
            "smile": [],
            "buckets": list(BUCKETS_IV),
            "mapa": [],
            "min_iv": None,
            "max_iv": None,
        }

    min_iv = min(p["iv"] for p in validos)
    max_iv = max(p["iv"] for p in validos)

    por_venc: dict[str, list[dict[str, Any]]] = {}
    for p in validos:
        por_venc.setdefault(p["vencimento"], []).append(p)

    smile: list[dict[str, Any]] = []
    mapa: list[dict[str, Any]] = []
    for venc in sorted(por_venc):
        grupo = por_venc[venc]
        if len(grupo) >= 2:
            ordenados = sorted(grupo, key=lambda p: (p["strike"], p["tipo"]))
            min_k = ordenados[0]["strike"]
            max_k = ordenados[-1]["strike"]
            min_iv_v = min(p["iv"] for p in ordenados)
            max_iv_v = max(p["iv"] for p in ordenados)
            pontos = []
            for p in ordenados:
                x = 50.0 if max_k == min_k else round(6.0 + 88.0 * (p["strike"] - min_k) / (max_k - min_k), 2)
                y = 50.0 if max_iv_v == min_iv_v else round(94.0 - 84.0 * (p["iv"] - min_iv_v) / (max_iv_v - min_iv_v), 2)
                pontos.append(
                    {
                        "strike": p["strike"],
                        "iv": p["iv"],
                        "tipo": p["tipo"],
                        "moneyness": p["moneyness"],
                        "x": x,
                        "y": y,
                    }
                )
            smile.append({"vencimento": venc, "dias": ordenados[0]["dias"], "pontos": pontos})

        baldes: list[list[float]] = [[] for _ in range(5)]
        for p in grupo:
            baldes[_indice_bucket(p["moneyness"])].append(p["iv"])

        celulas: list[float | None] = []
        classes: list[str] = []
        for balde in baldes:
            if not balde:
                celulas.append(None)
                classes.append("")
                continue
            med = float(median(balde))
            celulas.append(med)
            if max_iv == min_iv:
                classes.append("iv-3")
            else:
                pos = (med - min_iv) / (max_iv - min_iv)
                faixa = min(5, max(1, int(pos * 5) + 1))
                classes.append(f"iv-{faixa}")
        mapa.append({"vencimento": venc, "celulas": celulas, "classes": classes})

    return {
        "smile": smile,
        "buckets": list(BUCKETS_IV),
        "mapa": mapa,
        "min_iv": min_iv,
        "max_iv": max_iv,
    }
