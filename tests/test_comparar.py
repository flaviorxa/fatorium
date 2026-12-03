import pytest

from app.api.main import _contexto_comparacao


def _ativo(ticker: str, pontos: list[tuple[str, float]]) -> dict:
    return {
        "ativo": {"ticker": ticker},
        "cotacoes": [
            {"data": data, "fechamento": valor} for data, valor in pontos
        ],
    }


def test_tres_ativos_normaliza_em_100():
    ativos = [
        _ativo("PETR4", [("2025-01-02", 20.0), ("2025-01-03", 21.0), ("2025-01-06", 22.0)]),
        _ativo("VALE3", [("2025-01-02", 50.0), ("2025-01-03", 55.0), ("2025-01-06", 60.0)]),
        _ativo("ITUB4", [("2025-01-02", 40.0), ("2025-01-03", 38.0), ("2025-01-06", 36.0)]),
    ]

    resultado = _contexto_comparacao(ativos)

    assert resultado["tipo"] == "comparacao"
    assert [s["rotulo"] for s in resultado["series"]] == ["PETR4", "VALE3", "ITUB4"]
    esperado = [110.0, 120.0, 90.0]
    for serie, final_esperado in zip(resultado["series"], esperado):
        assert [p["time"] for p in serie["dados"]] == ["2025-01-02", "2025-01-03", "2025-01-06"]
        assert serie["dados"][0]["value"] == pytest.approx(100.0)
        assert serie["dados"][-1]["value"] == pytest.approx(final_esperado)


def test_datas_sem_comum_ficam_de_fora():
    ativos = [
        _ativo("PETR4", [("2025-01-02", 20.0), ("2025-01-03", 22.0)]),
        _ativo("VALE3", [("2025-01-02", 50.0), ("2025-01-03", 55.0)]),
        _ativo("ITUB4", [("2025-02-03", 30.0), ("2025-02-04", 33.0)]),
    ]

    # Com join="inner", datas fora da interseção entre todos os ativos são descartadas;
    # sem datas em comum, o resultado devolve series vazio.
    resultado = _contexto_comparacao(ativos)

    assert resultado == {"tipo": "comparacao", "series": []}


def test_lista_com_um_ativo_devolve_vazio():
    ativo_unico = _ativo("PETR4", [("2025-01-02", 20.0), ("2025-01-03", 22.0)])

    assert _contexto_comparacao([ativo_unico]) == {"tipo": "comparacao", "series": []}
    assert _contexto_comparacao([]) == {"tipo": "comparacao", "series": []}
