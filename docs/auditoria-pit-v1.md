# Auditoria Forense: Look-Ahead Bias e Indisciplina Point-in-Time (PIT) — Backtest v1 (2021–2026)

> Auditoria realizada sobre a primeira versão do estudo ([backtest-5-anos.md](backtest-5-anos.md)), cujas falhas motivaram a criação do [Backtest v2 (PIT Rigoroso)](backtest-5-anos-v2-pit.md).

## Resumo Executivo

Esta auditoria avaliou o backtest de 5 anos do FATORIUM (v1) contra *look-ahead bias* e indisciplina *point-in-time* (PIT). Embora cotações, dividendos e protocolos CVM respeitem as datas de corte (`0` violações de `DT_RECEB <= data`), o estudo apresenta **duas falhas críticas** e **três falhas altas/médias** que impedem tratá-lo como simulação institucional limpa.

Primeiro, há **forte viés de sobrevivência e seleção ex-post**: os universos foram fixados em dez/2026, ignorando **185 companhias canceladas** e **12 suspensas** pós-DFP 2021, além de incluir **4 a 5 entradas no Top 10** abaixo de R\$ 1 milhão/dia na data da compra. Segundo, aplicou-se o **número de ações de dez/2026 retroativamente**: comparando a CVM de 2021 contra 2025 (ajustada por *splits*), **46 de 201 empresas** tiveram distorção real superior a 25%, contaminando `P/L`, `P/VP` e `EV` históricos. Terceiro, os arquivos da CVM sobrescrevem versões antigas (`17,1%` têm `versao > 1`), gerando reapresentações retroativas (**195/2.255** avaliações) e defasagens extremas (`BPAC11` com balanço de **977 dias**). Quarto, `crescimento_receita_5a` ficou quase zerado até 2025 (`0%–6,1%`), saltando para `90,7%` em 2026.

Conclusão: o *alpha* (**+99,4%** na B3 8L e **+89,1%** no IBOV 8L contra **+53,8%** do Ibovespa) **não é artefato de execução** (resiste a `T+1` e liquidez dinâmica), mas está **inflado por sobrevivência e base acionária estática**.

---

## Matriz de Achados e Severidade

| ID | Achado | Tipo | Severidade | Evidência Medida nos Dados |
|---|---|---|---|---|
| **A1** | Universos definidos em dez/2026 (empresas canceladas/suspensas ausentes + liquidez ex-post) | Look-Ahead / Sobrevivência | **CRÍTICA** | **185 canceladas** e **12 suspensas** pós-DFP 2021; **5 picks (9L)** e **4 picks (8L)** com `< R$ 1M/dia` na data |
| **A2** | `nro_acoes_equiv` de dez/2026 aplicado retroativamente a 2021–2025 | Indisciplina PIT / Look-Ahead | **CRÍTICA** | **67/201** ações com drift > 10%, **46** > 25%, **32** > 50% (ex.: `CMIN3` `+908,6%` no Top 10) |
| **A3** | CVM ZIPs sobrescrevem `v1` com `versao > 1` (reapresentação + *staleness* artificial) | Indisciplina PIT | **ALTA** | **908/5.302** (`17,13%`) com `versao > 1`; **195/2.255** evals com `v>1`; **27** stale `>180d` (`BPAC11` **977d**) |
| **A4** | `crescimento_receita_5a` ausente em 2021–2025 (`0%–6,1%`) e ativo só em 2026 (`90,7%`) | Indisciplina PIT | **ALTA** | Falta de `ITR 2016–2019` zerou o fator em 9 de 11 datas; 5 empresas com ano fiscal `!= 31/12` |
| **A5** | Execução no mesmo fechamento do sinal (`T+0 close` vs `T+1 open/close`) | Look-Ahead de Execução | **MÉDIA** | B3 8L cai de **+99,4%** (`T+0`) para **+95,1%** (`T+1 open`) / **+94,2%** (`T+1 close`) |
| **A6** | Ano parcial em junho (`Bazin`/`Dividendos`), pares ON/PN, setor estático e 0% de IR | Indisciplina PIT / Metodologia | **MÉDIA** | **6–10/10** ações em junho com ano de 5 meses; **60%–100%** das carteiras com emissor duplicado (`PETR3+4`) |

---

## Evidências Detalhadas por Vetor de Auditoria

### 1. Viés de Sobrevivência e Seleção Ex-Post do Universo (CRÍTICA)
O backtest v1 filtrou os universos com informação de **dez/2026** (`205` ações da B3 com `Liq.2m > R$ 1M` e `76` do Ibovespa atual) e projetou essas listas para **dez/2021**:
- **Empresas desaparecidas na CVM (`2021 → 2026`):** dos **765 CNPJs** que protocolaram a `DFP 2021`, **185** constam hoje como `CANCELADA` no `cad_cia_aberta.csv` (`24,2%`), **12** estão `SUSPENSA`, e **175** não entregaram `DFP 2025` (`22,9%`).
- **Liquidez ex-post no Top 10 da B3 > R$ 1M:** no cenário padrão v1, ações que hoje negociam acima de R\$ 1M/dia entraram no Top 10 quando ainda eram ilíquidas:
  - **9 Listas (5 ocorrências):** `CLSC4` (`2021-12-13`, R\$ 461 mil/dia; `2025-06-02`, R\$ 394 mil/dia), `EUCA4` (`2022-06-01`, R\$ 747 mil/dia), `MELK3` (`2023-12-01`, R\$ 936 mil/dia) e `ALLD3` (`2024-12-02`, R\$ 615 mil/dia).
  - **8 Listas (4 ocorrências):** `MELK3` (`2023-12-01`), `ALLD3` (`2024-12-02` e `2025-06-02`, R\$ 463 mil/dia) e `CLSC4` (`2025-06-02`).
- **Listagens tardias e lacunas:** **10 ações** do universo B3 > 1M só possuem cotações no Yahoo após `13/12/2021`, e `NATU3` apresenta **881 pregões ausentes** no Yahoo entre 2021 e 2025 (período negociado sob `NTCO3`).

### 2. Base Acionária Retroativa (`nro_acoes_equiv` de dez/2026) (CRÍTICA)
Cruzando `dfp_cia_aberta_composicao_capital` (`2021` vs `2025`, normalizando mudanças de escala `1000×` e ajustando por todos os *splits* do Yahoo no período) em **201 empresas comparáveis**:
- **67 empresas (`33,3%`)** tiveram variação real de ações **> 10%**; **46 (`22,9%`)** > 25%; **32 (`15,9%`)** > 50%.
- **Piores distorções:** `AZEV3/AZEV4` (`+21.672%`), `AMER3` (`+2.127%`), `ENJU3` (`+936%`), `BHIA3` (`+924%`), `CMIN3` (`+908,6%`), `RAIZ4` (`+493%`), `GFSA3` (`+408%`), `PMAM3` (`+178%`), `AZUL3` (`+140%`), `ONCO3` (`+136%`).
- `CMIN3` entrou no Top 10 inicial da B3 8L (`S04`) com distorção de **+908,6%**.

### 3. Sobrescrita de Versões na CVM (`VERSAO > 1`) e *Staleness* Artificial (ALTA)
Dos **5.302 arquivamentos** extraídos, **908 (`17,13%`)** têm `versao > 1` (defasagem mediana de entrega de `43 dias`, `p95` de `112 dias` e máximo de `1.453 dias`).
- **195 de 2.255 avaliações** (`8,6%`) usaram `versao > 1` (`DT_RECEB <= d`).
- **27 avaliações** usaram balanços com **> 180 dias** e **7** com **> 365 dias** (`BPAC11` com balanço de `2021-09-30` em `2024-06-03`: **977 dias**; `MRVE3` com **609 dias** em `2023-06-01`).

### 4. Assimetria de Features (`crescimento_receita_5a`) e Ano Fiscal Não-Calendário (ALTA)
- Sem `ITR 2016–2019`, a cobertura de `crescimento_receita_5a` foi de **0,5% (`1/194`)** em `dez/2021` e **0,0% (`0/198`)** em `dez/2025`, saltando para **90,7% (`185/204`)** em `jun/2026`.
- **5 empresas** (`RAIZ4`, `TEND3`, `SMTO3`, `CAML3`, `AGRO3`) têm DFP fora de `31/12`.

### 5. Execução Simultânea (`T+0 close` vs `T+1`) (MÉDIA)

| Estratégia | `T+0 close` (Original) | `T+1 open` | `T+1 close` |
|---|---:|---:|---:|
| B3 > R$ 1M (9 listas) | +76,15% (`12,01% a.a.`) | +74,09% (`11,74% a.a.`) | +81,02% (`12,62% a.a.`) |
| B3 > R$ 1M (8 listas) | +99,38% (`14,82% a.a.`) | +95,10% (`14,32% a.a.`) | +94,22% (`14,22% a.a.`) |
| IBOV 76 (9 listas) | +65,25% (`10,58% a.a.`) | +63,09% (`10,29% a.a.`) | +67,88% (`10,93% a.a.`) |
| IBOV 76 (8 listas) | +89,08% (`13,61% a.a.`) | +87,14% (`13,37% a.a.`) | +94,37% (`14,23% a.a.`) |

### 6. Outras Indisciplinas (MÉDIA / BAIXA)
- **Ano parcial em junho (`Bazin`/`Dividendos`):** entre **6 e 10 de cada 10 ativos** do Top 10 em junho tinham proventos de apenas 5 meses tratados como ano cheio.
- **Duplicação de emissor (ON/PN):** **6/10** carteiras (B3 8L), **9/10** (B3 9L), **8/10** (IBOV 9L) e **10/10** (IBOV 8L) concentraram **20%** na mesma empresa (`PETR3+PETR4`, `USIM3+USIM5`, `SAPR4+SAPR11`, `CMIG3+CMIG4`).
- **Setor estático (`2026`), omissão de `upside_consenso` e 0% de IR.**

---

## O que Passou na Auditoria & Remediação

- **Passou:** `0` violações de `DT_RECEB <= d`, `0` violações de datas futuras em preços/dividendos, `0` lacunas `> 5` pregões durante posse Top 10, e erro mediano CVM × Fundamentus em `11/12/2026` de **0,03% no P/L**, **0,26% no P/VP** e **0,25% no ROE**.
- **Remediação executada:** todas as correções (exceto recuperação da `v1` original sobrescrita pela CVM) foram implementadas no [Backtest v2 (PIT Rigoroso)](backtest-5-anos-v2-pit.md).
