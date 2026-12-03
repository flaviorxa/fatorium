"""Posições de opções: cadastro, fechamento, avaliação e consolidação."""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

from app import db
from app.motor import opcoes as opcoes_motor

LADOS = frozenset({"vendida", "comprada"})
TIPOS = frozenset({"call", "put"})
VOL_PADRAO = 0.30
CONTRATO_ACOES = 100


def _parse_data(valor: date | str) -> date:
    """Converte ``date``, ``datetime`` ou string ISO (``YYYY-MM-DD`` ou ``YYYYMMDD``)."""

    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or "").strip()
    if len(texto) == 8 and texto.isdigit():
        texto = f"{texto[:4]}-{texto[4:6]}-{texto[6:]}"
    if len(texto) != 10:
        raise ValueError(f"Data inválida (esperado YYYY-MM-DD): {valor!r}")
    return date.fromisoformat(texto)


def _numero_finito(
    valor: Any,
    nome: str,
    *,
    estritamente_positivo: bool = False,
    permitir_zero: bool = False,
) -> float:
    """Valida e converte valor numérico finito segundo o limite pedido."""

    if valor is None or isinstance(valor, bool):
        raise ValueError(f"{nome} inválido.")
    try:
        numero = float(valor)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{nome} inválido.") from exc
    if not math.isfinite(numero):
        raise ValueError(f"{nome} inválido.")
    if estritamente_positivo and numero <= 0:
        raise ValueError(f"{nome} deve ser maior que zero.")
    if permitir_zero and numero < 0:
        raise ValueError(f"{nome} não pode ser negativo.")
    return numero


def _calcular_pl(
    lado: str, premio_medio: float, premio_saida: float, quantidade: int
) -> tuple[float, float | None]:
    """Calcula P&L em R$ e percentual para uma posição de opção."""

    sinal = 1 if lado == "vendida" else -1
    pl_rs = sinal * (premio_medio - premio_saida) * CONTRATO_ACOES * quantidade
    base = premio_medio * CONTRATO_ACOES * quantidade
    pl_pct = (pl_rs / base) * 100 if base > 0 else None
    return pl_rs, pl_pct


def criar(
    ticker: str,
    serie: str,
    tipo: str,
    lado: str,
    strike: float,
    vencimento: date | str,
    quantidade: int,
    premio_medio: float,
    aberta_em: date | str | None = None,
) -> int:
    """Valida e registra uma nova posição em ``posicoes_opcoes``."""

    ticker_norm = str(ticker or "").strip().upper()
    if not ticker_norm:
        raise ValueError("ticker é obrigatório.")
    serie_norm = str(serie or "").strip().upper()
    if not serie_norm:
        raise ValueError("serie é obrigatória.")
    tipo_norm = str(tipo or "").strip().lower()
    if tipo_norm not in TIPOS:
        raise ValueError("tipo deve ser 'call' ou 'put'.")
    lado_norm = str(lado or "").strip().lower()
    if lado_norm not in LADOS:
        raise ValueError("lado deve ser 'vendida' ou 'comprada'.")

    strike_val = _numero_finito(strike, "strike", estritamente_positivo=True)
    venc_iso = _parse_data(vencimento).isoformat()

    if isinstance(quantidade, bool) or isinstance(quantidade, float) and not quantidade.is_integer():
        raise ValueError("quantidade deve ser um inteiro positivo.")
    try:
        qtd = int(quantidade)
    except (TypeError, ValueError) as exc:
        raise ValueError("quantidade deve ser um inteiro positivo.") from exc
    if qtd <= 0:
        raise ValueError("quantidade deve ser maior que zero.")

    premio_val = _numero_finito(premio_medio, "premio_medio", estritamente_positivo=True)
    aberta_iso = (
        date.today().isoformat()
        if aberta_em is None
        else _parse_data(aberta_em).isoformat()
    )

    with db.conectar() as conn:
        cursor = conn.execute(
            """
            INSERT INTO posicoes_opcoes (
                ticker, serie, tipo, lado, strike, vencimento,
                quantidade, premio_medio, aberta_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ticker_norm,
                serie_norm,
                tipo_norm,
                lado_norm,
                strike_val,
                venc_iso,
                qtd,
                premio_val,
                aberta_iso,
            ),
        )
        assert cursor.lastrowid is not None
        return int(cursor.lastrowid)


def listar(abertas: bool | None = None) -> list[dict[str, Any]]:
    """Lista posições ordenadas da mais recente para a mais antiga."""

    where = ""
    if abertas is True:
        where = "WHERE fechada_em IS NULL"
    elif abertas is False:
        where = "WHERE fechada_em IS NOT NULL"
    linhas = db.consultar(
        f"SELECT * FROM posicoes_opcoes {where} ORDER BY aberta_em DESC, id DESC"
    )
    return [dict(linha) for linha in linhas]


def fechar(
    id: int,
    premio_fechamento: float,
    quando: date | str | None = None,
) -> bool:
    """Fecha uma posição aberta; devolve ``False`` se não encontrada ou já fechada."""

    premio_val = _numero_finito(
        premio_fechamento, "premio_fechamento", permitir_zero=True
    )
    quando_iso = (
        date.today().isoformat() if quando is None else _parse_data(quando).isoformat()
    )
    with db.conectar() as conn:
        cursor = conn.execute(
            """
            UPDATE posicoes_opcoes
               SET fechada_em = ?, premio_fechamento = ?
             WHERE id = ? AND fechada_em IS NULL
            """,
            (quando_iso, premio_val, id),
        )
        return cursor.rowcount > 0


def avaliar_posicao(
    posicao: dict[str, Any],
    serie_atual: dict[str, Any] | None,
    preco_ativo: float | None,
    hoje: date | str,
    taxa: float = 0.15,
) -> dict[str, Any]:
    """Avalia uma posição aberta com marcação a mercado e gregas (função pura)."""

    hoje_data = _parse_data(hoje)
    venc_data = _parse_data(posicao["vencimento"])
    dias_para_vencer = (venc_data - hoje_data).days
    vencida = hoje_data > venc_data

    lado = str(posicao["lado"]).strip().lower()
    tipo = str(posicao["tipo"]).strip().lower()
    qtd = int(posicao["quantidade"])
    premio_medio = float(posicao["premio_medio"])
    strike = float(posicao["strike"])

    premio_atual: float | None = None
    if isinstance(serie_atual, dict) and serie_atual.get("premio") is not None:
        bruto = serie_atual.get("premio")
        if not isinstance(bruto, bool):
            try:
                val = float(bruto)
            except (TypeError, ValueError):
                val = -1.0
            if math.isfinite(val) and val >= 0:
                premio_atual = val

    if premio_atual is not None:
        pl_rs, pl_pct = _calcular_pl(lado, premio_medio, premio_atual, qtd)
    else:
        pl_rs, pl_pct = None, None

    delta: float | None = None
    theta_dia: float | None = None
    if preco_ativo is not None and not isinstance(preco_ativo, bool):
        try:
            preco_val = float(preco_ativo)
        except (TypeError, ValueError):
            preco_val = 0.0
        if math.isfinite(preco_val) and preco_val > 0:
            iv_bruta = serie_atual.get("iv") if isinstance(serie_atual, dict) else None
            vol = VOL_PADRAO
            if iv_bruta is not None and not isinstance(iv_bruta, bool):
                try:
                    iv_val = float(iv_bruta)
                except (TypeError, ValueError):
                    iv_val = 0.0
                if math.isfinite(iv_val) and iv_val > 0:
                    vol = iv_val
            anos = max(dias_para_vencer, 0) / 365.0
            gregas = opcoes_motor.bs_greeks(
                preco_val, strike, anos, taxa, vol, tipo == "call"
            )
            sinal = -1 if lado == "vendida" else 1
            delta = (gregas["delta"] * sinal * qtd) or 0.0
            theta_dia = (gregas["theta"] * sinal * qtd) or 0.0

    return {
        **posicao,
        "premio_atual": premio_atual,
        "pl_rs": pl_rs,
        "pl_pct": pl_pct,
        "dias_para_vencer": dias_para_vencer,
        "delta": delta,
        "theta_dia": theta_dia,
        "vencida": vencida,
    }


def avaliar_fechada(posicao: dict[str, Any]) -> dict[str, Any]:
    """Calcula P&L realizado de uma posição já encerrada (função pura)."""

    if posicao.get("premio_fechamento") is not None:
        pl_rs, pl_pct = _calcular_pl(
            str(posicao["lado"]).strip().lower(),
            float(posicao["premio_medio"]),
            float(posicao["premio_fechamento"]),
            int(posicao["quantidade"]),
        )
    else:
        pl_rs, pl_pct = None, None
    return {**posicao, "pl_rs": pl_rs, "pl_pct": pl_pct}


def consolidar(avaliadas: list[dict[str, Any]]) -> dict[str, Any]:
    """Consolida métricas totais das posições abertas avaliadas (função pura)."""

    premio_recebido = float(
        sum(
            (1 if str(p["lado"]).strip().lower() == "vendida" else -1)
            * float(p["premio_medio"])
            * CONTRATO_ACOES
            * int(p["quantidade"])
            for p in avaliadas
        )
    )
    pls = [float(p["pl_rs"]) for p in avaliadas if p.get("pl_rs") is not None]
    deltas = [float(p["delta"]) for p in avaliadas if p.get("delta") is not None]
    thetas = [
        float(p["theta_dia"]) for p in avaliadas if p.get("theta_dia") is not None
    ]
    vencs = [
        _parse_data(p["vencimento"]).isoformat()
        for p in avaliadas
        if not p.get("vencida") and p.get("vencimento")
    ]

    return {
        "posicoes_abertas": len(avaliadas),
        "premio_recebido": premio_recebido,
        "pl_total": sum(pls) if pls else None,
        "delta_total": sum(deltas) if deltas else None,
        "theta_dia_total": sum(thetas) if thetas else None,
        "proximo_vencimento": min(vencs) if vencs else None,
    }
