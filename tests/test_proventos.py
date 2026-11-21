"""Provento é um evento por (data ex, tipo): recoletar não pode empilhar versões."""

import pandas as pd
import pytest

from app import config, db


def _gravar(ticker: str, valor: float, data_ex: str = "2026-04-30") -> None:
    df = pd.DataFrame([{"data_ex": data_ex, "valor": valor, "tipo": "dividendo"}])
    db.gravar_proventos(ticker, df, "yahoo")


def test_recoleta_substitui_o_valor_do_mesmo_provento(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")

    _gravar("CPFE3", 3.731536)
    _gravar("CPFE3", 2.603313)
    _gravar("CPFE3", 2.820279)

    with db.conectar() as conn:
        total, quantidade = conn.execute(
            "SELECT SUM(valor), COUNT(*) FROM proventos WHERE ticker = 'CPFE3'"
        ).fetchone()

    assert quantidade == 1
    assert total == pytest.approx(2.820279)
