/**
 * Calculadora Black-Scholes + Gregas — FATORIUM
 * Arquivo estático para respeitar CSP (script-src 'self')
 */

(function() {
  'use strict';

  const form = document.getElementById('form-bs');
  const resultado = document.getElementById('bs-resultado');
  const erro = document.getElementById('bs-erro');
  const seletorSerie = document.getElementById('bs-serie');
  const comparacao = document.getElementById('bs-comparacao');
  const compTicker = document.getElementById('bs-c-ticker');
  const compMercado = document.getElementById('bs-c-mercado');
  const compRefLabel = document.getElementById('bs-c-ref-label');
  const compTeorico = document.getElementById('bs-c-teorico');
  const compDiferenca = document.getElementById('bs-c-diferenca');
  const compLeitura = document.getElementById('bs-c-leitura');
  const fmt = (v, casas = 6) => v === null || v === undefined ? '—' : v.toLocaleString('pt-BR', {minimumFractionDigits: casas, maximumFractionDigits: casas});
  const fmtMoeda = (v) => v === null || v === undefined ? '—' : 'R$ ' + v.toLocaleString('pt-BR', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const parseNum = (v) => {
    if (v === undefined || v === null || v === '') return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  };

  if (!form) return;

  const aplicarSerie = (dados, rolar) => {
    const strike = parseNum(dados.strike);
    const dias = parseNum(dados.dias);
    const iv = parseNum(dados.iv);
    const premio = parseNum(dados.premio);
    const realizada = parseNum(dados.realizada);
    const teorico = parseNum(dados.teorico);
    const difRs = parseNum(dados.diferenca);
    let difPct = parseNum(dados.diferencaPct);
    if (difPct === null && difRs !== null && teorico !== null && teorico > 0) {
      difPct = (difRs / teorico) * 100;
    }

    if (strike !== null && strike > 0) form['bs-strike'].value = strike.toFixed(2);
    if (dias !== null && dias > 0) form['bs-dias'].value = Math.round(dias);
    form['bs-vol'].value = iv !== null && iv > 0 ? iv.toFixed(4) : '0.30';
    form['bs-call'].value = dados.tipo === 'call' ? 'true' : 'false';

    if (comparacao) {
      if (compTicker) compTicker.textContent = dados.ticker || '—';
      if (compMercado) compMercado.textContent = fmtMoeda(premio);
      if (compRefLabel) {
        if (realizada !== null) {
          compRefLabel.textContent = 'vol. realizada ' + fmt(realizada, 1) + '%';
        } else if (teorico !== null) {
          compRefLabel.textContent = 'vol. implícita';
        } else {
          compRefLabel.textContent = 'vol. realizada';
        }
      }
      if (compTeorico) compTeorico.textContent = teorico !== null ? fmtMoeda(teorico) : '—';
      if (compDiferenca) {
        if (difRs !== null) {
          const sinalRs = difRs > 0 ? '+' : difRs < 0 ? '-' : '';
          let textoDif = sinalRs + fmtMoeda(Math.abs(difRs));
          if (difPct !== null) {
            const sinalPct = difPct > 0 ? '+' : '';
            textoDif += ' (' + sinalPct + fmt(difPct, 1) + '%)';
          }
          compDiferenca.textContent = textoDif;
        } else {
          compDiferenca.textContent = '—';
        }
      }
      if (compLeitura) compLeitura.textContent = dados.leitura || 'sem referência';
      comparacao.classList.remove('escondido');
    }

    if (rolar) {
      if (seletorSerie && dados.ticker) {
        seletorSerie.value = dados.ticker;
      }
      const alvo = document.getElementById('calculadora') || form;
      alvo.scrollIntoView({behavior: 'smooth', block: 'start'});
    }
  };

  if (seletorSerie) {
    seletorSerie.addEventListener('change', () => {
      const opt = seletorSerie.selectedOptions[0];
      if (!opt || !opt.value) {
        if (comparacao) comparacao.classList.add('escondido');
        return;
      }
      aplicarSerie(opt.dataset, false);
    });
  }

  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.usar-serie');
    if (!btn) return;
    aplicarSerie(btn.dataset, true);
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    erro.classList.add('escondido');
    resultado.classList.add('escondido');
    const btn = form.querySelector('button[type=submit]');
    btn.disabled = true;
    btn.textContent = 'Calculando...';
    try {
      const body = {
        preco: parseFloat(form['bs-preco'].value),
        strike: parseFloat(form['bs-strike'].value),
        dias: parseInt(form['bs-dias'].value, 10),
        taxa: parseFloat(form['bs-taxa'].value),
        vol: parseFloat(form['bs-vol'].value),
        call: form['bs-call'].value === 'true'
      };
      const resp = await fetch('/api/opcoes/bs', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body)
      });
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({erro: 'erro desconhecido'}));
        throw new Error(data.erro || `HTTP ${resp.status}`);
      }
      const data = await resp.json();
      document.getElementById('bs-r-premio').textContent = fmtMoeda(data.premio);
      document.getElementById('bs-r-delta').textContent = fmt(data.delta, 4);
      document.getElementById('bs-r-gamma').textContent = fmt(data.gamma, 6);
      document.getElementById('bs-r-theta').textContent = fmtMoeda(data.theta);
      document.getElementById('bs-r-vega').textContent = fmtMoeda(data.vega);
      document.getElementById('bs-r-rho').textContent = fmtMoeda(data.rho);
      resultado.classList.remove('escondido');
    } catch (err) {
      erro.textContent = err.message;
      erro.classList.remove('escondido');
    } finally {
      btn.disabled = false;
      btn.textContent = 'Calcular';
    }
  });

  // Preenche dias se houver análise selecionada (vencimento da primeira opção da cadeia)
  const primeiroVenc = form.dataset.primeiroVenc;
  if (primeiroVenc) {
    const hoje = new Date();
    const venc = new Date(primeiroVenc.slice(0,4), primeiroVenc.slice(4,6)-1, primeiroVenc.slice(6,8));
    const diff = Math.ceil((venc - hoje) / (1000*60*60*24));
    if (diff > 0) document.getElementById('bs-dias').value = diff;
  }
})();