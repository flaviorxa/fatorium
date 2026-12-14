import json
from datetime import date

import pandas as pd
import pytest

from app import config, db
from app.motor import consolidado, rankings


def _banco(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")


def _dados(ticker: str, **extra) -> dict:
    base = {
        "ticker": ticker,
        "nome": f"Empresa {ticker}",
        "classe": "acao_b3",
        "preco": 10.0,
        "data_ref": "2026-10-28",
        "indicadores": {"pl": 10.0, "pvp": 1.0, "dy": 5.0, "roe": 15.0},
    }
    base.update(extra)
    return base


def _gravar_ranking_com_dados(
    estrategia: str,
    itens: list[tuple[str, int]],
    setores: dict[str, str] | None = None,
    cnpjs: dict[str, str] | None = None,
    fora=(),
):
    with db.conectar() as conn:
        cursor = conn.execute(
            "INSERT INTO rankings (estrategia, gerado_em, config_json, universo_n) "
            "VALUES (?, ?, ?, ?)",
            (estrategia, "2026-10-28", "{}", len(itens) + len(fora)),
        )
        ranking_id = int(cursor.lastrowid)
        for ticker, posicao in itens:
            extra = {}
            if setores and ticker in setores:
                extra["setor"] = setores[ticker]
            if cnpjs and ticker in cnpjs:
                extra["cnpj"] = cnpjs[ticker]
            conn.execute(
                "INSERT INTO ranking_itens (ranking_id, ticker, posicao, pontuacao, "
                "dados_json, motivos_json, fora_da_lista) "
                "VALUES (?, ?, ?, ?, ?, '{}', 0)",
                (
                    ranking_id,
                    ticker,
                    posicao,
                    50.0,
                    json.dumps(_dados(ticker, **extra), ensure_ascii=False),
                ),
            )
        for ticker in fora:
            conn.execute(
                "INSERT INTO ranking_itens (ranking_id, ticker, posicao, pontuacao, "
                "dados_json, motivos_json, fora_da_lista) "
                "VALUES (?, ?, NULL, NULL, ?, '{}', 1)",
                (
                    ranking_id,
                    ticker,
                    json.dumps(
                        {"ticker": ticker, "motivo": "inelegível", "dados": {}},
                        ensure_ascii=False,
                    ),
                ),
            )


def _gravar_ranking(estrategia: str, itens: list[tuple[str, int]], fora=()):
    _gravar_ranking_com_dados(estrategia, itens, fora=fora)


def _lista(tickers: list[str]) -> list[tuple[str, int]]:
    return [(ticker, posicao) for posicao, ticker in enumerate(tickers, start=1)]


def test_primeiro_em_tres_listas_supera_terceiro(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    _gravar_ranking("graham", _lista(["AAAA3", "BBBB3", "CCCC3"]))
    _gravar_ranking("bazin", _lista(["AAAA3", "BBBB3", "CCCC3", "DDDD3", "EEEE3"]))
    _gravar_ranking(
        "qualidade",
        _lista(
            ["AAAA3", "BBBB3", "CCCC3", "DDDD3", "EEEE3", "FFFF3", "GGGG3",
             "HHHH3", "IIII3", "JJJJ3"]
        ),
    )

    itens = {item["ticker"]: item for item in consolidado.consolidar()}

    assert itens["AAAA3"]["pontuacao"] == pytest.approx(100.0)
    assert itens["AAAA3"]["pontuacao"] > itens["CCCC3"]["pontuacao"]
    assert itens["CCCC3"]["listas"] == 3
    assert itens["CCCC3"]["posicoes"]["graham"]["percentil"] == pytest.approx(1 / 3)


def test_minimo_de_listas_filtra_presenca_em_duas(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    _gravar_ranking("graham", _lista(["AAAA3", "BBBB3"]))
    _gravar_ranking("bazin", _lista(["AAAA3", "BBBB3"]))

    assert consolidado.consolidar() == []

    itens = {item["ticker"]: item for item in consolidado.consolidar({"min_listas": 2})}
    assert set(itens) == {"AAAA3", "BBBB3"}
    assert itens["AAAA3"]["listas"] == 2


def test_fora_da_lista_nao_pontua_nem_conta_lista(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    _gravar_ranking("graham", _lista(["AAAA3", "CCCC3"]), fora=["BBBB3"])
    _gravar_ranking("bazin", _lista(["BBBB3", "CCCC3"]))
    _gravar_ranking("qualidade", _lista(["BBBB3", "CCCC3"]))

    with_minimo_3 = {item["ticker"]: item for item in consolidado.consolidar()}
    assert "BBBB3" not in with_minimo_3

    with_minimo_2 = {
        item["ticker"]: item for item in consolidado.consolidar({"min_listas": 2})
    }
    assert with_minimo_2["BBBB3"]["listas"] == 2
    assert set(with_minimo_2["BBBB3"]["posicoes"]) == {"bazin", "qualidade"}


def test_posicoes_trazem_posicao_de_e_percentil(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    _gravar_ranking(
        "graham", _lista(["AAAA3", "BBBB3", "CCCC3", "DDDD3"])
    )

    item = next(
        item for item in consolidado.consolidar({"min_listas": 1}) if item["ticker"] == "BBBB3"
    )

    assert item["posicoes"]["graham"]["posicao"] == 2
    assert item["posicoes"]["graham"]["de"] == 4
    assert item["posicoes"]["graham"]["percentil"] == pytest.approx(0.75)


def test_gerar_rankings_grava_consolidado_sem_entrar_nas_ativas(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    db.upsert_ativo("AAAA3", nome="Empresa AAAA3", classe="acao_b3", setor="Energia")
    datas = pd.bdate_range("2024-01-01", periods=300)
    db.gravar_cotacoes(
        "AAAA3",
        pd.DataFrame(
            {
                "data": datas,
                "abertura": 10.0,
                "maxima": 10.1,
                "minima": 9.9,
                "fechamento": 10.0,
                "volume": 1_000_000.0,
            }
        ),
    )
    db.gravar_fundos("AAAA3", "2026-10-28", {"pl": 10.0, "pvp": 1.0, "dy": 5.0})

    rankings.gerar_rankings()

    with db.conectar() as conn:
        linhas = conn.execute(
            "SELECT COUNT(*) FROM rankings WHERE estrategia = 'consolidado'"
        ).fetchone()[0]
        linhas_eq = conn.execute(
            "SELECT COUNT(*) FROM rankings WHERE estrategia = 'consolidado_equilibrado'"
        ).fetchone()[0]
    assert linhas == 1
    assert linhas_eq == 1
    assert "consolidado" not in rankings.estrategias_ativas()
    assert "consolidado" not in rankings.ORDEM
    assert "consolidado_equilibrado" not in rankings.estrategias_ativas()
    assert "consolidado_equilibrado" not in rankings.ORDEM


def test_classico_regressao_pontuacao_e_ordem(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    _gravar_ranking("graham", _lista(["AAAA3", "BBBB3", "CCCC3"]))
    _gravar_ranking("bazin", _lista(["BBBB3", "AAAA3", "DDDD3", "CCCC3"]))
    _gravar_ranking("qualidade", _lista(["AAAA3", "CCCC3", "BBBB3", "EEEE3", "DDDD3"]))
    _gravar_ranking("dividendos", _lista(["DDDD3", "BBBB3"]))
    _gravar_ranking("consolidado_equilibrado", _lista(["EEEE3", "AAAA3"]))

    resultado = consolidado.consolidar()
    esperado = [
        ("BBBB3", 4, 8300 / 120),
        ("AAAA3", 3, 275 / 3),
        ("DDDD3", 3, 170 / 3),
        ("CCCC3", 3, 8300 / 180),
    ]

    assert [(item["ticker"], item["listas"]) for item in resultado] == [
        (ticker, listas) for ticker, listas, _ in esperado
    ]
    for item, (_, _, pontuacao) in zip(resultado, esperado):
        assert item["pontuacao"] == pytest.approx(pontuacao)
        assert set(item) == {
            "ticker",
            "classe",
            "nome",
            "preco",
            "data_ref",
            "posicoes",
            "listas",
            "pontuacao",
            "indicadores",
        }
        assert "consolidado_equilibrado" not in item["posicoes"]


def test_equilibrado_financeiras_usam_so_listas_aplicaveis(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    setores = {
        "ITUB4": "Bancos",
        "SANB3": "Bancos",
        "WEGE3": "Bens Industriais",
        "PSSA3": "Previdência e Seguros",
    }
    _gravar_ranking_com_dados(
        "pl_roe", _lista(["ITUB4", "SANB3", "WEGE3", "PSSA3"]), setores=setores
    )
    _gravar_ranking_com_dados(
        "bazin", _lista(["ITUB4", "SANB3", "WEGE3", "PSSA3"]), setores=setores
    )
    _gravar_ranking_com_dados(
        "dividendos", _lista(["ITUB4", "WEGE3", "PSSA3"]), setores=setores
    )
    _gravar_ranking_com_dados(
        "regularidade_proventos", _lista(["PSSA3", "WEGE3"]), setores=setores
    )
    _gravar_ranking_com_dados("graham", _lista(["PSSA3", "WEGE3"]), setores=setores)
    _gravar_ranking_com_dados("magic_formula", _lista(["WEGE3"]), setores=setores)
    _gravar_ranking_com_dados("qualidade", _lista(["WEGE3"]), setores=setores)
    _gravar_ranking_com_dados("earnings_yield", _lista(["VALE3"]), setores=setores)
    _gravar_ranking_com_dados("upside_consenso", _lista(["VALE3"]), setores=setores)
    _gravar_ranking_com_dados(
        "trend_template", _lista(["WEGE3", "ITUB4", "PSSA3"]), setores=setores
    )

    itens = {item["ticker"]: item for item in consolidado.consolidar_equilibrado()}

    assert "SANB3" not in itens
    assert itens["ITUB4"]["listas"] == 3
    assert itens["ITUB4"]["aplicaveis"] == 4
    assert itens["ITUB4"]["cobertura_pct"] == pytest.approx(75.0)

    assert itens["WEGE3"]["listas"] == 7
    assert itens["WEGE3"]["aplicaveis"] == 9
    assert itens["WEGE3"]["cobertura_pct"] == pytest.approx(7 / 9 * 100)

    assert itens["PSSA3"]["listas"] == 5
    assert itens["PSSA3"]["aplicaveis"] == 4
    assert itens["PSSA3"]["cobertura_pct"] == pytest.approx(100.0)
    assert itens["PSSA3"]["cobertura_bruta"] == pytest.approx(1.25)


def test_equilibrado_trend_off_por_padrao_e_toggle(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    listas_acao = [
        "magic_formula",
        "earnings_yield",
        "upside_consenso",
        "pl_roe",
        "graham",
        "bazin",
        "dividendos",
        "regularidade_proventos",
        "qualidade",
    ]
    for estrategia in listas_acao[:6]:
        tickers = ["ATIV3", "TRND3"] if estrategia != "bazin" else ["ATIV3"]
        _gravar_ranking(estrategia, _lista(tickers))
    for estrategia in listas_acao[6:]:
        _gravar_ranking(estrategia, _lista(["OUTR3"]))
    _gravar_ranking("trend_template", _lista(["TRND3"]))

    sem_trend_65 = {
        item["ticker"]: item
        for item in consolidado.consolidar_equilibrado({"cobertura_min": 0.65})
    }
    com_trend_65 = {
        item["ticker"]: item
        for item in consolidado.consolidar_equilibrado(
            {"cobertura_min": 0.65, "trend": True}
        )
    }
    assert "ATIV3" in sem_trend_65
    assert sem_trend_65["ATIV3"]["aplicaveis"] == 9
    assert "ATIV3" not in com_trend_65

    padrao = {item["ticker"]: item for item in consolidado.consolidar_equilibrado()}
    com_trend = {
        item["ticker"]: item
        for item in consolidado.consolidar_equilibrado({"trend": True})
    }
    assert "TRND3" not in padrao
    assert "TRND3" in com_trend
    assert com_trend["TRND3"]["listas"] == 6
    assert com_trend["TRND3"]["aplicaveis"] == 10
    assert "trend_template" in com_trend["TRND3"]["posicoes"]


def test_equilibrado_dedup_emissores_por_padrao(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    setores = {
        "PETR3": "Petróleo",
        "PETR4": "Petróleo",
        "VALE3": "Mineração",
        "VALE5": "Mineração",
    }
    cnpjs = {
        "PETR3": "33.000.167/0001-01",
        "PETR4": "33000167000101",
    }
    for estrategia in (
        "magic_formula",
        "earnings_yield",
        "upside_consenso",
        "pl_roe",
        "graham",
        "bazin",
    ):
        _gravar_ranking_com_dados(
            estrategia,
            _lista(["PETR4", "PETR3", "VALE3", "VALE5"]),
            setores=setores,
            cnpjs=cnpjs,
        )

    dedup_on = consolidado.consolidar_equilibrado()
    dedup_off = consolidado.consolidar_equilibrado({"dedup": False})

    assert [item["ticker"] for item in dedup_on] == ["PETR4", "VALE3"]
    assert [item["ticker"] for item in dedup_off] == ["PETR4", "PETR3", "VALE3", "VALE5"]


def test_personalizado_escolhe_listas_e_dedup(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    _gravar_ranking("graham", _lista(["PETR4", "PETR3", "AAAA3"]))
    _gravar_ranking("bazin", _lista(["BBBB3", "PETR4"]))
    _gravar_ranking("fiis_ltm", _lista(["HGLG11"]))

    sem_dedup = consolidado.consolidar_personalizado(
        {"listas": ["graham", "bazin", "fiis_ltm"], "dedup": False}
    )
    com_dedup = consolidado.consolidar_personalizado(
        {"listas": ["graham", "bazin", "fiis_ltm"], "dedup": True}
    )

    assert [item["ticker"] for item in sem_dedup] == [
        "BBBB3",
        "PETR4",
        "PETR3",
        "AAAA3",
    ]
    assert [item["ticker"] for item in com_dedup] == ["BBBB3", "PETR4", "AAAA3"]
    assert all(item["ticker"] != "HGLG11" for item in sem_dedup)


def test_personalizado_ordem_percentis_ou_classico(monkeypatch, tmp_path):
    _banco(monkeypatch, tmp_path)
    _gravar_ranking("graham", _lista(["PETR4", "VALE3", "AAAA3"]))
    _gravar_ranking("bazin", _lista(["VALE3", "BBBB3", "CCCC3"]))

    percentis = consolidado.consolidar_personalizado(
        {"listas": ["graham", "bazin"], "min_listas": 1, "ordem": "percentis"}
    )
    classico = consolidado.consolidar_personalizado(
        {"listas": ["graham", "bazin"], "min_listas": 1, "ordem": "classico"}
    )

    assert percentis[0]["ticker"] == "PETR4"
    assert percentis[1]["ticker"] == "VALE3"
    assert classico[0]["ticker"] == "VALE3"
    assert classico[0]["listas"] == 2
    assert classico[1]["ticker"] == "PETR4"


def test_sugerir_rebalanceamento_top10():
    itens = [
        {"ticker": "AAAA3", "preco": 10.0},
        {"ticker": "BBBB3", "preco": 20.0},
        {"ticker": "SEMP4", "preco": None},
        {"ticker": "CCCC3", "preco": 30.0},
    ]

    sugestao = consolidado.sugerir_rebalanceamento_top10(itens, 1000.0)

    assert [(i["ticker"], i["quantidade"], i["custo"]) for i in sugestao["itens"]] == [
        ("AAAA3", 33, 330.0),
        ("BBBB3", 16, 320.0),
        ("CCCC3", 11, 330.0),
    ]
    assert sugestao["investido"] == pytest.approx(980.0)
    assert sugestao["sobra"] == pytest.approx(20.0)

    vazio = consolidado.sugerir_rebalanceamento_top10(itens, 0.0)
    assert vazio == {"aporte": 0.0, "itens": [], "investido": 0.0, "sobra": 0.0}


def test_dias_desde_data_ref_e_defasagem():
    hoje = date(2026, 1, 1)

    assert (
        consolidado.dias_desde_data_ref({"data_ref": "2025-01-01"}, hoje=hoje)
        == 365
    )
    assert consolidado.dias_desde_data_ref({}, hoje=hoje) is None
    assert consolidado.dias_desde_data_ref({"data_ref": None}, hoje=hoje) is None
    assert (
        consolidado.dias_desde_data_ref({"data_ref": "invalida"}, hoje=hoje)
        is None
    )
