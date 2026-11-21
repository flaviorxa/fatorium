import pytest

from app.fontes import coinmetrics


def test_mvrv_le_a_serie_diaria(monkeypatch):
    def falso_get(caminho, **params):
        assert caminho == "timeseries/asset-metrics"
        assert params["assets"] == "btc"
        assert params["metrics"] == "CapMVRVCur"
        return {
            "data": [
                {"asset": "btc", "time": "2026-11-13T00:00:00.000000000Z", "CapMVRVCur": "1.2666"},
                {"asset": "btc", "time": "2026-11-14T00:00:00.000000000Z", "CapMVRVCur": "1.1877"},
            ]
        }

    monkeypatch.setattr(coinmetrics, "_get", falso_get)

    campos, avisos = coinmetrics.mvrv("BTC-BRL")

    assert avisos == []
    assert campos["mvrv"] == pytest.approx(1.1877)
    assert campos["data_cotacao"] == "2026-11-14"


def test_mvrv_sem_dado_devolve_vazio_e_aviso(monkeypatch):
    monkeypatch.setattr(coinmetrics, "_get", lambda *a, **k: {"data": []})

    campos, avisos = coinmetrics.mvrv("BTC-BRL")

    assert campos == {}
    assert avisos
