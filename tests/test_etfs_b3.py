from __future__ import annotations

import json

import pytest

from app.fontes import etfs_b3


LISTA = """
<table>
  <tr><th>Ativos</th><th>Preço Atual</th><th>Variação 12m</th><th>Variação 24m</th>
      <th>Capitalização</th><th>DY</th><th>DY 5a</th><th>Variação 5a</th>
      <th>Cotistas</th><th>Variação 30d</th><th>Categoria</th></tr>
  <tr>
    <td><button x-data="{ id: 9 }">favoritar</button>#3 BOVA11 iShares Ibovespa Fundo de Índice</td>
    <td>R$ 165,15</td><td>6,83%</td><td>33,40%</td><td>16,73 B</td>
    <td>-</td><td>-</td><td>60,55%</td><td>100.430</td><td>-0,40%</td>
    <td>Índice Amplo</td>
  </tr>
  <tr>
    <td><button x-data="{ id: 1718 }">favoritar</button>#25 IMAB11 It Now IMA-B Fundo de Índice</td>
    <td>R$ 121,55</td><td>12,78%</td><td>24,11%</td><td>4,40 B</td>
    <td>-</td><td>-</td><td>-</td><td>47.555</td><td>1,40%</td>
    <td>Renda Fixa</td>
  </tr>
</table>
"""

DETALHE = """
<section id="about-section">
  SOBRE O iShares Ibovespa Fundo de Índice Média de avaliações dos usuários: Avalie
  O BOVA11 busca refletir o desempenho do índice Ibovespa, principal indicador do
  mercado brasileiro. Classificado como ETF de ações, o BOVA11 adota gestão passiva.
</section>
<section id="composition-section">
  <table>
    <tr><th>Nome da empresa</th><th>Ticker</th><th>Tipo do ativo</th><th>Setor</th>
        <th>Valor de mercado</th><th>% no ETF</th></tr>
    <tr><td>Vale</td><td>VALE3</td><td>Ação</td><td>Minerais Metálicos</td>
        <td>R$ 260,13 B</td><td>11,16%</td></tr>
    <tr><td>Petrobras</td><td>PETR4</td><td>Ação</td><td>Exploração</td>
        <td>R$ 562,97 B</td><td>8,00%</td></tr>
  </table>
</section>
"""


def test_extrai_lista_com_id_preco_retorno_e_categoria():
    itens = etfs_b3._extrair_lista(LISTA)

    assert [item["ticker"] for item in itens] == ["BOVA11", "IMAB11"]
    assert itens[0]["id"] == 9
    assert itens[0]["preco"] == pytest.approx(165.15)
    assert itens[0]["var12"] == pytest.approx(6.83)
    assert itens[0]["var24"] == pytest.approx(33.40)
    assert itens[0]["categoria"] == "Índice Amplo"
    assert itens[1]["categoria"] == "Renda Fixa"


def test_detalhe_extrai_classe_indice_e_composicao():
    detalhe = etfs_b3._extrair_detalhe(DETALHE)

    assert detalhe["classe_etf"] == "ETF de ações"
    assert detalhe["tipo"] == "rv"
    assert detalhe["indice"] == "Ibovespa"
    assert [c["ticker"] for c in detalhe["componentes"]] == ["VALE3", "PETR4"]
    assert detalhe["componentes"][0]["peso"] == pytest.approx(11.16)


def test_indice_generico_cai_para_o_nome_do_fundo():
    texto = (
        "busca refletir a variação do ouro por meio da replicação de um índice "
        "internacional atrelado à commodity."
    )
    assert etfs_b3._indice(texto, "Trend ETF LBMA Gold Fundo de Índice") == "LBMA Gold"


def test_indice_remove_cauda_e_prefixo_de_renda_fixa():
    texto = "replicação do índice IMA-B, calculado pela Anbima."
    assert etfs_b3._indice(texto, "IMAB11") == "IMA-B"

    texto = "refletir o desempenho do Índice de Renda Fixa IMA-B 5, que acompanha títulos."
    assert etfs_b3._indice(texto, "Bradesco IMA-B 5 ETF") == "IMA-B 5"


def test_tipo_usa_a_classe_do_detalhe_quando_existe():
    assert etfs_b3._tipo("Ouro", "um ETF de renda fixa") == "rf"
    assert etfs_b3._tipo("Renda Fixa", "ETF de renda fixa internacional") == "rf"
    assert etfs_b3._tipo("Ouro", "um ETF de commodities") == "rv"
    assert etfs_b3._tipo("Renda Fixa", "") == "rf"
    assert etfs_b3._tipo("-", "") == "rv"


def test_numero_aceita_formato_brasileiro_e_ignora_moeda():
    assert etfs_b3._numero("R$ 1.234,56") == pytest.approx(1234.56)
    assert etfs_b3._numero("-12,30%") == pytest.approx(-12.30)
    assert etfs_b3._numero("-") is None
    assert etfs_b3._numero("") is None


def test_volume_usa_mediana_e_ignora_dias_sem_negocio(monkeypatch):
    resposta = json.dumps(
        [
            {"financial": 100.0},
            {"financial": 0.0},
            {"financial": 300.0},
            {"financial": 200.0},
        ]
    )
    monkeypatch.setattr(etfs_b3, "_obter", lambda url, timeout=45.0: resposta)

    mediana, dias = etfs_b3._volume(9, 21)

    assert mediana == pytest.approx(200.0)
    assert dias == 3


def test_volume_sem_fonte_devolve_zero(monkeypatch):
    def falha(url, timeout=45.0):
        raise OSError("sem rede")

    monkeypatch.setattr(etfs_b3, "_obter", falha)
    assert etfs_b3._volume(9, 21) == (0.0, 0)


def test_carregar_le_o_cache_e_devolve_vazio_quando_nao_existe(monkeypatch, tmp_path):
    caminho = tmp_path / "etfs_b3.json"
    monkeypatch.setattr(etfs_b3, "CACHE", caminho)

    assert etfs_b3.carregar() == {}
    caminho.write_text(json.dumps({"total": 2}), encoding="utf-8")
    assert etfs_b3.carregar() == {"total": 2}


def test_detalhar_recusa_ticker_fora_do_padrao():
    with pytest.raises(ValueError):
        etfs_b3.detalhar("BOVA11/../x")
