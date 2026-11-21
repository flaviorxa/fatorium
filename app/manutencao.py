"""Manutenção: apaga dado velho do banco e arquivo que não é mais usado.

O que sobra é o que o site lê: histórico de preço, proventos, fundamentos dos
últimos dois anos, rankings recentes e a cadeia de opções dos últimos meses.
O resto (resumo de coleta antigo, falha velha, arquivo anual da B3, backup
antigo) só ocupa disco.
"""

from __future__ import annotations

import shutil
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app import config, db

PASTA_B3 = Path(config.RAIZ) / "data" / "b3"
PASTA_BACKUPS = Path(config.RAIZ) / "data" / "backups"
PASTA_PLANILHAS = Path(config.RAIZ) / "data" / "planilhas"
PASTA_CVM = Path(config.RAIZ) / "data" / "cvm"

LIMITES = {
    "opcoes_dias": 90,
    "cotacoes_anos": 5,
    "fundamentos_anos": 2,
    "falhas_dias": 90,
    "coletas_dias": 180,
    "alertas_dias": 90,
    "backups_manter": 10,
    "planilhas_dias": 180,
    "cvm_dias": 120,
}


def _corte(dias: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=dias)).strftime("%Y-%m-%d")


def _tamanho(caminho: Path) -> int:
    if caminho.is_file():
        return caminho.stat().st_size
    return sum(p.stat().st_size for p in caminho.rglob("*") if p.is_file())


def estado() -> dict[str, Any]:
    """Tamanhos atuais, para a tela de Fontes."""

    banco = Path(config.DB_PATH)
    return {
        "banco_mb": round(_tamanho(banco) / 1e6, 1),
        "b3_mb": round(_tamanho(PASTA_B3) / 1e6, 1),
        "cvm_mb": round(_tamanho(PASTA_CVM) / 1e6, 1),
        "backups_mb": round(_tamanho(PASTA_BACKUPS) / 1e6, 1),
        "livre_gb": round(shutil.disk_usage(Path(config.RAIZ)).free / 1e9, 1),
    }


def _apagar_antigos(conn: sqlite3.Connection, tabela: str, coluna: str, corte: str) -> int:
    cursor = conn.execute(f"DELETE FROM {tabela} WHERE {coluna} < ?", (corte,))
    return cursor.rowcount or 0


def limpar() -> dict[str, Any]:
    """Executa a limpeza inteira e devolve o que foi apagado."""

    antes = estado()
    resultado: dict[str, Any] = {}

    with db.conectar() as conn:
        resultado["opcoes"] = _apagar_antigos(
            conn, "opcoes", "data", _corte(LIMITES["opcoes_dias"])
        )
        corte_anos = (date.today() - timedelta(days=365 * LIMITES["cotacoes_anos"])).isoformat()
        resultado["cotacoes"] = _apagar_antigos(conn, "cotacoes", "data", corte_anos)
        corte_fund = (
            date.today() - timedelta(days=365 * LIMITES["fundamentos_anos"])
        ).isoformat()
        resultado["fundamentos"] = _apagar_antigos(conn, "fundamentos", "data_ref", corte_fund)
        resultado["falhas"] = _apagar_antigos(conn, "falhas", "quando", _corte(LIMITES["falhas_dias"]))
        resultado["coletas"] = _apagar_antigos(conn, "coletas", "iniciado_em", _corte(LIMITES["coletas_dias"]))
        resultado["alertas"] = _apagar_antigos(
            conn, "alertas", "criado_em", _corte(LIMITES["alertas_dias"])
        )

    resultado["rankings"] = db.podar_rankings(30)

    apagados = 0
    ano_atual = date.today().year

    for zip_path in PASTA_B3.glob("COTAHIST_*.ZIP"):
        try:
            ano = int(zip_path.stem.split("_A")[-1])
        except ValueError:
            continue
        if ano < ano_atual:
            zip_path.unlink(missing_ok=True)
            apagados += 1
    for extra in PASTA_B3.glob("*.TXT"):  # versões antigas extraíam o TXT
        extra.unlink(missing_ok=True)
        apagados += 1
    resultado["arquivos_b3"] = apagados

    backups = sorted(
        (p for p in PASTA_BACKUPS.glob("invest*") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    antigos = backups[LIMITES["backups_manter"] :]
    for arquivo in antigos:
        arquivo.unlink(missing_ok=True)
    resultado["backups"] = len(antigos)

    planilhas = 0
    for arquivo in PASTA_PLANILHAS.glob("*"):
        if arquivo.is_file() and arquivo.stat().st_mtime < (
            datetime.now() - timedelta(days=LIMITES["planilhas_dias"])
        ).timestamp():
            arquivo.unlink(missing_ok=True)
            planilhas += 1
    resultado["planilhas"] = planilhas

    cvm = 0
    for arquivo in PASTA_CVM.glob("*"):
        if arquivo.is_file() and arquivo.stat().st_mtime < (
            datetime.now() - timedelta(days=LIMITES["cvm_dias"])
        ).timestamp():
            arquivo.unlink(missing_ok=True)
            cvm += 1
    resultado["cvm"] = cvm

    # O cache HTTP do pacote Fundamentus é recriado na próxima coleta.
    cache = Path(config.RAIZ) / "http_cache.sqlite"
    resultado["cache_http"] = 0
    if cache.exists():
        cache.unlink(missing_ok=True)
        resultado["cache_http"] = 1

    if resultado.get("cotacoes") or resultado.get("fundamentos") or resultado.get("opcoes"):
        try:
            with db.conectar() as conn:
                conn.execute("VACUUM")
        except sqlite3.Error:
            pass  # VACUUM é otimização; não pode derrubar a manutenção

    depois = estado()
    resultado["antes"] = antes
    resultado["depois"] = depois
    return resultado
