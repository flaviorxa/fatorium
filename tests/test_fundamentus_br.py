"""O pacote ``fundamentus`` usa requests_cache sem validade: sem limpar o
cache, a coleta diária relê o retrato do primeiro dia."""

from app.fontes import fundamentus_br


def test_cache_do_fundamentus_e_limpo_uma_vez_por_processo(monkeypatch):
    chamadas = []

    class SessaoFalsa:
        def __init__(self, nome):
            chamadas.append(nome)

        def __enter__(self):
            self.cache = self
            return self

        def __exit__(self, *args):
            return False

        def clear(self):
            chamadas.append("clear")

    monkeypatch.setattr("requests_cache.CachedSession", SessaoFalsa)
    monkeypatch.setattr(fundamentus_br, "_CACHE_LIMPO", False)

    fundamentus_br._limpar_cache_uma_vez()
    fundamentus_br._limpar_cache_uma_vez()

    assert chamadas == ["http_cache", "clear"]
