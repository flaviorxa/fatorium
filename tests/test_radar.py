import math

import pytest

from app.api.main import RADAR_EIXOS, _contexto_radar


def _ativos(*tickers: str) -> list[dict]:
    return [
        {"ativo": {"ticker": ticker, "nome": f"Empresa {ticker}"}}
        for ticker in tickers
    ]


def _montar_linhas(valores_por_chave: dict[str, list[float | None]]) -> list[dict]:
    return [
        {
            "chave": chave,
            "celulas": [{"numero": valor} for valor in valores],
        }
        for chave, valores in valores_por_chave.items()
    ]


def test_percentil_respeita_sentido():
    ativos = _ativos("PETR4", "VALE3", "ITUB4")
    linhas = _montar_linhas(
        {
            "pl": [5.0, 10.0, 20.0],
            "dy": [8.0, 5.0, 3.0],
            "roe": [20.0, 15.0, 10.0],
        }
    )

    resultado = _contexto_radar(ativos, linhas)

    assert resultado["tem_dados"] is True
    pcts_pl = [item["vertices"][0]["pct"] for item in resultado["ativos"]]
    assert pcts_pl == [pytest.approx(100.0), pytest.approx(50.0), pytest.approx(0.0)]


def test_percentil_com_empate():
    ativos = _ativos("A3", "B3", "C3")
    linhas = _montar_linhas(
        {
            "pl": [10.0, 10.0, 20.0],
            "dy": [10.0, 10.0, 20.0],
            "roe": [12.0, 15.0, 18.0],
        }
    )

    resultado = _contexto_radar(ativos, linhas)

    pcts_pl = [item["vertices"][0]["pct"] for item in resultado["ativos"]]
    pcts_dy = [item["vertices"][1]["pct"] for item in resultado["ativos"]]
    assert pcts_pl[0] == pcts_pl[1] == pytest.approx(75.0)
    assert pcts_pl[2] == pytest.approx(0.0)
    assert pcts_dy[0] == pcts_dy[1] == pytest.approx(25.0)
    assert pcts_dy[2] == pytest.approx(100.0)


def test_radar_sem_dados_nao_desenha():
    resultado_um = _contexto_radar(
        _ativos("PETR4"),
        _montar_linhas({"pl": [6.0], "dy": [None]}),
    )

    assert resultado_um["tem_dados"] is False
    vertices = resultado_um["ativos"][0]["vertices"]
    assert len(vertices) == len(RADAR_EIXOS)
    assert all(v["sem_dado"] is True and v["pct"] is None for v in vertices)
    assert all(
        math.hypot(v["x"] - 50.0, v["y"] - 50.0) == pytest.approx(19.0, abs=0.05)
        for v in vertices
    )

    resultado_insuficiente = _contexto_radar(
        _ativos("PETR4", "VALE3"),
        _montar_linhas({"pl": [6.0, 8.0], "dy": [10.0, 9.0], "roe": [20.0, None]}),
    )
    assert resultado_insuficiente["tem_dados"] is False
    assert resultado_insuficiente["ativos"][1]["vertices"][2]["sem_dado"] is True


def test_radar_coordenadas_dentro_do_svg():
    ativos = _ativos("PETR4", "VALE3", "ITUB4")
    linhas = _montar_linhas(
        {
            "pl": [5.0, 10.0, 15.0],
            "dy": [4.0, 8.0, 12.0],
            "roe": [10.0, 20.0, 30.0],
            "divida_liquida_ebitda": [1.0, 2.0, 3.0],
            "margem_liquida": [8.0, 16.0, 24.0],
            "crescimento_receita_5a": [2.0, 6.0, 10.0],
        }
    )

    resultado = _contexto_radar(ativos, linhas)

    assert resultado["tem_dados"] is True
    for item in resultado["ativos"]:
        assert len(item["vertices"]) == 6
        for v in item["vertices"]:
            assert v["sem_dado"] is False
            assert 10.0 <= v["x"] <= 90.0
            assert 10.0 <= v["y"] <= 90.0
        pares = item["pontos"].split()
        assert len(pares) == 6
        for par in pares:
            x_str, y_str = par.split(",")
            assert 10.0 <= float(x_str) <= 90.0
            assert 10.0 <= float(y_str) <= 90.0


def test_eixo_sem_dado_fica_na_mediana():
    ativos = _ativos("PETR4", "VALE3")
    linhas = _montar_linhas(
        {
            "pl": [5.0, 10.0],
            "dy": [8.0, 5.0],
            "roe": [20.0, 15.0],
            "divida_liquida_ebitda": [None, 1.5],
            "margem_liquida": [15.0, 20.0],
            "crescimento_receita_5a": [None, 8.0],
        }
    )

    resultado = _contexto_radar(ativos, linhas)

    assert resultado["tem_dados"] is True
    vertices_petr = resultado["ativos"][0]["vertices"]
    for idx in (3, 5):
        vertice = vertices_petr[idx]
        assert vertice["pct"] is None
        assert vertice["sem_dado"] is True
        dist = math.sqrt((vertice["x"] - 50.0) ** 2 + (vertice["y"] - 50.0) ** 2)
        assert dist == pytest.approx(19.0, abs=0.05)
        assert dist != 0.0
