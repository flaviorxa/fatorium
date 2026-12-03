"""Geração, consulta e marcação de alertas.

Um alerta nasce de quatro situações: um ativo entrou numa lista, saiu de uma
lista, a última coleta de uma fonte falhou ou a cotação de um ativo está velha.
A chave ``(tipo, ticker, estrategia, data_ref)`` é única, então repetir a mesma
verificação não duplica registros.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app import db
from app.motor import opcoes as opcoes_motor, rankings
from app.web import formato

DIAS_UTEIS_LIMITE = 5
IV_MIN_SERIES = 3  # mediana de 1 ou 2 séries não representa a cadeia
IV_MIN = 0.05  # 5% a.a.: abaixo disso a IV é erro de arredondamento de prêmio
IV_MAX = 1.5  # 150% a.a.: acima disso é série ilíquida/muito OTM, não sinal
TIPOS = {
    "entrou": "Entrou na lista",
    "saiu": "Saiu da lista",
    "falha_coleta": "Falha de coleta",
    "desatualizado": "Cotação desatualizada",
    "vencimento_opcao": "Vencimento de opção",
    "iv_cara": "IV acima da realizada",
    "iv_barata": "IV abaixo da realizada",
}


def _agora() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _data_iso(valor: Any, padrao: date | None = None) -> str:
    if valor is not None:
        convertido = formato.em_brasilia(valor)
        if isinstance(convertido, datetime):
            return convertido.date().isoformat()
        texto = str(convertido).strip()[:10]
        try:
            return date.fromisoformat(texto).isoformat()
        except ValueError:
            pass
    return (padrao or date.today()).isoformat()


def criar(
    tipo: str,
    *,
    ticker: str | None = None,
    estrategia: str | None = None,
    titulo: str,
    motivo: str,
    data_ref: Any,
    criado_em: str | None = None,
) -> bool:
    """Insere um alerta; devolve ``True`` se ele ainda não existia."""

    with db.conectar() as conn:
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO alertas (
                criado_em, tipo, ticker, estrategia, titulo, motivo, data_ref, lido
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                criado_em or _agora(),
                tipo,
                ticker,
                estrategia,
                titulo,
                motivo,
                _data_iso(data_ref),
            ),
        )
        return cursor.rowcount > 0


def _posicoes(conn: Any, ranking_id: int) -> dict[str, int]:
    linhas = conn.execute(
        """
        SELECT ticker, posicao
          FROM ranking_itens
         WHERE ranking_id = ? AND fora_da_lista = 0 AND posicao IS NOT NULL
        """,
        (ranking_id,),
    ).fetchall()
    return {linha["ticker"]: int(linha["posicao"]) for linha in linhas}


def gerar_alertas_rankings() -> dict[str, int]:
    """Compara cada ranking com o anterior e grava entradas e saídas."""

    inseridos = {"entrou": 0, "saiu": 0}
    with db.conectar() as conn:
        for estrategia in rankings.ORDEM:
            linhas = conn.execute(
                """
                SELECT id, gerado_em
                  FROM rankings
                 WHERE estrategia = ?
                 ORDER BY id DESC
                 LIMIT 2
                """,
                (estrategia,),
            ).fetchall()
            if len(linhas) < 2:
                continue

            atual = _posicoes(conn, int(linhas[0]["id"]))
            anterior = _posicoes(conn, int(linhas[1]["id"]))
            data_ref = _data_iso(linhas[0]["gerado_em"])
            referencia = date.fromisoformat(data_ref)
            nome = estrategia.replace("_", " ").title()

            for ticker in sorted(set(atual) - set(anterior)):
                criado = criar(
                    "entrou",
                    ticker=ticker,
                    estrategia=estrategia,
                    titulo=f"Entrou em {nome}",
                    motivo=(
                        f"estava fora do ranking anterior e entrou na lista de "
                        f"{nome}; referência: {formato.data_br(referencia)}"
                    ),
                    data_ref=data_ref,
                )
                inseridos["entrou"] += int(criado)

            for ticker in sorted(set(anterior) - set(atual)):
                criado = criar(
                    "saiu",
                    ticker=ticker,
                    estrategia=estrategia,
                    titulo=f"Saiu de {nome}",
                    motivo=(
                        f"estava na lista anterior e saiu de {nome}; "
                        f"referência: {formato.data_br(referencia)}"
                    ),
                    data_ref=data_ref,
                )
                inseridos["saiu"] += int(criado)
    return inseridos


def _ultima_coleta_bem_sucedida(conn: Any, fonte: str) -> str | None:
    instantes: list[str] = []
    for tabela in ("cotacoes", "fundamentos", "proventos"):
        valor = conn.execute(
            f"SELECT MAX(coletado_em) FROM {tabela} WHERE fonte = ?", (fonte,)
        ).fetchone()[0]
        if valor:
            instantes.append(str(valor))
    return max(instantes) if instantes else None


def gerar_alertas_falhas() -> int:
    """Grava alerta quando a última coleta de uma fonte terminou em falha."""

    inseridos = 0
    with db.conectar() as conn:
        fontes = [
            linha["fonte"]
            for linha in conn.execute(
                "SELECT DISTINCT fonte FROM falhas WHERE fonte IS NOT NULL ORDER BY fonte"
            ).fetchall()
        ]
        for fonte in fontes:
            ultima = conn.execute(
                """
                SELECT quando, ticker, etapa, erro
                  FROM falhas
                 WHERE fonte = ?
                 ORDER BY id DESC
                 LIMIT 1
                """,
                (fonte,),
            ).fetchone()
            if ultima is None or not ultima["quando"]:
                continue
            bem_sucedida = _ultima_coleta_bem_sucedida(conn, fonte)
            if bem_sucedida and str(ultima["quando"]) <= bem_sucedida:
                continue

            data_ref = _data_iso(ultima["quando"])
            detalhe = str(ultima["erro"] or "erro não informado")
            if ultima["etapa"]:
                detalhe = f"{ultima['etapa']}: {detalhe}"
            criado = criar(
                "falha_coleta",
                titulo=f"Falha na coleta de {fonte}",
                motivo=(
                    f"a última coleta da fonte {fonte} falhou em "
                    f"{formato.data_br(data_ref)}: {detalhe}"
                ),
                data_ref=data_ref,
            )
            inseridos += int(criado)
    return inseridos


def _dias_uteis(inicio: date, fim: date) -> int:
    total = 0
    atual = inicio
    while atual < fim:
        atual += timedelta(days=1)
        if atual.weekday() < 5:
            total += 1
    return total


def gerar_alertas_desatualizados(hoje: date | None = None) -> int:
    """Alerta para cada ativo cuja cotação mais recente tem mais de 5 dias úteis."""

    referencia = hoje or date.today()
    inseridos = 0
    cache: dict[str, int] = {}
    with db.conectar() as conn:
        linhas = conn.execute(
            "SELECT ticker, MAX(data) AS ultima FROM cotacoes GROUP BY ticker"
        ).fetchall()

    for linha in linhas:
        ticker = str(linha["ticker"])
        ultima_texto = _data_iso(linha["ultima"])
        ultima = date.fromisoformat(ultima_texto)
        if ultima_texto not in cache:
            cache[ultima_texto] = _dias_uteis(ultima, referencia)
        dias = cache[ultima_texto]
        if dias <= DIAS_UTEIS_LIMITE:
            continue
        criado = criar(
            "desatualizado",
            ticker=ticker,
            titulo=f"Cotação desatualizada: {ticker}",
            motivo=(
                f"última cotação em {formato.data_br(ultima)}, há {dias} dias "
                f"úteis; critério: mais de {DIAS_UTEIS_LIMITE} dias úteis sem barra "
                f"nova (referência: {formato.data_br(referencia)})"
            ),
            data_ref=ultima_texto,
        )
        inseridos += int(criado)
    return inseridos


def _numero_finito(valor: Any) -> float | None:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    numero = float(valor)
    return numero if math.isfinite(numero) else None


def _data_vencimento(valor: Any) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or "").strip()
    if len(texto) == 8 and texto.isdigit():
        texto = f"{texto[:4]}-{texto[4:6]}-{texto[6:]}"
    elif len(texto) >= 10:
        texto = texto[:10]
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


def _series_vencendo(
    cadeia: list[dict[str, Any]],
    referencia: date,
    max_dias_uteis: int = 5,
    moneyness_max: float = 15.0,
    volume_min: float = opcoes_motor.VOLUME_MIN,
) -> list[dict[str, Any]]:
    """Filtra séries líquidas próximas do dinheiro e a até ``max_dias_uteis`` do vencimento."""

    candidatas: list[tuple[date, float, dict[str, Any]]] = []
    for item in cadeia:
        venc_data = _data_vencimento(item.get("vencimento"))
        volume = _numero_finito(item.get("volume"))
        moneyness = _numero_finito(item.get("moneyness"))
        if venc_data is None or volume is None or moneyness is None:
            continue
        if volume < volume_min or abs(moneyness) > moneyness_max:
            continue
        dias_uteis = _dias_uteis(referencia, venc_data)
        if not 0 < dias_uteis <= max_dias_uteis:
            continue
        strike = _numero_finito(item.get("strike"))
        candidatas.append((venc_data, 0.0 if strike is None else strike, item))

    candidatas.sort(key=lambda par: (par[0], par[1]))
    return [par[2] for par in candidatas]


def _iv_confiavel(iv_mediana: float | None, n_series_iv: int) -> bool:
    """Confirma se a IV mediana tem amostra mínima e faixa plausível para alertar."""

    iv = _numero_finito(iv_mediana)
    if iv is None:
        return False
    return IV_MIN <= iv <= IV_MAX and n_series_iv >= IV_MIN_SERIES


def _leitura_iv(
    iv_mediana: float | None,
    realizada: float | None,
    limiar_pp: float = 5.0,
) -> str | None:
    """Classifica IV mediana (decimal) frente à volatilidade realizada (%)."""

    iv = _numero_finito(iv_mediana)
    rv = _numero_finito(realizada)
    if iv is None or rv is None:
        return None
    gap = iv * 100.0 - rv
    if gap >= limiar_pp:
        return "iv_cara"
    if gap <= -limiar_pp:
        return "iv_barata"
    return None


def gerar_alertas_opcoes(hoje: date | None = None) -> dict[str, int]:
    """Gera alertas de vencimento próximo e distorção de IV para ativos acompanhados."""

    inseridos = {"vencimento_opcao": 0, "iv_cara": 0, "iv_barata": 0}
    dados_ativos: list[tuple[str, float, list[float], list[dict[str, Any]]]] = []

    with db.conectar() as conn:
        linha_data = conn.execute("SELECT MAX(data) AS data FROM opcoes").fetchone()
        data_bruta = linha_data["data"] if linha_data is not None else None
        if not data_bruta:
            return inseridos

        data_sql = str(data_bruta)
        data_ref = _data_iso(data_sql)
        referencia = hoje or date.fromisoformat(data_ref)

        tickers = [
            str(linha["ticker"])
            for linha in conn.execute(
                """
                SELECT a.ticker
                  FROM ativos a
                 WHERE a.ativo = 1
                   AND a.classe = 'acao_b3'
                   AND EXISTS (
                       SELECT 1
                         FROM opcoes o
                        WHERE o.raiz = substr(a.ticker, 1, 4)
                          AND o.data = ?
                   )
                 ORDER BY a.ticker
                """,
                (data_sql,),
            ).fetchall()
        ]

        for ticker in tickers:
            fechamentos_desc = [
                float(linha["fechamento"])
                for linha in conn.execute(
                    """
                    SELECT fechamento
                      FROM cotacoes
                     WHERE ticker = ?
                       AND fechamento IS NOT NULL
                       AND fechamento > 0
                     ORDER BY data DESC
                     LIMIT 22
                    """,
                    (ticker,),
                ).fetchall()
            ]
            if not fechamentos_desc:
                continue

            linhas = [
                dict(linha)
                for linha in conn.execute(
                    "SELECT * FROM opcoes WHERE raiz = substr(?, 1, 4) AND data = ?",
                    (ticker, data_sql),
                ).fetchall()
            ]
            dados_ativos.append((ticker, fechamentos_desc[0], fechamentos_desc, linhas))

    for ticker, preco, fechamentos_desc, linhas in dados_ativos:
        avaliacao = opcoes_motor.avaliar(preco, linhas, referencia)
        realizada = opcoes_motor.volatilidade_realizada(list(reversed(fechamentos_desc)))

        series = _series_vencendo(avaliacao["cadeia"], referencia)
        if series:
            venc_proximo = _data_vencimento(series[0].get("vencimento"))
            maior_vol = max(float(s.get("volume") or 0.0) for s in series)
            criado = criar(
                "vencimento_opcao",
                ticker=ticker,
                titulo=f"Opções de {ticker} vencendo",
                motivo=(
                    f"{len(series)} série(s) com volume >= R$ 300 mil e moneyness "
                    f"dentro de ±15%; próximo vencimento em {formato.data_br(venc_proximo)} "
                    f"e maior volume de {formato.moeda(maior_vol, casas=0)}"
                ),
                data_ref=data_ref,
            )
            inseridos["vencimento_opcao"] += int(criado)

        n_series_iv = len([c for c in avaliacao["cadeia"] if c.get("iv")])
        leitura = (
            _leitura_iv(avaliacao["iv_mediana"], realizada)
            if _iv_confiavel(avaliacao["iv_mediana"], n_series_iv)
            else None
        )
        if leitura is not None:
            iv_pct = float(avaliacao["iv_mediana"]) * 100.0
            rv_pct = float(realizada)
            gap = iv_pct - rv_pct
            sinal = "+" if gap > 0 else ""
            titulo = f"IV cara em {ticker}" if leitura == "iv_cara" else f"IV barata em {ticker}"
            criado = criar(
                leitura,
                ticker=ticker,
                titulo=titulo,
                motivo=(
                    f"IV mediana em {formato.percentual(iv_pct, casas=1)} contra "
                    f"volatilidade realizada de {formato.percentual(rv_pct, casas=1)} "
                    f"(diferença de {sinal}{formato.numero(gap, casas=1)} p.p.)"
                ),
                data_ref=data_ref,
            )
            inseridos[leitura] += int(criado)

    return inseridos


def listar(lidos: int | None = None, limite: int | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM alertas"
    parametros: list[Any] = []
    if lidos is not None:
        sql += " WHERE lido = ?"
        parametros.append(int(bool(lidos)))
    sql += " ORDER BY id DESC"
    if limite is not None:
        sql += " LIMIT ?"
        parametros.append(int(limite))
    with db.conectar() as conn:
        linhas = conn.execute(sql, parametros).fetchall()
    return [{chave: linha[chave] for chave in linha.keys()} for linha in linhas]


def marcar_lido(id: int) -> bool:
    with db.conectar() as conn:
        cursor = conn.execute("UPDATE alertas SET lido = 1 WHERE id = ?", (id,))
        return cursor.rowcount > 0


def contar_nao_lidos() -> int:
    with db.conectar() as conn:
        return int(
            conn.execute("SELECT COUNT(*) FROM alertas WHERE lido = 0").fetchone()[0]
        )
