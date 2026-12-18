"""Opções: leitura do COTAHIST, Black-Scholes e as estratégias da página."""

import io
import os
import math
import zipfile
from datetime import date

import pytest

from app.fontes import opcoes_b3
from app.motor import opcoes as motor


def _linha(data: str, bdi: str, ticker: str, strike: float, venc: str, ultimo: float,
           bid: float, ask: float, volume: float, quantidade: int) -> str:
    """Monta uma linha do COTAHIST nas mesmas posições que o parser lê."""

    campos = [" "] * 245
    def por(inicio: int, fim: int, texto: str) -> None:
        campos[inicio:fim] = list(texto.ljust(fim - inicio)[: fim - inicio])

    por(0, 2, "01")
    por(2, 10, data)
    por(10, 12, bdi)
    por(12, 24, ticker)
    por(108, 121, f"{int(round(ultimo * 100)):013d}")
    por(121, 134, f"{int(round(bid * 100)):013d}")
    por(134, 147, f"{int(round(ask * 100)):013d}")
    por(152, 170, f"{quantidade:018d}")
    por(170, 188, f"{int(round(volume)):018d}")
    por(188, 201, f"{int(round(strike * 100)):013d}")
    por(202, 210, venc)
    return "".join(campos)


def _zip(tmp_path, linhas: list[str]):
    conteudo = "00COTAHIST.2026BOVESPA 20261119" + " " * 200 + "\n" + "\n".join(linhas) + "\n"
    caminho = tmp_path / "COTAHIST_A2026.ZIP"
    with zipfile.ZipFile(caminho, "w") as pacote:
        pacote.writestr("COTAHIST_A2026.TXT", conteudo)
    return caminho


def test_ler_cotahist_extrai_call_e_put(tmp_path):
    caminho = _zip(
        tmp_path,
        [
            _linha("20261119", "78", "PETRL467", 44.41, "20261218", 1.00, 0.70, 1.06, 2_107_730, 900),
            _linha("20261119", "82", "PETRX436", 41.91, "20261218", 1.05, 0.88, 1.13, 1_475_421, 700),
            _linha("20261119", "02", "PETR4", 0, "00000000", 42.67, 0, 0, 0, 0),
        ],
    )
    data_ref, linhas = opcoes_b3.ler(caminho)

    assert data_ref == "20261119"
    assert [l["tipo"] for l in linhas] == ["call", "put"]
    assert linhas[0]["strike"] == pytest.approx(44.41)
    assert linhas[0]["vencimento"] == "20261218"
    assert linhas[0]["ultimo"] == pytest.approx(1.00)
    assert linhas[1]["raiz"] == "PETR"


def test_black_scholes_paridade_call_put():
    s, k, t, r, vol = 42.67, 44.41, 29 / 365, 0.15, 0.30
    call = motor.bs(s, k, t, r, vol, True)
    put = motor.bs(s, k, t, r, vol, False)

    assert call - put == pytest.approx(s - k * math.exp(-r * t), abs=1e-9)


def test_volatilidade_implicita_recupera_a_vol_de_entrada():
    preco = motor.bs(42.67, 44.41, 29 / 365, 0.15, 0.30, True)
    achada = motor.volatilidade_implicita(preco, 42.67, 44.41, 29 / 365, 0.15, True)

    assert achada == pytest.approx(0.30, abs=1e-4)


def _opcao(ticker, tipo, strike, dias, premio, volume=1_000_000, quantidade=1_000):
    venc = (date(2026, 11, 19) + __import__("datetime").timedelta(days=dias)).strftime("%Y%m%d")
    return {
        "ticker": ticker,
        "raiz": "TEST",
        "tipo": tipo,
        "strike": strike,
        "vencimento": venc,
        "ultimo": premio,
        "bid": 0.0,
        "ask": 0.0,
        "volume": volume,
        "quantidade": quantidade,
    }


def test_venda_coberta_e_put_caixa_calculam_o_retorno_do_periodo():
    linhas = [
        _opcao("TESTC110", "call", 110.0, 30, 2.0),
        _opcao("TESTP90", "put", 90.0, 30, 1.8),
    ]
    resultado = motor.avaliar(100.0, linhas, date(2026, 11, 19), taxa=0.15)

    coberta = resultado["venda_coberta"][0]
    assert coberta["pct_periodo"] == pytest.approx(2.0)
    assert coberta["pct_ano"] == pytest.approx(2.0 * 365 / 30)

    put = resultado["put_caixa"][0]
    assert put["preco_efetivo"] == pytest.approx(88.2)
    assert put["pct_ano"] == pytest.approx(1.8 / 90 * 365 / 30 * 100)


def test_volatilidade_implicita_so_aparece_fora_do_dinheiro():
    linhas = [_opcao("TESTP120", "put", 120.0, 30, 25.0)]
    resultado = motor.avaliar(100.0, linhas, date(2026, 11, 19), taxa=0.15)

    assert resultado["cadeia"][0]["itm"] is True
    assert resultado["cadeia"][0]["iv"] is None


def test_trava_de_alta_tem_custo_ganho_e_break_even():
    linhas = [
        _opcao("TESTC100", "call", 100.0, 30, 4.0),
        _opcao("TESTC110", "call", 110.0, 30, 1.0),
    ]
    resultado = motor.avaliar(100.0, linhas, date(2026, 11, 19), taxa=0.15)

    trava = resultado["trava_alta"][0]
    assert trava["custo"] == pytest.approx(3.0)
    assert trava["ganho_max"] == pytest.approx(7.0)
    assert trava["perda_max"] == pytest.approx(3.0)
    assert trava["break_even"] == pytest.approx(103.0)


def test_trava_de_baixa_compra_o_strike_maior():
    linhas = [
        _opcao("TESTP90", "put", 90.0, 30, 1.0),
        _opcao("TESTP100", "put", 100.0, 30, 4.0),
    ]
    resultado = motor.avaliar(100.0, linhas, date(2026, 11, 19), taxa=0.15)

    trava = resultado["trava_baixa"][0]
    assert trava["k2"]["ticker"] == "TESTP100"
    assert trava["custo"] == pytest.approx(3.0)
    assert trava["ganho_max"] == pytest.approx(7.0)
    assert trava["break_even"] == pytest.approx(97.0)


def test_bs_greeks_call_put_paridade():
    """Gregas respeitam paridade call-put: delta_call - delta_put = 1, gamma/vega iguais."""
    s, k, t, r, vol = 100.0, 100.0, 30 / 365, 0.15, 0.30
    g_call = motor.bs_greeks(s, k, t, r, vol, True)
    g_put = motor.bs_greeks(s, k, t, r, vol, False)

    # Put-call parity nas gregas
    assert g_call["delta"] - g_put["delta"] == pytest.approx(1.0, abs=1e-9)
    assert g_call["gamma"] == pytest.approx(g_put["gamma"])
    assert g_call["vega"] == pytest.approx(g_put["vega"])
    # Theta e rho têm sinais diferentes
    assert g_call["theta"] < 0 and g_put["theta"] < 0
    assert g_call["rho"] > 0 and g_put["rho"] < 0


def test_bs_greeks_atm_delta_perto_de_05():
    """ATM: delta ~0.5 call, ~-0.5 put."""
    s, k, t, r, vol = 100.0, 100.0, 30 / 365, 0.15, 0.30
    g_call = motor.bs_greeks(s, k, t, r, vol, True)
    g_put = motor.bs_greeks(s, k, t, r, vol, False)

    assert g_call["delta"] == pytest.approx(0.5, abs=0.15)  # ~0.57 com carry
    assert g_put["delta"] == pytest.approx(-0.5, abs=0.15)  # ~-0.43


def test_bs_greeks_deep_itm_otm():
    """Deep ITM/OTM: delta -> 1/0, gamma/vega -> 0."""
    s, t, r, vol = 100.0, 30 / 365, 0.15, 0.30

    # Deep ITM call
    g = motor.bs_greeks(s, 50.0, t, r, vol, True)
    assert g["delta"] == pytest.approx(1.0, abs=0.02)
    assert g["gamma"] == pytest.approx(0.0, abs=0.01)

    # Deep OTM call
    g = motor.bs_greeks(s, 150.0, t, r, vol, True)
    assert g["delta"] == pytest.approx(0.0, abs=0.02)
    assert g["gamma"] == pytest.approx(0.0, abs=0.01)


def test_bs_greeks_premio_igual_bs():
    """Prêmio retornado por bs_greeks == bs()."""
    s, k, t, r, vol = 42.67, 44.41, 29 / 365, 0.15, 0.30
    g = motor.bs_greeks(s, k, t, r, vol, True)
    assert g["premio"] == pytest.approx(motor.bs(s, k, t, r, vol, True))


def test_rolar_posicao_call_para_call_mesmo_strike():
    """Rolar call mesmo strike, vencimento mais longo: recebe prêmio, theta menos negativo."""
    atual = {"tipo": "call", "strike": 100, "vencimento": "20261218", "premio": 2.0, "quantidade": 1, "dias": 30}
    nova = {"tipo": "call", "strike": 100, "vencimento": "20270115", "premio": 3.5, "quantidade": 1, "dias": 60}
    r = motor.rolar_posicao(atual, nova, 100.0, taxa=0.15)

    # Prêmio líquido por ação: 3.5 - 2.0 = +1.5
    assert r["premio_liquido_por_acao"] == pytest.approx(1.5)
    # Caixa líquido: (3.5*1 - 2.0*1) * 100 = 150
    assert r["caixa_liquido"] == pytest.approx(150.0)
    assert "Vencimento mais curto" not in r["alertas"]  # alongou
    assert "Mesmo strike e tipo" in r["alertas"][0]


def test_rolar_posicao_put_para_put_strike_menor():
    """Rolar put para strike menor (mais OTM): prêmio menor, preço efetivo melhor."""
    atual = {"tipo": "put", "strike": 95, "vencimento": "20261218", "premio": 2.5, "quantidade": 2, "dias": 30}
    nova = {"tipo": "put", "strike": 90, "vencimento": "20270115", "premio": 1.8, "quantidade": 2, "dias": 60}
    r = motor.rolar_posicao(atual, nova, 100.0, taxa=0.15)

    # Prêmio líquido por ação: 1.8 - 2.5 = -0.7
    assert r["premio_liquido_por_acao"] == pytest.approx(-0.7)
    # Caixa líquido: (1.8*2 - 2.5*2) * 100 = -140
    assert r["caixa_liquido"] == pytest.approx(-140.0)
    assert r["se_exercido_preco_efetivo"] == pytest.approx(88.2)  # 90 - 1.8
    assert r["break_even_novo"] == pytest.approx(88.2)


def test_rolar_posicao_inverte_tipo_call_put():
    """Inverter de call vendida para put vendida: alerta de tipo alterado."""
    atual = {"tipo": "call", "strike": 105, "vencimento": "20261218", "premio": 1.5, "quantidade": 1, "dias": 30}
    nova = {"tipo": "put", "strike": 95, "vencimento": "20270115", "premio": 2.0, "quantidade": 1, "dias": 60}
    r = motor.rolar_posicao(atual, nova, 100.0, taxa=0.15)

    assert any("Tipo alterado" in a for a in r["alertas"])
    assert r["posicao_atual"]["tipo"] == "call"
    assert r["nova_posicao"]["tipo"] == "put"


def test_rolar_posicao_valida_campos_obrigatorios():
    """Deve levantar ValueError se faltar campo obrigatório."""
    atual = {"tipo": "call", "strike": 100, "vencimento": "20261218", "premio": 2.0, "quantidade": 1}  # sem dias
    nova = {"tipo": "call", "strike": 100, "vencimento": "20270115", "premio": 3.0, "quantidade": 1, "dias": 60}
    with pytest.raises(ValueError, match="campo obrigatório ausente: dias"):
        motor.rolar_posicao(atual, nova, 100.0)


def test_comparar_premio_mercado_caro():
    """Prêmio de mercado >= 10% acima do teórico retorna leitura 'caro'."""
    teorico = motor.bs(100.0, 105.0, 30 / 365, 0.15, 0.30, True)
    serie = {
        "tipo": "call",
        "strike": 105.0,
        "premio": teorico * 1.25,
        "dias": 30,
        "vencimento": "20261218",
        "iv": 0.42,
    }
    res = motor.comparar_premio(100.0, serie, taxa=0.15, vol_referencia=0.30)

    assert res["leitura"] == "caro"
    assert res["diferenca_pct"] > 0
    assert res["diferenca_pct"] == pytest.approx(25.0)
    assert res["diferenca_rs"] == pytest.approx(teorico * 0.25)
    assert res["premio_teorico"] == pytest.approx(teorico)
    assert res["vol_referencia_usada"] == pytest.approx(0.30)


def test_comparar_premio_mercado_barato():
    """Prêmio de mercado <= -10% abaixo do teórico retorna leitura 'barato'."""
    teorico = motor.bs(100.0, 95.0, 30 / 365, 0.15, 0.30, False)
    serie = {
        "tipo": "put",
        "strike": 95.0,
        "premio": teorico * 0.75,
        "dias": 30,
        "vencimento": "20261218",
        "iv": 0.22,
    }
    res = motor.comparar_premio(100.0, serie, taxa=0.15, vol_referencia=0.30)

    assert res["leitura"] == "barato"
    assert res["diferenca_pct"] == pytest.approx(-25.0)
    assert res["diferenca_rs"] < 0


def test_comparar_premio_sem_referencia():
    """Sem IV e sem vol_referencia retorna prêmio teórico None e leitura 'sem referência'."""
    serie = {
        "tipo": "call",
        "strike": 105.0,
        "premio": 2.50,
        "dias": 30,
        "vencimento": "20261218",
        "iv": None,
    }
    res = motor.comparar_premio(100.0, serie, taxa=0.15, vol_referencia=None)

    assert res["premio_teorico"] is None
    assert res["diferenca_rs"] is None
    assert res["diferenca_pct"] is None
    assert res["vol_referencia_usada"] is None
    assert res["leitura"] == "sem referência"


def test_mapa_volatilidade_agrupa_por_vencimento():
    cadeia = [
        {"vencimento": "20270219", "dias": 60, "strike": 110.0, "tipo": "call", "iv": 0.35, "moneyness": 10.0},
        {"vencimento": "20270115", "dias": 30, "strike": 105.0, "tipo": "call", "iv": 0.28, "moneyness": 5.0},
        {"vencimento": "20270115", "dias": 30, "strike": 95.0, "tipo": "put", "iv": 0.32, "moneyness": -5.0},
        {"vencimento": "20270219", "dias": 60, "strike": 90.0, "tipo": "put", "iv": 0.40, "moneyness": -10.0},
    ]
    res = motor.mapa_volatilidade(100.0, cadeia)

    assert [s["vencimento"] for s in res["smile"]] == ["20270115", "20270219"]
    assert res["min_iv"] == pytest.approx(0.28)
    assert res["max_iv"] == pytest.approx(0.40)

    for bloco in res["smile"]:
        strikes = [p["strike"] for p in bloco["pontos"]]
        assert strikes == sorted(strikes)
        for ponto in bloco["pontos"]:
            assert 0 <= ponto["x"] <= 100
            assert 0 <= ponto["y"] <= 100


def test_mapa_volatilidade_ignora_itens_sem_iv():
    cadeia = [
        {"vencimento": "20270115", "dias": 30, "strike": 90.0, "tipo": "put", "iv": None, "moneyness": -10.0},
        {"vencimento": "20270115", "dias": 30, "strike": 95.0, "tipo": "put", "iv": 0.0, "moneyness": -5.0},
        {"vencimento": "20270115", "dias": 30, "strike": 102.0, "tipo": "call", "iv": -0.2, "moneyness": 2.0},
        {"vencimento": "20270115", "dias": 30, "strike": 105.0, "tipo": "call", "iv": "x", "moneyness": 5.0},
        {"vencimento": "20270115", "dias": 30, "strike": 108.0, "tipo": "call", "iv": False, "moneyness": 8.0},
        {"vencimento": "20270115", "dias": 30, "strike": 110.0, "tipo": "call", "iv": 0.30, "moneyness": 10.0},
        {"vencimento": "20270219", "dias": 60, "strike": 95.0, "tipo": "put", "iv": 0.32, "moneyness": -5.0},
        {"vencimento": "20270219", "dias": 60, "strike": 105.0, "tipo": "call", "iv": 0.28, "moneyness": 5.0},
    ]
    res = motor.mapa_volatilidade(100.0, cadeia)

    assert [s["vencimento"] for s in res["smile"]] == ["20270219"]
    assert len(res["smile"][0]["pontos"]) == 2
    assert [m["vencimento"] for m in res["mapa"]] == ["20270115", "20270219"]


def test_mapa_volatilidade_buckets_e_classes():
    cadeia = [
        {"vencimento": "20270115", "dias": 30, "strike": 88.0, "tipo": "put", "iv": 0.20, "moneyness": -12.0},
        {"vencimento": "20270115", "dias": 30, "strike": 99.0, "tipo": "put", "iv": 0.25, "moneyness": -1.0},
        {"vencimento": "20270115", "dias": 30, "strike": 100.0, "tipo": "call", "iv": 0.30, "moneyness": 0.0},
        {"vencimento": "20270115", "dias": 30, "strike": 102.0, "tipo": "call", "iv": 0.35, "moneyness": 2.0},
        {"vencimento": "20270115", "dias": 30, "strike": 112.0, "tipo": "call", "iv": 0.50, "moneyness": 12.0},
    ]
    res = motor.mapa_volatilidade(100.0, cadeia)

    assert res["buckets"] == ["≤ -10%", "-10 a -3%", "-3 a +3%", "+3 a +10%", "≥ +10%"]
    linha = res["mapa"][0]
    assert linha["celulas"][0] == pytest.approx(0.20)
    assert linha["celulas"][1] is None
    assert linha["celulas"][2] == pytest.approx(0.30)
    assert linha["celulas"][3] is None
    assert linha["celulas"][4] == pytest.approx(0.50)

    assert linha["classes"][0] == "iv-1"
    assert linha["classes"][1] == ""
    assert linha["classes"][2] == "iv-2"
    assert linha["classes"][3] == ""
    assert linha["classes"][4] == "iv-5"


def test_mapa_volatilidade_sem_dados():
    vazio = motor.mapa_volatilidade(100.0, [])
    assert vazio["smile"] == []
    assert vazio["mapa"] == []
    assert vazio["min_iv"] is None
    assert vazio["max_iv"] is None
    assert len(vazio["buckets"]) == 5

    sem_iv = motor.mapa_volatilidade(100.0, [{"vencimento": "20270115", "strike": 95.0, "iv": None}])
    assert sem_iv["smile"] == []
    assert sem_iv["mapa"] == []
    assert sem_iv["min_iv"] is None
    assert sem_iv["max_iv"] is None

def test_arquivo_recusa_download_que_nao_e_zip_e_preserva_o_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(opcoes_b3, "PASTA", tmp_path)
    bom = tmp_path / "COTAHIST_A2026.ZIP"
    with zipfile.ZipFile(bom, "w") as pacote:
        pacote.writestr("x.txt", "x")
    antigo = bom.stat().st_mtime - 30 * 3600
    os.utime(bom, (antigo, antigo))

    class Resposta:
        def __init__(self, dados):
            self.dados = dados

        def read(self, tamanho=-1):
            dados, self.dados = self.dados, b""
            return dados

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(
        opcoes_b3.urllib.request,
        "urlopen",
        lambda *args, **kwargs: Resposta(b"<html>manutencao</html>"),
    )
    monkeypatch.setattr(opcoes_b3.time, "sleep", lambda segundos: None)

    with pytest.raises(ValueError, match="não é um ZIP"):
        opcoes_b3.arquivo(2026)

    assert zipfile.is_zipfile(bom)
    assert not (tmp_path / "COTAHIST_A2026.tmp").exists()
