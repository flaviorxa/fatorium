"""Stock Guide do BTG em Excel, enviado à mão pela tela /fontes.

O layout do guia muda de mês para mês, então o parser não fixa coluna nem
aba: procura, em todas as abas, a linha de cabeçalho que tenha uma coluna de
ticker e uma de preço-alvo, e lê as linhas abaixo. Número em formato brasileiro
("R$ 90,00") e valor numérico são aceitos.
"""

from __future__ import annotations

import io
import itertools
import math
import re
from datetime import date
from typing import Any

from openpyxl import load_workbook

from app import config, db

FONTE = "btg_planilha"
COLUNAS_TICKER = ("ticker", "papel", "codigo", "código", "ativo")
COLUNAS_ALVO = (
    "preço-alvo",
    "preco-alvo",
    "preço alvo",
    "preco alvo",
    "target price",
    "target",
    "alvo",
)
COLUNAS_REC = ("recomendação", "recomendacao", "rating")
# Colunas de projeção: precisam de ANO no cabeçalho ("Dividendos 2027E",
# "DPA 2027", "Dividend Yield 2027E"). Sem ano a coluna é ignorada — não dá
# para saber a que exercício ela se refere.
PALAVRAS_DPA = ("dividendo", "dividendos", "dpa", "provento", "proventos")
# "%" sozinho não identifica DY: "Roe (%) 2026E" também tem "%", e a colisão
# sobrescrevia a coluna de Dividend Yield. O rótulo do guia
# ("Dividend Yield (%)") já casa por "yield".
PALAVRAS_DY = ("yield", " dy", "dy ")
ANO_COLUNA = re.compile(r"\b(20[2-9]\d)(?!\d)")
ANO_CURTO = re.compile(r"\b(2[0-9])\s*[Ee](?!\w)")
# O guia real declara 16 mil colunas e usa até a AA; ler 200 basta e evita
# varrer 4 milhões de células por aba.
_MAX_COLUNAS = 200
# Aba com milhões de linhas declaradas (DATA_10SIM) faz o iter_rows varrer tudo;
# o cabeçalho e os dados deste guia cabem em 500 linhas.
_MAX_LINHAS = 500
RECOMENDACOES = {
    "COMPRA": "Compra",
    "NEUTRO": "Neutro",
    "VENDA": "Venda",
    "BUY": "Compra",
    "NEUTRAL": "Neutro",
    "SELL": "Venda",
}
TICKER = re.compile(r"\b([A-Z]{4}\d{1,2})\b")


def _texto(valor: Any) -> str:
    return str(valor).strip() if valor is not None else ""


def _numero(valor: Any) -> float | None:
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        numero = float(valor)
        return numero if math.isfinite(numero) else None
    bruto = (
        _texto(valor)
        .replace("R$", "")
        .replace("%", "")
        .replace("\xa0", "")
        .strip()
    )
    if not bruto:
        return None
    if "," in bruto:
        bruto = bruto.replace(".", "").replace(",", ".")
    try:
        numero = float(bruto)
    except ValueError:
        return None
    return numero if math.isfinite(numero) else None


def _ticker(valor: Any) -> str | None:
    achado = TICKER.search(_texto(valor).upper())
    return achado.group(1) if achado else None


def _coluna(cabecalho: list[str], nomes: tuple[str, ...]) -> int | None:
    for indice, celula in enumerate(cabecalho):
        if any(nome in celula for nome in nomes):
            return indice
    return None


def _colunas_projecao(cabecalho: list[str]) -> dict[str, int]:
    """``{campo: índice}`` das colunas com ano e palavra de dividendo.

    ``Dividendos 2027E`` -> ``dpa_proj_2027``; ``Dividend Yield 2027`` ->
    ``dy_proj_2027``. Cabeçalho sem ano ou sem palavra de dividendo fica fora.
    """

    mapa: dict[str, int] = {}
    for indice, celula in enumerate(cabecalho):
        ano = ANO_COLUNA.search(celula)
        if ano:
            exercicio = ano.group(1)
        else:
            # Planilha que abrevia o exercício: "DPA 26E", "DY 27E".
            curto = ANO_CURTO.search(celula)
            if not curto:
                continue
            exercicio = f"20{curto.group(1)}"
        if any(palavra in celula for palavra in PALAVRAS_DY):
            mapa[f"dy_proj_{exercicio}"] = indice
        elif any(palavra in celula for palavra in PALAVRAS_DPA):
            mapa[f"dpa_proj_{exercicio}"] = indice
    return mapa


def _escalar_percentuais(
    do_sheet: dict[str, dict[str, Any]], colunas: dict[str, int]
) -> None:
    """DY que a planilha traz em fração (0,073) vira porcentagem (7,3).

    A escala é decidida pela mediana da COLUNA, não pelo valor: se a mediana
    daquele exercício fica em |v| <= 1,5 a planilha está em fração. Uma célula
    fora de escala (medida: SEQL3 com 6,636 no lugar de 0,06636) não impede a
    conversão das demais, e valores já em pontos percentuais ficam como estão.
    """

    for campo in colunas:
        if not campo.startswith("dy_proj_"):
            continue
        valores = [
            campos[campo] for campos in do_sheet.values() if campo in campos
        ]
        if not valores:
            continue
        # Mediana, não "todos": um papel com 160% de DY em fração (1,6) não
        # pode desligar a escala da coluna inteira.
        ordenados = sorted(abs(valor) for valor in valores)
        if ordenados[len(ordenados) // 2] <= 1.5:
            for campos in do_sheet.values():
                valor = campos.get(campo)
                if valor is not None and abs(valor) <= 1.5:
                    campos[campo] = round(valor * 100, 6)


def extrair(conteudo: bytes) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Lê os alvos da planilha; devolve ``{ticker: campos}`` e avisos."""

    try:
        livro = load_workbook(
            io.BytesIO(conteudo), read_only=True, data_only=True
        )
    except Exception as exc:  # noqa: BLE001 - arquivo enviado pelo usuário
        return {}, [f"não foi possível abrir a planilha: {type(exc).__name__}"]

    achados: dict[str, dict[str, Any]] = {}
    avisos: list[str] = []
    abas_com_alvo = 0

    for aba in livro.worksheets:
        linhas = aba.iter_rows(
            max_row=min(aba.max_row or _MAX_LINHAS, _MAX_LINHAS),
            max_col=_MAX_COLUNAS,
            values_only=True,
        )
        anterior: list[str] = []
        cabecalho: list[str] | None = None
        col_ticker = col_alvo = col_rec = None
        for linha in linhas:
            textos = [_texto(celula).lower() for celula in linha]
            # O Stock Guide usa cabeçalho de DUAS linhas: o rótulo do grupo
            # ("Dividend Yield (%)") fica uma linha acima do exercício
            # ("2026E"). Só a combinação das duas identifica a coluna.
            # O rótulo aparece apenas sobre o primeiro exercício; propague-o
            # para a direita, senão "2027E" fica sem "Dividend Yield".
            rotulos = anterior
            if sum(1 for valor in rotulos if valor) >= 2:
                propagados: list[str] = []
                ultimo = ""
                for indice in range(max(len(rotulos), len(textos))):
                    if indice < len(rotulos) and rotulos[indice]:
                        ultimo = rotulos[indice]
                    propagados.append(ultimo)
                rotulos = propagados
            combinado = [
                f"{antes} {agora}".strip()
                for antes, agora in itertools.zip_longest(
                    rotulos, textos, fillvalue=""
                )
            ]
            ticker = _coluna(combinado, COLUNAS_TICKER)
            alvo = _coluna(combinado, COLUNAS_ALVO)
            if ticker is not None and alvo is not None:
                cabecalho = combinado
                col_ticker, col_alvo = ticker, alvo
                col_rec = _coluna(combinado, COLUNAS_REC)
                abas_com_alvo += 1
                break
            anterior = textos

        if cabecalho is None:
            continue
        assert col_ticker is not None and col_alvo is not None

        colunas_proj = _colunas_projecao(cabecalho)
        do_sheet: dict[str, dict[str, Any]] = {}

        for linha in linhas:
            if col_ticker >= len(linha):
                continue
            ticker = _ticker(linha[col_ticker])
            if not ticker or ticker in do_sheet:
                continue
            campos: dict[str, Any] = {}
            if col_alvo < len(linha):
                alvo = _numero(linha[col_alvo])
                if alvo is not None and alvo > 0:
                    campos["btg_alvo"] = alvo
            for campo, indice in colunas_proj.items():
                if indice < len(linha):
                    valor = _numero(linha[indice])
                    if valor is not None:
                        campos[campo] = valor
            if not campos:
                continue
            if col_rec is not None and col_rec < len(linha):
                avaliacao = _texto(linha[col_rec]).upper()
                if avaliacao in RECOMENDACOES:
                    campos["btg_recomendacao"] = RECOMENDACOES[avaliacao]
            do_sheet[ticker] = campos

        _escalar_percentuais(do_sheet, colunas_proj)
        # A primeira aba que tem o ticker manda: a StockGuide vem antes das
        # abas de setor, que repetem o mesmo dado.
        for ticker, campos in do_sheet.items():
            achados.setdefault(ticker, campos)

    livro.close()

    if abas_com_alvo == 0:
        return {}, ["não achei uma aba com colunas de ticker e preço-alvo"]
    if not achados:
        return {}, ["a planilha tem cabeçalho, mas nenhuma linha com alvo válido"]
    return achados, avisos


def _preco_atual(ticker: str) -> float | None:
    linhas = db.consultar(
        "SELECT fechamento FROM cotacoes WHERE ticker = ? "
        "ORDER BY data DESC LIMIT 1",
        (ticker,),
    )
    if not linhas:
        return None
    valor = linhas[0]["fechamento"]
    return float(valor) if valor else None


def _resumo_projecoes(campos_por_ticker: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Quantos tickers têm projeção e quais anos apareceram."""

    anos: set[int] = set()
    tickers = 0
    for campos in campos_por_ticker.values():
        do_ticker = False
        for chave in campos:
            if chave.startswith(("dpa_proj_", "dy_proj_")):
                anos.add(int(chave.rsplit("_", 1)[1]))
                do_ticker = True
        if do_ticker:
            tickers += 1
    return {"anos": sorted(anos), "tickers": tickers}


def _guardar(conteudo: bytes) -> str | None:
    """Guarda o arquivo enviado em ``data/planilhas`` (um por dia)."""

    try:
        pasta = config.DB_PATH.parent / "planilhas"
        pasta.mkdir(parents=True, exist_ok=True)
        destino = pasta / f"btg-{date.today().isoformat()}.xlsx"
        destino.write_bytes(conteudo)
        return destino.name
    except OSError:
        return None


def importar(conteudo: bytes) -> dict[str, Any]:
    """Extrai e grava os alvos; ignora ticker fora do universo ou suspeito."""

    campos_por_ticker, avisos = extrair(conteudo)
    if not campos_por_ticker:
        return {"erro": avisos[0] if avisos else "planilha vazia", "gravados": 0}

    universo = {
        linha["ticker"]
        for linha in db.consultar("SELECT ticker FROM ativos")
    }
    hoje = date.today().isoformat()
    gravados = 0
    campos_gravados = 0
    fora = 0
    suspeitos: list[str] = []
    gravados_campos: dict[str, dict[str, Any]] = {}
    for ticker, campos in campos_por_ticker.items():
        if ticker not in universo:
            fora += 1
            continue
        alvo = campos.get("btg_alvo")
        if alvo is not None:
            preco = _preco_atual(ticker)
            if preco and not (preco / 50 <= alvo <= preco * 50):
                suspeitos.append(ticker)
                continue
        linhas = db.gravar_fundos(ticker, hoje, campos, FONTE)
        if linhas:
            gravados += 1
            campos_gravados += linhas
            gravados_campos[ticker] = campos

    if suspeitos:
        avisos.append(
            "alvo fora de faixa (provável coluna trocada): "
            + ", ".join(sorted(suspeitos)[:10])
        )
    if fora:
        avisos.append(f"{fora} ticker(s) fora do universo ignorado(s)")

    return {
        "lidos": len(campos_por_ticker),
        "gravados": gravados,
        "campos": campos_gravados,
        "ignorados": fora,
        "suspeitos": len(suspeitos),
        "avisos": avisos,
        "projecoes": _resumo_projecoes(gravados_campos),
        "arquivo": _guardar(conteudo),
    }
