"""ETFs listados na B3 — catálogo, liquidez, retorno e composição.

Fonte: Investidor10 (páginas públicas). A listagem de ``/etfs/`` traz, por
ETF, o ticker, o nome, o preço, a variação de 12 e 24 meses e a categoria.
A API de volume devolve o financeiro negociado por pregão; usamos a mediana
(um dia de block trade não distorce o ranking). A página de cada ETF traz a
classificação (ações/renda fixa/cambial/commodity) e a tabela de composição
do índice — a mesma lista de ações que o ETF replica.

O resultado fica em ``data/etfs_b3.json`` e é servido pela página ``/etfs``.
Nada aqui passa pelo banco do universo: são todos os ETFs da B3, não só os
que estão na lista pessoal do dono.
"""

from __future__ import annotations

import json
import logging
import os
import re
import statistics
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from app import config

BASE = "https://investidor10.com.br"
URL_LISTA = BASE + "/etfs/"
URL_PAGINA = BASE + "/etfs?page={pagina}"
URL_DETALHE = BASE + "/etfs/{ticker}/"
URL_VOLUME = BASE + "/api/cotacoes/volume/etf/{id}/{dias}/"
CACHE = Path(config.RAIZ) / "data" / "etfs_b3.json"

JANELA_RV = 21
JANELA_RF = 126
MAX_PAGINAS = 8
MAX_WORKERS_VOLUME = 6
MAX_WORKERS_DETALHE = 3
INTERVALO_MIN_S = 0.2
CABECALHOS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9",
    "Referer": BASE + "/etfs/",
}

_LOCK = threading.Lock()
_RITMO = threading.Lock()
_ULTIMO_PEDIDO = 0.0
_LOG = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# HTTP e conversão


def _obter(url: str, timeout: float = 45.0) -> str:
    """GET com ritmo global e uma espera longa no 429 do Cloudflare."""

    global _ULTIMO_PEDIDO
    for tentativa in range(3):
        with _RITMO:
            espera = INTERVALO_MIN_S - (time.monotonic() - _ULTIMO_PEDIDO)
            if espera > 0:
                time.sleep(espera)
            _ULTIMO_PEDIDO = time.monotonic()
        pedido = urllib.request.Request(url, headers=CABECALHOS)
        try:
            with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
                return resposta.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or tentativa == 2:
                raise
            time.sleep(10.0 * (tentativa + 1))
    raise RuntimeError("429 persistente")


def _numero(texto: str | None) -> float | None:
    """Número no formato brasileiro (``1.234,56``), ignorando R$ e %."""

    bruto = re.sub(r"[^\d,.\-]", "", texto or "")
    if not bruto or bruto in {"-", ".", ","}:
        return None
    if "," in bruto:
        bruto = bruto.replace(".", "").replace(",", ".")
    try:
        return float(bruto)
    except ValueError:
        return None


def _texto(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


# ---------------------------------------------------------------------------
# Listagem


def _extrair_lista(html: str) -> list[dict[str, Any]]:
    """Linhas da tabela de ETFs (função pura, testável sem rede)."""

    sopa = BeautifulSoup(html, "html.parser")
    tabela = sopa.find("table")
    if tabela is None:
        return []

    itens: list[dict[str, Any]] = []
    for linha in tabela.find_all("tr")[1:]:
        celulas = [celula.get_text(" ", strip=True) for celula in linha.find_all("td")]
        if len(celulas) < 11:
            continue
        achado = re.search(r"#\d+\s+([A-Z0-9]{4,6}\d{1,2})\s+(.*)", celulas[0])
        if achado is None:
            continue
        identificador = re.search(r"id:\s*(\d+)", str(linha.find_all("td")[0]))
        itens.append(
            {
                "ticker": achado.group(1),
                "nome": achado.group(2).strip(),
                "id": int(identificador.group(1)) if identificador else None,
                "preco": _numero(celulas[1]),
                "var12": _numero(celulas[2]),
                "var24": _numero(celulas[3]),
                "categoria": celulas[10].strip(),
            }
        )
    return itens


def _listar() -> dict[str, dict[str, Any]]:
    itens: dict[str, dict[str, Any]] = {}
    for pagina in range(1, MAX_PAGINAS + 1):
        url = URL_LISTA if pagina == 1 else URL_PAGINA.format(pagina=pagina)
        html = _obter(url)
        novos = 0
        for item in _extrair_lista(html):
            if item["ticker"] in itens:
                continue
            itens[item["ticker"]] = item
            novos += 1
        if novos == 0:
            break
    return itens


# ---------------------------------------------------------------------------
# Volume


def _volume(id_etf: int | None, dias: int) -> tuple[float, int]:
    """Mediana do financeiro negociado por pregão e o tamanho da amostra."""

    if not id_etf:
        return 0.0, 0
    try:
        bruto = json.loads(_obter(URL_VOLUME.format(id=id_etf, dias=dias), timeout=30))
    except (OSError, ValueError, urllib.error.HTTPError):
        return 0.0, 0
    valores = [
        float(linha.get("financial") or 0)
        for linha in bruto
        if float(linha.get("financial") or 0) > 0
    ]
    if not valores:
        return 0.0, 0
    return float(statistics.median(valores)), len(valores)


def _janela(item: dict[str, Any]) -> int:
    categoria = (item.get("categoria") or "").strip().casefold()
    return JANELA_RF if categoria in {"renda fixa", "-"} else JANELA_RV


# ---------------------------------------------------------------------------
# Detalhe e composição

_PREFIXOS = (
    "classe única ",
    "classe unica ",
    "trend etf ",
    "it now ",
    "ishares ",
    "bb etf ",
    "b-index etf ",
    "b-index ",
    "btg pactual ",
    "investo ",
    "vaneck ",
    "buena vista ",
    "galapagos ",
    "grão ",
    "grao ",
    "itbr ",
    "teva ",
    "itaú ",
    "itau ",
    "bradesco ",
    "xp ",
)
_SUFIXOS = (
    " fundo de índice",
    " fundo de indice",
    " fundo de investimento etf",
    " fundo de investimento",
    " classe de índice",
    " classe de indice",
    " – quanto brl",
    " - quanto brl",
    " quanto brl",
    " etf",
    "®",
)
_GENERICOS = re.compile(
    r"^(?:um |uma )?(?:internacional|cambial|global|amplo|local|"
    r"de renda|renda fixa|de ações|de acoes|de cripto|de commodity|"
    r"atrelado|indexado|do mercado|da bolsa|de títulos|de titulos|"
    r"de letras|de referência|de referencia|referência|referencia|"
    r"preço|preco|mercado|média|media|usuários|usuarios)\b",
    re.I,
)


def _limpar_indice(candidato: str) -> str | None:
    nome = re.split(
        r"\s*[,;.]\s*|\s+[–-]\s+|\s+(?:calculado|que|com|para|indexad[oa]|considerando|é|"
        r"por meio d[aeo])\b",
        candidato,
        maxsplit=1,
    )[0]
    nome = re.sub(r"^(?:de|do|da)\s+", "", nome.strip(), flags=re.I)
    nome = re.sub(r"^[íiÍ]ndice\s+(?:de\s+)?", "", nome).strip()
    nome = re.sub(r"^renda fixa\s+", "", nome, flags=re.I)
    nome = _sem_gestor(nome) or nome
    nome = re.sub(r"\s+", " ", nome).strip(" .;:-")
    minusculo = nome.casefold()
    if (
        not nome
        or _GENERICOS.match(nome)
        or "média de avalia" in minusculo
        or "media de avalia" in minusculo
        or "usuários" in minusculo
        or "usuarios" in minusculo
    ):
        return None
    return nome


def _sem_gestor(texto: str) -> str:
    """Remove a gestora e o sufixo societário do nome do fundo."""

    limpo = re.sub(r"\s+", " ", texto or "").strip()
    mudou = True
    while mudou:
        mudou = False
        minusculo = limpo.casefold()
        for prefixo in _PREFIXOS:
            if minusculo.startswith(prefixo):
                limpo = limpo[len(prefixo) :].strip()
                mudou = True
                break
        minusculo = limpo.casefold()
        for sufixo in _SUFIXOS:
            if minusculo.endswith(sufixo):
                limpo = limpo[: -len(sufixo)].strip()
                mudou = True
                break
    return limpo


def _indice_do_nome(nome: str) -> str:
    return _sem_gestor(nome) or nome


def _indice(texto: str, nome: str) -> str:
    # Primeiro as frases que apresentam o índice ("replicação do índice X",
    # "refletir o desempenho do índice X"). A varredura solta por "índice"
    # pega "Fundo de Índice" do nome do fundo e não serve como primeira opção.
    padroes = (
        r"(?:replica[çc][ãa]o|refletir|refletindo|acompanhar|espelhar)\s+"
        r"(?:o\s+)?(?:desempenho\s+|a\s+performance\s+|a\s+varia[çc][ãa]o\s+|"
        r"os\s+movimentos\s+)?d[eo]\s+(?:um\s+)?(?:[íiÍ]ndice\s+)?"
        r"([A-Z0-9][^.,;]{1,90})",
        r"(?:[íiÍ]ndice|[Ii]ndex)\s+([A-Z0-9][^.,;]{1,90})",
    )
    for padrao in padroes:
        for achado in re.finditer(padrao, texto):
            candidato = _limpar_indice(achado.group(1))
            if not candidato:
                continue
            # Código interno (NEOSSPYI, NDXHIEN): o nome do fundo descreve
            # melhor para quem lê a página do que o código do índice.
            if " " not in candidato and len(candidato) >= 6:
                continue
            return candidato
    return _indice_do_nome(nome)


def _tipo(categoria: str | None, classe_etf: str | None) -> str:
    classe = (classe_etf or "").casefold()
    if "renda fixa" in classe:
        return "rf"
    if classe:
        return "rv"
    return "rf" if (categoria or "").strip().casefold() == "renda fixa" else "rv"


def _extrair_componentes(sopa: BeautifulSoup) -> list[dict[str, Any]]:
    secao = sopa.find(id="composition-section")
    if secao is None:
        return []
    componentes: list[dict[str, Any]] = []
    for linha in secao.find_all("tr"):
        celulas = [celula.get_text(" ", strip=True) for celula in linha.find_all("td")]
        if len(celulas) < 6:
            continue
        ticker = celulas[1].strip().upper()
        peso = _numero(celulas[5])
        if peso is None or not re.fullmatch(r"[A-Z0-9.\-]{1,12}", ticker):
            continue
        componentes.append(
            {
                "nome": celulas[0],
                "ticker": ticker,
                "tipo": celulas[2],
                "setor": celulas[3],
                "peso": peso,
            }
        )
    return componentes


def _extrair_detalhe(html: str, nome: str = "") -> dict[str, Any]:
    """Classificação, índice e composição da página de um ETF (função pura)."""

    sopa = BeautifulSoup(html, "html.parser")
    secao = sopa.find(id="about-section")
    texto = (
        re.sub(r"\s+", " ", secao.get_text(" ", strip=True))
        if secao is not None
        else ""
    )
    achado_nome = re.search(r"SOBRE O (.+?) Média de avalia", texto, re.I)
    if not nome and achado_nome:
        nome = achado_nome.group(1).strip()
    achado_classe = re.search(r"Classificado como ([^.,]+)", texto)
    classe = achado_classe.group(1).strip() if achado_classe else ""
    classe = re.sub(r"^(?:um|uma)\s+", "", classe, flags=re.I)
    return {
        "nome": nome,
        "classe_etf": classe,
        "tipo": _tipo(None, classe),
        "indice": _indice(texto, nome),
        "componentes": _extrair_componentes(sopa),
    }


def _detalhe(ticker: str, nome: str = "") -> dict[str, Any]:
    try:
        return _extrair_detalhe(_obter(URL_DETALHE.format(ticker=ticker.lower())), nome)
    except Exception as exc:  # noqa: BLE001 - detalhe é enriquecimento, não o catálogo
        _LOG.warning("etfs: detalhe de %s falhou: %s: %s", ticker, type(exc).__name__, exc)
        return {}


# ---------------------------------------------------------------------------
# Coleta


def _com_volume(item: dict[str, Any]) -> tuple[str, int, float, int]:
    janela = _janela(item)
    volume, dias = _volume(item.get("id"), janela)
    return item["ticker"], janela, volume, dias


def _coletar() -> dict[str, Any]:
    iniciado = datetime.now(timezone.utc)
    itens = _listar()
    if len(itens) < 50:
        raise RuntimeError(f"listagem de ETFs incompleta: {len(itens)} tickers")
    for item in itens.values():
        item["tipo"] = _tipo(item.get("categoria"), "")
        item["indice"] = ""
        item["classe_etf"] = ""

    with ThreadPoolExecutor(max_workers=MAX_WORKERS_VOLUME) as pool:
        for ticker, janela, volume, dias in pool.map(_com_volume, itens.values()):
            itens[ticker].update(
                {"volume": volume, "volume_dias": dias, "volume_janela": janela}
            )

    def volume_de(item: dict[str, Any]) -> float:
        return float(item.get("volume") or 0)

    # A categoria da listagem é a primeira pista; o detalhe confirma a classe.
    rv = sorted(
        [item for item in itens.values() if _tipo(item["categoria"], "") == "rv"],
        key=volume_de,
        reverse=True,
    )
    rf = sorted(
        [item for item in itens.values() if _tipo(item["categoria"], "") == "rf"],
        key=volume_de,
        reverse=True,
    )

    # Busca detalhe para uma folga (30) de cada lado. Se a classe real mover
    # algum ETF de grupo, o 21º já tem dado para entrar no lugar.
    candidatos = {item["ticker"]: item for item in rv[:30] + rf[:30]}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS_DETALHE) as pool:
        detalhes = list(
            pool.map(lambda item: _detalhe(item["ticker"], item["nome"]), candidatos.values())
        )
    for item, detalhe in zip(candidatos.values(), detalhes, strict=True):
        if detalhe.get("classe_etf"):
            item["tipo"] = detalhe["tipo"]
        item["classe_etf"] = detalhe.get("classe_etf") or item.get("classe_etf", "")
        item["indice"] = detalhe.get("indice") or item.get("indice") or ""
        item["componentes"] = detalhe.get("componentes") or []

    # Reclassificação e corte final. Se a mudança trouxer um ETF sem detalhe,
    # busca o que falta e repete (no máximo três voltas).
    for _ in range(3):
        rv = sorted(
            [item for item in itens.values() if item.get("tipo", "rv") == "rv"],
            key=volume_de,
            reverse=True,
        )
        rf = sorted(
            [item for item in itens.values() if item.get("tipo", "rv") == "rf"],
            key=volume_de,
            reverse=True,
        )
        faltando = [
            item
            for item in rv[:20] + rf[:20]
            if "componentes" not in item
        ]
        if not faltando:
            break
        with ThreadPoolExecutor(max_workers=MAX_WORKERS_DETALHE) as pool:
            detalhes = list(
                pool.map(lambda item: _detalhe(item["ticker"], item["nome"]), faltando)
            )
        for item, detalhe in zip(faltando, detalhes, strict=True):
            if detalhe.get("classe_etf"):
                item["tipo"] = detalhe["tipo"]
            item["classe_etf"] = detalhe.get("classe_etf") or item.get("classe_etf", "")
            item["indice"] = detalhe.get("indice") or item.get("indice") or ""
            item["componentes"] = detalhe.get("componentes") or []

    rv = rv[:20]
    rf = rf[:20]
    for item in itens.values():
        if item.get("tipo") == "rf":
            item["categoria"] = "Renda Fixa"
    for posicao, item in enumerate(rv, start=1):
        item["posicao"] = posicao
    for posicao, item in enumerate(rf, start=1):
        item["posicao"] = posicao

    # O catálogo completo serve a página de detalhe de qualquer ETF; a
    # composição só é guardada para os que aparecem na página.
    todos = []
    for item in sorted(itens.values(), key=lambda entrada: entrada["ticker"]):
        todos.append(
            {
                "ticker": item["ticker"],
                "nome": item["nome"],
                "preco": item.get("preco"),
                "var12": item.get("var12"),
                "var24": item.get("var24"),
                "categoria": item.get("categoria"),
                "tipo": item.get("tipo", "rv"),
                "indice": item.get("indice", ""),
                "volume": item.get("volume", 0.0),
                "volume_dias": item.get("volume_dias", 0),
                "volume_janela": item.get("volume_janela", JANELA_RV),
            }
        )

    dados = {
        "coletado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fonte": "Investidor10",
        "total": len(itens),
        "janela_rv": JANELA_RV,
        "janela_rf": JANELA_RF,
        "rv": rv,
        "rf": rf,
        "todos": todos,
    }
    _gravar(dados)
    _LOG.info(
        "etfs: %d ETFs, %d RV + %d RF, %.1fs",
        len(itens),
        len(rv),
        len(rf),
        (datetime.now(timezone.utc) - iniciado).total_seconds(),
    )
    return {
        "status": "ok",
        "total": len(itens),
        "rv": len(rv),
        "rf": len(rf),
        "coletado_em": dados["coletado_em"],
        "segundos": round((datetime.now(timezone.utc) - iniciado).total_seconds(), 1),
    }


def coletar() -> dict[str, Any]:
    """Atualiza o catálogo. Recusa se outra coleta já estiver em andamento."""

    if not _LOCK.acquire(blocking=False):
        return {"status": "recusado", "motivo": "coleta de ETFs em andamento"}
    try:
        return _coletar()
    finally:
        _LOCK.release()


def _gravar(dados: dict[str, Any]) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    temporario = CACHE.with_suffix(".json.tmp")
    temporario.write_text(
        json.dumps(dados, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    os.replace(temporario, CACHE)


# ---------------------------------------------------------------------------
# Leitura para as páginas


def carregar() -> dict[str, Any]:
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def encontrar(dados: dict[str, Any], ticker: str) -> dict[str, Any] | None:
    alvo = (ticker or "").strip().upper()
    for lado in ("rv", "rf"):
        for item in dados.get(lado) or []:
            if item.get("ticker") == alvo:
                return item
    for item in dados.get("todos") or []:
        if item.get("ticker") == alvo:
            return item
    return None


def detalhar(ticker: str, dados: dict[str, Any] | None = None) -> dict[str, Any]:
    """Detalhe ao vivo para ticker fora dos 20 primeiros (e composição)."""

    alvo = (ticker or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{4}\d{2}", alvo):
        raise ValueError("ticker de ETF inválido")
    base = encontrar(dados or {}, alvo) or {"ticker": alvo, "nome": ""}
    detalhe = _detalhe(alvo, str(base.get("nome") or ""))
    if not detalhe.get("classe_etf") and not detalhe.get("componentes"):
        raise LookupError(f"ETF não encontrado: {alvo}")
    item = {**base, **detalhe}
    item["tipo"] = detalhe.get("tipo") or base.get("tipo") or "rv"
    return item
