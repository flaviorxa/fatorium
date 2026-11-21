"""Opções: leitura do COTAHIST, Black-Scholes e as estratégias da página."""

import io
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
