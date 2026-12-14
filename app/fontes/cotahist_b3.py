"""Leitura de ações no COTAHIST da B3 direto do ZIP oficial."""

from __future__ import annotations

import io
import re
import zipfile
from collections import deque
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pandas as pd

from app.fontes import opcoes_b3

_RE_ACAO = re.compile(r"^[A-Z]{4}\d{1,2}$")
_COLUNAS_HISTORICO = [
    "data",
    "abertura",
    "maxima",
    "minima",
    "fechamento",
    "fechamento_ajustado",
    "volume",
]


def _reais(campo: str) -> float:
    texto = campo.strip()
    if not texto:
        return 0.0
    try:
        return int(texto) / 100.0
    except ValueError:
        return 0.0


def _inteiro(campo: str) -> int:
    texto = campo.strip()
    if not texto:
        return 0
    try:
        return int(texto)
    except ValueError:
        return 0


def _abrir_acoes(
    zip_path: Path,
) -> Iterator[tuple[str, str, float, float, float, float, int, float]]:
    with zipfile.ZipFile(zip_path) as pacote:
        nome = next(
            (n for n in pacote.namelist() if n.upper().endswith(".TXT")),
            None,
        )
        if nome is None:
            return
        with io.TextIOWrapper(pacote.open(nome), encoding="latin-1") as arquivo_txt:
            for linha in arquivo_txt:
                if linha[:2] != "01" or linha[10:12] != "02":
                    continue
                ticker = linha[12:24].strip().upper()
                if not _RE_ACAO.match(ticker):
                    continue
                data_bruta = linha[2:10]
                if len(data_bruta) != 8 or not data_bruta.isdigit():
                    continue
                data_iso = f"{data_bruta[:4]}-{data_bruta[4:6]}-{data_bruta[6:8]}"
                yield (
                    data_iso,
                    ticker,
                    _reais(linha[56:69]),
                    _reais(linha[69:82]),
                    _reais(linha[82:95]),
                    _reais(linha[108:121]),
                    _inteiro(linha[152:170]),
                    _reais(linha[170:188]),
                )


def liquidez_diaria_minima(
    minimo: float = 1_000_000.0,
    janela: int = 42,
    zip_path: Path | None = None,
) -> list[str]:
    """Devolve tickers de ações cuja média de volume na janela atinge o mínimo."""

    caminho = Path(zip_path) if zip_path is not None else opcoes_b3.arquivo()
    maxlen = max(1, int(janela))
    volumes: dict[str, deque[float]] = {}
    ultima_data: dict[str, str] = {}
    maior_data = ""

    for data_iso, ticker, _, _, _, _, _, volume_financeiro in _abrir_acoes(caminho):
        if data_iso > maior_data:
            maior_data = data_iso
        if ticker not in volumes:
            volumes[ticker] = deque(maxlen=maxlen)
        volumes[ticker].append(volume_financeiro)
        if data_iso > ultima_data.get(ticker, ""):
            ultima_data[ticker] = data_iso

    if not maior_data:
        return []

    selecionados = [
        ticker
        for ticker, serie in volumes.items()
        if ultima_data.get(ticker) == maior_data
        and serie
        and (sum(serie) / len(serie)) >= minimo
    ]
    return sorted(selecionados)


def historico(
    ticker: str,
    anos: int = 2,
    zip_paths: list[Path] | None = None,
) -> pd.DataFrame:
    """Lê a série histórica OHLCV de uma ação a partir dos ZIPs do COTAHIST."""

    alvo = str(ticker or "").strip().upper()
    if not _RE_ACAO.match(alvo):
        return pd.DataFrame(columns=_COLUNAS_HISTORICO)

    if zip_paths is not None:
        caminhos = [Path(p) for p in zip_paths]
    else:
        ano_atual = date.today().year
        qtd_anos = max(1, int(anos))
        caminhos = [
            opcoes_b3.arquivo(ano)
            for ano in range(ano_atual - qtd_anos + 1, ano_atual + 1)
        ]

    por_data: dict[str, dict[str, object]] = {}
    for caminho in caminhos:
        for (
            data_iso,
            codigo,
            abertura,
            maxima,
            minima,
            fechamento,
            quantidade,
            _,
        ) in _abrir_acoes(caminho):
            if codigo != alvo:
                continue
            por_data[data_iso] = {
                "data": data_iso,
                "abertura": abertura,
                "maxima": maxima,
                "minima": minima,
                "fechamento": fechamento,
                "fechamento_ajustado": None,
                "volume": quantidade,
            }

    if not por_data:
        return pd.DataFrame(columns=_COLUNAS_HISTORICO)

    linhas = [por_data[d] for d in sorted(por_data)]
    return pd.DataFrame(linhas, columns=_COLUNAS_HISTORICO)
