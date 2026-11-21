"""Coleta manual pelo CLI precisa regerar os rankings (eles são retrato)."""

import sys

from scripts import coletar


def test_cli_regera_os_rankings_depois_de_coletar(monkeypatch):
    chamadas = []

    monkeypatch.setattr(sys, "argv", ["coletar", "--tickers", "PETR4"])
    monkeypatch.setattr(
        coletar, "coletar", lambda tickers, periodo: {"total": 1, "falhas": 0}
    )
    monkeypatch.setattr(coletar.db, "abrir_coleta_ou_recusar", lambda tipo: 1)
    monkeypatch.setattr(coletar.db, "finalizar_coleta", lambda *a, **k: None)
    monkeypatch.setattr(
        "app.agenda._job_rankings", lambda: chamadas.append("rankings") or {}
    )

    coletar.main()

    assert chamadas == ["rankings"]
