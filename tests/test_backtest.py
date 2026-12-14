from datetime import date

import numpy as np
import pandas as pd
import pytest

from app import config, db
from app.motor import backtest, estrategias


@pytest.fixture()
def banco(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")


def _inserir_ativo(
    ticker: str,
    datas,
    fechamentos,
    *,
    campos: dict | None = None,
    data_ref: str | None = None,
    classe: str = "acao_b3",
    setor: str = "Energia",
    proventos: list[dict] | None = None,
) -> None:
    db.upsert_ativo(ticker, nome=f"Empresa {ticker}", classe=classe, setor=setor)
    db.gravar_cotacoes(
        ticker,
        pd.DataFrame(
            {
                "data": datas,
                "abertura": fechamentos,
                "maxima": np.asarray(fechamentos) * 1.01,
                "minima": np.asarray(fechamentos) * 0.99,
                "fechamento": fechamentos,
                "volume": 1_000_000.0,
            }
        ),
    )
    if campos and data_ref:
        db.gravar_fundos(ticker, data_ref, campos)
    if proventos:
        db.gravar_proventos(
            ticker,
            pd.DataFrame(
                [
                    {
                        "data_ex": item["data_ex"],
                        "valor": item["valor"],
                        "tipo": item.get("tipo", "dividendo"),
                    }
                    for item in proventos
                ]
            ),
        )


def _crescente(inicio: str, periodos: int, de: float = 10.0, ate: float = 20.0):
    datas = pd.bdate_range(inicio, periods=periodos)
    return datas, np.linspace(de, ate, periodos)


def test_look_ahead_nao_escolhe_ativo_que_ainda_nao_existia(banco):
    datas_a, precos_a = _crescente("2024-01-02", 420, 10.0, 30.0)
    _inserir_ativo("AAAA3", datas_a, precos_a)

    datas_b, precos_b = _crescente("2025-06-02", 120, 5.0, 40.0)
    _inserir_ativo("BBBB3", datas_b, precos_b)

    resultado = backtest.simular(
        "trend_template",
        date(2025, 1, 2),
        date(2025, 9, 30),
        rebalanceamento_meses=1,
        top_n=1,
    )

    escolhidos = {
        ticker
        for carteira in resultado["carteiras"]
        for ticker in carteira["tickers"]
    }
    assert "BBBB3" not in escolhidos
    assert resultado["rebalanceamentos"] >= 2


def test_preco_futuro_nao_muda_a_ultima_carteira(banco):
    datas, precos = _crescente("2024-01-02", 400, 10.0, 25.0)
    _inserir_ativo("AAAA3", datas, precos)
    _inserir_ativo("BBBB3", datas, np.linspace(20.0, 10.0, len(datas)))

    primeira = backtest.simular(
        "trend_template",
        date(2025, 1, 2),
        date(2025, 6, 30),
        rebalanceamento_meses=3,
        top_n=1,
    )
    ultima_antes = primeira["carteiras"][-1]

    # Um salto depois da última decisão (abril) não pode alterar a escolha.
    fortes = precos.copy()
    fortes[-40:] = fortes[-40:] * 10
    db.gravar_cotacoes(
        "BBBB3",
        pd.DataFrame(
            {
                "data": datas,
                "abertura": fortes,
                "maxima": fortes,
                "minima": fortes,
                "fechamento": fortes,
                "volume": 1_000_000.0,
            }
        ),
    )

    segunda = backtest.simular(
        "trend_template",
        date(2025, 1, 2),
        date(2025, 6, 30),
        rebalanceamento_meses=3,
        top_n=1,
    )

    assert segunda["carteiras"][-1] == ultima_antes


def test_drawdown_maximo_100_80_120(banco):
    assert backtest._drawdown_maximo([100.0, 80.0, 120.0]) == pytest.approx(20.0)


def test_custo_reduz_o_valor_final(banco):
    datas = pd.bdate_range("2024-01-02", periods=500)
    _inserir_ativo("AAAA3", datas, np.linspace(10.0, 80.0, len(datas)))
    _inserir_ativo("BBBB3", datas, np.linspace(30.0, 31.0, len(datas)))

    sem_custo = backtest.simular(
        "trend_template",
        date(2025, 1, 2),
        date(2025, 12, 31),
        rebalanceamento_meses=1,
        top_n=2,
        custo_bps=0,
    )
    com_custo = backtest.simular(
        "trend_template",
        date(2025, 1, 2),
        date(2025, 12, 31),
        rebalanceamento_meses=1,
        top_n=2,
        custo_bps=10,
    )

    assert com_custo["valor_final"] < sem_custo["valor_final"]
    diferenca_relativa = 1 - com_custo["valor_final"] / sem_custo["valor_final"]
    assert 0 < diferenca_relativa < 0.1


def test_fundamentalista_antes_da_primeira_foto_reduz_periodo(banco):
    datas = pd.bdate_range("2024-01-02", periods=750)
    _inserir_ativo(
        "AAAA3",
        datas,
        np.linspace(8.0, 12.0, len(datas)),
        campos={
            "pl": 8.0,
            "pvp": 1.0,
            "lpa": 1.5,
            "vpa": 12.0,
            "lucro_12m": 100.0,
            "divida_liquida": 50.0,
            "patrimonio_liquido": 500.0,
            "liquidez_corrente": 2.0,
        },
        data_ref="2026-01-02",
    )

    resultado = backtest.simular(
        "graham",
        date(2024, 1, 2),
        date(2026, 10, 28),
        rebalanceamento_meses=3,
    )

    assert resultado["cobertura"]["primeira_foto"] == "2026-01-02"
    assert any(
        "sem foto de fundamentos antes de 2026-01-02" in item
        for item in resultado["limitacoes"]
    )
    assert resultado["inicio"] >= "2026-01-02"
    assert resultado["rebalanceamentos"] >= 1


def test_magic_formula_deriva_valor_firma_asof(banco):
    datas = pd.bdate_range("2024-01-02", periods=500)
    _inserir_ativo(
        "AAAA3",
        datas,
        np.linspace(8.0, 15.0, len(datas)),
        campos={
            "nro_acoes": 1_000.0,
            "divida_bruta": 100.0,
            "caixa": 50.0,
            "ebit_12m": 200.0,
            "patrimonio_liquido": 1_000.0,
            "divida_liquida": 50.0,
        },
        data_ref="2024-12-30",
    )

    resultado = backtest.simular(
        "magic_formula",
        date(2025, 1, 2),
        date(2025, 12, 31),
        rebalanceamento_meses=3,
    )

    assert resultado["carteiras"][0]["tickers"]
    assert any(
        "AAAA3" in carteira["tickers"] for carteira in resultado["carteiras"]
    )
    assert not any(
        "nenhum ativo elegível em" in item for item in resultado["limitacoes"]
    )


def test_trend_template_backtest_nao_inclui_fii_etf_cripto(banco):
    datas = pd.bdate_range("2024-01-02", periods=500)
    _inserir_ativo("AAAA3", datas, np.linspace(10.0, 30.0, len(datas)))
    _inserir_ativo(
        "FIIX11",
        datas,
        np.linspace(10.0, 40.0, len(datas)),
        classe="fii",
        setor=None,
    )
    _inserir_ativo(
        "ETF11",
        datas,
        np.linspace(10.0, 40.0, len(datas)),
        classe="etf",
        setor=None,
    )
    _inserir_ativo(
        "BTC-USD",
        datas,
        np.linspace(10.0, 40.0, len(datas)),
        classe="cripto",
        setor=None,
    )

    resultado = backtest.simular(
        "trend_template",
        date(2025, 1, 2),
        date(2025, 12, 31),
        rebalanceamento_meses=3,
        top_n=10,
    )

    escolhidos = {
        ticker
        for carteira in resultado["carteiras"]
        for ticker in carteira["tickers"]
    }
    assert "AAAA3" in escolhidos
    assert not escolhidos & {"FIIX11", "ETF11", "BTC-USD"}


def test_rebalanceamento_sem_elegiveis_registra_limitacao(banco):
    datas = pd.bdate_range("2024-01-02", periods=500)
    _inserir_ativo(
        "AAAA3",
        datas,
        np.linspace(8.0, 15.0, len(datas)),
        campos={"pl": 10.0},
        data_ref="2024-12-30",
    )

    resultado = backtest.simular(
        "magic_formula",
        date(2025, 1, 2),
        date(2025, 12, 31),
        rebalanceamento_meses=3,
    )

    assert any(
        "nenhum ativo elegível em" in item for item in resultado["limitacoes"]
    )
    assert all(not carteira["tickers"] for carteira in resultado["carteiras"])
    assert (
        "simulação sem carteira: verifique elegibilidade"
        in resultado["limitacoes"]
    )


def test_classes_da_estrategia_usa_a_mesma_regra_do_ranking():
    from app.motor import rankings

    assert rankings.classes_da_estrategia("fiis") == {"fii"}
    assert rankings.classes_da_estrategia("etfs") == {"etf"}
    assert rankings.classes_da_estrategia("trend_template") == {"acao_b3", "bdr"}


def _inserir_fotos_completas(
    quantidade: int = 20,
    *,
    data_ref: str = "2026-10-28",
    ebit: float = 200.0,
    data_inicio: str = "2025-01-02",
    data_fim: str = "2026-10-30",
) -> None:
    datas = pd.bdate_range(data_inicio, data_fim)
    for indice in range(quantidade):
        _inserir_ativo(
            f"COMP{indice:02d}3",
            datas,
            np.linspace(8.0, 12.0, len(datas)),
            campos={
                "ebit_12m": ebit,
                "nro_acoes": 1_000.0,
                "divida_bruta": 100.0,
                "caixa": 50.0,
                "patrimonio_liquido": 1_000.0,
            },
            data_ref=data_ref,
        )


def test_fundamentalista_comeca_na_primeira_foto_completa(banco):
    _inserir_fotos_completas()

    resultado = backtest.simular(
        "magic_formula",
        date(2026, 1, 1),
        date(2026, 10, 30),
        rebalanceamento_meses=1,
    )

    assert resultado["cobertura"]["primeira_foto_completa"] == "2026-10-28"
    assert resultado["inicio_pedido"] == "2026-01-01"
    assert resultado["inicio"] == "2026-10-28"
    assert any(
        "sem foto completa de fundamentos antes de 2026-10-28" in item
        for item in resultado["limitacoes"]
    )
    assert resultado["rebalanceamentos"] >= 1
    assert resultado["carteiras"][0]["tickers"]


def test_fundamentalista_sem_periodo_simulavel_devolve_erro(banco):
    _inserir_fotos_completas()

    resultado = backtest.simular(
        "magic_formula",
        date(2026, 1, 1),
        date(2026, 10, 28),
        rebalanceamento_meses=1,
    )

    assert resultado["erro"] == "sem período simulável"
    assert resultado["inicio_pedido"] == "2026-01-01"
    assert resultado["inicio"] == "2026-10-28"
    assert resultado["retorno_total_pct"] is None
    assert resultado["retorno_anualizado_pct"] is None
    assert resultado["volatilidade_anual_pct"] is None
    assert resultado["drawdown_maximo_pct"] is None
    assert resultado["serie"] == []
    assert any("sem período simulável" in item for item in resultado["limitacoes"])


def test_rebalanceamento_sem_elegiveis_nomeia_o_que_faltou_com_contagem(banco):
    _inserir_fotos_completas(ebit=-1.0)

    resultado = backtest.simular(
        "magic_formula",
        date(2026, 1, 1),
        date(2026, 10, 30),
        rebalanceamento_meses=1,
    )

    limitacao = next(
        item
        for item in resultado["limitacoes"]
        if "nenhum ativo elegível em 2026-10-28" in item
    )
    assert "20" in limitacao


def test_somar_meses():
    assert backtest._somar_meses(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert backtest._somar_meses(date(2024, 12, 15), 2) == date(2025, 2, 15)
    assert backtest._somar_meses(date(2024, 1, 15), 13) == date(2025, 2, 15)


def test_execucao_t1_open_usa_abertura_e_data_seguinte(banco):
    datas = pd.bdate_range("2025-01-02", periods=30)
    fechamentos = [10.0] * len(datas)
    aberturas = [10.0] * len(datas)
    aberturas[1] = 20.0

    db.upsert_ativo("AAAA3", nome="Empresa AAAA3", classe="acao_b3", setor="Energia")
    db.gravar_cotacoes(
        "AAAA3",
        pd.DataFrame(
            {
                "data": datas,
                "abertura": aberturas,
                "maxima": np.maximum(aberturas, fechamentos) * 1.01,
                "minima": np.minimum(aberturas, fechamentos) * 0.99,
                "fechamento": fechamentos,
                "volume": 1_000_000.0,
            }
        ),
    )
    db.gravar_fundos(
        "AAAA3",
        datas[0].date().isoformat(),
        {
            "pl": 10.0,
            "pvp": 1.0,
            "divida_liquida_patrim": 0.5,
            "lucro_12m": 10.0,
            "liquidez_corrente": 2.0,
            "lpa": 1.0,
            "vpa_calculado": 2.0,
        },
    )

    res_close = backtest.simular(
        "graham",
        datas[0].date(),
        datas[-1].date(),
        rebalanceamento_meses=3,
        top_n=1,
        execucao="close",
        custo_bps=0,
    )
    res_open = backtest.simular(
        "graham",
        datas[0].date(),
        datas[-1].date(),
        rebalanceamento_meses=3,
        top_n=1,
        execucao="t1_open",
        custo_bps=0,
    )

    assert res_open["execucao"] == "t1_open"
    assert res_open["carteiras"][0]["data"] == datas[1].date().isoformat()
    assert res_open["valor_final"] < res_close["valor_final"]
    assert any("T+1 open" in item for item in res_open["limitacoes"])


def test_staleness_exclui_fundamento_antigo(banco):
    datas = pd.bdate_range("2024-01-02", "2025-06-30")
    _inserir_ativo(
        "AAAA3",
        datas,
        [10.0] * len(datas),
        campos={
            "pl": 10.0,
            "pvp": 1.0,
            "divida_liquida_patrim": 0.5,
            "lucro_12m": 10.0,
            "liquidez_corrente": 2.0,
            "lpa": 1.0,
            "vpa_calculado": 2.0,
        },
        data_ref="2024-01-01",
    )

    com_limite = backtest.simular(
        "graham",
        date(2025, 1, 2),
        date(2025, 6, 30),
        rebalanceamento_meses=3,
        top_n=1,
        max_staleness_dias=210,
    )
    assert com_limite["rebalanceamentos"] >= 1
    assert all(not carteira["tickers"] for carteira in com_limite["carteiras"])

    sem_limite = backtest.simular(
        "graham",
        date(2025, 1, 2),
        date(2025, 6, 30),
        rebalanceamento_meses=3,
        top_n=1,
    )
    assert any("AAAA3" in carteira["tickers"] for carteira in sem_limite["carteiras"])


def test_dedup_emissores_no_top(banco):
    datas = pd.bdate_range("2025-01-02", periods=30)
    campos_base = {
        "pl": 8.0,
        "pvp": 1.0,
        "divida_liquida_patrim": 0.5,
        "lucro_12m": 10.0,
        "liquidez_corrente": 2.0,
        "vpa_calculado": 4.0,
    }
    _inserir_ativo(
        "PETR3",
        datas,
        [10.0] * len(datas),
        campos={**campos_base, "lpa": 3.0, "vpa": 4.0},
        data_ref="2025-01-02",
        setor="Petróleo",
    )
    _inserir_ativo(
        "PETR4",
        datas,
        [10.0] * len(datas),
        campos={**campos_base, "lpa": 2.5, "vpa": 4.0},
        data_ref="2025-01-02",
        setor="Petróleo",
    )
    _inserir_ativo(
        "VALE3",
        datas,
        [10.0] * len(datas),
        campos={**campos_base, "lpa": 2.0, "vpa": 4.0},
        data_ref="2025-01-02",
        setor="Mineração",
    )

    sem_dedup = backtest.simular(
        "graham",
        datas[0].date(),
        datas[-1].date(),
        rebalanceamento_meses=3,
        top_n=2,
        deduplicar_emissores=False,
    )
    assert sem_dedup["carteiras"][0]["tickers"] == ["PETR3", "PETR4"]

    com_dedup = backtest.simular(
        "graham",
        datas[0].date(),
        datas[-1].date(),
        rebalanceamento_meses=3,
        top_n=2,
        deduplicar_emissores=True,
    )
    assert com_dedup["carteiras"][0]["tickers"] == ["PETR3", "VALE3"]


def test_multistart_devolve_trilhas_e_resumo(banco):
    datas = pd.bdate_range("2024-01-02", "2025-12-31")
    _inserir_ativo("AAAA3", datas, np.linspace(10.0, 30.0, len(datas)))
    _inserir_ativo("BBBB3", datas, np.linspace(12.0, 24.0, len(datas)))

    res = backtest.simular_multistart(
        "trend_template",
        date(2025, 1, 2),
        date(2025, 12, 31),
        trilhas=3,
        rebalanceamento_meses=3,
        top_n=1,
    )

    assert len(res["trilhas"]) == 3
    assert [t["inicio"] for t in res["trilhas"][:2]] == ["2025-01-02", "2025-02-02"]
    assert isinstance(res["resumo"]["retorno_total_pct"]["media"], float)


def test_selecionar_equilibrado_cobertura_e_dedup(monkeypatch):
    ativos = {
        "BANCO3": {"ticker": "BANCO3", "setor": "Bancos", "classe": "acao_b3"},
        "PETR3": {"ticker": "PETR3", "setor": "Petróleo", "classe": "acao_b3"},
        "PETR4": {"ticker": "PETR4", "setor": "Petróleo", "classe": "acao_b3"},
        "VALE3": {"ticker": "VALE3", "setor": "Mineração", "classe": "acao_b3"},
        "PEQ3": {"ticker": "PEQ3", "setor": "Energia", "classe": "acao_b3"},
        "OUTRO3": {"ticker": "OUTRO3", "setor": "Energia", "classe": "acao_b3"},
    }
    listas_fake = {
        "magic_formula": ["PETR3", "VALE3", "PETR4", "OUTRO3"],
        "earnings_yield": ["PETR3", "VALE3", "PETR4", "OUTRO3"],
        "pl_roe": ["BANCO3", "PETR3", "VALE3", "PETR4", "PEQ3"],
        "graham": ["PETR3", "VALE3", "PETR4", "OUTRO3"],
        "bazin": ["BANCO3", "PETR3", "VALE3", "PETR4", "PEQ3"],
        "dividendos": ["BANCO3", "OUTRO3"],
        "qualidade": [],
        "trend_template": [],
    }

    def fake_selecionar(estrategia, *args, **kwargs):
        return list(listas_fake.get(estrategia, [])), {}

    monkeypatch.setattr(backtest, "_selecionar", fake_selecionar)

    selecionados, motivos = backtest._selecionar_equilibrado(
        date(2025, 1, 2),
        list(ativos),
        {},
        ativos,
        {},
        {},
        None,
        estrategias.CONFIG_PADRAO,
        10,
        deduplicar_emissores=True,
    )
    assert motivos == {}
    assert selecionados == ["BANCO3", "PETR3", "VALE3"]
    assert "PETR4" not in selecionados
    assert "PEQ3" not in selecionados
    assert "OUTRO3" not in selecionados

    sem_dedup, _ = backtest._selecionar_equilibrado(
        date(2025, 1, 2),
        list(ativos),
        {},
        ativos,
        {},
        {},
        None,
        estrategias.CONFIG_PADRAO,
        10,
        deduplicar_emissores=False,
    )
    assert sem_dedup == ["BANCO3", "PETR3", "VALE3", "PETR4"]

    sem_trend, _ = backtest._selecionar_equilibrado(
        date(2025, 1, 2),
        list(ativos),
        {},
        ativos,
        {},
        {},
        None,
        estrategias.CONFIG_PADRAO,
        10,
        cobertura_min=0.65,
        incluir_trend=False,
    )
    assert sem_trend == ["BANCO3", "PETR3", "VALE3"]

    com_trend, _ = backtest._selecionar_equilibrado(
        date(2025, 1, 2),
        list(ativos),
        {},
        ativos,
        {},
        {},
        None,
        estrategias.CONFIG_PADRAO,
        10,
        cobertura_min=0.65,
        incluir_trend=True,
    )
    assert com_trend == ["BANCO3"]

    limite_exato, _ = backtest._selecionar_equilibrado(
        date(2025, 1, 2),
        list(ativos),
        {},
        ativos,
        {},
        {},
        None,
        estrategias.CONFIG_PADRAO,
        10,
        cobertura_min=0.625,
        incluir_trend=True,
    )
    assert limite_exato == ["BANCO3", "PETR3", "VALE3"]

    acima_limite, _ = backtest._selecionar_equilibrado(
        date(2025, 1, 2),
        list(ativos),
        {},
        ativos,
        {},
        {},
        None,
        estrategias.CONFIG_PADRAO,
        10,
        cobertura_min=0.6251,
        incluir_trend=True,
    )
    assert acima_limite == ["BANCO3"]


def test_simular_equilibrado_integra_motor(banco):
    datas = pd.bdate_range("2024-01-02", "2025-06-30")
    proventos = [
        {"data_ex": f"{ano:04d}-{mes:02d}-15", "valor": 0.10}
        for ano in range(2022, 2026)
        for mes in range(1, 13)
        if date(ano, mes, 15) <= date(2025, 6, 30)
    ]
    campos_base = {
        "pl": 5.0,
        "pvp": 0.8,
        "divida_liquida": 100.0,
        "patrimonio_liquido": 1000.0,
        "divida_liquida_patrim": 0.1,
        "ebitda": 200.0,
        "lucro_12m": 200.0,
        "liquidez_corrente": 2.0,
        "lpa": 2.0,
        "vpa_calculado": 12.5,
        "dy": 10.0,
        "roe": 20.0,
        "roic": 18.0,
        "margem_liquida": 15.0,
    }
    _inserir_ativo(
        "AAAA3",
        datas,
        np.linspace(10.0, 12.0, len(datas)),
        campos=campos_base,
        data_ref="2024-01-02",
        proventos=proventos,
    )
    _inserir_ativo(
        "BBBB3",
        datas,
        np.linspace(10.0, 11.0, len(datas)),
        campos=campos_base,
        data_ref="2024-01-02",
        proventos=proventos,
    )

    resultado = backtest.simular(
        "equilibrado",
        date(2025, 1, 2),
        date(2025, 6, 30),
        rebalanceamento_meses=3,
    )

    assert resultado["erro"] is None
    assert resultado["estrategia"] == "equilibrado"
    assert resultado["execucao"] == "close"
    assert any("modo Equilibrado" in item for item in resultado["limitacoes"])
    assert resultado["rebalanceamentos"] >= 1
    assert any(carteira["tickers"] for carteira in resultado["carteiras"])


def test_ativo_as_of_usa_foto_historica_por_dt_receb(banco):
    datas, precos = _crescente("2024-01-02", 700, 30.0, 40.0)
    _inserir_ativo("PETR4", datas, precos)

    db.gravar_fundos_historicos(
        "PETR4",
        dt_refer="2024-12-31",
        dt_receb="2025-03-20",
        campos={
            "lucro_12m": 100.0,
            "patrimonio_liquido": 1000.0,
            "nro_acoes": 100.0,
            "receita_12m": 1000.0,
            "ebit_12m": 200.0,
            "divida_bruta": 100.0,
            "caixa": 50.0,
            "lpa": 1.0,
            "vpa_calculado": 10.0,
            "roe": 10.0,
            "roic": 20.0,
            "margem_liquida": 10.0,
        },
    )
    db.gravar_fundos_historicos(
        "PETR4",
        dt_refer="2025-12-31",
        dt_receb="2026-03-20",
        campos={
            "lucro_12m": 200.0,
            "patrimonio_liquido": 2000.0,
            "nro_acoes": 100.0,
            "lpa": 2.0,
            "vpa_calculado": 20.0,
            "roe": 10.0,
        },
    )

    base = backtest.ativo_as_of("PETR4", date(2025, 6, 30))
    assert base is not None
    assert base["lucro_12m"] == 100.0
    assert base["roe"] == 10.0
    assert base["data_ref"] == "2025-03-20"

    base_futuro = backtest.ativo_as_of("PETR4", date(2026, 6, 30))
    assert base_futuro is not None
    assert base_futuro["lucro_12m"] == 200.0
    assert base_futuro["data_ref"] == "2026-03-20"

    assert backtest.ativo_as_of("PETR4", date(2025, 1, 31), exigir_foto=True) is None

    db.gravar_fundos("PETR4", "2025-04-01", {"fluxo_caixa_operacional": 123.0})
    base_parcial = backtest.ativo_as_of("PETR4", date(2025, 6, 30))
    assert base_parcial is not None
    assert base_parcial["lucro_12m"] == 100.0
    assert base_parcial["fluxo_caixa_operacional"] == 123.0


def test_carregar_fundamentos_inclui_historico(banco):
    db.gravar_fundos_historicos(
        "PETR4",
        dt_refer="2024-12-31",
        dt_receb="2025-03-20",
        campos={"lucro_12m": 100.0},
    )

    with db.conectar() as conn:
        por_ticker, primeira = backtest._carregar_fundamentos(conn, date(2025, 6, 30))

    assert date(2025, 3, 20) in por_ticker["PETR4"]
    assert por_ticker["PETR4"][date(2025, 3, 20)]["lucro_12m"] == 100.0
    assert primeira == date(2025, 3, 20)


def test_primeira_foto_completa_considera_historico(banco):
    datas, precos = _crescente("2025-01-02", 80, 30.0, 35.0)
    _inserir_ativo("PETR4", datas, precos)
    db.gravar_fundos_historicos(
        "PETR4",
        dt_refer="2024-12-31",
        dt_receb="2025-03-20",
        campos={
            "ebit_12m": 200.0,
            "preco": 32.0,
            "nro_acoes": 100.0,
            "divida_bruta": 100.0,
            "caixa": 50.0,
            "patrimonio_liquido": 1000.0,
        },
    )

    with db.conectar() as conn:
        assert backtest._primeira_foto_completa(conn, minimo=1) == date(2025, 3, 20)

