import io
import json
import zipfile
from datetime import date
from pathlib import Path

import pytest

from app import config, db
from app.fontes import cvm_dfp
from app.motor import estrategias

_CABECALHO_DOC = "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;CATEG_DOC;ID_DOC;DT_RECEB"
_CABECALHO_DRE = (
    "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;"
    "ORDEM_EXERC;DT_INI_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA"
)
_CABECALHO_BPP = (
    "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;CD_CVM;GRUPO_DFP;MOEDA;ESCALA_MOEDA;"
    "ORDEM_EXERC;DT_FIM_EXERC;CD_CONTA;DS_CONTA;VL_CONTA;ST_CONTA_FIXA"
)
_CABECALHO_DFC = _CABECALHO_DRE
_CABECALHO_COMP = (
    "CNPJ_CIA;DT_REFER;VERSAO;DENOM_CIA;"
    "QT_ACAO_ORDIN_CAP_INTEGR;QT_ACAO_PREF_CAP_INTEGR;QT_ACAO_TOTAL_CAP_INTEGR;"
    "QT_ACAO_ORDIN_TESOURO;QT_ACAO_PREF_TESOURO;QT_ACAO_TOTAL_TESOURO"
)


def _montar_zip_dfp(
    destino: Path,
    ano: int,
    docs: list[dict[str, str]],
    dre: list[dict[str, str]],
    bpp: list[dict[str, str]],
    dfc: list[dict[str, str]],
    composicao: list[dict[str, str]],
    bpa: list[dict[str, str]] | None = None,
) -> Path:
    def _csv(cabecalho: str, linhas: list[str]) -> bytes:
        buf = io.StringIO()
        buf.write(cabecalho + "\n")
        for linha in linhas:
            buf.write(linha + "\n")
        return buf.getvalue().encode("latin-1")

    linhas_doc = [
        f"{d['cnpj']};{d['dt_refer']};{d.get('versao', '1')};{d.get('denom', 'CIA TESTE')};"
        f"00001;DFP;1;{d['dt_receb']}"
        for d in docs
    ]
    linhas_dre = [
        f"{r['cnpj']};{r['dt_refer']};{r.get('versao', '1')};{r.get('denom', 'CIA TESTE')};"
        f"00001;DF Consolidado - DRE;REAL;MIL;{r['ordem']};{r['dt_ini']};{r['dt_fim']};"
        f"{r['conta']};{r.get('ds', 'Conta')};{r['valor']};S"
        for r in dre
    ]
    linhas_bpp = [
        f"{r['cnpj']};{r['dt_refer']};{r.get('versao', '1')};{r.get('denom', 'CIA TESTE')};"
        f"00001;DF Consolidado - BPP;REAL;MIL;{r['ordem']};{r['dt_fim']};"
        f"{r['conta']};{r.get('ds', 'Conta')};{r['valor']};S"
        for r in bpp
    ]
    linhas_dfc = [
        f"{r['cnpj']};{r['dt_refer']};{r.get('versao', '1')};{r.get('denom', 'CIA TESTE')};"
        f"00001;DF Consolidado - DFC MI;REAL;MIL;{r['ordem']};{r['dt_ini']};{r['dt_fim']};"
        f"{r['conta']};{r.get('ds', 'Conta')};{r['valor']};S"
        for r in dfc
    ]
    linhas_comp = [
        f"{r['cnpj']};{r['dt_refer']};{r.get('versao', '1')};{r.get('denom', 'CIA TESTE')};"
        f"{r['total']};0;{r['total']};{r['tesouro']};0;{r['tesouro']}"
        for r in composicao
    ]

    with zipfile.ZipFile(destino, "w") as pacote:
        pacote.writestr(f"dfp_cia_aberta_{ano}.csv", _csv(_CABECALHO_DOC, linhas_doc))
        pacote.writestr(f"dfp_cia_aberta_DRE_con_{ano}.csv", _csv(_CABECALHO_DRE, linhas_dre))
        pacote.writestr(f"dfp_cia_aberta_BPP_con_{ano}.csv", _csv(_CABECALHO_BPP, linhas_bpp))
        pacote.writestr(f"dfp_cia_aberta_DFC_MI_con_{ano}.csv", _csv(_CABECALHO_DFC, linhas_dfc))
        pacote.writestr(
            f"dfp_cia_aberta_composicao_capital_{ano}.csv",
            _csv(_CABECALHO_COMP, linhas_comp),
        )
        if bpa is not None:
            linhas_bpa = [
                f"{r['cnpj']};{r['dt_refer']};{r.get('versao', '1')};{r.get('denom', 'CIA TESTE')};"
                f"00001;DF Consolidado - BPA;REAL;MIL;{r['ordem']};{r['dt_fim']};"
                f"{r['conta']};{r.get('ds', 'Conta')};{r['valor']};S"
                for r in bpa
            ]
            pacote.writestr(
                f"dfp_cia_aberta_BPA_con_{ano}.csv",
                _csv(_CABECALHO_BPP, linhas_bpa),
            )
    return destino


def _zips_padrao(tmp_path: Path, cnpj_fmt: str) -> tuple[Path, Path]:
    zip25 = _montar_zip_dfp(
        tmp_path / "dfp_2025.zip",
        2025,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2025-12-31", "dt_receb": "2026-03-25"}],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2024-01-01",
                "dt_fim": "2024-12-31",
                "conta": "3.11",
                "valor": "100",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-12-31",
                "conta": "3.11",
                "valor": "200",
            },
        ],
        bpp=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "PENÚLTIMO",
                "dt_fim": "2024-12-31",
                "conta": "2.03",
                "valor": "1000",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_fim": "2025-12-31",
                "conta": "2.03",
                "valor": "1500",
            },
        ],
        dfc=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-12-31",
                "conta": "6.01",
                "valor": "300",
            }
        ],
        composicao=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "total": "1000",
                "tesouro": "100",
            }
        ],
    )
    zip24 = _montar_zip_dfp(
        tmp_path / "dfp_2024.zip",
        2024,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2024-12-31", "dt_receb": "2025-03-20"}],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2024-12-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2023-01-01",
                "dt_fim": "2023-12-31",
                "conta": "3.11",
                "valor": "50",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2024-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2024-01-01",
                "dt_fim": "2024-12-31",
                "conta": "3.11",
                "valor": "100",
            },
        ],
        bpp=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2024-12-31",
                "ordem": "PENÚLTIMO",
                "dt_fim": "2023-12-31",
                "conta": "2.03",
                "valor": "500",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2024-12-31",
                "ordem": "ÚLTIMO",
                "dt_fim": "2024-12-31",
                "conta": "2.03",
                "valor": "1000",
            },
        ],
        dfc=[],
        composicao=[],
    )
    return zip25, zip24


def test_campos_por_cnpj_extrai_fluxo_roe_e_acoes(tmp_path):
    cnpj_fmt = "33.000.167/0001-01"
    cnpj_dig = "33000167000101"
    zip25, zip24 = _zips_padrao(tmp_path, cnpj_fmt)

    dados = cvm_dfp.campos_por_cnpj(
        [cnpj_fmt],
        hoje=date(2026, 6, 1),
        zips=[("DFP", 2025, zip25), ("DFP", 2024, zip24)],
    )

    assert cnpj_dig in dados
    campos = dados[cnpj_dig]
    assert campos["fluxo_caixa_operacional"] == pytest.approx(300_000.0)
    assert campos["nro_acoes"] == 900
    assert campos["cvm_data_ref"] == "2025-12-31"
    assert campos["cvm_dt_receb"] == "2026-03-25"
    assert isinstance(campos["historico_roes"], str)
    roes = json.loads(campos["historico_roes"])
    assert roes == pytest.approx([10.0, 10.0, 13.33], abs=0.01)


def test_max_age_dias_exclui_fluxo_velho(tmp_path):
    cnpj_fmt = "33.000.167/0001-01"
    cnpj_dig = "33000167000101"
    zip25, zip24 = _zips_padrao(tmp_path, cnpj_fmt)

    dados = cvm_dfp.campos_por_cnpj(
        [cnpj_dig],
        hoje=date(2027, 6, 1),
        max_age_days=210,
        zips=[("DFP", 2025, zip25), ("DFP", 2024, zip24)],
    )

    campos = dados[cnpj_dig]
    assert "fluxo_caixa_operacional" not in campos
    assert "nro_acoes" not in campos
    assert "historico_roes" in campos


def test_fallback_dre_3_11_01_e_bpp_2_07_2_08(tmp_path):
    cnpj1_fmt = "11.111.111/0001-11"
    cnpj1_dig = "11111111000111"
    cnpj2_fmt = "22.222.222/0001-22"
    cnpj2_dig = "22222222000122"

    zip25 = _montar_zip_dfp(
        tmp_path / "dfp_fb_2025.zip",
        2025,
        docs=[
            {"cnpj": cnpj1_fmt, "dt_refer": "2025-12-31", "dt_receb": "2026-03-20"},
            {"cnpj": cnpj2_fmt, "dt_refer": "2025-12-31", "dt_receb": "2026-03-20"},
        ],
        dre=[
            {
                "cnpj": cnpj1_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2024-01-01",
                "dt_fim": "2024-12-31",
                "conta": "3.11",
                "valor": "0",
            },
            {
                "cnpj": cnpj1_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2024-01-01",
                "dt_fim": "2024-12-31",
                "conta": "3.11.01",
                "valor": "150",
            },
            {
                "cnpj": cnpj1_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-12-31",
                "conta": "3.11",
                "valor": "0",
            },
            {
                "cnpj": cnpj1_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-12-31",
                "conta": "3.11.01",
                "valor": "150",
            },
            {
                "cnpj": cnpj2_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2024-01-01",
                "dt_fim": "2024-12-31",
                "conta": "3.11",
                "valor": "120",
            },
            {
                "cnpj": cnpj2_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-12-31",
                "conta": "3.11",
                "valor": "120",
            },
        ],
        bpp=[
            {
                "cnpj": cnpj1_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "PENÚLTIMO",
                "dt_fim": "2024-12-31",
                "conta": "2.07",
                "valor": "1000",
            },
            {
                "cnpj": cnpj1_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_fim": "2025-12-31",
                "conta": "2.07",
                "valor": "1000",
            },
            {
                "cnpj": cnpj2_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "PENÚLTIMO",
                "dt_fim": "2024-12-31",
                "conta": "2.08",
                "valor": "1000",
            },
            {
                "cnpj": cnpj2_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_fim": "2025-12-31",
                "conta": "2.08",
                "valor": "1000",
            },
        ],
        dfc=[],
        composicao=[],
    )
    zip24 = _montar_zip_dfp(
        tmp_path / "dfp_fb_2024.zip",
        2024,
        docs=[
            {"cnpj": cnpj1_fmt, "dt_refer": "2024-12-31", "dt_receb": "2025-03-20"},
            {"cnpj": cnpj2_fmt, "dt_refer": "2024-12-31", "dt_receb": "2025-03-20"},
        ],
        dre=[
            {
                "cnpj": cnpj1_fmt,
                "dt_refer": "2024-12-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2023-01-01",
                "dt_fim": "2023-12-31",
                "conta": "3.11.01",
                "valor": "150",
            },
            {
                "cnpj": cnpj2_fmt,
                "dt_refer": "2024-12-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2023-01-01",
                "dt_fim": "2023-12-31",
                "conta": "3.11",
                "valor": "120",
            },
        ],
        bpp=[
            {
                "cnpj": cnpj1_fmt,
                "dt_refer": "2024-12-31",
                "ordem": "PENÚLTIMO",
                "dt_fim": "2023-12-31",
                "conta": "2.07",
                "valor": "1000",
            },
            {
                "cnpj": cnpj2_fmt,
                "dt_refer": "2024-12-31",
                "ordem": "PENÚLTIMO",
                "dt_fim": "2023-12-31",
                "conta": "2.08",
                "valor": "1000",
            },
        ],
        dfc=[],
        composicao=[],
    )

    dados = cvm_dfp.campos_por_cnpj(
        [cnpj1_dig, cnpj2_dig],
        hoje=date(2026, 6, 1),
        zips=[("DFP", 2025, zip25), ("DFP", 2024, zip24)],
    )

    assert json.loads(dados[cnpj1_dig]["historico_roes"]) == [15.0, 15.0, 15.0]
    assert json.loads(dados[cnpj2_dig]["historico_roes"]) == [12.0, 12.0, 12.0]


def test_exercicio_fiscal_fora_de_31_12(tmp_path):
    cnpj_fmt = "44.444.444/0001-44"
    cnpj_dig = "44444444000144"

    zip26 = _montar_zip_dfp(
        tmp_path / "dfp_2026.zip",
        2026,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2026-03-31", "dt_receb": "2026-05-20"}],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-03-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2024-04-01",
                "dt_fim": "2025-03-31",
                "conta": "3.11",
                "valor": "120",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-03-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-04-01",
                "dt_fim": "2026-03-31",
                "conta": "3.11",
                "valor": "200",
            },
        ],
        bpp=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-03-31",
                "ordem": "PENÚLTIMO",
                "dt_fim": "2025-03-31",
                "conta": "2.03",
                "valor": "1000",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-03-31",
                "ordem": "ÚLTIMO",
                "dt_fim": "2026-03-31",
                "conta": "2.03",
                "valor": "1000",
            },
        ],
        dfc=[],
        composicao=[],
    )
    zip25 = _montar_zip_dfp(
        tmp_path / "dfp_2025_fiscal.zip",
        2025,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2025-03-31", "dt_receb": "2025-05-20"}],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-03-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2023-04-01",
                "dt_fim": "2024-03-31",
                "conta": "3.11",
                "valor": "100",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-03-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2024-04-01",
                "dt_fim": "2025-03-31",
                "conta": "3.11",
                "valor": "120",
            },
        ],
        bpp=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-03-31",
                "ordem": "PENÚLTIMO",
                "dt_fim": "2024-03-31",
                "conta": "2.03",
                "valor": "1000",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-03-31",
                "ordem": "ÚLTIMO",
                "dt_fim": "2025-03-31",
                "conta": "2.03",
                "valor": "1000",
            },
        ],
        dfc=[],
        composicao=[],
    )

    dados = cvm_dfp.campos_por_cnpj(
        [cnpj_dig],
        hoje=date(2026, 6, 1),
        zips=[("DFP", 2026, zip26), ("DFP", 2025, zip25)],
    )

    roes = json.loads(dados[cnpj_dig]["historico_roes"])
    assert roes == [10.0, 12.0, 20.0]


def test_coletar_grava_fundos_e_qualidade_usa_os_campos(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")
    monkeypatch.setattr(cvm_dfp, "mapa_cnpj", lambda: {"PETR4": "33000167000101"})
    monkeypatch.setattr(
        cvm_dfp,
        "campos_por_cnpj",
        lambda cnpjs, hoje=None: {
            "33000167000101": {
                "fluxo_caixa_operacional": 300000.0,
                "nro_acoes": 900,
                "historico_roes": "[10.0, 10.0, 13.33]",
                "cvm_data_ref": "2025-12-31",
                "cvm_dt_receb": "2026-03-25",
            }
        },
    )

    resumo = cvm_dfp.coletar(["PETR4"])

    assert resumo["ok"] == 1
    assert resumo["erros"] == []

    recentes = db.fundamentos_mais_recentes("PETR4")
    assert recentes["fluxo_caixa_operacional"]["valor"] == 300000.0
    assert recentes["nro_acoes"]["valor"] == 900
    assert recentes["historico_roes"]["valor"] == "[10.0, 10.0, 13.33]"
    assert recentes["cvm_data_ref"]["valor"] == "2025-12-31"
    assert recentes["cvm_dt_receb"]["valor"] == "2026-03-25"
    assert recentes["cvm_divergencias"]["valor"] == "[]"

    ativo = {
        "ticker": "PETR4",
        "roic": 15.0,
        "roe": 18.0,
        "margem_liquida": 14.0,
        "lucro_12m": 250000.0,
        "fluxo_caixa_operacional": recentes["fluxo_caixa_operacional"]["valor"],
        "historico_roes": recentes["historico_roes"]["valor"],
    }
    resultado = estrategias.qualidade_crescimento(ativo, estrategias.CONFIG_PADRAO)

    assert resultado["elegivel"] is True
    assert "conversao_caixa" not in resultado["indisponiveis"]
    assert "estabilidade_roe" not in resultado["indisponiveis"]
    assert "120.0%" in resultado["motivos"]["conversao_caixa"]
    assert "desvio dos ROEs:" in resultado["motivos"]["estabilidade_roe"]


def _montar_zip_itr(
    destino: Path,
    ano: int,
    docs: list[dict[str, str]],
    dfc: list[dict[str, str]],
    composicao: list[dict[str, str]],
    dre: list[dict[str, str]] | None = None,
    bpp: list[dict[str, str]] | None = None,
) -> Path:
    def _csv(cabecalho: str, linhas: list[str]) -> bytes:
        buf = io.StringIO()
        buf.write(cabecalho + "\n")
        for linha in linhas:
            buf.write(linha + "\n")
        return buf.getvalue().encode("latin-1")

    linhas_doc = [
        f"{d['cnpj']};{d['dt_refer']};{d.get('versao', '1')};{d.get('denom', 'CIA TESTE')};"
        f"00001;ITR;1;{d['dt_receb']}"
        for d in docs
    ]
    linhas_dfc = [
        f"{r['cnpj']};{r['dt_refer']};{r.get('versao', '1')};{r.get('denom', 'CIA TESTE')};"
        f"00001;DF Consolidado - DFC MI;REAL;MIL;{r['ordem']};{r['dt_ini']};{r['dt_fim']};"
        f"{r['conta']};{r.get('ds', 'Conta')};{r['valor']};S"
        for r in dfc
    ]
    linhas_comp = [
        f"{r['cnpj']};{r['dt_refer']};{r.get('versao', '1')};{r.get('denom', 'CIA TESTE')};"
        f"{r['total']};0;{r['total']};{r['tesouro']};0;{r['tesouro']}"
        for r in composicao
    ]

    with zipfile.ZipFile(destino, "w") as pacote:
        pacote.writestr(f"itr_cia_aberta_{ano}.csv", _csv(_CABECALHO_DOC, linhas_doc))
        pacote.writestr(
            f"itr_cia_aberta_DFC_MI_con_{ano}.csv",
            _csv(_CABECALHO_DFC, linhas_dfc),
        )
        pacote.writestr(
            f"itr_cia_aberta_composicao_capital_{ano}.csv",
            _csv(_CABECALHO_COMP, linhas_comp),
        )
        if dre is not None:
            linhas_dre = [
                f"{r['cnpj']};{r['dt_refer']};{r.get('versao', '1')};{r.get('denom', 'CIA TESTE')};"
                f"00001;DF Consolidado - DRE;REAL;MIL;{r['ordem']};{r['dt_ini']};{r['dt_fim']};"
                f"{r['conta']};{r.get('ds', 'Conta')};{r['valor']};S"
                for r in dre
            ]
            pacote.writestr(
                f"itr_cia_aberta_DRE_con_{ano}.csv",
                _csv(_CABECALHO_DRE, linhas_dre),
            )
        if bpp is not None:
            linhas_bpp = [
                f"{r['cnpj']};{r['dt_refer']};{r.get('versao', '1')};{r.get('denom', 'CIA TESTE')};"
                f"00001;DF Consolidado - BPP;REAL;MIL;{r['ordem']};{r['dt_fim']};"
                f"{r['conta']};{r.get('ds', 'Conta')};{r['valor']};S"
                for r in bpp
            ]
            pacote.writestr(
                f"itr_cia_aberta_BPP_con_{ano}.csv",
                _csv(_CABECALHO_BPP, linhas_bpp),
            )
    return destino


def test_itens_do_itr_entram_quando_dfp_esta_velho(tmp_path):
    cnpj_fmt = "33.000.167/0001-01"
    cnpj_dig = "33000167000101"
    zip25, _ = _zips_padrao(tmp_path, cnpj_fmt)
    zip_itr = _montar_zip_itr(
        tmp_path / "itr_2026.zip",
        2026,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2026-09-30", "dt_receb": "2026-11-10"}],
        dfc=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "ÚLTIMO",
                "dt_ini": "2026-01-01",
                "dt_fim": "2026-09-30",
                "conta": "6.01",
                "valor": "400",
            }
        ],
        composicao=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "total": "2000",
                "tesouro": "0",
            }
        ],
    )

    dados = cvm_dfp.campos_por_cnpj(
        [cnpj_fmt],
        hoje=date(2026, 12, 14),
        zips=[("DFP", 2025, zip25), ("ITR", 2026, zip_itr)],
    )

    assert cnpj_dig in dados
    campos = dados[cnpj_dig]
    assert campos["fluxo_caixa_operacional"] == pytest.approx(400_000.0)
    assert campos["nro_acoes"] == 2000
    assert campos["cvm_data_ref"] == "2026-09-30"
    assert campos["cvm_dt_receb"] == "2026-11-10"


def test_ajustar_escala_acoes():
    assert cvm_dfp.ajustar_escala_acoes(11026869, 11026900000) == 11026869000
    assert cvm_dfp.ajustar_escala_acoes(12888732761, 12888700000) == 12888732761
    assert cvm_dfp.ajustar_escala_acoes(None, 1) is None
    assert cvm_dfp.ajustar_escala_acoes(1000, None) == 1000


def test_coletar_normaliza_escala_do_nro_acoes(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")
    monkeypatch.setattr(cvm_dfp, "mapa_cnpj", lambda: {"PETR4": "33000167000101"})
    monkeypatch.setattr(
        cvm_dfp,
        "campos_por_cnpj",
        lambda cnpjs, hoje=None: {
            "33000167000101": {
                "nro_acoes": 900,
                "cvm_data_ref": "2026-09-30",
                "cvm_dt_receb": "2026-11-10",
            }
        },
    )
    ler_recentes = db.fundamentos_mais_recentes
    monkeypatch.setattr(
        db,
        "fundamentos_mais_recentes",
        lambda ticker: {"nro_acoes": {"valor": 900000.0}},
    )

    resumo = cvm_dfp.coletar(["PETR4"])

    assert resumo["ok"] == 1
    assert resumo["erros"] == []
    recentes = ler_recentes("PETR4")
    assert recentes["nro_acoes"]["valor"] == 900_000
    assert recentes["cvm_divergencias"]["valor"] == "[]"

    monkeypatch.setattr(
        db,
        "fundamentos_mais_recentes",
        lambda ticker: {"nro_acoes": {"valor": 1_000_000.0}},
    )
    resumo_div = cvm_dfp.coletar(["PETR4"])

    assert resumo_div["ok"] == 1
    assert resumo_div["erros"] == []
    recentes_div = ler_recentes("PETR4")
    assert recentes_div["nro_acoes"]["valor"] == 900_000
    assert json.loads(recentes_div["cvm_divergencias"]["valor"]) == [
        {
            "campo": "nro_acoes",
            "cvm": 900_000,
            "fundamentus": 1_000_000.0,
            "diferenca_pct": 10.0,
        }
    ]


def test_bpp_de_banco_escolhe_pl_pela_descricao(tmp_path):
    cnpj_fmt = "00.000.000/0001-91"
    cnpj_dig = "00000000000191"
    ordens = [
        ("ANTEPENÚLTIMO", "2023-01-01", "2023-12-31", "150"),
        ("PENÚLTIMO", "2024-01-01", "2024-12-31", "180"),
        ("ÚLTIMO", "2025-01-01", "2025-12-31", "200"),
    ]

    zip25 = _montar_zip_dfp(
        tmp_path / "dfp_banco_2025.zip",
        2025,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2025-12-31", "dt_receb": "2026-03-20"}],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": ordem,
                "dt_ini": dt_ini,
                "dt_fim": dt_fim,
                "conta": "3.11",
                "valor": lucro,
            }
            for ordem, dt_ini, dt_fim, lucro in ordens
        ],
        bpp=[
            item
            for ordem, _, dt_fim, _ in ordens
            for item in (
                {
                    "cnpj": cnpj_fmt,
                    "dt_refer": "2025-12-31",
                    "ordem": ordem,
                    "dt_fim": dt_fim,
                    "conta": "2.03",
                    "ds": "Provisões",
                    "valor": "500",
                },
                {
                    "cnpj": cnpj_fmt,
                    "dt_refer": "2025-12-31",
                    "ordem": ordem,
                    "dt_fim": dt_fim,
                    "conta": "2.07",
                    "ds": "Patrimônio Líquido Consolidado",
                    "valor": "1000",
                },
            )
        ],
        dfc=[],
        composicao=[],
    )

    dados = cvm_dfp.campos_por_cnpj(
        [cnpj_dig],
        hoje=date(2026, 6, 1),
        zips=[("DFP", 2025, zip25)],
    )

    roes = json.loads(dados[cnpj_dig]["historico_roes"])
    assert roes[-1] == 20.0
    assert roes == [15.0, 18.0, 20.0]

    assert (
        cvm_dfp._patrimonio_do_bpp(
            {
                "2.03": {"valor": 800.0, "descricao": "Patrimônio Líquido"},
                "2.08": {
                    "valor": 1000.0,
                    "descricao": "Patrimônio Líquido Consolidado",
                },
            }
        )
        == 1000.0
    )


def test_bpp_sem_descricao_usa_fallback_por_codigo(tmp_path):
    cnpj_fmt = "55.555.555/0001-55"
    cnpj_dig = "55555555000155"
    ordens = [
        ("ANTEPENÚLTIMO", "2023-01-01", "2023-12-31"),
        ("PENÚLTIMO", "2024-01-01", "2024-12-31"),
        ("ÚLTIMO", "2025-01-01", "2025-12-31"),
    ]

    zip25 = _montar_zip_dfp(
        tmp_path / "dfp_sem_desc_2025.zip",
        2025,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2025-12-31", "dt_receb": "2026-03-20"}],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": ordem,
                "dt_ini": dt_ini,
                "dt_fim": dt_fim,
                "conta": "3.11",
                "valor": "200",
            }
            for ordem, dt_ini, dt_fim in ordens
        ],
        bpp=[
            item
            for ordem, _, dt_fim in ordens
            for item in (
                {
                    "cnpj": cnpj_fmt,
                    "dt_refer": "2025-12-31",
                    "ordem": ordem,
                    "dt_fim": dt_fim,
                    "conta": "2.03",
                    "ds": "",
                    "valor": "1000",
                },
                {
                    "cnpj": cnpj_fmt,
                    "dt_refer": "2025-12-31",
                    "ordem": ordem,
                    "dt_fim": dt_fim,
                    "conta": "2.07",
                    "ds": "",
                    "valor": "2000",
                },
            )
        ],
        dfc=[],
        composicao=[],
    )

    dados = cvm_dfp.campos_por_cnpj(
        [cnpj_dig],
        hoje=date(2026, 6, 1),
        zips=[("DFP", 2025, zip25)],
    )

    assert json.loads(dados[cnpj_dig]["historico_roes"]) == [20.0, 20.0, 20.0]
    assert (
        cvm_dfp._patrimonio_do_bpp(
            {
                "2.03": {"valor": 0.0},
                "2.07": {"valor": 1000.0},
                "2.08": {"valor": 2000.0},
            }
        )
        == 1000.0
    )


def test_fluxo_e_lucro_ltm_com_itr_e_dfp_anterior(tmp_path):
    cnpj_fmt = "33.000.167/0001-01"
    cnpj_dig = "33000167000101"

    zip25 = _montar_zip_dfp(
        tmp_path / "dfp_ltm_2025.zip",
        2025,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2025-12-31", "dt_receb": "2026-03-25"}],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2024-01-01",
                "dt_fim": "2024-12-31",
                "conta": "3.11",
                "valor": "80",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-12-31",
                "conta": "3.11",
                "valor": "100",
            },
        ],
        bpp=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_fim": "2025-12-31",
                "conta": "2.03",
                "ds": "Patrimônio Líquido Consolidado",
                "valor": "1000",
            }
        ],
        dfc=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-12-31",
                "conta": "6.01",
                "valor": "250",
            }
        ],
        composicao=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "total": "1000",
                "tesouro": "0",
            }
        ],
    )
    zip26 = _montar_zip_itr(
        tmp_path / "itr_ltm_2026.zip",
        2026,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2026-09-30", "dt_receb": "2026-11-10"}],
        dfc=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-09-30",
                "conta": "6.01",
                "valor": "200",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "ÚLTIMO",
                "dt_ini": "2026-01-01",
                "dt_fim": "2026-09-30",
                "conta": "6.01",
                "valor": "300",
            },
        ],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-09-30",
                "conta": "3.11",
                "valor": "60",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "ÚLTIMO",
                "dt_ini": "2026-01-01",
                "dt_fim": "2026-09-30",
                "conta": "3.11",
                "valor": "90",
            },
        ],
        bpp=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "ÚLTIMO",
                "dt_fim": "2026-09-30",
                "conta": "2.03",
                "ds": "Patrimônio Líquido Consolidado",
                "valor": "1100",
            }
        ],
        composicao=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "total": "1000",
                "tesouro": "0",
            }
        ],
    )

    dados = cvm_dfp.campos_por_cnpj(
        [cnpj_fmt],
        hoje=date(2026, 12, 14),
        zips=[("DFP", 2025, zip25), ("ITR", 2026, zip26)],
    )

    campos = dados[cnpj_dig]
    assert campos["fluxo_caixa_operacional"] == pytest.approx(350_000.0)
    assert campos["fluxo_caixa_janela"] == "LTM"
    assert campos["cvm_lucro_12m"] == pytest.approx(130_000.0)
    assert campos["cvm_lucro_janela"] == "LTM"
    assert campos["cvm_patrimonio_liquido"] == pytest.approx(1_100_000.0)
    assert campos["cvm_roe_12m"] == pytest.approx(130_000.0 / 1_100_000.0 * 100.0)
    assert campos["cvm_data_ref"] == "2026-09-30"
    assert campos["cvm_dt_receb"] == "2026-11-10"


def test_ltm_cai_para_ytd_sem_anterior(tmp_path):
    cnpj_fmt = "33.000.167/0001-01"
    cnpj_dig = "33000167000101"

    zip25 = _montar_zip_dfp(
        tmp_path / "dfp_ytd_2025.zip",
        2025,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2025-12-31", "dt_receb": "2026-03-25"}],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-12-31",
                "conta": "3.11",
                "valor": "100",
            }
        ],
        bpp=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_fim": "2025-12-31",
                "conta": "2.03",
                "ds": "Patrimônio Líquido Consolidado",
                "valor": "1000",
            }
        ],
        dfc=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2025-12-31",
                "ordem": "ÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-12-31",
                "conta": "6.01",
                "valor": "250",
            }
        ],
        composicao=[],
    )
    zip26_sem_pen = _montar_zip_itr(
        tmp_path / "itr_ytd_sem_pen_2026.zip",
        2026,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2026-09-30", "dt_receb": "2026-11-10"}],
        dfc=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "ÚLTIMO",
                "dt_ini": "2026-01-01",
                "dt_fim": "2026-09-30",
                "conta": "6.01",
                "valor": "300",
            }
        ],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "ÚLTIMO",
                "dt_ini": "2026-01-01",
                "dt_fim": "2026-09-30",
                "conta": "3.11",
                "valor": "90",
            }
        ],
        bpp=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "ÚLTIMO",
                "dt_fim": "2026-09-30",
                "conta": "2.03",
                "ds": "Patrimônio Líquido Consolidado",
                "valor": "1100",
            }
        ],
        composicao=[],
    )

    dados = cvm_dfp.campos_por_cnpj(
        [cnpj_fmt],
        hoje=date(2026, 12, 14),
        zips=[("DFP", 2025, zip25), ("ITR", 2026, zip26_sem_pen)],
    )
    campos = dados[cnpj_dig]
    assert campos["fluxo_caixa_operacional"] == pytest.approx(300_000.0)
    assert campos["fluxo_caixa_janela"] == "YTD"
    assert campos["cvm_lucro_12m"] == pytest.approx(90_000.0)
    assert campos["cvm_lucro_janela"] == "YTD"

    zip26_com_pen = _montar_zip_itr(
        tmp_path / "itr_ytd_sem_dfp_2026.zip",
        2026,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": "2026-09-30", "dt_receb": "2026-11-10"}],
        dfc=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "PENÚLTIMO",
                "dt_ini": "2025-01-01",
                "dt_fim": "2025-09-30",
                "conta": "6.01",
                "valor": "200",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": "2026-09-30",
                "ordem": "ÚLTIMO",
                "dt_ini": "2026-01-01",
                "dt_fim": "2026-09-30",
                "conta": "6.01",
                "valor": "300",
            },
        ],
        composicao=[],
    )
    dados_sem_dfp = cvm_dfp.campos_por_cnpj(
        [cnpj_fmt],
        hoje=date(2026, 12, 14),
        zips=[("ITR", 2026, zip26_com_pen)],
    )
    assert dados_sem_dfp[cnpj_dig]["fluxo_caixa_operacional"] == pytest.approx(300_000.0)
    assert dados_sem_dfp[cnpj_dig]["fluxo_caixa_janela"] == "YTD"


def test_comparar_fundamentos():
    assert cvm_dfp.comparar_fundamentos(
        {"nro_acoes": 11026869},
        {"nro_acoes": 11026900000},
    ) == []

    div_acoes = cvm_dfp.comparar_fundamentos(
        {"nro_acoes": 1000},
        {"nro_acoes": 1500},
    )
    assert len(div_acoes) == 1
    assert div_acoes[0]["campo"] == "nro_acoes"
    assert div_acoes[0]["cvm"] == 1000
    assert div_acoes[0]["fundamentus"] == 1500
    assert div_acoes[0]["diferenca_pct"] == pytest.approx(33.33, abs=0.01)

    div_lucro = cvm_dfp.comparar_fundamentos(
        {"cvm_lucro_12m": 100_000},
        {"lucro_12m": 80_000},
    )
    assert div_lucro == [
        {
            "campo": "lucro_12m",
            "cvm": 100_000.0,
            "fundamentus": 80_000.0,
            "diferenca_pct": 25.0,
        }
    ]

    assert cvm_dfp.comparar_fundamentos(
        {"cvm_patrimonio_liquido": 1_000_000},
        {"patrimonio_liquido": 1_000_000},
    ) == []

    div_roe = cvm_dfp.comparar_fundamentos(
        {"cvm_roe_12m": 15},
        {"roe": 10},
    )
    assert div_roe == [
        {
            "campo": "roe",
            "cvm": 15.0,
            "fundamentus": 10.0,
            "diferenca_pct": 50.0,
        }
    ]

    assert cvm_dfp.comparar_fundamentos(
        {
            "nro_acoes": 1000,
            "cvm_lucro_12m": 100_000,
            "cvm_patrimonio_liquido": 1_000_000,
            "cvm_roe_12m": 15,
        },
        {},
    ) == []

    multi = cvm_dfp.comparar_fundamentos(
        {
            "nro_acoes": 1000,
            "cvm_lucro_12m": 100_000,
            "cvm_roe_12m": 15,
        },
        {
            "nro_acoes": 1500,
            "lucro_12m": 80_000,
            "roe": 10,
        },
    )
    assert [item["campo"] for item in multi] == ["lucro_12m", "nro_acoes", "roe"]


def _montar_zip_historico(
    destino: Path,
    ano: int,
    cnpj_fmt: str,
    lucro: str,
    pl: str,
) -> Path:
    dt_refer = f"{ano}-12-31"
    dt_receb = f"{ano + 1}-03-20"
    dt_ini = f"{ano}-01-01"
    return _montar_zip_dfp(
        destino,
        ano,
        docs=[{"cnpj": cnpj_fmt, "dt_refer": dt_refer, "dt_receb": dt_receb}],
        dre=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": dt_refer,
                "ordem": "ÚLTIMO",
                "dt_ini": dt_ini,
                "dt_fim": dt_refer,
                "conta": "3.01",
                "valor": "1000",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": dt_refer,
                "ordem": "ÚLTIMO",
                "dt_ini": dt_ini,
                "dt_fim": dt_refer,
                "conta": "3.05",
                "valor": "300",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": dt_refer,
                "ordem": "ÚLTIMO",
                "dt_ini": dt_ini,
                "dt_fim": dt_refer,
                "conta": "3.11",
                "valor": lucro,
            },
        ],
        bpp=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": dt_refer,
                "ordem": "ÚLTIMO",
                "dt_fim": dt_refer,
                "conta": "2.03",
                "ds": "Patrimônio Líquido Consolidado",
                "valor": pl,
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": dt_refer,
                "ordem": "ÚLTIMO",
                "dt_fim": dt_refer,
                "conta": "2.01.04",
                "valor": "50",
            },
            {
                "cnpj": cnpj_fmt,
                "dt_refer": dt_refer,
                "ordem": "ÚLTIMO",
                "dt_fim": dt_refer,
                "conta": "2.02.01",
                "valor": "100",
            },
        ],
        dfc=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": dt_refer,
                "ordem": "ÚLTIMO",
                "dt_ini": dt_ini,
                "dt_fim": dt_refer,
                "conta": "6.01",
                "valor": "150",
            }
        ],
        composicao=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": dt_refer,
                "total": "1000",
                "tesouro": "0",
            }
        ],
        bpa=[
            {
                "cnpj": cnpj_fmt,
                "dt_refer": dt_refer,
                "ordem": "ÚLTIMO",
                "dt_fim": dt_refer,
                "conta": "1.01.01",
                "valor": "80",
            }
        ],
    )


def test_historico_dfp_snapshots_e_pit(tmp_path):
    cnpj_fmt = "33.000.167/0001-01"
    cnpj_dig = "33000167000101"
    zip23 = _montar_zip_historico(tmp_path / "dfp_2023.zip", 2023, cnpj_fmt, "100", "400")
    zip24 = _montar_zip_historico(tmp_path / "dfp_2024.zip", 2024, cnpj_fmt, "120", "500")
    zip25 = _montar_zip_historico(tmp_path / "dfp_2025.zip", 2025, cnpj_fmt, "140", "700")
    zips = [("DFP", 2023, zip23), ("DFP", 2024, zip24), ("DFP", 2025, zip25)]

    resultado = cvm_dfp.historico_dfp(
        [cnpj_fmt],
        [2023, 2024, 2025],
        hoje=date(2026, 12, 14),
        zips=zips,
        referencias_acoes={cnpj_dig: 1000},
    )

    snaps = resultado[cnpj_dig]
    assert [s["dt_receb"] for s in snaps] == ["2024-03-20", "2025-03-20", "2026-03-20"]

    ultimo = snaps[2]["campos"]
    assert ultimo["lucro_12m"] == 140_000
    assert ultimo["receita_12m"] == 1_000_000
    assert ultimo["ebit_12m"] == 300_000
    assert ultimo["patrimonio_liquido"] == 700_000
    assert ultimo["divida_bruta"] == 150_000
    assert ultimo["caixa"] == 80_000
    assert ultimo["fluxo_caixa_operacional"] == 150_000
    assert ultimo["nro_acoes"] == 1000
    assert ultimo["lpa"] == pytest.approx(140.0)
    assert ultimo["vpa_calculado"] == pytest.approx(700.0)
    assert ultimo["roe"] == pytest.approx(20.0)
    assert ultimo["margem_liquida"] == pytest.approx(14.0)
    assert ultimo["margem_ebit"] == pytest.approx(30.0)
    assert ultimo["roic"] == pytest.approx(300_000 / (700_000 + 150_000 - 80_000) * 100)
    assert ultimo["cvm_data_ref"] == "2025-12-31"

    assert "historico_roes" not in snaps[0]["campos"]
    assert "historico_roes" not in snaps[1]["campos"]
    assert json.loads(ultimo["historico_roes"]) == [25.0, 24.0, 20.0]

    filtrado = cvm_dfp.historico_dfp(
        [cnpj_fmt],
        [2023, 2024, 2025],
        hoje=date(2025, 12, 31),
        zips=zips,
        referencias_acoes={cnpj_dig: 1000},
    )
    assert [s["dt_receb"] for s in filtrado[cnpj_dig]] == ["2024-03-20", "2025-03-20"]


def test_historico_dfp_normaliza_acoes_por_referencia(tmp_path):
    cnpj_fmt = "33.000.167/0001-01"
    cnpj_dig = "33000167000101"
    zip25 = _montar_zip_historico(tmp_path / "dfp_2025.zip", 2025, cnpj_fmt, "140", "700")

    resultado = cvm_dfp.historico_dfp(
        [cnpj_fmt],
        [2025],
        hoje=date(2026, 12, 14),
        zips=[("DFP", 2025, zip25)],
        referencias_acoes={cnpj_dig: 1_000_000},
    )

    assert resultado[cnpj_dig][0]["campos"]["nro_acoes"] == 1_000_000


def test_coletar_historico_grava(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "invest.db")
    monkeypatch.setattr(cvm_dfp, "mapa_cnpj", lambda: {"PETR4": "33000167000101"})
    monkeypatch.setattr(
        db,
        "fundamentos_mais_recentes",
        lambda ticker: {"nro_acoes": {"valor": 1_000_000}},
    )

    capturado: dict[str, object] = {}

    def _fake_historico(cnpjs, anos, hoje=None, zips=None, referencias_acoes=None):
        capturado["referencias_acoes"] = referencias_acoes
        return {
            "33000167000101": [
                {
                    "dt_refer": "2025-12-31",
                    "dt_receb": "2026-03-20",
                    "campos": {
                        "lucro_12m": 140_000.0,
                        "patrimonio_liquido": 700_000.0,
                        "roe": 20.0,
                        "nro_acoes": 1_000_000,
                        "historico_roes": "[25.0, 24.0, 20.0]",
                        "cvm_data_ref": "2025-12-31",
                    },
                }
            ]
        }

    monkeypatch.setattr(cvm_dfp, "historico_dfp", _fake_historico)

    resumo = cvm_dfp.coletar_historico(
        ["PETR4"],
        hoje=date(2026, 12, 14),
        anos=[2025],
    )

    assert resumo["total"] == 1
    assert resumo["ok"] == 1
    assert resumo["sem_dado"] == 0
    assert resumo["snapshots"] == 1
    assert resumo["gravados"] > 0
    assert resumo["anos"] == [2025]
    assert resumo["erros"] == []
    assert capturado["referencias_acoes"] == {"33000167000101": 1_000_000}

    linhas = db.consultar(
        "SELECT dt_refer, dt_receb, campo, valor, fonte FROM fundamentos_historicos WHERE ticker = 'PETR4'"
    )
    por_campo = {linha["campo"]: linha for linha in linhas}
    assert set(por_campo) == {
        "lucro_12m",
        "patrimonio_liquido",
        "roe",
        "nro_acoes",
        "historico_roes",
        "cvm_data_ref",
    }
    assert por_campo["lucro_12m"]["valor"] == 140_000.0
    assert por_campo["historico_roes"]["valor"] == "[25.0, 24.0, 20.0]"
    assert por_campo["cvm_data_ref"]["valor"] == "2025-12-31"
    assert por_campo["lucro_12m"]["dt_refer"] == "2025-12-31"
    assert por_campo["lucro_12m"]["dt_receb"] == "2026-03-20"
    assert por_campo["lucro_12m"]["fonte"] == "cvm_dfp"
