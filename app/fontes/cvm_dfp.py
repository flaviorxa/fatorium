"""Dados abertos de DFP da CVM (fluxo de caixa, ROE histórico e ações)."""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import time
import unicodedata
import urllib.request
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable

from app import config, db

logger = logging.getLogger(__name__)

URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/{tipo}/DADOS/{tipo_min}_cia_aberta_{ano}.zip"
PASTA = Path(config.RAIZ) / "data" / "cvm" / "dfp"
MAPA_CNPJ = Path(config.RAIZ) / "config" / "mapa_cnpj_acoes.json"
VALIDADE_S = 7 * 24 * 3600
MAX_DEFASAGEM_DIAS = 210
CAMPOS_DRE_LUCRO = ("3.11", "3.11.01", "3.09")
CAMPOS_BPP_PL = ("2.03", "2.07", "2.08")
CAMPOS_DRE_RECEITA = ("3.01",)
CAMPOS_DRE_EBIT = ("3.05",)
CAMPOS_BPA_CAIXA = ("1.01.01",)
CAMPOS_BPP_DIVIDA = ("2.01.04", "2.02.01")

_USER_AGENT = "FATORIUM/1.0 (+github.com/flaviorxa/fatorium)"


def _cnpj_digitos(valor: Any) -> str:
    """Extrai apenas os dígitos de um CNPJ."""

    return "".join(c for c in str(valor or "") if c.isdigit())


def _cnpj_formatado(digitos: str) -> str:
    """Formata um CNPJ de 14 dígitos no padrão ``00.000.000/0001-91``."""

    d = _cnpj_digitos(digitos)
    if len(d) != 14:
        return d
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:14]}"


def _numero(valor: Any) -> float | None:
    if valor is None:
        return None
    texto = str(valor).strip()
    if not texto:
        return None
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return None


def _inteiro(valor: Any) -> int:
    numero = _numero(valor)
    if numero is None:
        return 0
    return int(round(numero))


def _parse_data(valor: Any) -> date | None:
    texto = str(valor or "").strip()
    if not texto:
        return None
    try:
        return date.fromisoformat(texto[:10])
    except ValueError:
        return None


def _escala(valor: Any) -> float:
    return 1000.0 if str(valor or "").strip().upper() == "MIL" else 1.0


def ajustar_escala_acoes(nro_acoes: Any, referencia: Any) -> int | None:
    """Normaliza o número de ações da CVM (algumas companhias informam em milhares)."""

    valor = _numero(nro_acoes)
    if valor is None or not math.isfinite(valor):
        return None
    ref = _numero(referencia)
    if (
        ref is not None
        and math.isfinite(ref)
        and valor > 0
        and ref > 0
        and 800.0 <= (ref / valor) <= 1250.0
    ):
        return int(round(valor * 1000))
    return int(round(valor))


def _encontrar_membro(pacote: zipfile.ZipFile, nome: str) -> str | None:
    alvo = nome.lower()
    for membro in pacote.namelist():
        if Path(membro).name.lower() == alvo:
            return membro
    return None


def mapa_cnpj() -> dict[str, str]:
    """Lê ``MAPA_CNPJ`` e devolve ``{TICKER: cnpj_digitos}``."""

    if not MAPA_CNPJ.exists():
        return {}
    try:
        dados = json.loads(MAPA_CNPJ.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(dados, dict):
        return {}
    resultado: dict[str, str] = {}
    for ticker, cnpj in dados.items():
        t = str(ticker or "").strip().upper()
        d = _cnpj_digitos(cnpj)
        if t and d:
            resultado[t] = d
    return resultado


def arquivo(tipo: str, ano: int) -> Path:
    """Baixa o ZIP anual da CVM (DFP ou ITR) se ausente ou expirado."""

    tipo_up = tipo.strip().upper()
    tipo_min = tipo_up.lower()
    PASTA.mkdir(parents=True, exist_ok=True)
    zip_path = PASTA / f"{tipo_min}_cia_aberta_{ano}.zip"
    velho = (
        not zip_path.exists()
        or (time.time() - zip_path.stat().st_mtime) > VALIDADE_S
    )
    if velho:
        destino = zip_path.with_suffix(".tmp")
        req = urllib.request.Request(
            URL.format(tipo=tipo_up, tipo_min=tipo_min, ano=ano),
            headers={"User-Agent": _USER_AGENT},
        )
        try:
            with (
                urllib.request.urlopen(req, timeout=300) as resp,
                open(destino, "wb") as saida,
            ):
                while bloco := resp.read(1 << 20):
                    saida.write(bloco)
            destino.replace(zip_path)
        except Exception:
            destino.unlink(missing_ok=True)
            raise
    return zip_path


def ler_documentos(
    pacote: zipfile.ZipFile,
    tipo: str,
    ano: int,
    cnpjs_fmt: set[str],
) -> list[dict[str, Any]]:
    """Lê o CSV de cabeçalho de documentos do ZIP e filtra pelos CNPJs."""

    if not cnpjs_fmt:
        return []
    membro = _encontrar_membro(pacote, f"{tipo.strip().lower()}_cia_aberta_{ano}.csv")
    if membro is None:
        return []

    documentos: list[dict[str, Any]] = []
    with pacote.open(membro) as bruto:
        texto = io.TextIOWrapper(bruto, encoding="latin-1", newline="")
        leitor = csv.DictReader(texto, delimiter=";")
        for linha in leitor:
            cnpj_raw = str(linha.get("CNPJ_CIA") or "").strip()
            if cnpj_raw not in cnpjs_fmt:
                continue
            documentos.append(
                {
                    "cnpj": _cnpj_digitos(cnpj_raw),
                    "dt_refer": str(linha.get("DT_REFER") or "").strip()[:10],
                    "dt_receb": str(linha.get("DT_RECEB") or "").strip()[:10],
                    "versao": str(linha.get("VERSAO") or "").strip(),
                    "denom": str(linha.get("DENOM_CIA") or "").strip(),
                }
            )
    return documentos


def _ler_contas(
    pacote: zipfile.ZipFile,
    membro: str,
    cnpjs_fmt: set[str],
    codigos: Iterable[str] | None = None,
) -> dict[tuple[str, ...], dict[str, Any]]:
    """Lê um CSV contábil ou composição de capital direto do ZIP sem extrair."""

    if not cnpjs_fmt:
        return {}
    alvo = _encontrar_membro(pacote, membro)
    if alvo is None:
        return {}

    codigos_set = set(codigos) if codigos is not None else None
    resultado: dict[tuple[str, ...], dict[str, Any]] = {}
    versoes: dict[tuple[str, ...], int] = {}

    with pacote.open(alvo) as bruto:
        texto = io.TextIOWrapper(bruto, encoding="latin-1", newline="")
        cabecalho_linha = texto.readline()
        if not cabecalho_linha:
            return {}
        colunas = next(csv.reader([cabecalho_linha], delimiter=";"))
        colunas = [c.lstrip("\ufeff").strip() for c in colunas]
        idx = {col: pos for pos, col in enumerate(colunas)}

        col_cnpj = idx.get("CNPJ_CIA")
        col_refer = idx.get("DT_REFER")
        if col_cnpj is None or col_refer is None:
            return {}

        col_versao = idx.get("VERSAO")
        col_conta = idx.get("CD_CONTA")
        eh_composicao = col_conta is None
        col_desc = idx.get("DS_CONTA")
        col_ordem = idx.get("ORDEM_EXERC")
        col_ini = idx.get("DT_INI_EXERC")
        col_fim = idx.get("DT_FIM_EXERC")
        col_escala = idx.get("ESCALA_MOEDA")
        col_valor = idx.get("VL_CONTA")
        col_total = idx.get("QT_ACAO_TOTAL_CAP_INTEGR")
        col_tesouro = idx.get("QT_ACAO_TOTAL_TESOURO")

        def _campo(linha: list[str], pos: int | None) -> str:
            if pos is None or pos >= len(linha):
                return ""
            return linha[pos].strip()

        for linha_bruta in texto:
            if col_cnpj == 0:
                primeiro = linha_bruta.partition(";")[0].strip().strip('"')
                if primeiro not in cnpjs_fmt:
                    continue
            elif not any(c in linha_bruta for c in cnpjs_fmt):
                continue

            linha = next(csv.reader([linha_bruta], delimiter=";"))
            cnpj_fmt = _campo(linha, col_cnpj)
            if cnpj_fmt not in cnpjs_fmt:
                continue
            cnpj_dig = _cnpj_digitos(cnpj_fmt)
            dt_refer = _campo(linha, col_refer)[:10]
            versao = _inteiro(_campo(linha, col_versao))

            if eh_composicao:
                chave: tuple[str, ...] = (cnpj_dig, dt_refer)
                if versao < versoes.get(chave, -1):
                    continue
                versoes[chave] = versao
                resultado[chave] = {
                    "total": _inteiro(_campo(linha, col_total)),
                    "tesouro": _inteiro(_campo(linha, col_tesouro)),
                }
                continue

            cd_conta = _campo(linha, col_conta)
            if codigos_set is not None and cd_conta not in codigos_set:
                continue
            num = _numero(_campo(linha, col_valor))
            if num is None:
                continue

            ordem = _campo(linha, col_ordem).upper()
            chave = (cnpj_dig, dt_refer, ordem, cd_conta)
            versao_ant = versoes.get(chave, -1)
            if versao < versao_ant:
                continue

            dt_ini = _parse_data(_campo(linha, col_ini))
            dt_fim = _parse_data(_campo(linha, col_fim))
            dt_ref_d = _parse_data(dt_refer)
            ano = (
                dt_fim.year
                if dt_fim is not None
                else (dt_ref_d.year if dt_ref_d is not None else None)
            )
            dias = (
                (dt_fim - dt_ini).days
                if (dt_ini is not None and dt_fim is not None)
                else None
            )
            if versao == versao_ant and chave in resultado:
                prev_dias = resultado[chave].get("dias")
                if dias is not None and prev_dias is not None and dias < prev_dias:
                    continue

            versoes[chave] = versao
            resultado[chave] = {
                "valor": num * _escala(_campo(linha, col_escala)),
                "ano": ano,
                "dias": dias,
                "descricao": _campo(linha, col_desc),
            }

    return resultado


def _indexar_por_doc(
    dados: dict[tuple[str, ...], dict[str, Any]],
) -> dict[tuple[str, str], dict[str, dict[str, dict[str, Any]]]]:
    indice: dict[tuple[str, str], dict[str, dict[str, dict[str, Any]]]] = {}
    for (cnpj, dt_refer, ordem, cd_conta), info in dados.items():
        por_ordem = indice.setdefault((cnpj, dt_refer), {})
        por_conta = por_ordem.setdefault(ordem, {})
        por_conta[cd_conta] = info
    return indice


def _ordem_por_nomes(
    por_ordem: dict[str, dict[str, dict[str, Any]]],
    nomes: tuple[str, ...],
) -> str | None:
    for candidata in nomes:
        if candidata in por_ordem:
            return candidata
    return None


def _escolher_conta(
    contas: dict[str, dict[str, Any]],
    codigos: tuple[str, ...],
    ignorar_zero: bool = False,
) -> dict[str, Any] | None:
    for cod in codigos:
        cand = contas.get(cod)
        if cand is None:
            continue
        if ignorar_zero and cand["valor"] == 0:
            continue
        return cand
    return None


def _conta_recorrente(
    cnpj: str,
    docs_desc: list[tuple[str, dict[str, Any], int]],
    zips_dados: list[dict[str, Any]],
    extrato: str,
    codigos: tuple[str, ...],
    hoje: date,
    max_age_days: int | None,
) -> tuple[float, str, dict[str, Any]] | None:
    """Extrai conta recorrente (DFC/DRE) anual ou LTM quando o documento mais recente é ITR."""

    ignorar_zero = extrato == "dre"
    doc_atual: dict[str, Any] | None = None
    tipo_atual = ""
    por_ordem_atual: dict[str, dict[str, dict[str, Any]]] = {}

    for tipo, doc, zip_idx in docs_desc:
        por_ordem = zips_dados[zip_idx][extrato].get((cnpj, doc["dt_refer"]), {})
        if any(
            _escolher_conta(contas, codigos, ignorar_zero=ignorar_zero) is not None
            for contas in por_ordem.values()
        ):
            doc_atual = doc
            tipo_atual = tipo
            por_ordem_atual = por_ordem
            break

    if doc_atual is None:
        return None

    dt_ref_d = _parse_data(doc_atual["dt_refer"])
    if dt_ref_d is None:
        return None
    if max_age_days is not None and (hoje - dt_ref_d).days > max_age_days:
        return None

    ordem_atual = _ordem_por_nomes(por_ordem_atual, ("ÚLTIMO", "ULTIMO"))
    if ordem_atual is None:
        return None
    info_atual = _escolher_conta(
        por_ordem_atual[ordem_atual], codigos, ignorar_zero=ignorar_zero
    )
    if info_atual is None:
        return None

    valor_atual = float(info_atual["valor"])
    dias_atual = info_atual.get("dias")
    eh_anual = (
        (300 <= dias_atual <= 400)
        if dias_atual is not None
        else (tipo_atual == "DFP")
    )
    if eh_anual:
        return (valor_atual, "anual", doc_atual)

    ordem_pen = _ordem_por_nomes(por_ordem_atual, ("PENÚLTIMO", "PENULTIMO"))
    info_pen = (
        _escolher_conta(por_ordem_atual[ordem_pen], codigos, ignorar_zero=ignorar_zero)
        if ordem_pen is not None
        else None
    )

    valor_anual_anterior: float | None = None
    if info_pen is not None:
        for tipo_ant, doc_ant, zip_idx_ant in docs_desc:
            if tipo_ant != "DFP" or doc_ant["dt_refer"] >= doc_atual["dt_refer"]:
                continue
            por_ordem_ant = zips_dados[zip_idx_ant][extrato].get(
                (cnpj, doc_ant["dt_refer"]), {}
            )
            ordem_ant = _ordem_por_nomes(por_ordem_ant, ("ÚLTIMO", "ULTIMO"))
            if ordem_ant is None:
                continue
            info_ant = _escolher_conta(
                por_ordem_ant[ordem_ant], codigos, ignorar_zero=ignorar_zero
            )
            if info_ant is None:
                continue
            dias_ant = info_ant.get("dias")
            if dias_ant is not None and not (300 <= dias_ant <= 400):
                continue
            valor_anual_anterior = float(info_ant["valor"])
            break

    if info_pen is not None and valor_anual_anterior is not None:
        return (
            valor_atual + valor_anual_anterior - float(info_pen["valor"]),
            "LTM",
            doc_atual,
        )
    return (valor_atual, "YTD", doc_atual)


def _mesclar_prioritario(
    destino: dict[tuple[str, ...], dict[str, Any]],
    origem: dict[tuple[str, ...], dict[str, Any]],
) -> None:
    for chave, valor in origem.items():
        destino.setdefault(chave, valor)


def _normalizar_descricao(texto: Any) -> str:
    decomp = unicodedata.normalize("NFKD", str(texto or ""))
    return "".join(c for c in decomp if not unicodedata.combining(c)).lower()


def _patrimonio_do_bpp(contas_bpp: dict[str, dict[str, Any]]) -> float | None:
    tem_pl_descrito = False
    pl_simples: float | None = None
    for cod in CAMPOS_BPP_PL:
        cand = contas_bpp.get(cod)
        if cand is None:
            continue
        desc = _normalizar_descricao(cand.get("descricao"))
        if "patrimonio liquido" not in desc:
            continue
        tem_pl_descrito = True
        if cand["valor"] <= 0:
            continue
        if "consolidado" in desc:
            return float(cand["valor"])
        if pl_simples is None:
            pl_simples = float(cand["valor"])

    if tem_pl_descrito:
        return pl_simples

    for cod in CAMPOS_BPP_PL:
        cand = contas_bpp.get(cod)
        if cand is not None and cand["valor"] > 0:
            return float(cand["valor"])
    return None


def campos_por_cnpj(
    cnpjs: Iterable[str],
    hoje: date | None = None,
    max_age_days: int | None = MAX_DEFASAGEM_DIAS,
    zips: list[tuple[str, int, Path]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Extrai fluxo de caixa, ações e histórico de ROE por CNPJ."""

    cnpjs_dig = {_cnpj_digitos(c) for c in cnpjs if _cnpj_digitos(c)}
    if not cnpjs_dig:
        return {}
    cnpjs_fmt = {_cnpj_formatado(c) for c in cnpjs_dig}
    hoje = hoje or date.today()

    if zips is None:
        zips = []
        for tipo, ano in (
            ("DFP", hoje.year - 1),
            ("DFP", hoje.year - 2),
            ("ITR", hoje.year),
        ):
            try:
                zips.append((tipo, ano, arquivo(tipo, ano)))
            except Exception as exc:  # noqa: BLE001
                logger.warning("falha ao baixar %s %s: %s", tipo, ano, exc)

    docs_por_chave: dict[tuple[str, str, str], tuple[dict[str, Any], int]] = {}
    zips_dados: list[dict[str, Any]] = []

    for tipo, ano, caminho in zips:
        tipo_up = tipo.strip().upper()
        tipo_min = tipo_up.lower()
        dre: dict[tuple[str, ...], dict[str, Any]] = {}
        bpp: dict[tuple[str, ...], dict[str, Any]] = {}
        dfc: dict[tuple[str, ...], dict[str, Any]] = {}
        composicao: dict[tuple[str, ...], dict[str, Any]] = {}

        with zipfile.ZipFile(caminho) as pacote:
            docs = ler_documentos(pacote, tipo_up, ano, cnpjs_fmt)
            for sufixo in ("con", "ind"):
                _mesclar_prioritario(
                    dre,
                    _ler_contas(
                        pacote,
                        f"{tipo_min}_cia_aberta_DRE_{sufixo}_{ano}.csv",
                        cnpjs_fmt,
                        CAMPOS_DRE_LUCRO,
                    ),
                )
                _mesclar_prioritario(
                    bpp,
                    _ler_contas(
                        pacote,
                        f"{tipo_min}_cia_aberta_BPP_{sufixo}_{ano}.csv",
                        cnpjs_fmt,
                        CAMPOS_BPP_PL,
                    ),
                )
                _mesclar_prioritario(
                    dfc,
                    _ler_contas(
                        pacote,
                        f"{tipo_min}_cia_aberta_DFC_MI_{sufixo}_{ano}.csv",
                        cnpjs_fmt,
                        {"6.01"},
                    ),
                )
            _mesclar_prioritario(
                composicao,
                _ler_contas(
                    pacote,
                    f"{tipo_min}_cia_aberta_composicao_capital_{ano}.csv",
                    cnpjs_fmt,
                ),
            )

        zip_idx = len(zips_dados)
        zips_dados.append(
            {
                "dre": _indexar_por_doc(dre),
                "bpp": _indexar_por_doc(bpp),
                "dfc": _indexar_por_doc(dfc),
                "composicao": composicao,
            }
        )

        for doc in docs:
            dt_receb = _parse_data(doc["dt_receb"])
            if dt_receb is None or dt_receb > hoje:
                continue
            chave_doc = (tipo_up, doc["cnpj"], doc["dt_refer"])
            atual = docs_por_chave.get(chave_doc)
            if atual is None or (doc["dt_receb"], _inteiro(doc["versao"])) > (
                atual[0]["dt_receb"],
                _inteiro(atual[0]["versao"]),
            ):
                docs_por_chave[chave_doc] = (doc, zip_idx)

    docs_por_cnpj: dict[str, list[tuple[str, dict[str, Any], int]]] = {}
    for (tipo_up, cnpj, _), (doc, zip_idx) in docs_por_chave.items():
        docs_por_cnpj.setdefault(cnpj, []).append((tipo_up, doc, zip_idx))

    resultado: dict[str, dict[str, Any]] = {}
    for cnpj in cnpjs_dig:
        lista_docs = docs_por_cnpj.get(cnpj, [])
        if not lista_docs:
            continue

        docs_desc = sorted(
            lista_docs,
            key=lambda item: (item[1]["dt_refer"], item[1]["dt_receb"]),
            reverse=True,
        )
        campos: dict[str, Any] = {}
        doc_fluxo: dict[str, Any] | None = None
        doc_lucro: dict[str, Any] | None = None
        doc_acoes: dict[str, Any] | None = None
        doc_pl: dict[str, Any] | None = None

        fluxo = _conta_recorrente(
            cnpj, docs_desc, zips_dados, "dfc", ("6.01",), hoje, max_age_days
        )
        if fluxo is not None:
            campos["fluxo_caixa_operacional"], campos["fluxo_caixa_janela"], doc_fluxo = fluxo

        lucro = _conta_recorrente(
            cnpj, docs_desc, zips_dados, "dre", CAMPOS_DRE_LUCRO, hoje, max_age_days
        )
        if lucro is not None:
            campos["cvm_lucro_12m"], campos["cvm_lucro_janela"], doc_lucro = lucro

        for _, doc, zip_idx in docs_desc:
            dt_ref_d = _parse_data(doc["dt_refer"])
            if dt_ref_d is None:
                continue
            if max_age_days is not None and (hoje - dt_ref_d).days > max_age_days:
                continue

            comp = zips_dados[zip_idx]["composicao"].get((cnpj, doc["dt_refer"]))
            if doc_acoes is None and comp is not None:
                nro_acoes = int(comp["total"] - comp["tesouro"])
                if nro_acoes > 0:
                    campos["nro_acoes"] = nro_acoes
                    doc_acoes = doc

            por_ordem_bpp = zips_dados[zip_idx]["bpp"].get((cnpj, doc["dt_refer"]), {})
            if doc_pl is None and por_ordem_bpp:
                ordem_bpp = _ordem_por_nomes(por_ordem_bpp, ("ÚLTIMO", "ULTIMO"))
                if ordem_bpp is not None:
                    pl_atual = _patrimonio_do_bpp(por_ordem_bpp[ordem_bpp])
                    if pl_atual is not None:
                        campos["cvm_patrimonio_liquido"] = pl_atual
                        doc_pl = doc

            if doc_acoes is not None and doc_pl is not None:
                break

        if (
            "cvm_lucro_12m" in campos
            and "cvm_patrimonio_liquido" in campos
            and campos["cvm_patrimonio_liquido"] > 0
        ):
            campos["cvm_roe_12m"] = (
                float(campos["cvm_lucro_12m"])
                / float(campos["cvm_patrimonio_liquido"])
                * 100.0
            )

        roe_por_ano: dict[int, float] = {}
        docs_dfp_asc = sorted(
            (item for item in lista_docs if item[0] == "DFP"),
            key=lambda item: (item[1]["dt_receb"], item[1]["dt_refer"]),
        )
        for _, doc, zip_idx in docs_dfp_asc:
            chave = (cnpj, doc["dt_refer"])
            dre_doc = zips_dados[zip_idx]["dre"].get(chave, {})
            bpp_doc = zips_dados[zip_idx]["bpp"].get(chave, {})
            ordens = sorted(
                dre_doc.keys(),
                key=lambda o: (o in {"ÚLTIMO", "ULTIMO"}, o),
            )
            for ordem in ordens:
                contas_dre = dre_doc[ordem]
                contas_bpp = bpp_doc.get(ordem, {})
                lucro_info = _escolher_conta(
                    contas_dre, CAMPOS_DRE_LUCRO, ignorar_zero=True
                )
                if lucro_info is None:
                    continue
                dias = lucro_info.get("dias")
                ano_ex = lucro_info.get("ano")
                if ano_ex is None or (dias is not None and not (300 <= dias <= 400)):
                    continue

                patrimonio = _patrimonio_do_bpp(contas_bpp)
                if patrimonio is None or patrimonio <= 0:
                    continue

                roe_por_ano[ano_ex] = float(lucro_info["valor"]) / patrimonio * 100.0

        if len(roe_por_ano) >= 3:
            ultimos_anos = sorted(roe_por_ano)[-5:]
            campos["historico_roes"] = json.dumps(
                [round(roe_por_ano[a], 2) for a in ultimos_anos]
            )

        docs_ref = [
            d for d in (doc_fluxo, doc_acoes, doc_lucro, doc_pl) if d is not None
        ]
        if docs_ref:
            doc_ref = max(docs_ref, key=lambda d: (d["dt_refer"], d["dt_receb"]))
            if doc_ref.get("dt_refer"):
                campos["cvm_data_ref"] = doc_ref["dt_refer"]
            if doc_ref.get("dt_receb"):
                campos["cvm_dt_receb"] = doc_ref["dt_receb"]

        if campos:
            resultado[cnpj] = campos

    return resultado


def historico_dfp(
    cnpjs: Iterable[str],
    anos: Iterable[int],
    hoje: date | None = None,
    zips: list[tuple[str, int, Path]] | None = None,
    referencias_acoes: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Extrai série histórica anual PIT de DFP por CNPJ, ordenada por ``dt_receb``."""

    cnpjs_dig = {_cnpj_digitos(c) for c in cnpjs if _cnpj_digitos(c)}
    if not cnpjs_dig:
        return {}
    cnpjs_fmt = {_cnpj_formatado(c) for c in cnpjs_dig}
    anos_norm = sorted({int(a) for a in anos})
    hoje = hoje or date.today()

    refs_norm: dict[str, Any] = {}
    if referencias_acoes:
        for chave_ref, valor_ref in referencias_acoes.items():
            dig = _cnpj_digitos(chave_ref)
            if dig and valor_ref is not None:
                refs_norm[dig] = valor_ref

    if zips is None:
        zips = []
        for ano in anos_norm:
            try:
                zips.append(("DFP", ano, arquivo("DFP", ano)))
            except Exception as exc:  # noqa: BLE001
                logger.warning("falha ao baixar DFP %s: %s", ano, exc)

    codigos_dre = tuple(
        dict.fromkeys(CAMPOS_DRE_RECEITA + CAMPOS_DRE_EBIT + CAMPOS_DRE_LUCRO)
    )
    codigos_bpp = tuple(dict.fromkeys(CAMPOS_BPP_PL + CAMPOS_BPP_DIVIDA))

    docs_por_chave: dict[tuple[str, str], tuple[dict[str, Any], int]] = {}
    zips_dados: list[dict[str, Any]] = []

    for _, ano, caminho in zips:
        dre: dict[tuple[str, ...], dict[str, Any]] = {}
        bpp: dict[tuple[str, ...], dict[str, Any]] = {}
        bpa: dict[tuple[str, ...], dict[str, Any]] = {}
        dfc: dict[tuple[str, ...], dict[str, Any]] = {}
        composicao: dict[tuple[str, ...], dict[str, Any]] = {}

        with zipfile.ZipFile(caminho) as pacote:
            docs = ler_documentos(pacote, "DFP", ano, cnpjs_fmt)
            for sufixo in ("con", "ind"):
                _mesclar_prioritario(
                    dre,
                    _ler_contas(
                        pacote,
                        f"dfp_cia_aberta_DRE_{sufixo}_{ano}.csv",
                        cnpjs_fmt,
                        codigos_dre,
                    ),
                )
                _mesclar_prioritario(
                    bpp,
                    _ler_contas(
                        pacote,
                        f"dfp_cia_aberta_BPP_{sufixo}_{ano}.csv",
                        cnpjs_fmt,
                        codigos_bpp,
                    ),
                )
                _mesclar_prioritario(
                    bpa,
                    _ler_contas(
                        pacote,
                        f"dfp_cia_aberta_BPA_{sufixo}_{ano}.csv",
                        cnpjs_fmt,
                        CAMPOS_BPA_CAIXA,
                    ),
                )
                _mesclar_prioritario(
                    dfc,
                    _ler_contas(
                        pacote,
                        f"dfp_cia_aberta_DFC_MI_{sufixo}_{ano}.csv",
                        cnpjs_fmt,
                        ("6.01",),
                    ),
                )
            _mesclar_prioritario(
                composicao,
                _ler_contas(
                    pacote,
                    f"dfp_cia_aberta_composicao_capital_{ano}.csv",
                    cnpjs_fmt,
                ),
            )

        zip_idx = len(zips_dados)
        zips_dados.append(
            {
                "dre": _indexar_por_doc(dre),
                "bpp": _indexar_por_doc(bpp),
                "bpa": _indexar_por_doc(bpa),
                "dfc": _indexar_por_doc(dfc),
                "composicao": composicao,
            }
        )

        for doc in docs:
            dt_refer_d = _parse_data(doc["dt_refer"])
            dt_receb_d = _parse_data(doc["dt_receb"])
            if dt_refer_d is None or dt_receb_d is None or dt_receb_d > hoje:
                continue
            dt_refer = dt_refer_d.isoformat()
            dt_receb = dt_receb_d.isoformat()
            chave_doc = (doc["cnpj"], dt_refer)
            atual = docs_por_chave.get(chave_doc)
            if atual is None or (dt_receb, _inteiro(doc["versao"])) > (
                atual[0]["dt_receb"],
                _inteiro(atual[0]["versao"]),
            ):
                doc_norm = dict(doc)
                doc_norm["dt_refer"] = dt_refer
                doc_norm["dt_receb"] = dt_receb
                docs_por_chave[chave_doc] = (doc_norm, zip_idx)

    docs_por_cnpj: dict[str, list[tuple[dict[str, Any], int]]] = {}
    for (cnpj, _), (doc, zip_idx) in docs_por_chave.items():
        docs_por_cnpj.setdefault(cnpj, []).append((doc, zip_idx))

    resultado: dict[str, list[dict[str, Any]]] = {}
    for cnpj in cnpjs_dig:
        lista_docs = docs_por_cnpj.get(cnpj, [])
        if not lista_docs:
            continue

        docs_asc = sorted(
            lista_docs,
            key=lambda item: (item[0]["dt_receb"], item[0]["dt_refer"]),
        )
        snapshots: list[dict[str, Any]] = []
        roes_acumulados: list[float] = []

        for doc, zip_idx in docs_asc:
            dt_refer = doc["dt_refer"]
            dt_receb = doc["dt_receb"]
            chave = (cnpj, dt_refer)
            por_ordem_dre = zips_dados[zip_idx]["dre"].get(chave, {})
            por_ordem_bpp = zips_dados[zip_idx]["bpp"].get(chave, {})
            por_ordem_bpa = zips_dados[zip_idx]["bpa"].get(chave, {})
            por_ordem_dfc = zips_dados[zip_idx]["dfc"].get(chave, {})

            ordem_dre = _ordem_por_nomes(por_ordem_dre, ("ÚLTIMO", "ULTIMO"))
            ordem_bpp = _ordem_por_nomes(por_ordem_bpp, ("ÚLTIMO", "ULTIMO"))
            if ordem_dre is None and ordem_bpp is None:
                continue
            ordem_bpa = _ordem_por_nomes(por_ordem_bpa, ("ÚLTIMO", "ULTIMO"))
            ordem_dfc = _ordem_por_nomes(por_ordem_dfc, ("ÚLTIMO", "ULTIMO"))

            contas_dre = por_ordem_dre[ordem_dre] if ordem_dre is not None else {}
            contas_bpp = por_ordem_bpp[ordem_bpp] if ordem_bpp is not None else {}
            contas_bpa = por_ordem_bpa[ordem_bpa] if ordem_bpa is not None else {}
            contas_dfc = por_ordem_dfc[ordem_dfc] if ordem_dfc is not None else {}

            info_receita = _escolher_conta(contas_dre, CAMPOS_DRE_RECEITA)
            receita = float(info_receita["valor"]) if info_receita is not None else None

            info_ebit = _escolher_conta(contas_dre, CAMPOS_DRE_EBIT)
            ebit = float(info_ebit["valor"]) if info_ebit is not None else None

            info_lucro = _escolher_conta(
                contas_dre, CAMPOS_DRE_LUCRO, ignorar_zero=True
            )
            lucro = float(info_lucro["valor"]) if info_lucro is not None else None

            patrimonio = _patrimonio_do_bpp(contas_bpp)

            if lucro is None and patrimonio is None:
                continue

            partes_divida = [
                float(contas_bpp[cod]["valor"])
                for cod in CAMPOS_BPP_DIVIDA
                if cod in contas_bpp
            ]
            soma_divida = sum(partes_divida)
            divida_bruta = (
                soma_divida if (partes_divida and soma_divida != 0.0) else None
            )

            info_caixa = _escolher_conta(contas_bpa, CAMPOS_BPA_CAIXA)
            caixa = float(info_caixa["valor"]) if info_caixa is not None else None

            info_fluxo = _escolher_conta(contas_dfc, ("6.01",))
            fluxo = float(info_fluxo["valor"]) if info_fluxo is not None else None

            nro_acoes: int | None = None
            comp = zips_dados[zip_idx]["composicao"].get(chave)
            if comp is not None:
                bruto = comp["total"] - comp["tesouro"]
                if bruto > 0:
                    ref_acoes = refs_norm.get(cnpj)
                    if ref_acoes is not None:
                        nro_acoes = ajustar_escala_acoes(bruto, ref_acoes)
                    else:
                        nro_acoes = int(bruto)

            campos: dict[str, Any] = {}
            for nome_campo, valor_campo in (
                ("receita_12m", receita),
                ("ebit_12m", ebit),
                ("lucro_12m", lucro),
                ("patrimonio_liquido", patrimonio),
                ("divida_bruta", divida_bruta),
                ("caixa", caixa),
                ("fluxo_caixa_operacional", fluxo),
                ("nro_acoes", nro_acoes),
            ):
                if valor_campo is not None:
                    campos[nome_campo] = valor_campo

            if lucro is not None and nro_acoes is not None and nro_acoes > 0:
                campos["lpa"] = lucro / nro_acoes
            if patrimonio is not None and nro_acoes is not None and nro_acoes > 0:
                campos["vpa_calculado"] = patrimonio / nro_acoes

            roe: float | None = None
            if lucro is not None and patrimonio is not None and patrimonio > 0:
                roe = lucro / patrimonio * 100.0
                campos["roe"] = roe

            if lucro is not None and receita is not None and receita > 0:
                campos["margem_liquida"] = lucro / receita * 100.0
            if ebit is not None and receita is not None and receita > 0:
                campos["margem_ebit"] = ebit / receita * 100.0

            # ponytail: ROIC simplificado (EBIT/(PL+dívida-caixa), sem ajuste fiscal)
            if (
                ebit is not None
                and patrimonio is not None
                and divida_bruta is not None
                and caixa is not None
            ):
                capital_investido = patrimonio + divida_bruta - caixa
                if capital_investido > 0:
                    campos["roic"] = ebit / capital_investido * 100.0

            campos["cvm_data_ref"] = dt_refer

            if roe is not None:
                roes_acumulados.append(roe)
            if len(roes_acumulados) >= 3:
                campos["historico_roes"] = json.dumps(
                    [round(v, 2) for v in roes_acumulados[-5:]]
                )

            snapshots.append(
                {
                    "dt_refer": dt_refer,
                    "dt_receb": dt_receb,
                    "campos": campos,
                }
            )

        if snapshots:
            resultado[cnpj] = snapshots

    return resultado


def _num_valido(valor: Any) -> float | None:
    if isinstance(valor, bool):
        return None
    numero = _numero(valor)
    if numero is None or not math.isfinite(numero):
        return None
    return numero


def comparar_fundamentos(
    cvm: dict[str, Any],
    atuais: dict[str, Any],
) -> list[dict[str, Any]]:
    """Compara fundamentos da CVM com os atuais (Fundamentus) e lista divergências."""

    divergencias: list[dict[str, Any]] = []

    cvm_acoes = _num_valido(cvm.get("nro_acoes"))
    atual_acoes = _num_valido(atuais.get("nro_acoes"))
    if cvm_acoes is not None and atual_acoes is not None and atual_acoes != 0:
        norm = ajustar_escala_acoes(cvm_acoes, atual_acoes)
        if norm is not None:
            diff = abs(norm / atual_acoes - 1.0) * 100.0
            if diff > 5.0:
                divergencias.append(
                    {
                        "campo": "nro_acoes",
                        "cvm": norm,
                        "fundamentus": atual_acoes,
                        "diferenca_pct": round(diff, 2),
                    }
                )

    for campo, chave_cvm, limite in (
        ("lucro_12m", "cvm_lucro_12m", 10.0),
        ("patrimonio_liquido", "cvm_patrimonio_liquido", 10.0),
        ("roe", "cvm_roe_12m", 20.0),
    ):
        cvm_val = _num_valido(cvm.get(chave_cvm))
        atual_val = _num_valido(atuais.get(campo))
        if cvm_val is None or atual_val is None or atual_val == 0:
            continue
        diff = abs(cvm_val / atual_val - 1.0) * 100.0
        if diff > limite:
            divergencias.append(
                {
                    "campo": campo,
                    "cvm": cvm_val,
                    "fundamentus": atual_val,
                    "diferenca_pct": round(diff, 2),
                }
            )

    divergencias.sort(key=lambda item: item["campo"])
    return divergencias


def coletar(
    tickers: list[str] | None = None,
    hoje: date | None = None,
) -> dict[str, Any]:
    """Coleta dados de DFP da CVM e grava fundamentos por ticker."""

    iniciado = datetime.now().isoformat(timespec="seconds")
    hoje = hoje or date.today()
    mapa = mapa_cnpj()

    if tickers is None:
        universo = config.ler_universo()
        lista = [
            ticker
            for ticker, classe in universo.items()
            if classe in {"acao_b3", "bdr"} and ticker in mapa
        ]
    else:
        vistos: set[str] = set()
        lista = []
        for item in tickers:
            t = str(item or "").strip().upper()
            if t and t in mapa and t not in vistos:
                vistos.add(t)
                lista.append(t)

    alvos = {ticker: mapa[ticker] for ticker in lista}
    if not alvos:
        return {
            "iniciado_em": iniciado,
            "terminado_em": datetime.now().isoformat(timespec="seconds"),
            "total": 0,
            "ok": 0,
            "sem_dado": 0,
            "gravados": 0,
            "erros": [],
        }

    try:
        por_cnpj = campos_por_cnpj(set(alvos.values()), hoje=hoje)
    except Exception as exc:  # noqa: BLE001
        mensagem = f"{type(exc).__name__}: {exc}"
        db.registrar_falha("cvm_dfp", None, "dfp", mensagem)
        return {
            "iniciado_em": iniciado,
            "terminado_em": datetime.now().isoformat(timespec="seconds"),
            "total": len(alvos),
            "ok": 0,
            "sem_dado": len(alvos),
            "gravados": 0,
            "erros": [mensagem],
        }

    ok = 0
    sem_dado = 0
    gravados = 0
    for ticker, cnpj in alvos.items():
        campos = por_cnpj.get(cnpj)
        if not campos:
            sem_dado += 1
            continue
        dados_gravar = dict(campos)
        existentes: dict[str, Any] = {}
        try:
            existentes = db.fundamentos_mais_recentes(ticker) or {}
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "falha ao ler fundamentos recentes para %s: %s",
                ticker,
                exc,
            )

        if dados_gravar.get("nro_acoes") is not None:
            item_ref = existentes.get("nro_acoes")
            referencia = item_ref.get("valor") if isinstance(item_ref, dict) else None
            ajustado = ajustar_escala_acoes(dados_gravar["nro_acoes"], referencia)
            if ajustado is not None:
                dados_gravar["nro_acoes"] = ajustado

        atuais = {
            campo: info.get("valor")
            for campo, info in existentes.items()
            if isinstance(info, dict)
        }
        dados_gravar["cvm_divergencias"] = json.dumps(
            comparar_fundamentos(dados_gravar, atuais),
            ensure_ascii=False,
        )
        ref = (
            dados_gravar.get("cvm_dt_receb")
            or dados_gravar.get("cvm_data_ref")
            or hoje.isoformat()
        )
        gravados += db.gravar_fundos(ticker, ref, dados_gravar, "cvm_dfp")
        ok += 1

    return {
        "iniciado_em": iniciado,
        "terminado_em": datetime.now().isoformat(timespec="seconds"),
        "total": len(alvos),
        "ok": ok,
        "sem_dado": sem_dado,
        "gravados": gravados,
        "erros": [],
    }


def coletar_historico(
    tickers: list[str] | None = None,
    hoje: date | None = None,
    anos: list[int] | None = None,
) -> dict[str, Any]:
    """Coleta a série histórica PIT de DFP da CVM e grava em ``fundamentos_historicos``."""

    iniciado = datetime.now().isoformat(timespec="seconds")
    hoje = hoje or date.today()
    anos_lista = list(anos) if anos else list(range(hoje.year - 7, hoje.year))
    mapa = mapa_cnpj()

    if tickers is None:
        universo = config.ler_universo()
        lista = [
            ticker
            for ticker, classe in universo.items()
            if classe in {"acao_b3", "bdr"} and ticker in mapa
        ]
    else:
        vistos: set[str] = set()
        lista = []
        for item in tickers:
            t = str(item or "").strip().upper()
            if t and t in mapa and t not in vistos:
                vistos.add(t)
                lista.append(t)

    alvos = {ticker: mapa[ticker] for ticker in lista}
    if not alvos:
        return {
            "iniciado_em": iniciado,
            "terminado_em": datetime.now().isoformat(timespec="seconds"),
            "total": 0,
            "ok": 0,
            "sem_dado": 0,
            "snapshots": 0,
            "gravados": 0,
            "anos": anos_lista,
            "erros": [],
        }

    referencias_acoes: dict[str, Any] = {}
    for ticker, cnpj in alvos.items():
        if cnpj in referencias_acoes:
            continue
        try:
            existentes = db.fundamentos_mais_recentes(ticker) or {}
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "falha ao ler fundamentos recentes para %s: %s",
                ticker,
                exc,
            )
            continue
        item_ref = existentes.get("nro_acoes")
        valor_ref = item_ref.get("valor") if isinstance(item_ref, dict) else None
        if valor_ref is not None:
            referencias_acoes[cnpj] = valor_ref

    try:
        por_cnpj = historico_dfp(
            set(alvos.values()),
            anos_lista,
            hoje=hoje,
            referencias_acoes=referencias_acoes,
        )
    except Exception as exc:  # noqa: BLE001
        mensagem = f"{type(exc).__name__}: {exc}"
        db.registrar_falha("cvm_dfp", None, "dfp_historico", mensagem)
        return {
            "iniciado_em": iniciado,
            "terminado_em": datetime.now().isoformat(timespec="seconds"),
            "total": len(alvos),
            "ok": 0,
            "sem_dado": len(alvos),
            "snapshots": 0,
            "gravados": 0,
            "anos": anos_lista,
            "erros": [mensagem],
        }

    ok = 0
    sem_dado = 0
    snapshots = 0
    gravados = 0
    for ticker, cnpj in alvos.items():
        lista_snaps = por_cnpj.get(cnpj)
        if not lista_snaps:
            sem_dado += 1
            continue
        for snap in lista_snaps:
            gravados += db.gravar_fundos_historicos(
                ticker,
                snap["dt_refer"],
                snap["dt_receb"],
                snap["campos"],
                "cvm_dfp",
            )
            snapshots += 1
        ok += 1

    return {
        "iniciado_em": iniciado,
        "terminado_em": datetime.now().isoformat(timespec="seconds"),
        "total": len(alvos),
        "ok": ok,
        "sem_dado": sem_dado,
        "snapshots": snapshots,
        "gravados": gravados,
        "anos": anos_lista,
        "erros": [],
    }
