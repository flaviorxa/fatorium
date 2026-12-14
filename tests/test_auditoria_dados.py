import json
from datetime import date

import pandas as pd
import pytest

from app import config, db
from app.motor import auditoria_dados


@pytest.fixture()
def banco(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")


def _ativo(ticker, *, fechamento=10.0, data_cotacao="2026-12-11", classe="acao_b3"):
    db.upsert_ativo(ticker, nome=f"Empresa {ticker}", classe=classe, setor="Energia")
    db.gravar_cotacoes(
        ticker,
        pd.DataFrame(
            {
                "data": [data_cotacao],
                "abertura": [fechamento],
                "maxima": [fechamento],
                "minima": [fechamento],
                "fechamento": [fechamento],
                "volume": [1_000_000.0],
            }
        ),
    )


def _proventos(ticker, itens):
    db.gravar_proventos(
        ticker,
        pd.DataFrame(
            [
                {"data_ex": data, "valor": valor, "tipo": "dividendo"}
                for data, valor in itens
            ]
        ),
    )


def test_dy_janela_de_365_dias_aparece_como_excecao(banco):
    _ativo("VALE3", fechamento=57.99)
    db.gravar_fundos(
        "VALE3",
        "2026-12-08",
        {"dy": 9.6, "preco": 58.6},
        "fundamentus",
    )
    _proventos(
        "VALE3",
        [
            ("2025-12-12", 3.581771),
            ("2026-08-12", 2.030722),
        ],
    )

    resultado = auditoria_dados.auditar(hoje=date(2026, 12, 14))

    tipos = [item["tipo"] for item in resultado["excecoes"]]
    assert tipos == ["dy_janela"]
    assert resultado["excecoes"][0]["ticker"] == "VALE3"
    assert resultado["total_excecoes"] == 1


def test_fonte_maior_que_proventos_sinaliza_provento_faltando(banco):
    _ativo("PETR4", fechamento=40.0)
    db.gravar_fundos(
        "PETR4", "2026-12-08", {"dy": 9.0, "preco": 40.0}, "fundamentus"
    )
    _proventos("PETR4", [("2026-08-12", 1.0)])

    resultado = auditoria_dados.auditar(hoje=date(2026, 12, 14))

    assert [item["tipo"] for item in resultado["excecoes"]] == ["provento_faltando"]


def test_fonte_menor_que_proventos_e_aviso_de_cobertura(banco):
    _ativo("AAAA3", fechamento=10.0)
    db.gravar_fundos(
        "AAAA3", "2026-12-08", {"dy": 2.0, "preco": 10.0}, "fundamentus"
    )
    _proventos("AAAA3", [("2026-08-12", 1.0)])

    resultado = auditoria_dados.auditar(hoje=date(2026, 12, 14))

    assert [item["tipo"] for item in resultado["excecoes"]] == ["dy_cobertura"]


def test_fonte_parada_e_divergencia_cvm(banco):
    _ativo("BBBB3", fechamento=10.0)
    db.gravar_fundos(
        "BBBB3",
        "2026-11-01",
        {
            "pl": 10.0,
            "cvm_divergencias": json.dumps(
                [
                    {
                        "campo": "roe",
                        "cvm": 20.0,
                        "fundamentus": 15.0,
                        "diferenca_pct": 33.3,
                    }
                ]
            ),
        },
        "fundamentus",
    )

    resultado = auditoria_dados.auditar(hoje=date(2026, 12, 14))
    tipos = sorted(item["tipo"] for item in resultado["excecoes"])

    assert tipos == ["cvm_divergencia", "fonte_desatualizada"]
    assert resultado["resumo"][0]["quantidade"] >= 1
