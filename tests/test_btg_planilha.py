import io

import pandas as pd
import pytest
from openpyxl import Workbook

from app import config, db
from app.fontes import btg_planilha


def _planilha(linhas: list[list], cabecalho: list | None = None) -> bytes:
    livro = Workbook()
    aba = livro.worksheets[0]
    aba.title = "Resumo"
    aba.append(["BTG Pactual — Stock Guide"])
    aba.append([])
    aba.append(cabecalho or ["Ticker", "Empresa", "Preço-alvo (R$)", "Recomendação"])
    for linha in linhas:
        aba.append(linha)
    ruido = livro.create_sheet("Notas")
    ruido.append(["Este mês mantemos a carteira"])
    buffer = io.BytesIO()
    livro.save(buffer)
    return buffer.getvalue()


def test_le_ticker_alvo_e_recomendacao():
    conteudo = _planilha(
        [
            ["VALE3", "Vale", 90.0, "COMPRA"],
            ["PETR4", "Petrobras", "R$ 65,00", "NEUTRO"],
        ]
    )
    campos, avisos = btg_planilha.extrair(conteudo)

    assert avisos == []
    assert campos["VALE3"] == {"btg_alvo": 90.0, "btg_recomendacao": "Compra"}
    assert campos["PETR4"] == {"btg_alvo": 65.0, "btg_recomendacao": "Neutro"}


def test_aceita_ticker_com_sufixo_e_ignora_duplicado():
    conteudo = _planilha(
        [
            ["VALE3 BZ Equity", "Vale", "90,00", "COMPRA"],
            ["VALE3", "Vale repetida", 99.0, "COMPRA"],
        ]
    )
    campos, _ = btg_planilha.extrair(conteudo)
    assert campos["VALE3"]["btg_alvo"] == 90.0


def test_planilha_sem_cabecalho_avisa():
    conteudo = _planilha([["VALE3", "Vale", 90.0]], cabecalho=["Papel", "Empresa"])
    campos, avisos = btg_planilha.extrair(conteudo)
    assert campos == {}
    assert avisos == ["não achei uma aba com colunas de ticker e preço-alvo"]


def test_arquivo_que_nao_e_xlsx_nao_levanta():
    campos, avisos = btg_planilha.extrair(b"nao e planilha")
    assert campos == {}
    assert avisos and avisos[0].startswith("não foi possível abrir a planilha")


def test_importar_grava_so_o_que_esta_no_universo(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")
    db.upsert_ativo("VALE3", nome="Vale", classe="acao_b3")
    db.gravar_cotacoes(
        "VALE3",
        pd.DataFrame(
            {
                "data": ["2026-10-30"],
                "fechamento": [60.0],
            }
        ),
    )
    db.upsert_ativo("PETR4", nome="Petrobras", classe="acao_b3")
    conteudo = _planilha(
        [
            ["VALE3", "Vale", 90.0, "COMPRA"],
            ["ZZZZ3", "Fora do universo", 10.0, None],
            ["PETR4", "Sem cotação no banco", 40.0, None],
        ]
    )

    resumo = btg_planilha.importar(conteudo)

    assert resumo["gravados"] == 2
    assert resumo["ignorados"] == 1
    linhas = db.consultar(
        "SELECT ticker, valor FROM fundamentos "
        "WHERE fonte = 'btg_planilha' AND campo = 'btg_alvo' ORDER BY ticker"
    )
    assert [(linha["ticker"], linha["valor"]) for linha in linhas] == [
        ("PETR4", 40.0),
        ("VALE3", 90.0),
    ]


def _xlsx(linhas: list[list]) -> bytes:
    from io import BytesIO

    from openpyxl import Workbook

    livro = Workbook()
    aba = livro.active
    for linha in linhas:
        aba.append(linha)
    buffer = BytesIO()
    livro.save(buffer)
    return buffer.getvalue()


def test_extrai_projecao_de_dividendos_por_ano():
    conteudo = _xlsx(
        [
            [
                "Ticker",
                "Preço-alvo",
                "Recomendação",
                "Dividendos 2026E",
                "Dividendos 2027E",
                "Dividend Yield 2027E",
            ],
            ["PETR4", 48.0, "COMPRA", 6.5, 7.2, "16,4%"],
            ["VALE3", 70.0, "NEUTRO", 4.1, 4.4, None],
        ]
    )

    campos, avisos = btg_planilha.extrair(conteudo)

    assert avisos == []
    assert campos["PETR4"]["btg_alvo"] == 48.0
    assert campos["PETR4"]["dpa_proj_2026"] == 6.5
    assert campos["PETR4"]["dpa_proj_2027"] == 7.2
    assert campos["PETR4"]["dy_proj_2027"] == 16.4
    assert campos["VALE3"]["dpa_proj_2026"] == 4.1


def test_guarda_o_arquivo_enviado(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")
    db.upsert_ativo("PETR4", nome="Petrobras", classe="acao_b3")
    conteudo = _xlsx(
        [["Ticker", "Preço-alvo", "Dividendos 2027E"], ["PETR4", 48.0, 7.2]]
    )

    resumo = btg_planilha.importar(conteudo)

    assert resumo["gravados"] == 1
    assert resumo["arquivo"]
    assert (tmp_path / "planilhas" / resumo["arquivo"]).exists()
    assert resumo["projecoes"] == {"anos": [2027], "tickers": 1}


def test_extrai_projecao_com_ano_de_dois_digitos():
    conteudo = _xlsx(
        [
            ["Ticker", "Preço-alvo", "DPA 26E", "DPA 27E", "DY 27E"],
            ["PETR4", 48.0, 6.5, 7.2, "16,4%"],
        ]
    )

    campos, _ = btg_planilha.extrair(conteudo)

    assert campos["PETR4"]["dpa_proj_2026"] == 6.5
    assert campos["PETR4"]["dpa_proj_2027"] == 7.2
    assert campos["PETR4"]["dy_proj_2027"] == 16.4


def test_extrai_guia_real_com_cabecalho_de_duas_linhas_e_dy_em_fracao():
    conteudo = _xlsx(
        [
            [None, 5.51],
            [None, "2026-11-06 00:00:00"],
            [None, None, 2, None, 4, 5, 6, 7, 8, 9, 10],
            [None, "Stock Guide", "Dados Gerais", "Rating", None, "Market Cap.", "Volume Negociado (R$ mn)", None, None, "Preço (R$)", None, "Upside (%)", None, None, None, "P/L", None, "EV/EBITDA", None, "P/VP", None, "Dividend Yield (%)", None, "Dívida Líquida/EBITDA", None, "Roe (%)"],
            [None, None, "Ticker", "Rating", None, "(R$ mn)", "Semana", "Média (12M)", "% da Média", "Último", "Alvo", "Upside (%)", "Semana", "Mês", "Ano", "2026E", "2027E", "2026E", "2027E", "2026E", "2027E", "2026E", "2027E", "2026E", "2027E", "2026E", "2027E"],
            [None, "Bancos"],
            [None, "Itaú", "ITUB4", "Buy", None, 470794.4, 739.1, 1233.9, 0.599, 40.53, 53, 0.3077, 0.0294, -0.1743, 0.0561, 9.32, 8.44, "n.a.", "n.a.", 2.7, 2.4, 0.0732663139749749, 0.0704932238009136, "n.a.", "n.a.", 0.251, 0.26],
            [None, "Bradesco", "BBDC4", "Neutral", None, 152435.6, 567.8, 739.5, 0.768, 14.2, 18, 0.2676, 0.0338, -0.3415, -0.1672, 5.43, 5.2, "n.a.", "n.a.", 1.3, 1.2, 0.111179341961961, 0.0927069270094549, "n.a.", "n.a.", 0.155, 0.161],
        ]
    )

    campos, avisos = btg_planilha.extrair(conteudo)

    assert avisos == []
    assert campos["ITUB4"]["btg_alvo"] == 53.0
    assert campos["ITUB4"]["btg_recomendacao"] == "Compra"
    assert campos["ITUB4"]["dy_proj_2026"] == pytest.approx(7.32663139749749)
    assert campos["ITUB4"]["dy_proj_2027"] == pytest.approx(7.04932238009136)
    assert campos["BBDC4"]["btg_recomendacao"] == "Neutro"


def test_dy_em_pontos_percentuais_nao_e_multiplicado():
    conteudo = _xlsx(
        [
            ["Ticker", "Preço-alvo", "Dividend Yield 2026E"],
            ["PETR4", 48.0, 7.33],
            ["VALE3", 70.0, 5.0],
        ]
    )

    campos, _ = btg_planilha.extrair(conteudo)

    assert campos["PETR4"]["dy_proj_2026"] == pytest.approx(7.33)
    assert campos["VALE3"]["dy_proj_2026"] == pytest.approx(5.0)


def test_resumo_de_projecoes_conta_so_o_que_foi_gravado(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")
    db.upsert_ativo("PETR4", nome="Petrobras", classe="acao_b3")
    conteudo = _xlsx(
        [
            ["Ticker", "Preço-alvo", "Dividendos 2027E"],
            ["PETR4", 48.0, 7.2],
            ["ZZZZ3", 10.0, 4.0],
        ]
    )

    resumo = btg_planilha.importar(conteudo)

    assert resumo["gravados"] == 1
    assert resumo["projecoes"] == {"anos": [2027], "tickers": 1}
