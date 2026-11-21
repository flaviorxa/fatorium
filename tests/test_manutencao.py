"""Manutenção: apaga dado velho e mantém o que o site usa."""

import sqlite3
from datetime import date, datetime, timedelta, timezone

from app import config, manutencao


def _agora(dias_atras: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=dias_atras)).isoformat(timespec="seconds")


def test_limpeza_apaga_velho_e_preserva_recente(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")
    monkeypatch.setattr(config, "RAIZ", tmp_path)
    monkeypatch.setattr(manutencao, "PASTA_B3", tmp_path / "b3")
    monkeypatch.setattr(manutencao, "PASTA_BACKUPS", tmp_path / "backups")
    monkeypatch.setattr(manutencao, "PASTA_PLANILHAS", tmp_path / "planilhas")
    for pasta in (tmp_path / "b3", tmp_path / "backups", tmp_path / "planilhas"):
        pasta.mkdir()

    with manutencao.db.conectar() as conn:
        conn.execute(
            "INSERT INTO opcoes (data, ticker, raiz, tipo, strike, vencimento, ultimo, bid, ask, volume, quantidade)"
            " VALUES (?, 'PETRL467', 'PETR', 'call', 44.41, '20261218', 1.0, 0, 0, 1, 100)",
            ((date.today() - timedelta(days=200)).isoformat(),),
        )
        conn.execute(
            "INSERT INTO opcoes (data, ticker, raiz, tipo, strike, vencimento, ultimo, bid, ask, volume, quantidade)"
            " VALUES (?, 'PETRL468', 'PETR', 'call', 44.41, '20261218', 1.0, 0, 0, 1, 100)",
            (date.today().isoformat(),),
        )
        conn.execute("INSERT INTO cotacoes (ticker, data, fechamento) VALUES ('PETR4', ?, 10)", (str(date.today() - timedelta(days=365 * 6)),))
        conn.execute("INSERT INTO cotacoes (ticker, data, fechamento) VALUES ('PETR4', ?, 10)", (date.today().isoformat(),))
        conn.execute("INSERT INTO falhas (quando, fonte, etapa, erro) VALUES (?, 't', 'e', 'x')", (_agora(200),))
        conn.execute("INSERT INTO falhas (quando, fonte, etapa, erro) VALUES (?, 't', 'e', 'x')", (_agora(1),))

    (tmp_path / "b3" / "COTAHIST_A2025.ZIP").write_bytes(b"x")
    (tmp_path / "b3" / "COTAHIST_A2026.ZIP").write_bytes(b"x")

    resultado = manutencao.limpar()

    with manutencao.db.conectar() as conn:
        opcoes = [linha[0] for linha in conn.execute("SELECT ticker FROM opcoes")]
        cotacoes = conn.execute("SELECT COUNT(*) FROM cotacoes").fetchone()[0]
        falhas = conn.execute("SELECT COUNT(*) FROM falhas").fetchone()[0]

    assert opcoes == ["PETRL468"]
    assert cotacoes == 1
    assert falhas == 1
    assert resultado["opcoes"] == 1
    assert resultado["arquivos_b3"] == 1
    assert not (tmp_path / "b3" / "COTAHIST_A2025.ZIP").exists()
    assert (tmp_path / "b3" / "COTAHIST_A2026.ZIP").exists()
