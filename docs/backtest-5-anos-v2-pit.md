# Backtest v2 (PIT Rigoroso) — FATORIUM vs Ibovespa (2021–2026)

> **Estudo quantitativo informativo.** Não é recomendação de investimento nem consultoria regulada pela CVM/Anbima. Retorno passado não garante retorno futuro.

## Por que existe uma v2? (Histórico de transparência)

A primeira versão deste estudo ([backtest-5-anos.md](backtest-5-anos.md), preservada como histórico) obteve **+99,4%** na B3 (> R\$ 1M/dia) e **+89,1%** no IBOV contra **+53,8%** do Ibovespa. Em seguida, submetemos a v1 a uma **auditoria forense agressiva contra *look-ahead bias* e indisciplina *point-in-time* (PIT)** ([auditoria-pit-v1.md](auditoria-pit-v1.md)), que expôs duas falhas críticas na simulação inicial:

1. **Viés de sobrevivência e seleção ex-post:** o universo da v1 usava a lista de ativos líquidos em `dez/2026`, deixando de fora **185 companhias canceladas** e **12 suspensas** desde 2021.
2. **Base acionária estática de 2026:** o cálculo de `LPA`, `VPA` e `EV` usava o número de ações de `dez/2026` retroativamente (contaminando `46` de `201` empresas em mais de 25% por diluições/recompras não ajustadas por *splits*).

Esta **v2** corrige todos os vieses corrigíveis usando **apenas fontes públicas gratuitas** (B3 `COTAHIST`, CVM Dados Abertos e Yahoo Finance) para medir quanto do *alpha* do FATORIUM sobrevive em condições reais.

---

## 1. O Que Mudou da v1 para a v2

1. **Universo histórico sem sobrevivência (`COTAHIST_A2020..2026`):** `335` ações/units que atingiram `>= R$ 1M/dia` em qualquer data entre 2021 e 2026 — incluindo **92 companhias deslistadas, incorporadas ou encerradas** antes de dez/2026 (`CIEL3`, `ENBR3`, `AESB3`, `BRFS3`, `ARZZ3`, `SOMA3`, `CRFB3`, `JBSS3`, `BIDI11`, `CCRO3`, `GOLL4`, etc.).
2. **Base acionária histórica da CVM (`composicao_capital` 2016–2026):** `MarketCap`, `LPA`, `VPA`, `P/L`, `P/VP` e `EV` calculados na data `d` com o preço nominal do `COTAHIST` × ações líquidas da época (`QT_ACAO_TOTAL_CAP_INTEGR - QT_ACAO_TOTAL_TESOURO`), eliminando o congelamento de 2026.
3. **Balanços limpos (`ITR 2016–2026` + `DFP 2016–2025`):** `crescimento_receita_5a` subiu de `0,5%` para `67,9%–76,9%` de cobertura a partir de jun/2022; suporte a ano fiscal `!= 31/12` (`RAIZ4`, `SMTO3`, `AGRO3`, `CAML3`, `TEND3`); e teto de *staleness* de **210 dias** (`0` balanços vencidos).
4. **Higiene de execução e carteira:** execução em **`T+1 open`**, janelas móveis de **365 dias** para dividendos (sem distorção de ano parcial em junho), **deduplicação por emissor** (máx. 1 classe por empresa no Top 10), liquidação automática de papéis deslistados no último fechamento `COTAHIST`, custos de **20 bps** (e **10 bps** para comparação direta) + cenário **pós-IR**.
5. **Teste *multi-start* em 6 trilhas semestrais paralelas:** `Jun/Dez`, `Jul/Jan`, `Ago/Fev`, `Set/Mar`, `Out/Abr` e `Nov/Mai`.

---

## 2. Comparação Direta: v1 (com vieses) vs v2 (PIT Rigoroso)

| Métrica (5 anos, B3 > R\$ 1M/dia) | Backtest v1 (`Jun/Dez`, 10 bps) | Backtest v2 (`Jun/Dez`, 20 bps) | Backtest v2 (Média 6 Trilhas, 20 bps) |
|---|---:|---:|---:|
| **Ibovespa (`^BVSP`)** | +53,8% | +54,7% | **+49,4%** |
| **Universo B3 Equal-Weight** | +14,6% | +5,9% | **+11,3%** |
| **Consolidado 9 Listas (c/ `trend_template`)** | +76,2% | +62,9% | **+63,5%** *(10 bps: +65,5%)* |
| **Consolidado 8 Listas (s/ `trend_template`)** | +99,4% | +74,3% | **+74,7%** *(10 bps: +76,5%)* |
| **Consolidado 8 Listas pós-IR (20 bps + IR)** | — | +60,4% | **+59,9%** |

```mermaid
xychart-beta horizontal
    title "Backtest v2 (Média 6 Trilhas, 2021–2026) — %"
    x-axis ["B3 335 (EW)", "Ibovespa", "8L pós-IR", "Cons. 9L", "Cons. 8L"]
    y-axis "Retorno (%)" 0 --> 85
    bar [11.3, 49.4, 59.9, 63.5, 74.7]
```

*Legenda: `EW` = pesos iguais · `9L` = Consolidado 9 listas (c/ `trend_template`) · `8L` = Consolidado 8 listas (s/ `trend_template`, só fundamentalista + proventos).*

> [!TIP]
> **Veredito:** Cerca de **23–25 p.p.** do `+99,4%` da v1 vinham dos vieses (sobrevivência, diluições não ajustadas, `T+0`, duplicatas ON/PN e custo de 10 vs 20 bps). Mesmo após remover tudo isso, o **Consolidado 8 Listas** manteve **+74,7%** na média das 6 trilhas (**+25,4 p.p. acima do Ibovespa** e **+63,4 p.p. acima da média das 335 ações da B3**), batendo o índice em **6 de 6 trilhas de calendário**.

---

## 3. Robustez de Calendário — 6 Trilhas Semestrais (`2021–2026`, 20 bps, `T+1 open`)

| Trilha | Ibovespa (`^BVSP`) | B3 `COTAHIST` EW | Cons. 9L (c/ Trend) | Cons. 8L (s/ Trend) | 8L pós-IR | Alpha 9L | Alpha 8L |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Jun/Dez** | +54,7% | +5,9% | +62,9% | **+74,3%** | +60,4% | +8,1 p.p. | **+19,6 p.p.** |
| **Jul/Jan** | +59,6% | +12,7% | **+112,6%** | +93,3% | +77,6% | **+53,0 p.p.** | **+33,7 p.p.** |
| **Ago/Fev** | +47,3% | +3,9% | +62,1% | **+74,3%** | +60,5% | +14,8 p.p. | **+27,0 p.p.** |
| **Set/Mar** | +43,4% | +24,1% | +54,0% | **+74,7%** | +60,1% | +10,6 p.p. | **+31,3 p.p.** |
| **Out/Abr** | +36,2% | +11,8% | +36,6% | **+54,2%** | +39,3% | +0,4 p.p. | **+18,0 p.p.** |
| **Nov/Mai** | +55,0% | +9,5% | +52,7% | **+77,6%** | +61,2% | -2,3 p.p. | **+22,6 p.p.** |
| **Média (6 trilhas)** | **+49,4%** | **+11,3%** | **+63,5%** | **+74,7%** | **+59,9%** | **+14,1 p.p.** | **+25,4 p.p.** |
| **Mediana (6 trilhas)** | +51,0% | +10,7% | +58,1% | **+74,5%** | +60,4% | — | — |

---

## 4. As 10 Carteiras da Trilha 1 (`Jun/Dez`) — Consolidado 8 Listas v2 (Deduplicado por Emissor)

| Safra | Execução (`T+1 open`) | Top 10 Consolidado 8L v2 (10% cada) | Carteira | IBOV | Alpha |
|---|---|---|---:|---:|---:|
| **S01** | `14/12/2021 → 02/06/2022` | TAEE3(8L:83), CSMG3(8L:70), CPLE3(8L:68), VBBR3(8L:67), SAPR11(8L:54), SYNE3(8L:33), VALE3(7L:89), RANI3(7L:87), GOAU3(7L:82), GGBR3(7L:79) | **+8,2%** | +5,3% | **+3,0 p.p.** |
| **S02** | `02/06/2022 → 02/12/2022` | SYNE3(8L:90), CPLE3(8L:68), CSMG3(8L:65), SAPR3(8L:56), TUPY3(8L:48), RANI3(7L:91), VALE3(7L:89), CMIG4(7L:89), TAEE4(7L:85), GGBR3(7L:84) | **+6,0%** | -0,4% | **+6,4 p.p.** |
| **S03** | `02/12/2022 → 02/06/2023` | SYNE3(8L:90), TAEE4(8L:77), VALE3(8L:77), DXCO3(8L:66), CYRE3(8L:59), CSMG3(8L:58), SAPR11(8L:53), RANI3(7L:90), CMIG4(7L:89), CSUD3(7L:86) | **+11,0%** | +0,6% | **+10,4 p.p.** |
| **S04** | `02/06/2023 → 04/12/2023` | VALE3(8L:85), CMIG4(79), POSI3(74), CSMG3(67), DXCO3(53), JHSF3(50), SAPR4(49), LAVV3(45), MTRE3(25), RANI3(7L:92) | +6,4% | **+12,7%** | -6,2 p.p. |
| **S05** | `04/12/2023 → 04/06/2024` | VALE3(8L:85), GOAU4(77), CSMG3(77), GGBR3(65), POSI3(63), ROMI3(60), DXCO3(55), LAVV3(55), SAPR11(52), MTRE3(41) | **+3,8%** | -3,9% | **+7,7 p.p.** |
| **S06** | `04/06/2024 → 03/12/2024` | CMIG4(8L:91), VALE3(84), RANI3(80), PETR4(79), CSMG3(78), ALLD3(74), GOAU4(73), GGBR3(68), LAVV3(63), JHSF3(61) | **+11,5%** | +3,6% | **+7,9 p.p.** |
| **S07** | `03/12/2024 → 03/06/2025` | CMIG4(8L:90), SYNE3(86), LAVV3(73), CSMG3(71), POSI3(71), ETER3(66), JHSF3(66), AURE3(62), VVEO3(61), GOAU4(60) | -2,5% | **+9,0%** | -11,6 p.p. |
| **S08** | `03/06/2025 → 02/12/2025` | CMIG4(8L:92), SYNE3(89), RANI3(81), VALE3(79), JHSF3(72), CSMG3(71), ISAE4(63), GOAU4(56), MTRE3(46), POSI3(42) | **+24,7%** | +17,1% | **+7,6 p.p.** |
| **S09** | `02/12/2025 → 02/06/2026` | SYNE3(8L:83), RANI3(82), VALE3(67), ARML3(65), RECV3(60), VLID3(52), GOAU4(51), VBBR3(50), ISAE4(48), MTRE3(45) | +2,4% | **+8,1%** | -5,8 p.p. |
| **S10** | `02/06/2026 → 02/12/2026` | VULC3(8L:90), ALLD3(89), CSUD3(81), ARML3(75), SYNE3(72), RANI3(71), VLID3(58), SHUL4(53), AZZA3(52), VALE3(51) | -1,0% | **-0,9%** | -0,1 p.p. |
| *S11 (parcial)* | `02/12/2026 → 11/12/2026` | VULC3(8L:84), CMIG4(82), CSUD3(81), PLPL3(78), POMO3(70), SYNE3(70), LAVV3(69), RANI3(61), DEXP3(55), PGMN3(53) | -5,4% | **-4,3%** | -1,1 p.p. |

---

## 5. Limitações Residuais (o que não é possível sem base paga / ENET)

- **Sobrescrita de `VERSAO = 1` na CVM:** os ZIPs anuais da CVM continuam mantendo apenas a última versão de cada `DT_REFER`; aplicamos teto de *staleness* de `210 dias`, mas reapresentações dentro de `DT_RECEB <= d` ainda refletem números retificados.
- **Dividendos de papéis deslistados:** o Yahoo Finance retornou `404` para `78` tickers antigos do `COTAHIST`; para esses papéis o retorno conta a valorização nominal sem proventos em dinheiro (conservador contra a estratégia).
- **`upside_consenso` (MSN):** segue fora por ausência de histórico de 5 anos.
