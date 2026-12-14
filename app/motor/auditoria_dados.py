"""Conferência automática da qualidade dos dados exibidos no site.

Não corrige nada: aponta divergências entre fontes e valores recalculados para
que apareçam em /fontes antes de virarem número errado na tela.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any

from app import db

ROTULOS = {
    "dy_janela": "DY: virada da janela de 365 dias na fonte",
    "dy_cobertura": "DY: fonte diverge dos proventos pagos",
    "provento_faltando": "DY: proventos parecem faltar na série",
    "fonte_desatualizada": "Fundamentos sem atualização",
    "cvm_desatualizada": "CVM com referência antiga",
    "cotacao_desatualizada": "Cotação sem atualização",
    "cvm_divergencia": "CVM x Fundamentus",
    "ev_divergente": "EV divergente",
}


def _num(valor: Any) -> float | None:
    if isinstance(valor, bool) or valor is None:
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero


def _data(valor: Any) -> date | None:
    try:
        return date.fromisoformat(str(valor)[:10])
    except (TypeError, ValueError):
        return None


def _soma_proventos(
    proventos: list[tuple[date, float]], inicio: date, fim: date
) -> float:
    return sum(valor for quando, valor in proventos if inicio <= quando <= fim)


def auditar(hoje: date | None = None) -> dict[str, Any]:
    """Recalcula os indicadores sensíveis e devolve as divergências por tipo."""

    hoje = hoje or date.today()
    with db.conectar() as conn:
        ativos = [
            (str(l["ticker"]).upper(), l["classe"])
            for l in conn.execute("SELECT ticker, classe FROM ativos WHERE ativo=1")
        ]
        linhas = conn.execute(
            """
            SELECT ticker, campo, valor, fonte, data_ref
              FROM fundamentos
             ORDER BY data_ref ASC,
                      CASE fonte WHEN 'fundamentus' THEN 4 WHEN 'cvm_dfp' THEN 3
                                 WHEN 'yahoo' THEN 2 ELSE 0 END
            """
        ).fetchall()
        proventos_linhas = conn.execute(
            "SELECT ticker, data_ex, valor FROM proventos WHERE fonte = 'yahoo'"
        ).fetchall()
        cotacoes = conn.execute(
            """
            SELECT c.ticker, c.data, c.fechamento
              FROM cotacoes c
              JOIN (SELECT ticker, MAX(data) AS ultima FROM cotacoes GROUP BY ticker) x
                ON x.ticker = c.ticker AND x.ultima = c.data
            """
        ).fetchall()

    campos: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for linha in linhas:
        ticker = str(linha["ticker"]).upper()
        campos[ticker][str(linha["campo"])] = {
            "valor": linha["valor"],
            "fonte": linha["fonte"],
            "data_ref": linha["data_ref"],
        }

    proventos: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for linha in proventos_linhas:
        quando = _data(linha["data_ex"])
        valor = _num(linha["valor"])
        if quando is not None and valor is not None and valor > 0:
            proventos[str(linha["ticker"]).upper()].append((quando, valor))

    ultima_cotacao: dict[str, tuple[date | None, float | None]] = {}
    for linha in cotacoes:
        ultima_cotacao[str(linha["ticker"]).upper()] = (
            _data(linha["data"]),
            _num(linha["fechamento"]),
        )

    excecoes: list[dict[str, str]] = []

    def adicionar(ticker: str, tipo: str, detalhe: str) -> None:
        excecoes.append({"ticker": ticker, "tipo": tipo, "detalhe": detalhe})

    for ticker, classe in ativos:
        valores = campos.get(ticker, {})
        ps = proventos.get(ticker, [])
        dy_info = valores.get("dy") or {}
        dy = _num(dy_info.get("valor"))
        dy_ref = _data(dy_info.get("data_ref"))
        preco_info = valores.get("preco") or {}
        preco_fonte = _num(preco_info.get("valor"))
        if preco_fonte is None:
            preco_fonte = ultima_cotacao.get(ticker, (None, None))[1]
        cot_data, cot_preco = ultima_cotacao.get(ticker, (None, None))
        preco_hoje = cot_preco if cot_preco is not None else preco_fonte

        datas_fonte = [
            _data(info.get("data_ref"))
            for info in valores.values()
            if info.get("fonte") == "fundamentus" and info.get("data_ref")
        ]
        datas_fonte = [d for d in datas_fonte if d is not None]
        if datas_fonte:
            ultima_fonte = max(datas_fonte)
            idade = (hoje - ultima_fonte).days
            if idade > 7:
                adicionar(
                    ticker,
                    "fonte_desatualizada",
                    f"Fundamentus em {ultima_fonte.strftime('%d/%m/%Y')} ({idade} dias)",
                )
        if cot_data is not None and (hoje - cot_data).days > 7:
            adicionar(
                ticker,
                "cotacao_desatualizada",
                f"última cotação em {cot_data.strftime('%d/%m/%Y')}",
            )

        cvm_info = valores.get("cvm_data_ref") or {}
        cvm_ref = _data(cvm_info.get("valor"))
        if cvm_ref is not None and (hoje - cvm_ref).days > 210:
            adicionar(
                ticker,
                "cvm_desatualizada",
                f"DFP/ITR de referência {cvm_ref.strftime('%d/%m/%Y')}",
            )

        if dy is not None and preco_fonte and preco_fonte > 0:
            ref = dy_ref or hoje
            soma_fonte = _soma_proventos(
                ps, ref - timedelta(days=365), ref
            )
            calc_fonte = soma_fonte / preco_fonte * 100
            diferenca_fonte = abs(dy - calc_fonte)
            if diferenca_fonte > 1.0:
                if dy > calc_fonte:
                    adicionar(
                        ticker,
                        "provento_faltando",
                        f"fonte {dy:.2f}% x proventos {calc_fonte:.2f}% "
                        f"em {ref.strftime('%d/%m/%Y')} (possível evento faltando)",
                    )
                else:
                    adicionar(
                        ticker,
                        "dy_cobertura",
                        f"fonte {dy:.2f}% x proventos {calc_fonte:.2f}% "
                        f"em {ref.strftime('%d/%m/%Y')}",
                    )
            elif preco_hoje and preco_hoje > 0:
                soma_hoje = _soma_proventos(
                    ps, hoje - timedelta(days=365), hoje
                )
                calc_hoje = soma_hoje / preco_hoje * 100
                if abs(dy - calc_hoje) > 1.0:
                    adicionar(
                        ticker,
                        "dy_janela",
                        f"fonte {dy:.2f}% ({ref.strftime('%d/%m')}) x "
                        f"calculado hoje {calc_hoje:.2f}%",
                    )

        div_json = valores.get("cvm_divergencias")
        if div_json and isinstance(div_json.get("valor"), str):
            try:
                import json

                divergencias = json.loads(div_json["valor"])
            except (TypeError, ValueError):
                divergencias = []
            if isinstance(divergencias, list):
                for item in divergencias:
                    if not isinstance(item, dict):
                        continue
                    adicionar(
                        ticker,
                        "cvm_divergencia",
                        f"{item.get('campo')}: CVM {item.get('cvm')} x "
                        f"Fundamentus {item.get('fundamentus')} "
                        f"({item.get('diferenca_pct')}%)",
                    )

        def campo_num(nome: str) -> float | None:
            return _num((valores.get(nome) or {}).get("valor"))

        ev_ebit = campo_num("ev_ebit")
        ebit = campo_num("ebit_12m")
        patrimonio = campo_num("patrimonio_liquido")
        pvp = campo_num("pvp")
        divida = campo_num("divida_bruta")
        caixa = campo_num("caixa")
        if (
            ev_ebit is not None
            and ebit is not None
            and patrimonio is not None
            and pvp is not None
            and divida is not None
            and caixa is not None
            and ev_ebit > 0
            and ebit > 0
            and patrimonio > 0
            and pvp > 0
        ):
            ev_fonte = ev_ebit * ebit
            ev_calc = patrimonio * pvp + divida - caixa
            if ev_fonte > 0 and abs(ev_calc / ev_fonte - 1) > 0.15:
                adicionar(
                    ticker,
                    "ev_divergente",
                    f"EV calculado R$ {ev_calc / 1e9:.1f} bi x "
                    f"EV/EBIT·EBIT R$ {ev_fonte / 1e9:.1f} bi",
                )

    contagem = Counter(item["tipo"] for item in excecoes)
    resumo = [
        {
            "tipo": tipo,
            "rotulo": ROTULOS.get(tipo, tipo),
            "quantidade": quantidade,
        }
        for tipo, quantidade in contagem.most_common()
    ]
    excecoes.sort(key=lambda item: (item["tipo"], item["ticker"]))
    return {
        "hoje": hoje.isoformat(),
        "total_ativos": len(ativos),
        "total_excecoes": len(excecoes),
        "resumo": resumo,
        "excecoes": excecoes,
    }
