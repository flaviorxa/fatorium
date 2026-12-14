from __future__ import annotations

import zipfile
from pathlib import Path

from app.fontes import cotahist_b3


def _linha_cotahist(
    data: str,
    bdi: str,
    ticker: str,
    abertura: float,
    maxima: float,
    minima: float,
    fechamento: float,
    quantidade: int,
    volume_financeiro: float,
) -> str:
    buf = [" "] * 245
    buf[0:2] = list("01")
    buf[2:10] = list(data)
    buf[10:12] = list(bdi)
    buf[12:24] = list(ticker.ljust(12)[:12])
    buf[56:69] = list(f"{int(round(abertura * 100)):013d}")
    buf[69:82] = list(f"{int(round(maxima * 100)):013d}")
    buf[82:95] = list(f"{int(round(minima * 100)):013d}")
    buf[108:121] = list(f"{int(round(fechamento * 100)):013d}")
    buf[152:170] = list(f"{quantidade:018d}")
    buf[170:188] = list(f"{int(round(volume_financeiro * 100)):018d}")
    return "".join(buf)


def _criar_zip_cotahist(tmp_path: Path) -> Path:
    cabecalho = "00COTAHIST.2026".ljust(30) + "BOVESPA 20261211".ljust(215)
    linhas = [
        cabecalho,
        _linha_cotahist(
            "20261210", "02", "PETR4", 35.0, 36.0, 34.5, 35.5, 1000, 2_000_000.0
        ),
        _linha_cotahist(
            "20261211", "02", "PETR4", 35.5, 36.5, 35.0, 36.25, 2000, 4_000_000.0
        ),
        _linha_cotahist(
            "20261211", "02", "VALE3", 60.0, 61.0, 59.0, 60.5, 500, 500_000.0
        ),
        _linha_cotahist(
            "20261211", "12", "HGLG11", 150.0, 152.0, 149.0, 151.0, 3000, 5_000_000.0
        ),
        _linha_cotahist(
            "20261210", "02", "ANTG3", 10.0, 10.5, 9.5, 10.2, 1500, 3_000_000.0
        ),
    ]
    zip_path = tmp_path / "COTAHIST_A2026.ZIP"
    with zipfile.ZipFile(zip_path, "w") as pacote:
        pacote.writestr(
            "COTAHIST_A2026.TXT",
            ("\n".join(linhas) + "\n").encode("latin-1"),
        )
    return zip_path


def test_liquidez_diaria_minima_e_historico(tmp_path):
    zip_path = _criar_zip_cotahist(tmp_path)

    assert (
        cotahist_b3.liquidez_diaria_minima(
            minimo=1_000_000.0, janela=42, zip_path=zip_path
        )
        == ["PETR4"]
    )

    df = cotahist_b3.historico("PETR4", zip_paths=[zip_path])
    assert list(df.columns) == [
        "data",
        "abertura",
        "maxima",
        "minima",
        "fechamento",
        "fechamento_ajustado",
        "volume",
    ]
    assert list(df["data"]) == ["2026-12-10", "2026-12-11"]
    assert list(df["fechamento"]) == [35.5, 36.25]
    assert list(df["volume"]) == [1000, 2000]
    assert df["fechamento_ajustado"].isna().all()

    vazio = cotahist_b3.historico("INVALIDO", zip_paths=[zip_path])
    assert vazio.empty
    assert list(vazio.columns) == list(df.columns)


def test_historico_um_ticker(tmp_path):
    zip_path = _criar_zip_cotahist(tmp_path)

    df = cotahist_b3.historico("PETR4", zip_paths=[zip_path])
    assert len(df) == 2
    assert list(df["data"]) == ["2026-12-10", "2026-12-11"]
    assert list(df["abertura"]) == [35.0, 35.5]
    assert list(df["maxima"]) == [36.0, 36.5]
    assert list(df["minima"]) == [34.5, 35.0]
    assert list(df["fechamento"]) == [35.5, 36.25]
