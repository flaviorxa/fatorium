# Backtest de 5 Anos (v1 — Histórico) — FATORIUM vs Ibovespa (2021–2026)

> [!NOTE]
> **Registro histórico (v1):** Esta foi a primeira versão do estudo, mantida para transparência. Após uma auditoria forense contra *look-ahead bias* e indisciplina *point-in-time* ([auditoria-pit-v1.md](auditoria-pit-v1.md)), que identificou inflação por viés de sobrevivência e base acionária estática de 2026, publicamos o **[Backtest v2 (PIT Rigoroso)](backtest-5-anos-v2-pit.md)** com `COTAHIST` da B3 (335 ações, incluindo 92 deslistadas), `composicao_capital` histórica, `T+1 open` e 6 trilhas paralelas de calendário.

> **Estudo quantitativo informativo.** Não é recomendação de investimento nem consultoria regulada pela CVM/Anbima. Retorno passado não garante retorno futuro.

Este estudo testa, em janela de **5 anos** (`13/12/2021` a `11/12/2026`), o desempenho do **Ranking Consolidado Top 10** do [FATORIUM](https://github.com/flaviorxa/fatorium) contra o **Ibovespa (`^BVSP`)** com rebalanceamento **semestral** (10 carteiras completas de 6 meses), pesos iguais (`10%` por ação), custo operacional de `10 bps` (`0,10%`) por giro e acúmulo de proventos na `data_ex`.

Para eliminar viés de seleção de carteira pessoal, o motor foi testado sobre **três universos 100% públicos e reprodutíveis**:
1. **Toda a B3 líquida (`> R$ 1M/dia`):** **205 ações** brasileiras com liquidez média diária (`Liq.2meses`) acima de R$ 1 milhão.
2. **Ibovespa (76 ações):** composição oficial do índice na B3 em `14/12/2026`.
3. **Lista de exemplo do repositório (`config/universo.md`):** **14 ações** padrão incluídas no projeto aberto.

### O que são o Consolidado de 9 listas e o de 8 listas
- **Consolidado 9 listas (c/ `trend_template`):** combina as **8 estratégias fundamentalistas e de proventos** (`magic_formula`, `earnings_yield`, `pl_roe`, `graham`, `bazin`, `dividendos`, `regularidade_proventos` e `qualidade`) mais o filtro técnico **`trend_template`** (critérios de tendência de preço sobre médias móveis).
- **Consolidado 8 listas (s/ `trend_template`):** exatamente o mesmo Ranking Consolidado, mas **removendo o `trend_template`** para medir o desempenho puro de **valor + qualidade + proventos**.

*(Nota: a estratégia `upside_consenso` do MSN não entra no backtest histórico de 5 anos por não possuir base pública histórica de preços-alvo.)*

---

## 1. Resumo Comparativo (5 Anos: `13/12/2021 → 11/12/2026`)

| Universo / Estratégia | Retorno 5a | CAGR | Volatilidade | Drawdown Máx. | Períodos > IBOV |
|---|---:|---:|---:|---:|---:|
| **Ibovespa (`^BVSP`)** | **+53,8%** | **9,0% a.a.** | 18,7% | 21,5% | — |
| **B3 > R$ 1M (205 ações) — Equal-Weight** | +14,6% | 2,8% a.a. | 23,6% | 31,2% | 2/11 |
| **B3 > R$ 1M — Consolidado 9 listas (c/ `trend_template`)** | **+76,2%** | **12,0% a.a.** | 21,4% | 26,6% | **6/11** |
| B3 > R$ 1M — Consolidado 9 listas (0 bps bruto) | +78,3% | 12,3% a.a. | 21,4% | 26,5% | 6/11 |
| B3 > R$ 1M — Consolidado 9 listas (liq. dinâmica >= R$ 1M na data) | +82,6% | 12,8% a.a. | 22,0% | 26,6% | 6/11 |
| **B3 > R$ 1M — Consolidado 8 listas (s/ `trend_template`)** | **+99,4%** | **14,8% a.a.** | 23,0% | 27,9% | **5/11** |
| B3 > R$ 1M — Consolidado 8 listas (0 bps bruto) | +101,5% | 15,1% a.a. | 23,0% | 27,9% | 5/11 |
| B3 > R$ 1M — Consolidado 8 listas (liq. dinâmica >= R$ 1M na data) | +85,3% | 13,1% a.a. | 23,1% | 27,9% | 5/11 |
| **IBOV (76 ações) — Equal-Weight** | +52,6% | 8,8% a.a. | 21,9% | 27,5% | 3/11 |
| **IBOV — Consolidado 9 listas (c/ `trend_template`)** | **+65,3%** | **10,6% a.a.** | 22,6% | 34,1% | **7/11** |
| **IBOV — Consolidado 8 listas (s/ `trend_template`)** | **+89,1%** | **13,6% a.a.** | 22,2% | 32,6% | **7/11** |
| **Exemplo do Repo (`config/universo.md`, 14 ações) — Top 10 (9L)** | **+118,7%** | **17,0% a.a.** | 15,2% | 17,6% | **9/11** |
| **Exemplo do Repo (`config/universo.md`, 14 ações) — Top 10 (8L)** | **+112,0%** | **16,2% a.a.** | 14,8% | 16,4% | **8/11** |

```mermaid
xychart-beta horizontal
    title "Retorno Acumulado em 5 Anos (2021–2026) — %"
    x-axis ["B3 205 (EW)", "IBOV 76 (EW)", "Ibovespa", "IBOV 9L", "B3 9L", "IBOV 8L", "B3 8L"]
    y-axis "Retorno (%)" 0 --> 110
    bar [14.6, 52.6, 53.8, 65.3, 76.2, 89.1, 99.4]
```

*Legenda: `EW` = pesos iguais · `9L` = Consolidado 9 listas (c/ `trend_template`) · `8L` = Consolidado 8 listas (s/ `trend_template`).*

---

## 2. Principais Achados

1. **Alpha consistente mesmo em um ciclo difícil para a bolsa ampla:**
   Nos últimos 5 anos, comprar em pesos iguais todas as **205 ações líquidas da B3 (> R$ 1M/dia)** rendeu apenas **+14,6%** (**2,8% a.a.**). Aplicando o **Ranking Consolidado Top 10** do FATORIUM sobre esse mesmo universo, o retorno subiu para **+76,2%** (com `trend_template`) e **+99,4%** (sem `trend_template`), superando o **Ibovespa (+53,8%)** em **+22,4 p.p.** e **+45,6 p.p.**, respectivamente.
2. **O núcleo do FATORIUM é Valor + Proventos (`trend_template` depende do universo):**
   Em universos abertos (**IBOV 76** e **B3 > R$ 1M**), retirar o `trend_template` aumentou o retorno composto em **+23,8 p.p.** e **+23,2 p.p.**: em listas abertas, o filtro técnico tende a promover papéis cíclicos ou de *turnaround* logo após ralis curtos que depois devolvem a alta. Já em listas previamente curadas por qualidade/dividendos (como a lista de exemplo de 14 ações), o filtro técnico atuou bem como critério de *timing* (**+118,7%** vs **+112,0%**).
3. **O Consolidado reduz o risco de depender de uma única estratégia:**
   Na B3 > R$ 1M, estratégias isoladas oscilaram entre **+24,6%** (`qualidade`) e **+104,2%** (`graham`), e no IBOV entre **+34,3%** (`magic_formula`) e **+118,2%** (`dividendos`). O **Consolidado** combinou os sinais por percentil de posição e entregou retorno superior ao Ibovespa nos dois universos.
4. **Comportamento por horizonte (Buy & Hold por safra até `11/12/2026`):**
   Em janelas curtas (6 a 18 meses), a estratégia pode ficar atrás do índice. Já nas safras de **2,5 a 5 anos**, quase todas bateram o Ibovespa com folga — na B3 > R$ 1M, a safra inicial (`dez/2021`) rendeu **+156,7%** (9L) e **+140,6%** (8L) com proventos reinvestidos, contra **+53,8%** do Ibovespa.

### Desempenho das 9 Sub-estratégias Isoladas (Top 10 por estratégia)

| Estratégia Isolada | B3 > R$ 1M (Ret. 5a) | B3 > R$ 1M (CAGR) | IBOV 76 (Ret. 5a) | IBOV 76 (CAGR) |
|---|---:|---:|---:|---:|
| `graham` | **+104,2%** | 15,4% | +66,5% | 10,7% |
| `regularidade_proventos` | +100,4% | 14,9% | +69,9% | 11,2% |
| `earnings_yield` | +76,0% | 12,0% | +86,0% | 13,2% |
| `dividendos` | +71,3% | 11,4% | **+118,2%** | 16,9% |
| `trend_template` | +48,8% | 8,3% | +51,1% | 8,6% |
| `bazin` | +40,6% | 7,1% | +82,3% | 12,8% |
| `pl_roe` | +33,0% | 5,9% | +58,5% | 9,7% |
| `magic_formula` | +26,2% | 4,8% | +34,3% | 6,1% |
| `qualidade` | +24,6% | 4,5% | +73,7% | 11,7% |

---

## 3. As 10 Carteiras Semestrais Sugeridas — B3 > R$ 1M (Consolidado 8 Listas, s/ `trend_template`)

Cada linha mostra o retorno **apenas daquele semestre** (com rebalanceamento) e quanto a mesma carteira rendeu em **Buy & Hold até `11/12/2026`** (com dividendos reinvestidos na própria ação na `data_ex`). Formato dos ativos: `TICKER(Listas:Pontuação)`.

| Safra | Montagem | Top 10 Consolidado (8 Listas — B3 > R$ 1M) | Ret. Semestre | IBOV Sem. | B&H até dez/26 | IBOV B&H | Alpha B&H |
|---|---|---|---:|---:|---:|---:|---:|
| **S01** | `13/12/2021` | ISAE4(8L:76), CSMG3(8L:61), CYRE3(8L:55), GOAU4(7L:91), USIM3(7L:89), USIM5(7L:89), GGBR4(7L:88), PETR4(7L:87), PETR3(7L:86), TAEE3(7L:85) | +3,0% | **+3,7%** | **+140,6%** | +53,8% | **+86,8 p.p.** |
| **S02** | `01/06/2022` | SYNE3(8L:91), ISAE4(8L:73), CYRE3(8L:58), MRVE3(8L:39), GOAU4(7L:92), USIM3(7L:92), GGBR4(7L:92), USIM5(7L:92), PETR4(7L:89), PETR3(7L:88) | -2,3% | **-0,4%** | **+57,1%** | +48,3% | **+8,7 p.p.** |
| **S03** | `01/12/2022` | SYNE3(8L:89), ISAE4(8L:60), SAPR4(8L:59), SAPR11(8L:58), RIAA3(8L:52), MRVE3(8L:44), CYRE3(8L:43), HBOR3(8L:32), GOAU4(7L:92), PETR4(7L:91) | **+11,0%** | -0,3% | **+57,8%** | +48,9% | **+8,9 p.p.** |
| **S04** | `01/06/2023` | PETR4(8L:93), PETR3(8L:90), RIAA3(8L:70), ISAE4(8L:58), LAVV3(8L:47), GOAU4(7L:94), GGBR4(7L:92), FESA4(7L:87), CMIN3(7L:78), POSI3(7L:78) | **+18,3%** | +15,9% | **+51,3%** | +49,4% | **+1,9 p.p.** |
| **S05** | `01/12/2023` | GOAU4(8L:89), GGBR4(8L:80), CMIG4(8L:77), LAVV3(8L:55), MTRE3(8L:54), ISAE4(8L:48), MELK3(8L:27), PETR4(7L:95), PETR3(7L:95), CBAV3(7L:83) | **+14,1%** | -4,7% | **+59,4%** | +28,9% | **+30,4 p.p.** |
| **S06** | `03/06/2024` | PETR4(8L:88), GOAU4(8L:87), PETR3(8L:86), CMIG4(8L:77), GGBR4(8L:77), VALE3(8L:73), CSMG3(8L:70), LAVV3(8L:69), CMIG3(8L:69), ALLD3(8L:67) | **+14,7%** | +2,6% | **+70,3%** | +35,4% | **+35,0 p.p.** |
| **S07** | `02/12/2024` | CMIG4(8L:84), SYNE3(8L:81), LAVV3(8L:78), GOAU4(8L:74), JHSF3(8L:73), POSI3(8L:69), CSMG3(8L:65), ISAE4(8L:60), ALLD3(8L:57), GRND3(8L:52) | +3,4% | **+9,2%** | **+43,8%** | +31,9% | **+11,9 p.p.** |
| **S08** | `02/06/2025` | SYNE3(8L:85), CMIG4(8L:85), JHSF3(8L:82), ISAE4(8L:73), GOAU4(8L:72), CLSC4(8L:71), VALE3(8L:69), GRND3(8L:67), RANI3(8L:66), ALLD3(8L:64) | **+25,6%** | +16,0% | **+37,1%** | +20,8% | **+16,4 p.p.** |
| **S09** | `01/12/2025` | ALLD3(8L:87), SYNE3(8L:74), RANI3(8L:73), GRND3(8L:71), RECV3(8L:70), GOAU4(8L:65), ISAE4(8L:57), MELK3(8L:55), MTRE3(8L:49), TASA4(8L:49) | +0,9% | **+8,6%** | -4,7% | **+4,1%** | -8,9 p.p. |
| **S10** | `01/06/2026` | ALLD3(8L:84), KEPL3(8L:70), AZZA3(8L:66), SYNE3(8L:62), GRND3(8L:61), VLID3(8L:61), SHUL4(8L:59), RANI3(8L:57), RECV3(8L:57), EVEN3(8L:57) | -1,5% | **+1,4%** | -8,8% | **-4,1%** | -4,7 p.p. |
| *S11 (10d)* | `01/12/2026` | LAVV3(8L:71), POMO3(8L:71), VULC3(8L:70), POMO4(8L:70), CMIG4(8L:69), ALLD3(8L:65), PGMN3(8L:65), DEXP3(8L:63), RECV3(8L:63), ISAE4(8L:62) | -9,7% | **-5,4%** | — | — | — |

<details>
<summary>Ver as 10 carteiras com trend_template (9 listas — B3 > R$ 1M) e as carteiras do universo IBOV (76 ações)</summary>

### B3 > R$ 1M — Consolidado 9 Listas (com `trend_template`)

| Safra | Montagem | Top 10 Consolidado (9 Listas) | Ret. Semestre | IBOV Sem. | B&H até dez/26 | IBOV B&H | Alpha B&H |
|---|---|---|---:|---:|---:|---:|---:|
| **S01** | `13/12/2021` | PETR3(8L:87), PETR4(8L:86), ISAE4(8L:76), CLSC4(8L:65), CSMG3(8L:61), CYRE3(8L:55), SYNE3(8L:31), GOAU4(7L:91), USIM3(7L:89), USIM5(7L:89) | -1,0% | **+3,7%** | **+156,7%** | +53,8% | **+102,9 p.p.** |
| **S02** | `01/06/2022` | SYNE3(8L:91), GGBR4(8L:82), PETR4(8L:79), PETR3(8L:78), CMIG4(8L:74), ISAE4(8L:73), CPLE3(8L:71), EUCA4(8L:68), SAPR11(8L:61), SAPR4(8L:61) | **+0,8%** | -0,4% | **+122,2%** | +48,3% | **+73,9 p.p.** |
| **S03** | `01/12/2022` | SYNE3(8L:89), GOAU4(8L:88), GGBR4(8L:86), ISAE4(8L:60), SAPR4(8L:59), SAPR11(8L:58), ROMI3(8L:58), RIAA3(8L:52), TUPY3(8L:49), PRNR3(8L:45) | **+2,9%** | -0,3% | +42,2% | **+48,9%** | -6,8 p.p. |
| **S04** | `01/06/2023` | LAVV3(9L:47), PETR4(8L:93), PETR3(8L:90), ALOS3(8L:72), ROMI3(8L:70), RIAA3(8L:70), CMIN3(8L:69), SAPR3(8L:68), SAPR11(8L:66), CSMG3(8L:64) | **+24,7%** | +15,9% | **+99,7%** | +49,4% | **+50,3 p.p.** |
| **S05** | `01/12/2023` | LAVV3(9L:51), MELK3(9L:27), PETR4(8L:90), GOAU4(8L:89), PETR3(8L:86), GGBR4(8L:80), ALOS3(8L:78), SAPR3(8L:77), CMIG4(8L:77), CMIN3(8L:76) | **+3,8%** | -4,7% | **+46,8%** | +28,9% | **+17,9 p.p.** |
| **S06** | `03/06/2024` | PETR4(9L:83), PETR3(9L:82), CMIG4(9L:76), CSMG3(9L:67), LAVV3(9L:65), GOAU4(8L:87), GGBR4(8L:77), VALE3(8L:73), SAPR4(8L:69), CMIG3(8L:69) | **+13,9%** | +2,6% | **+64,4%** | +35,4% | **+29,1 p.p.** |
| **S07** | `02/12/2024` | CMIG4(9L:84), GOAU4(9L:71), CSMG3(9L:68), ALLD3(9L:53), GGBR4(9L:50), CMIG3(8L:82), VLID3(8L:82), SYNE3(8L:81), LAVV3(8L:78), JHSF3(8L:73) | +3,4% | **+9,2%** | **+47,2%** | +31,9% | **+15,3 p.p.** |
| **S08** | `02/06/2025` | JHSF3(9L:79), CLSC4(9L:74), COGN3(9L:49), MTRE3(9L:44), SYNE3(8L:85), CMIG4(8L:85), VLID3(8L:78), CMIG3(8L:76), SAPR3(8L:74), ISAE4(8L:73) | +15,7% | **+16,0%** | +17,0% | **+20,8%** | -3,8 p.p. |
| **S09** | `01/12/2025` | ALLD3(9L:77), RANI3(9L:67), GOAU4(9L:61), ISAE4(9L:59), VALE3(9L:54), MELK3(9L:50), COGN3(9L:48), GGBR4(9L:38), EVEN3(9L:37), JHSF3(8L:90) | +3,5% | **+8,6%** | -5,9% | **+4,1%** | -10,0 p.p. |
| **S10** | `01/06/2026` | ISAE4(9L:49), ALLD3(8L:84), JHSF3(8L:82), PETR3(8L:76), LEVE3(8L:75), PETR4(8L:75), EUCA4(8L:74), KEPL3(8L:70), AZZA3(8L:66), SEER3(8L:62) | **+5,3%** | +1,4% | **-0,1%** | -4,1% | **+4,0 p.p.** |

### IBOV (76 ações) — Consolidado 8 Listas (sem `trend_template`)

| Safra | Montagem | Top 10 Consolidado (8 Listas — IBOV 76) | Ret. Semestre | IBOV Sem. | B&H até dez/26 | IBOV B&H | Alpha B&H |
|---|---|---|---:|---:|---:|---:|---:|
| **S01** | `13/12/2021` | ISAE4(8L:75), CSMG3(8L:63), CYRE3(8L:55), GOAU4(7L:90), USIM5(7L:88), GGBR4(7L:86), TAEE11(7L:82), PETR3(7L:81), PETR4(7L:81), CPLE3(7L:76) | **+7,0%** | +3,7% | **+170,8%** | +53,8% | **+117,0 p.p.** |
| **S02** | `01/06/2022` | ISAE4(8L:73), CYRE3(8L:60), MRVE3(8L:40), GOAU4(7L:91), USIM5(7L:91), GGBR4(7L:90), PETR4(7L:85), PETR3(7L:84), TAEE11(7L:77), CSNA3(7L:76) | -1,6% | **-0,4%** | **+55,8%** | +48,3% | **+7,5 p.p.** |
| **S03** | `01/12/2022` | ISAE4(8L:60), CYRE3(8L:47), MRVE3(8L:46), PETR4(7L:91), PETR3(7L:90), GOAU4(7L:90), GGBR4(7L:88), USIM5(7L:85), CMIG4(7L:78), TAEE11(7L:74) | **+10,0%** | -0,3% | **+65,7%** | +48,9% | **+16,8 p.p.** |
| **S04** | `01/06/2023` | PETR4(8L:93), PETR3(8L:89), ISAE4(8L:63), GOAU4(7L:92), GGBR4(7L:90), CMIN3(7L:80), CPFE3(7L:74), CMIG4(7L:74), ALOS3(7L:73), CSMG3(7L:64) | **+18,6%** | +15,9% | **+99,9%** | +49,4% | **+50,5 p.p.** |
| **S05** | `01/12/2023` | GOAU4(8L:89), GGBR4(8L:78), CMIG4(8L:75), ISAE4(8L:51), PETR3(7L:95), PETR4(7L:95), VALE3(7L:79), CMIN3(7L:77), ALOS3(7L:77), CPFE3(7L:73) | **+1,3%** | -4,7% | **+42,2%** | +28,9% | **+13,3 p.p.** |
| **S06** | `03/06/2024` | PETR4(8L:89), PETR3(8L:87), GOAU4(8L:86), CMIG4(8L:76), GGBR4(8L:75), VALE3(8L:74), CSMG3(8L:73), ISAE4(8L:54), VIVT3(8L:34), CMIN3(7L:84) | **+12,7%** | +2,6% | **+64,2%** | +35,4% | **+28,9 p.p.** |
| **S07** | `02/12/2024` | CMIG4(8L:86), GOAU4(8L:77), CSMG3(8L:69), ISAE4(8L:63), GGBR4(8L:55), HYPE3(8L:44), CMIN3(7L:89), VBBR3(7L:87), PETR4(7L:86), PETR3(7L:85) | -3,0% | **+9,2%** | **+47,8%** | +31,9% | **+15,9 p.p.** |
| **S08** | `02/06/2025` | CMIG4(8L:84), ISAE4(8L:75), GOAU4(8L:74), VALE3(8L:71), GGBR4(8L:53), COGN3(8L:46), CMIN3(7L:84), PETR3(7L:77), PETR4(7L:74), CSMG3(7L:71) | **+25,4%** | +16,0% | **+46,0%** | +20,8% | **+25,3 p.p.** |
| **S09** | `01/12/2025` | GOAU4(8L:67), ISAE4(8L:61), VALE3(8L:52), COGN3(8L:50), GGBR4(8L:45), PETR4(7L:89), PETR3(7L:89), CMIN3(7L:78), TAEE11(7L:71), CMIG4(7L:71) | **+11,8%** | +8,6% | **+10,1%** | +4,1% | **+6,0 p.p.** |
| **S10** | `01/06/2026` | AZZA3(8L:70), ISAE4(8L:57), COGN3(8L:39), PETR3(7L:85), PETR4(7L:82), CMIN3(7L:77), CEAB3(7L:75), CYRE3(7L:74), CMIG4(7L:73), BEEF3(7L:70) | -2,4% | **+1,4%** | -8,3% | **-4,1%** | -4,3 p.p. |

</details>

---

## 4. Metodologia e Fontes 100% Abertas

- **Paridade com o código do FATORIUM:** `app/motor/estrategias.py`, `indicadores.py`, `tecnicos.py`, `rankings.py`, `consolidado.py` (`(N - pos + 1) / N`, `min_listas = 3`, desempate por listas → pontuação → ticker) e `backtest.py` (`10 bps` por giro, proventos na `data_ex`).
- **Dados ponto-no-tempo sem *look-ahead*:**
  - **CVM Dados Abertos (`DFP 2016–2025` e `ITR 2020–2026`):** em cada data de decisão `d`, só entram demonstrações financeiras com **`DT_RECEB <= d`** (data real de protocolo na CVM), reconstruindo LTM (`YTD_atual + FY_anterior - YTD_anterior`) e crescimento de receita em 5 anos.
  - **Yahoo Finance & Fundamentus:** cotações diárias e proventos de `2016–2026` (`data <= d`) e classificação setorial/número de ações equivalente.
- **Validação CVM × Fundamentus (`11/12/2026`):** erro mediano absoluto de **0,03% no P/L**, **0,26% no P/VP** e **0,25% no ROE** nas 205 ações da B3 (e **0,02% / 0,15% / 0,23%** nas 76 do IBOV).

---

## 5. Limitações e Próximos Passos no Projeto

### Limitações conhecidas
- **Viés de sobrevivência / composição atual:** os universos refletem empresas ativas e líquidas em `dez/2026` (companhias deslistadas ou que perderam liquidez antes de 2026 não constam nas listas atuais).
- **Estratégias fora do escopo histórico:** `upside_consenso` (MSN) e `dividendos_projetados` (BTG) não têm base pública histórica de 5 anos.
- **Impostos e base de ações:** não há desconto de IR sobre ganho de capital ou JCP, e o número de ações ajustado por splits é constante (`Valor de mercado / Cotação`).
- **Pares ON/PN:** ações da mesma empresa (`PETR3`/`PETR4`, `USIM3`/`USIM5`, etc.) competem de forma independente no Top 10, conforme o código atual.

### Melhorias sugeridas para o FATORIUM a partir deste estudo
1. **Deduplicar por emissor (raiz de 4 letras)** no Ranking Consolidado para evitar concentração dupla na mesma empresa.
2. **Opção para incluir/excluir `trend_template`** na tela `/rankings/consolidado`.
3. **Integração nativa de DFP/ITR da CVM** no coletor para habilitar backtests fundamentalistas de 5–10 anos diretamente na interface web.
