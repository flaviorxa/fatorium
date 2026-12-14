"""Ranking consolidado: média dos percentis de posição entre estratégias.

Cada estratégia tem uma lista de tamanho próprio (ações, FIIs, ETFs). Comparar
posições absolutas entre listas diferentes não faz sentido, então a posição é
normalizada em percentil: ``(N - posicao + 1) / N``. O consolidado só entra com
ativos presentes em pelo menos ``min_listas`` listas.
"""

from __future__ import annotations

import json
import math
from datetime import date
from typing import Any

from app import db
from app.motor import estrategias, rankings

CONFIG_PADRAO: dict[str, Any] = {"min_listas": 3}
EXCLUIDAS: set[str] = {"fiis_ltm", "dividendos_projetados"}
LISTAS_FINANCEIRAS: set[str] = {
    "pl_roe",
    "bazin",
    "dividendos",
    "regularidade_proventos",
}
CONFIG_EQUILIBRADO: dict[str, Any] = {
    "min_listas": 3,
    "cobertura_min": 0.60,
    "trend": False,
    "dedup": True,
}
CONFIG_PERSONALIZADO: dict[str, Any] = {
    "listas": [],
    "dedup": False,
    "min_listas": 1,
    "ordem": "percentis",
}


def listas_consideradas() -> tuple[str, ...]:
    """Estratégias ativas elegíveis para composição do consolidado."""

    # ``fiis_ltm`` é ranking de desempenho e ``dividendos_projetados`` é
    # estimativa de terceiro: nenhum dos dois conta como mais uma lista para o
    # ativo no consolidado.
    return tuple(a for a in rankings.estrategias_ativas() if a not in EXCLUIDAS)


def _config(config: dict[str, Any] | None) -> dict[str, Any]:
    base = dict(CONFIG_PADRAO)
    if isinstance(config, dict):
        base.update(config)
    try:
        base["min_listas"] = max(1, int(base.get("min_listas", 3)))
    except (TypeError, ValueError):
        base["min_listas"] = CONFIG_PADRAO["min_listas"]
    return base


def _json(texto: Any) -> dict[str, Any]:
    if texto is None:
        return {}
    try:
        valor = json.loads(texto)
    except (TypeError, json.JSONDecodeError):
        return {}
    return valor if isinstance(valor, dict) else {}


def _indicadores(dados: dict[str, Any]) -> dict[str, Any]:
    origem = dados.get("indicadores") or {}
    if not isinstance(origem, dict):
        origem = {}
    return {
        chave: origem.get(chave) if origem.get(chave) is not None else dados.get(chave)
        for chave in ("pl", "pvp", "dy", "roe")
    }


def _ultimos_rankings(
    estrategias_lista: list[str] | tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    consideradas = listas_consideradas()
    if estrategias_lista is None:
        ativas = list(consideradas)
    else:
        permitidas = set(estrategias_lista)
        ativas = [a for a in consideradas if a in permitidas]
    if not ativas:
        return []
    marcadores = ", ".join("?" for _ in ativas)
    with db.conectar() as conn:
        linhas = conn.execute(
            f"""
            SELECT r.id, r.estrategia
              FROM rankings r
             WHERE r.estrategia IN ({marcadores})
               AND r.id IN (SELECT MAX(id) FROM rankings GROUP BY estrategia)
            """,
            ativas,
        ).fetchall()
    por_estrategia = {linha["estrategia"]: dict(linha) for linha in linhas}
    return [por_estrategia[nome] for nome in ativas if nome in por_estrategia]


def _itens_do_ranking(ranking_id: int) -> list[dict[str, Any]]:
    with db.conectar() as conn:
        linhas = conn.execute(
            """
            SELECT ticker, posicao, dados_json
              FROM ranking_itens
             WHERE ranking_id = ?
               AND fora_da_lista = 0
               AND posicao IS NOT NULL
               AND ticker NOT IN (
                   SELECT ticker FROM ativos WHERE ativo = 0
               )
             ORDER BY posicao, ticker
            """,
            (ranking_id,),
        ).fetchall()
    return [dict(linha) for linha in linhas]


def _percentis(
    estrategias_lista: list[str] | tuple[str, ...] | None = None,
) -> dict[str, dict[str, Any]]:
    por_ticker: dict[str, dict[str, Any]] = {}
    for ranking in _ultimos_rankings(estrategias_lista):
        estrategia = ranking["estrategia"]
        itens = _itens_do_ranking(int(ranking["id"]))
        total = len(itens)
        if total == 0:
            continue

        for item in itens:
            ticker = str(item["ticker"]).strip().upper()
            if not ticker:
                continue
            try:
                posicao = int(item["posicao"])
            except (TypeError, ValueError):
                continue
            if posicao < 1 or posicao > total:
                continue

            percentil = (total - posicao + 1) / total
            dados = _json(item.get("dados_json"))
            acumulado = por_ticker.setdefault(
                ticker,
                {
                    "ticker": ticker,
                    "classe": None,
                    "nome": None,
                    "setor": None,
                    "cnpj": None,
                    "preco": None,
                    "data_ref": None,
                    "posicoes": {},
                    "percentis": [],
                    "_indicadores": {},
                },
            )

            acumulado["posicoes"][estrategia] = {
                "posicao": posicao,
                "de": total,
                "percentil": percentil,
            }
            acumulado["percentis"].append(percentil)

            for chave in ("classe", "nome", "setor", "cnpj", "preco", "data_ref"):
                if acumulado.get(chave) is None and dados.get(chave) is not None:
                    acumulado[chave] = dados.get(chave)
            for chave, valor in _indicadores(dados).items():
                if acumulado["_indicadores"].get(chave) is None and valor is not None:
                    acumulado["_indicadores"][chave] = valor

    return por_ticker


def _chave_emissor(item: dict[str, Any]) -> str:
    cnpj = item.get("cnpj")
    if cnpj is not None:
        digitos = "".join(c for c in str(cnpj) if c.isdigit())
        if digitos:
            return digitos
    return str(item["ticker"])[:4].upper()


def _deduplicar(itens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    vistos: set[str] = set()
    resultado: list[dict[str, Any]] = []
    for item in itens:
        chave = _chave_emissor(item)
        if chave in vistos:
            continue
        vistos.add(chave)
        resultado.append(item)
    return resultado


def eh_financeiro(item: dict[str, Any]) -> bool:
    """Indica se o ativo pertence a um setor financeiro reconhecido pelo motor."""

    return estrategias._setor_financeiro(
        {"setor": item.get("setor")},
        estrategias.CONFIG_PADRAO,
    )


def consolidar(config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Devolve os ativos com a média dos percentis nas listas mais recentes."""

    configuracao = _config(config)
    minimo = int(configuracao["min_listas"])

    resultado: list[dict[str, Any]] = []
    for acumulado in _percentis().values():
        listas = len(acumulado["posicoes"])
        if listas < minimo:
            continue
        percentis = acumulado.pop("percentis")
        indicadores = acumulado.pop("_indicadores")
        acumulado.pop("setor", None)
        acumulado.pop("cnpj", None)
        acumulado["listas"] = listas
        acumulado["pontuacao"] = 100 * sum(percentis) / len(percentis)
        acumulado["indicadores"] = indicadores
        resultado.append(acumulado)

    resultado.sort(
        key=lambda item: (
            -item["listas"],
            -item["pontuacao"],
            item["ticker"],
        )
    )
    return resultado


def consolidar_equilibrado(
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Devolve o consolidado ponderado por cobertura setorial e sem duplicar emissores."""

    base = dict(CONFIG_EQUILIBRADO)
    if isinstance(config, dict):
        base.update(config)
    try:
        min_listas = max(1, int(base.get("min_listas", 3)))
    except (TypeError, ValueError):
        min_listas = int(CONFIG_EQUILIBRADO["min_listas"])
    try:
        cobertura_min = float(base.get("cobertura_min", 0.60))
    except (TypeError, ValueError):
        cobertura_min = float(CONFIG_EQUILIBRADO["cobertura_min"])
    trend = bool(base.get("trend", False))
    dedup = bool(base.get("dedup", True))

    ativas = [a for a in listas_consideradas() if trend or a != "trend_template"]
    por_ticker = _percentis(ativas)

    resultado: list[dict[str, Any]] = []
    for item in por_ticker.values():
        classe = item.get("classe")
        classe_ref = "acao_b3" if classe == "bdr" else classe
        aplicaveis_base = [
            a for a in ativas if classe_ref in rankings.classes_da_estrategia(a)
        ]
        if eh_financeiro(item):
            aplicaveis = [
                a
                for a in aplicaveis_base
                if a in LISTAS_FINANCEIRAS or (a == "trend_template" and trend)
            ]
        else:
            aplicaveis = aplicaveis_base

        listas = len(item["posicoes"])
        n_aplicaveis = len(aplicaveis)
        if n_aplicaveis == 0 or listas < min_listas:
            continue

        cobertura = listas / n_aplicaveis
        if cobertura < cobertura_min:
            continue

        percentis = item.pop("percentis")
        indicadores = item.pop("_indicadores")
        item["aplicaveis"] = n_aplicaveis
        item["cobertura"] = min(1.0, cobertura)
        item["cobertura_bruta"] = cobertura
        item["cobertura_pct"] = min(1.0, cobertura) * 100
        item["listas"] = listas
        item["pontuacao"] = 100 * sum(percentis) / len(percentis)
        item["indicadores"] = indicadores
        resultado.append(item)

    resultado.sort(
        key=lambda item: (
            -item["pontuacao"],
            -item["cobertura"],
            -item["listas"],
            item["ticker"],
        )
    )
    if dedup:
        resultado = _deduplicar(resultado)
    return resultado


def consolidar_personalizado(
    config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Devolve o consolidado calculado apenas sobre as listas selecionadas."""

    base = dict(CONFIG_PERSONALIZADO)
    if isinstance(config, dict):
        base.update(config)
    escolhidas = set(base.get("listas") or [])
    validas = [
        a
        for a in rankings.estrategias_ativas()
        if a in escolhidas and a not in EXCLUIDAS
    ]
    if not validas:
        return []

    try:
        min_listas = max(1, int(base.get("min_listas", 1)))
    except (TypeError, ValueError):
        min_listas = int(CONFIG_PERSONALIZADO["min_listas"])
    dedup = bool(base.get("dedup", False))
    ordem = str(base.get("ordem") or "percentis").strip().lower()
    if ordem not in {"percentis", "classico"}:
        ordem = "percentis"

    resultado: list[dict[str, Any]] = []
    for item in _percentis(validas).values():
        listas = len(item["posicoes"])
        if listas < min_listas:
            continue
        percentis = item.pop("percentis")
        indicadores = item.pop("_indicadores")
        item["listas"] = listas
        item["pontuacao"] = 100 * sum(percentis) / len(percentis)
        item["indicadores"] = indicadores
        resultado.append(item)

    if ordem == "classico":
        resultado.sort(
            key=lambda item: (
                -item["listas"],
                -item["pontuacao"],
                item["ticker"],
            )
        )
    else:
        resultado.sort(
            key=lambda item: (
                -item["pontuacao"],
                -item["listas"],
                item["ticker"],
            )
        )
    if dedup:
        resultado = _deduplicar(resultado)
    return resultado


def sugerir_rebalanceamento_top10(
    itens: list[dict[str, Any]],
    aporte: float,
    n: int = 10,
) -> dict[str, Any]:
    """Divide ``aporte`` igualmente entre os primeiros ``n`` ativos com preço válido."""

    try:
        valor_aporte = float(aporte)
    except (TypeError, ValueError):
        return {"aporte": 0.0, "itens": [], "investido": 0.0, "sobra": 0.0}
    if not math.isfinite(valor_aporte) or valor_aporte <= 0 or n <= 0:
        return {"aporte": 0.0, "itens": [], "investido": 0.0, "sobra": 0.0}

    elegiveis: list[tuple[dict[str, Any], float]] = []
    for item in itens[:n]:
        try:
            preco = float(item.get("preco"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(preco) or preco <= 0:
            continue
        elegiveis.append((item, preco))

    if not elegiveis:
        return {
            "aporte": valor_aporte,
            "itens": [],
            "investido": 0.0,
            "sobra": valor_aporte,
        }

    fatia = valor_aporte / len(elegiveis)
    sugestoes: list[dict[str, Any]] = []
    for item, preco in elegiveis:
        quantidade = int((fatia + 1e-9) // preco)
        custo = quantidade * preco
        sugestoes.append(
            {
                "ticker": item["ticker"],
                "preco": preco,
                "quantidade": quantidade,
                "custo": custo,
            }
        )

    investido = sum(sugestao["custo"] for sugestao in sugestoes)
    sobra = valor_aporte - investido
    return {
        "aporte": valor_aporte,
        "itens": sugestoes,
        "investido": investido,
        "sobra": sobra,
    }


def dias_desde_data_ref(
    item: dict[str, Any], hoje: date | None = None
) -> int | None:
    """Dias entre a data de referência dos dados e hoje (None se não houver data)."""
    bruto = item.get("data_ref")
    if bruto is None:
        return None
    try:
        referencia = date.fromisoformat(str(bruto)[:10])
    except ValueError:
        return None
    return max(0, ((hoje or date.today()) - referencia).days)
