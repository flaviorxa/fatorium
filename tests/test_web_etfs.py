from __future__ import annotations

from fastapi.testclient import TestClient

from app.api.main import app
from tests.conftest import CABECALHO_TESTE


ETFS_FIXTURE = {
    "coletado_em": "2026-12-09T10:00:00+00:00",
    "fonte": "Investidor10",
    "total": 242,
    "janela_rv": 21,
    "janela_rf": 126,
    "rv": [
        {
            "ticker": "BOVA11",
            "nome": "iShares Ibovespa Fundo de Índice",
            "categoria": "Índice Amplo",
            "tipo": "rv",
            "posicao": 1,
            "preco": 165.15,
            "var12": 6.83,
            "var24": 33.4,
            "volume": 786_100_000.0,
            "volume_dias": 21,
            "indice": "Ibovespa",
            "classe_etf": "ETF de ações",
            "componentes": [
                {"nome": "Vale", "ticker": "VALE3", "tipo": "Ação", "setor": "Minerais", "peso": 11.16},
                {"nome": "Petrobras", "ticker": "PETR4", "tipo": "Ação", "setor": "Exploração", "peso": 8.0},
            ],
        }
    ],
    "rf": [
        {
            "ticker": "IMAB11",
            "nome": "It Now IMA-B Fundo de Índice",
            "categoria": "Renda Fixa",
            "tipo": "rf",
            "posicao": 1,
            "preco": 121.55,
            "var12": 12.78,
            "var24": 24.11,
            "volume": 15_800_000.0,
            "volume_dias": 80,
            "indice": "IMA-B",
            "classe_etf": "ETF de renda fixa",
            "componentes": [],
        }
    ],
}


def test_pagina_de_etfs_mostra_os_dois_grupos_e_o_indice(monkeypatch):
    from app.fontes import etfs_b3

    monkeypatch.setattr(etfs_b3, "carregar", lambda: ETFS_FIXTURE)
    with TestClient(app, headers=CABECALHO_TESTE) as cliente_teste:
        resposta = cliente_teste.get("/etfs")

    assert resposta.status_code == 200
    pagina = resposta.text
    assert "Renda variável" in pagina
    assert "Renda fixa" in pagina
    assert "BOVA11" in pagina
    assert "IMAB11" in pagina
    assert "Ibovespa" in pagina
    assert "IMA-B" in pagina
    assert "+6,83%" in pagina
    assert "R$ 786,1 mi" in pagina


def test_pagina_de_etf_mostra_a_carteira_do_indice(monkeypatch):
    from app.fontes import etfs_b3

    monkeypatch.setattr(etfs_b3, "carregar", lambda: ETFS_FIXTURE)
    with TestClient(app, headers=CABECALHO_TESTE) as cliente_teste:
        resposta = cliente_teste.get("/etfs/BOVA11")

    assert resposta.status_code == 200
    pagina = resposta.text
    assert "Composição do índice" in pagina
    assert "VALE3" in pagina
    assert "PETR4" in pagina
    assert "11,16%" in pagina


def test_pagina_de_etf_de_renda_fixa_explica_que_nao_ha_acoes(monkeypatch):
    from app.fontes import etfs_b3

    monkeypatch.setattr(etfs_b3, "carregar", lambda: ETFS_FIXTURE)
    with TestClient(app, headers=CABECALHO_TESTE) as cliente_teste:
        resposta = cliente_teste.get("/etfs/IMAB11")

    assert resposta.status_code == 200
    assert "não por ações de empresas" in resposta.text


def test_etf_desconhecido_devolve_404(monkeypatch):
    from app.fontes import etfs_b3

    def nao_achou(ticker, dados=None):
        raise LookupError("ETF não encontrado")

    monkeypatch.setattr(etfs_b3, "carregar", lambda: ETFS_FIXTURE)
    monkeypatch.setattr(etfs_b3, "detalhar", nao_achou)
    with TestClient(app, headers=CABECALHO_TESTE) as cliente_teste:
        resposta = cliente_teste.get("/etfs/XXXX11")

    assert resposta.status_code == 404


def test_atualizar_etfs_dispara_a_coleta(monkeypatch):
    from app.fontes import etfs_b3

    chamadas = []
    monkeypatch.setattr(etfs_b3, "coletar", lambda: chamadas.append(True) or {"status": "ok"})
    with TestClient(app, headers=CABECALHO_TESTE) as cliente_teste:
        resposta = cliente_teste.post(
            "/etfs/atualizar",
            headers={"Origin": "http://testserver"},
            follow_redirects=False,
        )

    assert resposta.status_code == 303
    assert chamadas == [True]
