# FATORIUM

Inteligência quantitativa para investimentos: plataforma local de análise fundamentalista para ações,
FIIs, ETFs, BDRs e cripto da B3. Coleta dados de fontes públicas, calcula indicadores, monta
rankings e backtests, e serve um site próprio com login — tudo em um container, sem chave de API e
sem serviço pago.

[![CI](https://github.com/flaviorxa/fatorium/actions/workflows/ci.yml/badge.svg)](https://github.com/flaviorxa/fatorium/actions/workflows/ci.yml)
[![Licença: AGPL v3](https://img.shields.io/badge/licen%C3%A7a-AGPL--3.0-blue.svg)](LICENSE)

> Conteúdo informativo. Não é recomendação de investimento nem consultoria regulada pela CVM/Anbima.

## O que tem dentro

- **Coleta** de cotações, proventos e fundamentos: Yahoo Finance (via `yfinance`), Fundamentus,
  CVM (DFP/ITR de ações e informes de FIIs), Status Invest, Funds Explorer, MSN e OKX para o par
  em reais.
- **Qualidade e crescimento**: conversão de caixa (fluxo operacional LTM da DFC/MI) e
  estabilidade do ROE em até 5 anos calculadas da DFP/ITR da CVM, com defasagem máxima de 210
  dias e aviso quando o CVM diverge da fonte principal (Fundamentus) em ações, lucro, patrimônio
  ou ROE.
- **Indicadores**: P/L, P/VP, DY, EV/EBITDA, margens, dívida, Bazin, Graham, retorno total 12m,
  regularidade de proventos 24m, técnicos (médias, RSI, bandas) e Trend Template.
- **Backtest PIT**: a série anual de DFP da CVM (7 anos, por data de recebimento) alimenta
  receita, EBIT, lucro, patrimônio, dívida, caixa, fluxo e número de ações, permitindo simular
  estratégias com demonstrações que já existiam na data da decisão.
- **Rankings** por estratégia (dividendos, valor, qualidade, FIIs, LTM), screening com filtros,
  comparação lado a lado, backtest sem look-ahead e alertas de mudança de ranking.
- **Consolidado em 3 modos**: Clássico, Equilibrado (percentis com cobertura relativa ao setor,
  sem bloquear bancos e seguradoras) e Personalizado (lista escolhida na URL compartilhável),
  com deduplicação por emissor, piso de liquidez configurável e dividendos em blocos móveis de
  365 dias. Inclui calculadora de rebalanceamento para um aporte.
- **Backtest configurável**: execução em T+1 open, teto de staleness de fundamentos,
  deduplicação por emissor, trilhas multi-start e modo Equilibrado; cotações com fallback no
  COTAHIST da B3 quando o Yahoo falha ou atrasa.
- **Universos prontos** em `/universo`: Carteira IBOV e B3 > R$ 1M/dia, com um clique.
- **Opções da B3** (COTAHIST, fechamento do pregão): cadeia com IV, calculadora Black-Scholes com
  gregas ancorada na série real, rolagem de posição, smile/mapa de volatilidade, carteira de
  posições com P&L/delta/theta e alertas de vencimento e de IV fora da realizada.
- **ETFs da B3**: top 20 por volume em renda variável e renda fixa, com retorno 12/24m, índice
  replicado e a carteira do índice (fonte Investidor10).
- **Site** em FastAPI + Jinja com tema claro/escuro, gráfico de preços e exportação CSV.
- **Agendador** interno: coleta e rankings rodam sozinhos, com frequência e horário configuráveis
  na tela **Fontes**.
- **SQLite** (WAL) como banco — um arquivo, fácil de copiar e fazer backup.

## Backtest de 5 anos (2021–2026)

Testamos o **Ranking Consolidado Top 10** com rebalanceamento semestral em janela de 5 anos contra o Ibovespa (`^BVSP`). Após publicar a [v1 histórica](docs/backtest-5-anos.md) (`+99,4%` na B3 > R\$ 1M), realizamos uma [auditoria forense PIT](docs/auditoria-pit-v1.md) que apontou ~23–25 p.p. de inflação por viés de sobrevivência e base acionária estática de 2026.

Na **v2 (PIT rigoroso)** — usando **B3 `COTAHIST` (335 ações, incluindo 92 deslistadas/incorporadas)**, **`composicao_capital` histórica da CVM (`DT_RECEB <= data`)**, `ITR 2016–2019`, execução em **`T+1 open`**, deduplicação por emissor, **20 bps** de custo e **6 trilhas paralelas de calendário** — a média das 6 trilhas foi:

- **B3 `COTAHIST` > R\$ 1M/dia (Equal-Weight):** +11,3%
- **Ibovespa (`^BVSP`):** +49,4%
- **FATORIUM Top 10 (9 listas, c/ `trend_template`):** **+63,5%** *(10 bps: +65,5%)*
- **FATORIUM Top 10 (8 listas, s/ `trend_template`):** **+74,7%** *(10 bps: +76,5% · pós-IR: +59,9%)* — superou o Ibovespa em **6 de 6 trilhas de calendário**

Veja os relatórios completos:
- [docs/backtest-5-anos-v2-pit.md](docs/backtest-5-anos-v2-pit.md) — **Backtest v2 (PIT rigoroso)**
- [docs/auditoria-pit-v1.md](docs/auditoria-pit-v1.md) — **Auditoria forense da v1**
- [docs/backtest-5-anos.md](docs/backtest-5-anos.md) — **Estudo v1 (histórico)**

## Instalação rápida (Docker)

Padrão, sem login (acesso livre para quem alcançar a porta — use em rede local ou atrás de proxy/VPN):

```bash
mkdir -p ~/fatorium && cd ~/fatorium
curl -fsSL https://raw.githubusercontent.com/flaviorxa/fatorium/main/docker-compose.yml -o docker-compose.yml
docker compose up -d
```

Com login (Basic Auth): acrescente `INVEST_SENHA` ao `.env` antes de subir. A senha precisa de 16
caracteres ou mais; com ela definida, o site passa a pedir usuário e senha.

```bash
mkdir -p ~/fatorium && cd ~/fatorium
curl -fsSL https://raw.githubusercontent.com/flaviorxa/fatorium/main/docker-compose.yml -o docker-compose.yml
printf 'INVEST_SENHA=%s\n' "$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-32)" > .env
chmod 600 .env
docker compose up -d
```

Abra `http://localhost:8443` — usuário padrão `invest`, quando a autenticação está ligada.
A primeira execução dispara a coleta inicial em segundo plano (~15–20 min para o universo padrão);
até ela terminar, as telas mostram pouco ou nenhum dado.

Ou, em uma linha (cria o diretório e sobe sem senha):

```bash
curl -fsSL https://raw.githubusercontent.com/flaviorxa/fatorium/main/install.sh | sh
```

Quer exigir login? O mesmo instalador gera a senha para você com `--senha`:

```bash
curl -fsSL https://raw.githubusercontent.com/flaviorxa/fatorium/main/install.sh | sh -s -- --senha
```

(`--porta N` muda a porta publicada; sem ele, 8443.)

### CasaOS

Instalação como app personalizado, sem linha de comando:

1. No CasaOS, abra **App Store** e clique no **+** (canto superior direito) → **Install a
   customized app**.
2. Cole o YAML abaixo no campo do compose e clique em **Install**:

```yaml
name: fatorium
services:
  fatorium:
    image: ghcr.io/flaviorxa/fatorium:latest
    container_name: fatorium
    restart: unless-stopped
    ports:
      - "8443:8000"
    environment:
      TZ: America/Sao_Paulo
      INVEST_USUARIO: invest
      # opcional: descomente e defina para exigir login (16+ caracteres)
      # INVEST_SENHA: "sua-senha-de-16-ou-mais-caracteres"
    volumes:
      - fatorium-data:/app/data
volumes:
  fatorium-data:
```

3. Abra `http://IP-DO-SERVIDOR:8443`.

O `docker-compose.yml` do repositório já traz os metadados `x-casaos` (nome, ícone, categoria,
porta) usados pelo CasaOS. No terminal do servidor, o `install.sh` faz o mesmo caminho:

```bash
curl -fsSL https://raw.githubusercontent.com/flaviorxa/fatorium/main/install.sh | sh
```

O volume `fatorium-data` guarda banco, cache da CVM e a lista de ativos — é ele que você manteve
no backup.

### Atualizar

A imagem é publicada em `ghcr.io/flaviorxa/fatorium` a cada push na `main`. Para pegar a versão
nova (o volume e os dados ficam intactos):

```bash
cd ~/fatorium          # a pasta criada pelo install.sh
docker compose pull
docker compose up -d
```

No **CasaOS**, use o botão de atualizar do app — ele faz o mesmo `pull` e recria o container.

Quem preferir atualizar de propósito pode fixar uma versão no compose
(`image: ghcr.io/flaviorxa/fatorium:v1.0.0`) e trocar a tag quando quiser. Se você roda a partir
do código-fonte:

```bash
git pull
docker compose up -d --build
```

As migrações do banco rodam sozinhas na partida; não há passo manual.

> A imagem é construída **só no GitHub Actions** e publicada em `ghcr.io/flaviorxa/fatorium`.

## Rodando sem Docker

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
INVEST_SENHA=uma-senha-bem-longa-de-teste .venv/bin/python -m uvicorn app.api.main:app --port 8000
```

Testes: `.venv/bin/python -m pytest -q` (314 testes, nenhum acessa a rede).

## Configuração

| Variável | Padrão | Para que serve |
|---|---|---|
| `INVEST_SENHA` | — (opcional) | Com 16+ caracteres exige HTTP Basic; vazio roda sem login. |
| `INVEST_USUARIO` | `invest` | Usuário do Basic Auth. |
| `FATORIUM_PORTA` | `8443` | Porta publicada pelo compose. |
| `INVEST_LISTA_ATIVOS` | `config/universo.md` (no container, `/app/data/universo.md`) | Lista Markdown do universo. |
| `INVEST_COLETAR_NO_BOOT` | `1` | Na primeira execução, roda a coleta inicial em segundo plano. `0` desliga. |

A lista de ativos também é editável pela tela **Cadastro de Ativos**. O arquivo é a fonte de
verdade do universo: cada seção (`Ações`, `BDRs`, `ETFs`, `Fundos Imobiliários e Fi-Infras`,
`Criptomoedas`) tem os tickers separados por vírgula.

## Fontes, limites e responsabilidade

Os dados vêm de sites públicos, sem contrato de API: Yahoo Finance, Fundamentus, CVM, Status
Invest, Funds Explorer, MSN, Research BTG, Genial Analisa e OKX. **É melhor esforço.** Fonte que
muda de layout, limita requisições ou bloqueia a região onde você roda deixa de responder — a tela
**Fontes** mostra qual falhou e quando. Alguns dados (preço-alvo de BTG e Genial) cobrem só parte
do universo.

O uso de cada fonte está sujeito aos termos do próprio site. Este projeto não redistribui base de
dados de terceiros: ele consulta e guarda o resultado na sua máquina.

## Segurança e escopo

- Por padrão o site sobe **sem autenticação** — pensado para rede doméstica, VPN ou atrás de um
  reverse proxy. Defina `INVEST_SENHA` (16+ caracteres) para exigir login, e nunca publique a porta
  na internet sem TLS e senha.
- O container fala HTTP. Para expor na internet, coloque Caddy/Traefik/nginx na frente com TLS.
- **Um worker apenas**: o agendador vive dentro do processo; duas réplicas duplicariam os jobs.
- Sem integração com corretora, sem execução de ordens, sem multi-usuário.

## Estrutura

```
app/api/        rotas HTTP e montagem do FastAPI
app/motor/      indicadores, rankings, screening, backtest, consolidação
app/fontes/     um adaptador por fonte (contrato em fontes/base.py)
app/web/        consultas ao banco, formatação, autenticação, links
app/templates/  telas Jinja
app/static/     CSS e JS (externos: o CSP não permite inline)
scripts/        coletar.py e utilitários de manutenção
tests/          suíte pytest, sem rede
```

## Contribuindo

Issues e pull requests são bem-vindos — fork, branch, `pytest -q` verde e abra o PR descrevendo o
que mudou e como verificou. Preferências do projeto: sem dependência nova para o que a biblioteca
padrão resolve, CSS/JS sempre em arquivo externo (CSP `script-src 'self'`), e toda fonte de dado
nova entra como adaptador em `app/fontes/` com teste que não toca a rede.

## Apoie o projeto

O FATORIUM é gratuito, aberto e roda na sua máquina — sem assinatura, sem chave de API e sem
telemetria. Se ele te economiza tempo na análise, dá para retribuir com uma doação ou um café:
isso paga horas de manutenção, novas fontes de dados e as correções que sempre aparecem quando um
site muda de layout.

**Pix (chave aleatória)**

```
e6a254da-9d7f-4a69-80ce-6bbb2b242b01
```

<img src="docs/pix-qr.png" alt="QR Code Pix para doações ao FATORIUM" width="180">

Aponte a câmera do app do seu banco para o QR acima, ou copie a chave. Sem valor fixo: você decide
quanto.

**Bitcoin (BTC)**

```
bc1q6n8ky26je0ngx5m5w347g3p52jmu6kl04sprlx
```

Qualquer valor é bem-vindo. Doação é espontânea: não compra suporte, prioridade em issues nem
influência nas decisões do projeto.

## Licença

**GNU AGPL v3.0** — use, modifique e redistribua livremente, mantendo o aviso de copyright e o
código-fonte aberto. Se você rodar uma versão modificada como serviço de rede, o artigo 13 obriga a
oferecer o código-fonte dessa versão a quem interage com ela. É a mesma licença da imagem publicada
no GHCR. Veja [LICENSE](LICENSE).
