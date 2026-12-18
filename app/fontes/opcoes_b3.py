"""Opções da B3 a partir do COTAHIST — arquivo público de fim de dia.

Fonte: https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A<ano>.ZIP
um registro por papel por dia, com strike, vencimento, último preço, bid/ask
e volume. É o único dado oficial gratuito de opções da B3; não há book
intradiário público.
"""

from __future__ import annotations

import io
import logging
import re
import time
import urllib.request
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app import config, db

logger = logging.getLogger(__name__)

URL = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_A{ano}.ZIP"
PASTA = Path(config.RAIZ) / "data" / "b3"
VALIDADE_S = 20 * 3600
TIPOS = {"78": "call", "82": "put"}


def _numero(campo: str, casas: int = 2) -> float | None:
    try:
        return int(campo) / (10**casas)
    except ValueError:
        return None


def _baixar_zip(url: str, destino: Path) -> None:
    requisicao = urllib.request.Request(
        url,
        headers={"User-Agent": "FATORIUM/1.0 (+github.com/flaviorxa/fatorium)"},
    )
    with urllib.request.urlopen(requisicao, timeout=300) as resposta, open(destino, "wb") as saida:
        while bloco := resposta.read(1 << 20):
            saida.write(bloco)


def arquivo(ano: int | None = None) -> Path:
    """Baixa o ZIP do ano se a cópia local estiver velha e devolve o caminho.

    Não extrai o TXT: a leitura é feita direto do ZIP (economiza ~800 MB de
    disco por ano e o arquivo é descartável).
    """

    ano = ano or date.today().year
    PASTA.mkdir(parents=True, exist_ok=True)
    zip_path = PASTA / f"COTAHIST_A{ano}.ZIP"
    velho = not zip_path.exists() or time.time() - zip_path.stat().st_mtime > VALIDADE_S
    if velho:
        destino = zip_path.with_suffix(".tmp")
        # A B3 já devolveu página de manutenção com HTTP 200 no lugar do ZIP;
        # confere antes de substituir o cache bom que estava em disco.
        for tentativa in range(2):
            _baixar_zip(URL.format(ano=ano), destino)
            if zipfile.is_zipfile(destino):
                destino.replace(zip_path)
                break
            destino.unlink(missing_ok=True)
            if tentativa == 0:
                time.sleep(2)
        else:
            raise ValueError("COTAHIST: resposta da B3 não é um ZIP válido")
    return zip_path


def ler(zip_path: Path) -> tuple[str, list[dict[str, Any]]]:
    """Lê o COTAHIST de dentro do ZIP e devolve (data, opções do dia)."""

    data_ref = ""
    linhas: list[dict[str, Any]] = []
    with zipfile.ZipFile(zip_path) as pacote:
        nome = next(n for n in pacote.namelist() if n.upper().endswith(".TXT"))
        arquivo_txt = io.TextIOWrapper(pacote.open(nome), encoding="latin-1")
        cabecalho = arquivo_txt.readline()
        achado = re.search(r"BOVESPA\s+(\d{8})", cabecalho)
        if cabecalho[:2] != "00" or achado is None:
            raise ValueError("COTAHIST sem cabeçalho reconhecível")
        data_ref = achado.group(1)
        for linha in arquivo_txt:
            if linha[:2] != "01":
                continue
            if linha[2:10] != data_ref:
                continue
            tipo = TIPOS.get(linha[10:12])
            if tipo is None:
                continue
            strike = _numero(linha[188:201])
            ultimo = _numero(linha[108:121])
            if not strike or strike <= 0:
                continue
            ticker = linha[12:24].strip()
            if not ticker:
                continue
            linhas.append(
                {
                    "ticker": ticker,
                    "raiz": ticker[:4],
                    "tipo": tipo,
                    "strike": strike,
                    "vencimento": linha[202:210],
                    "ultimo": ultimo or 0.0,
                    "bid": _numero(linha[121:134]) or 0.0,
                    "ask": _numero(linha[134:147]) or 0.0,
                    "volume": _numero(linha[170:188]) or 0.0,
                    "quantidade": int(linha[152:170] or 0),
                }
            )
    return data_ref, linhas


def gravar(data_ref: str, linhas: list[dict[str, Any]]) -> int:
    if not linhas:
        return 0
    data_iso = f"{data_ref[:4]}-{data_ref[4:6]}-{data_ref[6:]}"
    with db.conectar() as conn:
        conn.execute("DELETE FROM opcoes WHERE data = ?", (data_iso,))
        conn.executemany(
            """
            INSERT INTO opcoes
                (data, ticker, raiz, tipo, strike, vencimento, ultimo, bid, ask, volume, quantidade)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    data_iso,
                    linha["ticker"],
                    linha["raiz"],
                    linha["tipo"],
                    linha["strike"],
                    linha["vencimento"],
                    linha["ultimo"],
                    linha["bid"],
                    linha["ask"],
                    linha["volume"],
                    linha["quantidade"],
                )
                for linha in linhas
            ],
        )
    return len(linhas)


def coletar() -> dict[str, Any]:
    """Baixa, lê e grava as opções do último pregão. Nunca levanta."""

    iniciado = datetime.now().isoformat(timespec="seconds")
    try:
        data_ref, linhas = ler(arquivo())
        gravados = gravar(data_ref, linhas)
        return {"iniciado_em": iniciado, "data": data_ref, "gravados": gravados, "erros": []}
    except Exception as exc:  # noqa: BLE001 - a coleta não derruba o site
        logger.warning("opções: %s: %s", type(exc).__name__, exc)
        try:
            db.registrar_falha("b3", None, "opcoes", f"{type(exc).__name__}: {exc}")
        except Exception:  # pragma: no cover - banco fora não pode derrubar
            pass
        return {"iniciado_em": iniciado, "data": None, "gravados": 0, "erros": [str(exc)]}
