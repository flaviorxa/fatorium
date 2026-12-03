from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import config, posicoes
from app.api.main import app
from tests.conftest import CABECALHO_TESTE


def _usar_banco_temporario(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")


def test_avaliar_vendida_ganha_quando_premio_cai():
    posicao = {
        "id": 1,
        "ticker": "PETR4",
        "serie": "PETRK400",
        "tipo": "call",
        "lado": "vendida",
        "strike": 40.0,
        "vencimento": "2026-11-20",
        "quantidade": 1,
        "premio_medio": 2.0,
        "aberta_em": "2026-10-20",
    }
    serie_atual = {"premio": 1.0, "iv": 0.35, "dias": 21}

    avaliada = posicoes.avaliar_posicao(
        posicao, serie_atual, preco_ativo=39.0, hoje=date(2026, 10, 30)
    )

    assert avaliada["premio_atual"] == pytest.approx(1.0)
    assert avaliada["pl_rs"] == pytest.approx(100.0)
    assert avaliada["pl_pct"] == pytest.approx(50.0)
    assert avaliada["dias_para_vencer"] == 21
    assert avaliada["vencida"] is False
    assert avaliada["delta"] < 0
    assert avaliada["theta_dia"] > 0


def test_avaliar_comprada_perde_quando_premio_cai():
    posicao = {
        "id": 2,
        "ticker": "PETR4",
        "serie": "PETRK400",
        "tipo": "call",
        "lado": "comprada",
        "strike": 40.0,
        "vencimento": "2026-11-20",
        "quantidade": 1,
        "premio_medio": 2.0,
        "aberta_em": "2026-10-20",
    }
    serie_atual = {"premio": 1.0, "iv": 0.35, "dias": 21}

    avaliada = posicoes.avaliar_posicao(
        posicao, serie_atual, preco_ativo=39.0, hoje=date(2026, 10, 30)
    )

    assert avaliada["pl_rs"] == pytest.approx(-100.0)
    assert avaliada["pl_pct"] == pytest.approx(-50.0)
    assert avaliada["delta"] > 0
    assert avaliada["theta_dia"] < 0


def test_avaliar_sem_preco_atual_devolve_none():
    posicao = {
        "id": 3,
        "ticker": "VALE3",
        "serie": "VALEK600",
        "tipo": "put",
        "lado": "vendida",
        "strike": 60.0,
        "vencimento": "2026-11-20",
        "quantidade": 2,
        "premio_medio": 1.5,
        "aberta_em": "2026-10-20",
    }

    avaliada = posicoes.avaliar_posicao(
        posicao, serie_atual=None, preco_ativo=None, hoje="2026-10-30"
    )

    assert avaliada["premio_atual"] is None
    assert avaliada["pl_rs"] is None
    assert avaliada["pl_pct"] is None
    assert avaliada["delta"] is None
    assert avaliada["theta_dia"] is None
    assert avaliada["dias_para_vencer"] == 21
    assert avaliada["vencida"] is False


def test_consolidar_soma_premio_com_sinal_e_agrega_gregas():
    avaliadas = [
        {
            "lado": "vendida",
            "premio_medio": 2.0,
            "quantidade": 2,
            "vencimento": "2026-11-20",
            "vencida": False,
            "pl_rs": 150.0,
            "delta": -0.8,
            "theta_dia": 0.06,
        },
        {
            "lado": "comprada",
            "premio_medio": 1.0,
            "quantidade": 1,
            "vencimento": "2026-12-18",
            "vencida": False,
            "pl_rs": -50.0,
            "delta": 0.3,
            "theta_dia": -0.02,
        },
        {
            "lado": "vendida",
            "premio_medio": 0.5,
            "quantidade": 1,
            "vencimento": "2026-10-16",
            "vencida": True,
            "pl_rs": None,
            "delta": None,
            "theta_dia": None,
        },
    ]

    totais = posicoes.consolidar(avaliadas)

    assert totais["posicoes_abertas"] == 3
    assert totais["premio_recebido"] == pytest.approx(350.0)
    assert totais["pl_total"] == pytest.approx(100.0)
    assert totais["delta_total"] == pytest.approx(-0.5)
    assert totais["theta_dia_total"] == pytest.approx(0.04)
    assert totais["proximo_vencimento"] == "2026-11-20"

    vazio = posicoes.consolidar([])
    assert vazio["posicoes_abertas"] == 0
    assert vazio["premio_recebido"] == pytest.approx(0.0)
    assert vazio["pl_total"] is None
    assert vazio["delta_total"] is None
    assert vazio["theta_dia_total"] is None
    assert vazio["proximo_vencimento"] is None


def test_criar_e_fechar_posicao_no_banco_temporario(monkeypatch, tmp_path):
    _usar_banco_temporario(monkeypatch, tmp_path)

    with pytest.raises(ValueError):
        posicoes.criar("PETR4", "PETRK400", "call", "invalido", 40.0, "2026-11-20", 1, 1.5)
    with pytest.raises(ValueError):
        posicoes.criar("PETR4", "PETRK400", "call", "vendida", 40.0, "2026-11-20", 0, 1.5)
    with pytest.raises(ValueError):
        posicoes.criar("PETR4", "PETRK400", "call", "vendida", 40.0, "2026-11-20", 1, 0.0)

    pos_id = posicoes.criar(
        "petr4",
        "petrk400",
        "CALL",
        "VENDIDA",
        40.0,
        "2026-11-20",
        2,
        1.8,
        aberta_em="2026-10-25",
    )
    assert pos_id > 0

    abertas = posicoes.listar(abertas=True)
    assert len(abertas) == 1
    assert abertas[0]["ticker"] == "PETR4"
    assert abertas[0]["serie"] == "PETRK400"
    assert abertas[0]["fechada_em"] is None

    with pytest.raises(ValueError):
        posicoes.fechar(pos_id, -0.1)

    assert posicoes.fechar(pos_id, 0.45, quando="2026-11-05") is True
    assert posicoes.fechar(pos_id, 0.40, quando="2026-11-06") is False

    assert posicoes.listar(abertas=True) == []
    fechadas = posicoes.listar(abertas=False)
    assert len(fechadas) == 1
    assert fechadas[0]["fechada_em"] == "2026-11-05"
    assert fechadas[0]["premio_fechamento"] == pytest.approx(0.45)


def test_pagina_posicoes_responde_e_mostra_posicao(monkeypatch, tmp_path):
    _usar_banco_temporario(monkeypatch, tmp_path)
    posicoes.criar(
        "PETR4",
        "PETRK400",
        "call",
        "vendida",
        40.0,
        "2026-11-20",
        3,
        1.75,
        aberta_em="2026-10-25",
    )

    with TestClient(app, headers=CABECALHO_TESTE) as cliente:
        resposta = cliente.get("/posicoes")

    assert resposta.status_code == 200
    assert "PETR4" in resposta.text
    assert "PETRK400" in resposta.text
    assert "style=" not in resposta.text
