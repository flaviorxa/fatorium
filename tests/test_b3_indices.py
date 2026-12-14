from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest

from app.fontes import b3_indices


def test_ibovespa_le_resultados_e_usa_cache(tmp_path, monkeypatch):
    cache = tmp_path / "ibovespa.json"
    monkeypatch.setattr(b3_indices, "CACHE", cache)

    codigos = [f"X{i:03d}3" for i in range(60)]
    chamadas = {"total": 0}

    class _RespostaFake:
        def __init__(self, payload: bytes) -> None:
            self._payload = payload

        def __enter__(self) -> _RespostaFake:
            return self

        def __exit__(self, *args) -> None:
            return None

        def read(self) -> bytes:
            return self._payload

    def _urlopen_fake(req, timeout=30):
        chamadas["total"] += 1
        corpo = json.dumps({"results": [{"cod": c} for c in codigos]}).encode(
            "utf-8"
        )
        return _RespostaFake(corpo)

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen_fake)

    primeira = b3_indices.ibovespa()
    assert len(primeira) == 60
    assert primeira == codigos
    assert chamadas["total"] == 1
    assert cache.exists()

    segunda = b3_indices.ibovespa()
    assert segunda == codigos
    assert chamadas["total"] == 1

    def _urlopen_falha(req, timeout=30):
        raise urllib.error.URLError("sem rede")

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen_falha)

    fallback = b3_indices.ibovespa(forcar=True)
    assert fallback == codigos

    cache.unlink()
    with pytest.raises(urllib.error.URLError):
        b3_indices.ibovespa()
