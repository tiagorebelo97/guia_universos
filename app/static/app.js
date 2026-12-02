(() => {
const $ = s => document.querySelector(s);
const view = $('#view');
const esc = s => String(s ?? '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
const IMG = p => p ? (p.startsWith('http') ? p : 'https://image.tmdb.org/t/p/w342' + p) : '';
const G = {e:'essencial', r:'recomendado', q:'quando quiseres', x:'dispensável'};
const K = {F:'filme', S:'série', A:'animação', E:'especial', D:'documentário'};
const ls = {get(k, d){try{const v = localStorage.getItem('guia-' + k); return v == null ? d : JSON.parse(v)}catch(e){return d}},
            set(k, v){try{localStorage.setItem('guia-' + k, JSON.stringify(v))}catch(e){}}};

async function api(path, body){
  const r = await fetch('/api/' + path, body === undefined ? {} : {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  if(!r.ok){ let t = await r.text(); try{t = JSON.parse(t).detail}catch(e){} throw new Error(t || r.status) }
  return r.json();
}
function toast(msg){ const t = $('#toast'); t.textContent = msg; t.hidden = false; clearTimeout(toast.h); toast.h = setTimeout(() => t.hidden = true, 3200) }
function modal(html){ $('#modalBody').innerHTML = html; $('#modal').hidden = false }
$('#modal').addEventListener('click', e => { if(e.target.id === 'modal' || e.target.closest('[data-close]')) $('#modal').hidden = true });
const on = c => { const h = c.replace('#',''); const l = (parseInt(h.slice(0,2),16)*299 + parseInt(h.slice(2,4),16)*587 + parseInt(h.slice(4,6),16)*114)/1000; return l > 150 ? '#141418' : '#fff' };
const se = (s, e) => s == null ? '' : `T${s} · E${e}`;
const hm = m => m >= 60 ? `${Math.floor(m/60)} h${m%60 ? ' ' + (m%60) + ' min' : ''}` : `${m} min`;
const endsAt = m => { const d = new Date(Date.now() + m*60000); return d.toTimeString().slice(0,5) };

// ---------------------------------------------------------------- tabs
const tabs = {sortear, continuar, universos, novidades, calendario, abandonadas, estatisticas, definicoes};
function route(){
  const [t, arg] = (location.hash.slice(1) || 'sortear').split('/');
  const fn = tabs[t] || sortear;
  document.querySelectorAll('#tabs button').forEach(b => b.setAttribute('aria-current', b.dataset.t === t ? 'page' : 'false'));
  const cur = document.querySelector('#tabs [aria-current=page]'); if(cur) cur.scrollIntoView({block:'nearest', inline:'center'});
  view.innerHTML = '<p class="mute">A carregar…</p>';
  fn(arg).catch(err => view.innerHTML = `<div class="card"><h3>Algo falhou</h3><p class="mute">${esc(err.message)}</p><p class="small mute">Vê o separador Definições para o estado das ligações.</p></div>`);
}
$('#tabs').addEventListener('click', e => { const b = e.target.closest('button'); if(b) location.hash = b.dataset.t });
window.addEventListener('hashchange', route);

// ---------------------------------------------------------------- sortear
const F = Object.assign({minutes: null, kind: '', only_plex: true, universe: '', genre: '', end_by: ''}, ls.get('filters', {}));
let lastResult = null, cands = [], genres = [];

async function sortear(){
  const [cd, uni, cu] = await Promise.all([api('candidates'), api('universes'), api('catchup')]);
  cands = cd.candidates; genres = cd.genres;
  const opts = [[null,'Sem limite'],[30,'30 min'],[60,'1 h'],[120,'2 h'],[180,'3 h']];
  view.innerHTML = `
  <div class="grid2">
    <section class="stack">
      <div class="card stack">
        <div class="field"><span class="lab">Tempo que tens</span><div class="chips" id="fMin">${opts.map(([v,l]) => `<button class="chip" data-v="${v}" aria-pressed="${F.minutes === v && !F.end_by}">${l}</button>`).join('')}</div></div>
        <div class="field"><label for="fEnd">Ou: tem de acabar até</label><input type="time" id="fEnd" value="${esc(F.end_by)}"></div>
        <div class="field"><span class="lab">Tipo</span><div class="chips" id="fKind">${[['','Tanto faz'],['episode','Episódio'],['movie','Filme']].map(([v,l]) => `<button class="chip" data-v="${v}" aria-pressed="${F.kind === v}">${l}</button>`).join('')}</div></div>
        <div class="field"><label for="fUni">Universo</label><select id="fUni"><option value="">Todos (e o resto)</option>${uni.universes.map(u => `<option value="${u.id}" ${F.universe === u.id ? 'selected' : ''}>${esc(u.name)}</option>`).join('')}</select></div>
        <div class="field"><label for="fGen">Género</label><select id="fGen"><option value="">Qualquer</option>${genres.map(g => `<option ${F.genre === g ? 'selected' : ''}>${esc(g)}</option>`).join('')}</select></div>
        <label class="switch"><input type="checkbox" id="fPlex" ${F.only_plex ? 'checked' : ''}> Só o que já está no Plex</label>
      </div>
      <button class="big-draw" id="go">Sortear</button>
      <div id="res"></div>
    </section>
    <aside class="stack">
      <div class="card"><h3>Estreias a chegar</h3>
        <p class="small mute">Desligado por defeito. Marca as que queres apanhar: o sorteio dá prioridade ao que falta ver antes delas.</p>
        <div id="cu">${catchupHtml(cu)}</div>
      </div>
      <div class="card"><h3>Últimos sorteios</h3><div id="hist" class="small mute">…</div></div>
    </aside>
  </div>`;
  const save = () => ls.set('filters', F);
  $('#fMin').onclick = e => { const b = e.target.closest('.chip'); if(!b) return; F.minutes = b.dataset.v === 'null' ? null : +b.dataset.v; F.end_by = ''; $('#fEnd').value = ''; [...$('#fMin').children].forEach(x => x.setAttribute('aria-pressed', x === b)); save() };
  $('#fEnd').onchange = e => { F.end_by = e.target.value; if(F.end_by) [...$('#fMin').children].forEach(x => x.setAttribute('aria-pressed', 'false')); save() };
  $('#fKind').onclick = e => { const b = e.target.closest('.chip'); if(!b) return; F.kind = b.dataset.v; [...$('#fKind').children].forEach(x => x.setAttribute('aria-pressed', x === b)); save() };
  $('#fUni').onchange = e => { F.universe = e.target.value; save() };
  $('#fGen').onchange = e => { F.genre = e.target.value; save() };
  $('#fPlex').onchange = e => { F.only_plex = e.target.checked; save() };
  $('#go').onclick = draw;
  $('#cu').onchange = async () => { const ids = [...document.querySelectorAll('#cu input:checked')].map(i => i.value); await api('catchup', {ids}); toast(ids.length ? 'Prioridade ativa para ' + ids.length + ' estreia(s)' : 'Modo desligado'); };
  loadHist();
  if(lastResult) showResult(lastResult);
}

function catchupHtml(list){
  if(!list.length) return '<p class="small mute">Nenhuma estreia com data nos teus universos.</p>';
  return list.filter(t => t.days <= 400).map(t => `<label class="tg"><input type="checkbox" value="${t.id}" ${t.selected ? 'checked' : ''}><span><b>${esc(t.title)}</b><br><span class="small mute">${esc(t.universe)} · faltam ${t.days} dias<br>
  Por ver antes: ${hm(t.essential_min)} só essenciais, ${hm(t.all_min)} com recomendados${t.essential_min ? ` · ~${hm(t.per_day_essential)}/dia` : ''}</span></span></label>`).join('');
}

function maxMinutes(){
  if(F.end_by){ const [h, m] = F.end_by.split(':').map(Number); const now = new Date(); const end = new Date(); end.setHours(h, m, 0, 0); if(end < now) end.setDate(end.getDate() + 1); return Math.max(1, Math.floor((end - now)/60000)) }
  return F.minutes;
}

async function draw(){
  const res = $('#res'); const btn = $('#go'); btn.disabled = true;
  const pool = cands.map(c => c.title);
  res.innerHTML = '<div class="card shuffle" id="sh"></div>';
  const sh = $('#sh'); let i = 0;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const tick = setInterval(() => { sh.textContent = pool[Math.floor(Math.random()*pool.length)] || '…'; i++ }, reduce ? 400 : 70);
  try{
    const [d] = await Promise.all([api('draw', {max_minutes: maxMinutes(), kind: F.kind || null, only_plex: F.only_plex, universe: F.universe || null, genre: F.genre || null}), new Promise(r => setTimeout(r, reduce ? 300 : 1100))]);
    clearInterval(tick);
    if(!d.result){ res.innerHTML = `<div class="card"><h3>Nada para sortear com estes filtros</h3><p class="mute">Há ${d.total} opções no total. Experimenta mais tempo, desligar "Só o que já está no Plex" ou outro universo.</p></div>`; return }
    lastResult = d.result; showResult(d.result, d.pool); loadHist();
  }catch(err){ clearInterval(tick); res.innerHTML = `<div class="card">Erro: ${esc(err.message)}</div>` }
  finally{ btn.disabled = false }
}

function showResult(c, pool){
  const col = c.universe ? c.universe.color : '#6e6e78';
  const reasons = (c.reasons || []).map(r => `<span class="pill hot">${esc(r)}</span>`).join('');
  $('#res').innerHTML = `
  <article class="card result" style="--c:${col};--on:${on(col)}">
    <div>${c.poster ? `<img class="poster" src="${IMG(c.poster)}" alt="" onerror="this.style.visibility='hidden'">` : '<div class="poster"></div>'}</div>
    <div>
      <div class="pills">${c.universe ? `<span class="pill u">${esc(c.universe.name)}</span>` : ''}<span class="pill">${c.kind === 'movie' ? 'filme' : 'episódio'}</span>${c.available ? '<span class="pill ok">No Plex</span>' : '<span class="pill no">Não está no Plex</span>'}${reasons}</div>
      <div class="rtitle">${esc(c.title)}</div>
      ${c.s != null ? `<div class="ep">${se(c.s, c.e)}${c.ep_name ? ' · ' + esc(c.ep_name) : ''}</div>` : ''}
      ${c.item_title && c.item_title !== c.title ? `<div class="small mute">Na linha: ${esc(c.item_title)}</div>` : ''}
      <div class="mute">${hm(c.runtime)} · acaba às ${endsAt(c.runtime)}${pool ? ` · 1 de ${pool} opções` : ''}</div>
      <button class="link" id="synBtn">Mostrar sinopse (pode ter spoilers)</button>
      <div class="syn" id="syn" hidden>${esc(c.overview || 'Sem sinopse.')}</div>
      <div class="actions">
        ${c.plex && c.available ? `<a class="btn primary" href="${esc(c.plex)}" target="_blank" rel="noopener">Ver no Plex ↗</a>` : ''}
        ${!c.available ? `<button class="btn primary" id="reqBtn">Pedir no Seerr</button>` : ''}
        <button class="btn" id="again">Sortear outra vez</button>
        <button class="btn ghost" id="nope">Hoje não</button>
      </div>
    </div>
  </article>`;
  $('#synBtn').onclick = () => { $('#syn').hidden = !$('#syn').hidden; $('#synBtn').textContent = $('#syn').hidden ? 'Mostrar sinopse (pode ter spoilers)' : 'Esconder sinopse' };
  $('#again').onclick = draw;
  $('#nope').onclick = async () => { await api('snooze', {ukey: c.ukey, days: 3}); toast('Fora do sorteio durante 3 dias'); lastResult = null; draw() };
  const rb = $('#reqBtn'); if(rb) rb.onclick = async () => { rb.disabled = true; try{ await api('request', {media_type: c.media_type, tmdb: c.tmdb, seasons: c.s != null ? [c.s] : null, title: c.title}); rb.textContent = 'Pedido ✓'; toast('Pedido enviado para o Seerr') }catch(err){ rb.disabled = false; toast('Erro: ' + err.message) } };
}

async function loadHist(){
  const h = await api('draws'); const el = $('#hist'); if(!el) return;
  el.innerHTML = h.length ? h.slice(0, 10).map(d => `<div class="drow"><span>${new Date(d.ts*1000).toLocaleDateString('pt-PT', {day:'numeric', month:'short'})} · ${esc(d.label)}</span><button class="x" data-del="${d.id}" aria-label="Apagar ${esc(d.label)}" title="Apagar">×</button></div>`).join('')
    + `<button class="link" id="clrDraws" style="margin-top:8px">Apagar todos</button><div class="small mute" style="margin-top:4px">Apagar faz com que deixem de contar para evitar repetições.</div>` : 'Ainda não sorteaste nada.';
  el.onclick = async e => {
    const x = e.target.closest('[data-del]');
    if(x){ await api('draws/delete', {id: +x.dataset.del}); return loadHist() }
    if(e.target.id === 'clrDraws'){
      if(e.target.dataset.ok){ await api('draws/delete', {}); toast('Histórico de sorteios apagado'); return loadHist() }
      e.target.dataset.ok = 1; e.target.textContent = 'Carrega outra vez para confirmar';
    }
  };
}

// ---------------------------------------------------------------- continuar
async function continuar(){
  const list = await api('continue');
  view.innerHTML = `<h2>Continuar</h2><p class="mute">Tudo o que tens a meio, com o próximo episódio. Nos universos, só aparece se a ordem o permitir.</p>
  <div class="list" style="margin-top:16px">${list.length ? list.map(c => `
    <div class="row" style="--c:${c.universe ? c.universe.color : '#6e6e78'}">
      ${c.poster ? `<img class="poster" src="${IMG(c.poster)}" alt="" onerror="this.style.visibility='hidden'">` : '<div class="poster"></div>'}
      <div><b>${esc(c.title)}</b><span class="small">${se(c.s, c.e)}${c.ep_name ? ' · ' + esc(c.ep_name) : ''}</span><br>
      <span class="small mute">${c.universe ? esc(c.universe.name) + ' · ' : ''}${hm(c.runtime)}${c.episodes_left ? ' · faltam ' + c.episodes_left + ' episódios' : ''}${c.available ? '' : ' · não está no Plex'}</span></div>
      <div class="rowact">${c.plex && c.available ? `<a class="btn" href="${esc(c.plex)}" target="_blank" rel="noopener">Plex ↗</a>` : ''}</div>
    </div>`).join('') : '<p class="mute">Nada a meio. Vai ao Sortear.</p>'}</div>`;
}

// ---------------------------------------------------------------- universos
let U = null, curU = ls.get('uni', 'mcu');
async function universos(arg, refresh){
  const d = await api('universes' + (refresh ? '?refresh=true' : ''));
  U = d; if(arg) curU = arg;
  if(!U.universes.find(u => u.id === curU)) curU = U.universes[0].id;
  renderUniverse();
}
function renderUniverse(){
  const u = U.universes.find(x => x.id === curU); ls.set('uni', curU);
  const excluded = new Set(U.excluded);
  let html = `<div class="lines" role="tablist">${U.universes.map(x => `<button class="ln" style="--c:${x.color}" data-id="${x.id}" aria-pressed="${x.id === curU}"><span class="dot"></span><b>${esc(x.name)}</b><div class="bar"><i style="width:${x.count ? Math.round(x.done/x.count*100) : 0}%"></i></div><small>${x.done} de ${x.count}${excluded.has(x.id) ? ' · fora do sorteio' : ''}</small></button>`).join('')}</div>`;
  const ess = u.items.filter(i => i.grade === 'e' && !i.done && !i.upcoming).reduce((a, i) => a + i.runtime_left, 0);
  html += `<section style="--c:${u.color};--on:${on(u.color)}">
  <div class="uhead"><div><h2>${esc(u.name)}</h2><div class="mute">${esc(u.subtitle)} · ${u.done} de ${u.count} vistos · faltam ${hm(ess)} de essenciais</div></div>
    <div class="actions" style="margin:0"><label class="switch small"><input type="checkbox" id="inDraw" ${excluded.has(u.id) ? '' : 'checked'}> No sorteio</label><button class="btn" id="reqAll">Pedir o que falta</button></div></div>
  <div class="why">${esc(u.why)}</div>`;
  let open = false;
  let lastSec;
  for(const it of u.items){
    if(it.section && it.section !== lastSec){ if(open) html += '</ol>'; html += `<h3 class="sec">${esc(it.section)}</h3><ol class="route">`; open = true; lastSec = it.section }
    if(!open){ html += '<ol class="route">'; open = true }
    const pct = it.total ? Math.round(it.seen/it.total*100) : 0;
    const cls = it.done ? 'done' : (it.seen ? 'part' : '');
    const status = !it.matched ? `<span class="pill no">sem correspondência</span>`
      : it.upcoming ? '<span class="pill hot">em breve</span>'
      : it.media_status === 5 ? '<span class="pill ok">No Plex</span>' : it.media_status === 4 ? '<span class="pill ok">Parcial no Plex</span>' : (it.media_status === 2 || it.media_status === 3) ? '<span class="pill">Pedido</span>' : '<span class="pill">Não está no Plex</span>';
    html += `<li class="st g-${it.grade} ${it.unlocked ? '' : 'locked'}">
      <span class="stop ${cls}" style="--p:${pct}%"></span>
      <div><div class="tt">${esc(it.title)} <span class="yr">${esc(it.year)}</span></div>
        <div class="pills"><span class="pill ${it.grade === 'e' ? 'u' : ''}">${G[it.grade]}</span><span class="pill">${K[it.kind]}</span>${status}
        ${it.total > 1 ? `<span class="pill">${it.seen}/${it.total} ep.</span>` : ''}${!it.done && !it.unlocked && it.requires ? `<span class="pill">depois de ${esc(it.requires)}</span>` : ''}</div>
        ${it.note ? `<div class="note">${it.note}</div>` : ''}
        <button class="link" data-fix="${it.id}" data-q="${esc(it.title.replace(/\s*\(.*\)$/, ''))}">${it.matched ? 'corrigir correspondência' : 'escolher título'}</button>
      </div>
      <div>${it.matched && !it.upcoming && (it.media_status || 1) < 2 ? `<button class="btn" data-req="${it.id}">Pedir</button>` : (it.plex && it.media_status >= 4 ? `<a class="btn" href="${esc(it.plex)}" target="_blank" rel="noopener">Plex ↗</a>` : '')}</div>
    </li>`;
  }
  if(open) html += '</ol>';
  html += '</section>';
  view.innerHTML = html;
  const sel = view.querySelector('.ln[aria-pressed=true]'); if(sel) sel.scrollIntoView({block:'nearest', inline:'center'});
  view.querySelector('.lines').onclick = e => { const b = e.target.closest('.ln'); if(b){ curU = b.dataset.id; history.replaceState(null, '', '#universos/' + curU); renderUniverse() } };
  $('#inDraw').onchange = async e => { await api('universe-toggle', {id: u.id, enabled: e.target.checked}); toast(e.target.checked ? 'Entra no sorteio' : 'Fora do sorteio'); U.excluded = e.target.checked ? U.excluded.filter(x => x !== u.id) : [...U.excluded, u.id] };
  $('#reqAll').onclick = () => requestPlan(u);
  view.querySelectorAll('[data-req]').forEach(b => b.onclick = async () => {
    const it = u.items.find(i => i.id === b.dataset.req); b.disabled = true;
    try{ await api('request', {media_type: it.media_type, tmdb: it.tmdb, seasons: it.media_type === 'tv' && it.seasons ? Array.from({length: it.seasons[1] - it.seasons[0] + 1}, (_, k) => it.seasons[0] + k) : null, title: it.title}); b.textContent = 'Pedido ✓' }catch(err){ b.disabled = false; toast('Erro: ' + err.message) }
  });
  view.querySelectorAll('[data-fix]').forEach(b => b.onclick = () => fixMatch(b.dataset.fix, b.dataset.q));
}

async function requestPlan(u){
  const scope = ls.get('reqscope', 'e');
  modal(`<h3>Pedir o que falta: ${esc(u.name)}</h3><div class="chips" id="rs">${[['e','Só essenciais'],['er','+ recomendados'],['all','Tudo']].map(([v,l]) => `<button class="chip" data-v="${v}" aria-pressed="${v === scope}">${l}</button>`).join('')}</div><div id="plan" style="margin-top:14px" class="mute">A calcular…</div>`);
  const load = async s => {
    ls.set('reqscope', s);
    const p = await api('request-plan/' + u.id + '?scope=' + s);
    const el = $('#plan');
    if(!p.items.length){ el.innerHTML = '<p>Já tens ou já pediste tudo deste nível. ✓</p><button class="btn" data-close>Fechar</button>'; return }
    el.innerHTML = `<div class="list">${p.items.map(i => `<div class="small">${esc(i.title)}${i.seasons ? ' · T' + i.seasons.join(', T') : ''} · ~${i.gb} GB</div>`).join('')}</div>
      <p><b>Total estimado: ~${p.total_gb} GB</b> (a ${p.gb_per_hour} GB por hora)${p.free_gb != null ? ` · livre no array: ${p.free_gb} GB` : ''}</p>
      ${p.fits ? '' : '<p style="color:#c0392b"><b>Não cabe com folga.</b> Liberta espaço ou pede só os essenciais.</p>'}
      <div class="actions"><button class="btn primary" id="doReq">Pedir ${p.items.length} título(s)</button><button class="btn ghost" data-close>Cancelar</button></div>`;
    $('#doReq').onclick = async () => {
      const btn = $('#doReq'); btn.disabled = true; let ok = 0, fail = 0;
      for(const i of p.items){ try{ await api('request', {media_type: i.media_type, tmdb: i.tmdb, seasons: i.seasons, title: i.title}); ok++ }catch(e){ fail++ } btn.textContent = `A pedir… ${ok + fail}/${p.items.length}` }
      $('#modal').hidden = true; toast(`${ok} pedido(s) enviados${fail ? ', ' + fail + ' falharam' : ''}`);
    };
  };
  $('#rs').onclick = e => { const b = e.target.closest('.chip'); if(!b) return; [...$('#rs').children].forEach(x => x.setAttribute('aria-pressed', x === b)); load(b.dataset.v) };
  load(scope);
}

function fixMatch(itemId, q){
  modal(`<h3>Escolher o título certo</h3><input type="search" id="fq" value="${esc(q)}"><div id="fr" class="list" style="margin-top:12px"></div><div class="actions"><button class="btn ghost" data-close>Fechar</button></div>`);
  const run = async () => {
    const r = await api('search?q=' + encodeURIComponent($('#fq').value));
    $('#fr').innerHTML = r.map(x => `<button class="btn" style="justify-content:flex-start" data-t="${x.tmdb}" data-m="${x.media_type}">${esc(x.title)} · ${x.year || '?'} · ${x.media_type === 'tv' ? 'série' : 'filme'}</button>`).join('') || '<p class="mute">Sem resultados.</p>';
    $('#fr').onclick = async e => { const b = e.target.closest('[data-t]'); if(!b) return; await api('match', {item_id: itemId, media_type: b.dataset.m, tmdb: +b.dataset.t}); $('#modal').hidden = true; toast('Corrigido. A recalcular…'); universos(curU, false) };
  };
  $('#fq').onkeydown = e => { if(e.key === 'Enter') run() };
  run();
}

// ---------------------------------------------------------------- calendário
async function calendario(){
  const ev = await api('calendar');
  const url = location.origin + '/calendar.ics';
  let html = `<h2>Calendário</h2><p class="mute">Próximos 90 dias: episódios das séries que segues (Sonarr), filmes (Radarr) e estreias dos teus universos.</p>
  <div class="actions"><button class="btn" id="ics">Copiar link do calendário (.ics)</button><a class="btn ghost" href="/calendar.ics">Descarregar .ics</a></div>`;
  let day = '';
  for(const e of ev){
    if(e.date !== day){ day = e.date; html += `<div class="cal-day">${new Date(e.date + 'T12:00').toLocaleDateString('pt-PT', {weekday:'long', day:'numeric', month:'long'})}</div>` }
    html += `<div class="row" style="grid-template-columns:10px minmax(0,1fr)"><span class="dot" style="--c:${e.color || (e.kind === 'movie' ? '#2f6bff' : '#6e6e78')};width:10px;height:10px"></span><div><b>${esc(e.title)}</b><span class="small mute">${esc(e.detail)} · ${esc(e.source)}</span></div></div>`;
  }
  if(!ev.length) html += '<p class="mute">Nada nos próximos 90 dias.</p>';
  view.innerHTML = html;
  $('#ics').onclick = async () => { try{ await navigator.clipboard.writeText(url); toast('Link copiado. No telemóvel: adicionar calendário por URL.') }catch(e){ modal(`<p>Copia este link:</p><input value="${url}" readonly><div class="actions"><button class="btn" data-close>Fechar</button></div>`) } };
}

// ---------------------------------------------------------------- abandonadas
async function abandonadas(){
  const list = await api('abandoned');
  view.innerHTML = `<h2>Séries abandonadas</h2><p class="mute">Começaste e não tocas há mais de 60 dias. Retomar tira-a desta lista por 60 dias; desistir marca-a como abandonada no Scrob e tira-a do sorteio.</p>
  <div class="list" style="margin-top:16px">${list.length ? list.map(s => `
    <div class="row" data-id="${s.tmdb}">
      ${s.poster ? `<img class="poster" src="${IMG(s.poster)}" alt="" onerror="this.style.visibility='hidden'">` : '<div class="poster"></div>'}
      <div><b>${esc(s.title)}</b><span class="small mute">Parada há ${s.days} dias · próximo ${se(s.s, s.e)}${s.episodes_left ? ' · faltam ' + s.episodes_left + ' episódios' : ''}</span></div>
      <div class="rowact"><button class="btn" data-keep>Retomar</button><button class="btn ghost" data-drop>Desistir</button></div>
    </div>`).join('') : '<p class="mute">Nada abandonado. ✓</p>'}</div>`;
  view.querySelectorAll('[data-keep],[data-drop]').forEach(b => b.onclick = async () => {
    const row = b.closest('.row'); const tmdb = +row.dataset.id; const drop = b.hasAttribute('data-drop');
    try{ await api('abandoned/' + (drop ? 'drop' : 'keep'), {tmdb}); row.remove(); toast(drop ? 'Marcada como abandonada no Scrob' : 'Fica no sorteio') }catch(e){ toast('Erro: ' + e.message) }
  });
}

// ---------------------------------------------------------------- definições
async function definicoes(){
  const [h, d] = await Promise.all([api('health'), api('universes')]);
  view.innerHTML = `<h2>Definições</h2>
  <div class="stack" style="max-width:640px;margin-top:12px">
    <div class="card"><h3>O que entra no sorteio</h3><div class="chips" id="scope">${[['e','Só essenciais'],['er','Essenciais, recomendados e quando quiseres'],['all','Tudo (inclui dispensáveis)']].map(([v,l]) => `<button class="chip" data-v="${v}" aria-pressed="${d.scope === v}">${l}</button>`).join('')}</div>
      <p class="small mute">Em "Só essenciais", os recomendados deixam de bloquear a ordem.</p></div>
    <div class="card"><h3>Ligações</h3><div class="kv">${Object.entries(h).map(([k, v]) => `<span>${esc(k)}</span><span class="${String(v).startsWith('erro') ? '' : 'mute'}">${esc(k === 'free_gb' ? (v == null ? '—' : v + ' GB livres') : v)}</span>`).join('')}</div></div>
    <div class="card"><h3>Atualizar dados</h3><p class="small mute">O histórico do Scrob atualiza a cada 15 minutos e o estado no Plex (Seerr) a cada 2 horas. Este botão força tudo agora (demora 1-2 min).</p><button class="btn" id="ref">Atualizar agora</button></div>
  </div>`;
  $('#scope').onclick = async e => { const b = e.target.closest('.chip'); if(!b) return; await api('scope', {scope: b.dataset.v}); [...$('#scope').children].forEach(x => x.setAttribute('aria-pressed', x === b)); toast('Guardado') };
  $('#ref').onclick = async () => { const b = $('#ref'); b.disabled = true; b.textContent = 'A atualizar…'; await api('refresh', {}); b.textContent = 'Atualizado ✓'; toast('Dados atualizados') };
}

// ---------------------------------------------------------------- novidades
async function badge(){ try{ const d = await api('alerts'); const b = $('#badge'); b.textContent = d.unread; b.hidden = !d.unread }catch(e){} }
async function novidades(){
  const d = await api('alerts');
  view.innerHTML = `<h2>Novidades</h2><p class="mute">O que chegou ao Plex: os teus pedidos, títulos dos universos e novas temporadas das séries que tens a meio. Verificado a cada 15 minutos.</p>
  <div class="list" style="margin-top:16px">${d.alerts.length ? d.alerts.map(a => `
    <div class="row" style="grid-template-columns:minmax(0,1fr) auto">
      <div><b>${a.read ? '' : '<span class="badge" style="margin:0 6px 0 0">novo</span>'}${esc(a.title)}</b><span class="small mute">${esc(a.detail)} · ${new Date(a.ts*1000).toLocaleString('pt-PT', {day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'})}</span></div>
      <div class="rowact">${a.plex ? `<a class="btn" href="${esc(a.plex)}" target="_blank" rel="noopener">Plex ↗</a>` : ''}</div>
    </div>`).join('') : '<p class="mute">Ainda nada. Quando algo chegar ao Plex aparece aqui, com um número no separador.</p>'}</div>`;
  if(d.unread){ await api('alerts/read', {}); badge() }
}

// ---------------------------------------------------------------- estatísticas
async function estatisticas(year){
  const [s, ach] = await Promise.all([api('stats' + (year ? '?year=' + year : '')), api('achievements')]);
  const MN = ['jan','fev','mar','abr','mai','jun','jul','ago','set','out','nov','dez'];
  const byM = Object.fromEntries(s.months.map(m => [m.month.slice(5), m]));
  const maxH = Math.max(1, ...s.months.map(m => m.hours));
  const maxS = Math.max(1, ...s.top_shows.map(t => t.hours));
  const earned = ach.reduce((a, u) => a + u.earned, 0), total = ach.reduce((a, u) => a + u.total, 0);
  view.innerHTML = `
  <div class="uhead" style="--c:var(--accent)"><div><h2>O teu ${esc(s.year)}</h2><div class="mute">A partir do histórico do Scrob</div></div>
    <select id="yr" style="width:auto">${s.years.map(y => `<option ${y === s.year ? 'selected' : ''}>${y}</option>`).join('')}</select></div>
  <div class="stats">
    <div class="card stat"><b>${s.hours}</b><span>horas vistas</span></div>
    <div class="card stat"><b>${s.episodes}</b><span>episódios</span></div>
    <div class="card stat"><b>${s.movies}</b><span>filmes</span></div>
    <div class="card stat"><b>${s.shows}</b><span>séries diferentes</span></div>
    <div class="card stat"><b>${s.streak}</b><span>dias seguidos (recorde)</span></div>
    <div class="card stat"><b>${s.active_days}</b><span>dias com algo visto</span></div>
  </div>
  <div class="grid2">
    <div class="stack">
      <div class="card"><h3>Séries do ano</h3><div class="bars">${s.top_shows.map(t => `<div class="barrow"><span class="name">${esc(t.title)}</span><i style="width:${Math.round(t.hours/maxS*100)}%"></i><span class="mute">${t.episodes} ep. · ${t.hours} h</span></div>`).join('') || '<span class="mute">Sem episódios este ano.</span>'}</div></div>
      <div class="card"><h3>Horas por mês</h3><div class="months">${MN.map((m, i) => { const x = byM[String(i+1).padStart(2,'0')]; return `<div title="${m}: ${x ? x.hours : 0} h" style="height:${x ? Math.max(2, Math.round(x.hours/maxH*100)) : 0}%"></div>` }).join('')}</div><div class="mlabels">${MN.map(m => `<span>${m}</span>`).join('')}</div></div>
    </div>
    <div class="stack">
      ${s.binge ? `<div class="card"><h3>Maior maratona</h3><p><b>${s.binge.episodes} episódios</b> de ${esc(s.binge.show)}<br><span class="mute">${new Date(s.binge.date + 'T12:00').toLocaleDateString('pt-PT', {day:'numeric', month:'long'})}</span></p></div>` : ''}
      ${s.best_day ? `<div class="card"><h3>Dia mais cheio</h3><p><b>${s.best_day.count} títulos</b><br><span class="mute">${new Date(s.best_day.date + 'T12:00').toLocaleDateString('pt-PT', {weekday:'long', day:'numeric', month:'long'})}</span></p></div>` : ''}
      ${s.movies_list.length ? `<div class="card"><h3>Últimos filmes</h3><div class="small">${s.movies_list.slice().reverse().map(esc).join('<br>')}</div></div>` : ''}
    </div>
  </div>
  <div class="uhead" style="--c:var(--accent);margin-top:32px"><div><h2>Conquistas</h2><div class="mute">${earned} de ${total} desbloqueadas</div></div></div>
  ${ach.map(u => `<section style="--c:${u.color};margin-top:18px"><h3><span class="dot" style="display:inline-block;margin-right:8px"></span>${esc(u.name)} <span class="mute small">${u.earned}/${u.total}</span></h3>
    <div class="medals">${u.medals.map(m => `<div class="medal ${m.earned ? 'on' : ''}"><b>${m.earned ? '★ ' : ''}${esc(m.name)}</b><span class="mute">${m.done} de ${m.total}</span><div class="bar"><i style="width:${Math.round(m.done/m.total*100)}%"></i></div></div>`).join('')}</div></section>`).join('')}`;
  $('#yr').onchange = e => { history.replaceState(null, '', '#estatisticas/' + e.target.value); estatisticas(e.target.value) };
}

badge(); setInterval(badge, 300000);
route();
})();
