{
const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const nf = (v, d = 0) => v == null ? '—' : v.toLocaleString('fr-FR', {maximumFractionDigits: d, minimumFractionDigits: d});
const FR = {'840':'États-Unis','036':'Australie','124':'Canada','152':'Chili','156':'Chine','180':'RD Congo','276':'Allemagne',
  '356':'Inde','360':'Indonésie','392':'Japon','398':'Kazakhstan','410':'Corée du Sud','484':'Mexique','604':'Pérou','616':'Pologne',
  '643':'Russie','894':'Zambie','586':'Pakistan','496':'Mongolie'};
const MODES = {
  mine: {key: 'mine_2025e_kt', total: 'mine_2025e_kt', label: 'Part de la production minière mondiale 2025e', bins: [2, 5, 10, 20]},
  refinery: {key: 'refinery_2025e_kt', total: 'refinery_2025e_kt', label: 'Part du raffinage mondial 2025e', bins: [2, 5, 10, 20]},
  reserves: {key: 'reserves_kt', total: 'reserves_kt', label: 'Part des réserves mondiales', bins: [2, 5, 8, 15]},
};
const STATUS = {confirme: ['✓', 'Confirmé'], source_unique: ['◐', 'Source unique'], rejete: ['✕', 'Rejeté']};
const KEYS = {quoi: '1', ampleur: '2', duree: '3', substitution: '4', prix_risque: '5'};
const chip = s => `<span class="chip ${esc(s)}">${STATUS[s]?.[0] || ''} ${STATUS[s]?.[1] || esc(s)}</span>`;
const cssv = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

let D, E, RUN, world, mode = 'mine', sel = null, zoom, g, path, proj, svg, activeEvt = null;
let byIso = {}, totals = {}, feats = [];
function evtXY(d) {
  if (d.event.lon != null) return proj([d.event.lon, d.event.lat]);
  // Pas de site précis : premier site connu du pays (le centre géométrique tombe mal
  // pour les pays étroits comme le Chili), sinon centre du pays.
  const site = D.sites.find(x => x.iso_num === d.event.country_iso);
  const f = feats.find(x => x.id === d.event.country_iso);
  if (!site && !f) return null;
  const [x, y] = site ? proj([site.lon, site.lat]) : path.centroid(f);
  const same = E.events.filter(o => o.event.lon == null && o.event.country_iso === d.event.country_iso);
  const k = same.indexOf(d), n = same.length;
  return n > 1 ? [x + 9 * Math.cos(2 * Math.PI * k / n), y + 9 * Math.sin(2 * Math.PI * k / n)] : [x, y];
}

/* ---------- chargement ---------- */
Promise.all(['data/copper.json', 'data/copper-events.json', 'data/copper-run.json', 'data/world-110m.json']
  .map(u => fetch(u).then(r => { if (!r.ok) throw new Error(u); return r.json(); })))
  .then(([d, e, r, w]) => {
    D = d; E = e; RUN = r; world = w;
    for (const p of D.production) {
      if (p.iso_num) byIso[p.iso_num] = p;
      if (p.country.startsWith('World')) totals = p;
    }
    $('#loading').remove();
    drawMap(); overview(); pipeline(); route();
  })
  .catch(err => { $('#loading').textContent = 'Données introuvables (' + err.message + '). Lancez le pipeline ou ouvrez via un serveur local.'; });

const share = (iso, m = mode) => {
  const p = byIso[iso], M = MODES[m];
  return p && p[M.key] ? 100 * p[M.key] / totals[M.total] : null;
};
const colorFor = v => v == null ? cssv('--land') : cssv('--c' + (1 + MODES[mode].bins.filter(b => v >= b).length));

/* ---------- carte ---------- */
function drawMap() {
  svg = d3.select('#map');
  feats = topojson.feature(world, world.objects.countries).features.filter(f => f.id !== '010');
  proj = d3.geoNaturalEarth1();
  path = d3.geoPath(proj);
  g = svg.append('g');
  g.append('g').attr('class', 'countries').selectAll('path').data(feats).join('path')
    .attr('class', 'country').attr('tabindex', -1)
    .on('mousemove', (ev, f) => tipCountry(ev, f)).on('mouseleave', hideTip)
    .on('click', (ev, f) => { ev.stopPropagation(); selectCountry(f); });
  const sitesG = g.append('g');
  const evtG = g.append('g');
  zoom = d3.zoom().scaleExtent([1, 12]).on('zoom', ev => {
    g.attr('transform', ev.transform);
    const k = ev.transform.k;
    g.selectAll('.country').attr('stroke-width', .5 / k);
    sitesG.selectAll('.site').attr('r', 3.6 / Math.sqrt(k)).attr('stroke-width', 1.5 / k);
    sitesG.selectAll('.site-label').style('font-size', (11 / k) + 'px').style('stroke-width', (3 / k) + 'px').attr('x', d => proj([d.lon, d.lat])[0] + 6 / k).attr('y', d => proj([d.lon, d.lat])[1] + 4 / k).attr('opacity', k > 2.2 ? 1 : 0);
    evtG.selectAll('.evt').attr('transform', d => `translate(${evtXY(d)}) scale(${1 / Math.sqrt(k)})`);
  });
  svg.call(zoom).on('dblclick.zoom', null).on('click', () => { if (sel) clearSel(); });

  const resize = () => {
    const el = $('#map'), W = el.clientWidth, H = el.clientHeight;
    proj.fitExtent([[12, 60], [W - 12, H - 20]], {type: 'Sphere'});
    g.selectAll('.country').attr('d', path);
    sitesG.selectAll('*').remove();
    const s = sitesG.selectAll('g').data(D.sites).join('g');
    s.append('circle').attr('class', 'site').attr('r', 3.6).attr('cx', d => proj([d.lon, d.lat])[0]).attr('cy', d => proj([d.lon, d.lat])[1])
      .on('mousemove', (ev, d) => showTip(ev, `<strong>${esc(d.name)}</strong>${esc(FR[d.iso_num] || d.country)} · ${d.stage === 'projet' ? 'projet' : 'mine en production'}<br><span class="note">${esc(d.note)}</span>`))
      .on('mouseleave', hideTip);
    s.append('text').attr('class', 'site-label').attr('x', d => proj([d.lon, d.lat])[0] + 6).attr('y', d => proj([d.lon, d.lat])[1] + 4).attr('opacity', 0).text(d => d.name);
    const ev = evtG.selectAll('g.evt').data(E.events.filter(e => evtXY(e)), d => d.event.id).join(enter => {
      const x = enter.append('g').attr('class', 'evt').attr('tabindex', 0).attr('role', 'button')
        .attr('aria-label', d => 'Événement : ' + d.event.title);
      x.append('circle').attr('class', 'ring').attr('r', 7);
      x.append('circle').attr('class', 'core').attr('r', 7);
      x.on('click', (e, d) => { e.stopPropagation(); openEvent(d.event.id); })
        .on('keydown', (e, d) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openEvent(d.event.id); } })
        .on('mousemove', (e, d) => showTip(e, `<strong>${esc(d.event.title)}</strong>${chip(d.event.status)} <span class="note">${esc(fmtDate(d.event.date))}</span><br><span class="note">Cliquer pour le résumé puis l'analyse</span>`))
        .on('mouseleave', hideTip);
      return x;
    });
    svg.call(zoom.transform, d3.zoomTransform(svg.node()));
  };
  const ro = new ResizeObserver(resize); ro.observe($('#map'));
  paint();

  $('#zin').onclick = () => svg.transition().duration(350).call(zoom.scaleBy, 1.6);
  $('#zout').onclick = () => svg.transition().duration(350).call(zoom.scaleBy, 1 / 1.6);
  $('#zreset').onclick = () => { clearSel(); svg.transition().duration(600).call(zoom.transform, d3.zoomIdentity); };
  document.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => {
    mode = b.dataset.mode;
    document.querySelectorAll('[data-mode]').forEach(x => x.setAttribute('aria-pressed', x === b));
    paint(); overview();
  });
}

function paint() {
  g.selectAll('.country').attr('fill', f => colorFor(share(f.id)));
  const M = MODES[mode], b = M.bins;
  $('#legend').innerHTML = `<strong>${esc(M.label)}</strong>
    <div class="bar">${[1, 2, 3, 4, 5].map(i => `<span style="background:var(--c${i})"></span>`).join('')}</div>
    <div class="ticks"><span>&lt; ${b[0]} %</span><span>${b[1]} %</span><span>${b[2]} %</span><span>&gt; ${b[3]} %</span></div>
    <div class="keys"><span><b style="background:var(--site)"></b>Site minier</span><span><b style="background:var(--ink)"></b>Événement</span><span><b style="background:var(--land)"></b>Non détaillé par l'USGS</span></div>`;
}

function showTip(ev, html) {
  const t = $('#tip'), r = $('.mapwrap').getBoundingClientRect();
  t.innerHTML = html; t.classList.add('on');
  const x = Math.min(ev.clientX - r.left + 14, r.width - t.offsetWidth - 8), y = Math.min(ev.clientY - r.top + 14, r.height - t.offsetHeight - 8);
  t.style.left = x + 'px'; t.style.top = y + 'px';
}
const hideTip = () => $('#tip').classList.remove('on');
function tipCountry(ev, f) {
  const p = byIso[f.id], name = FR[f.id] || f.properties.name, M = MODES[mode];
  if (!p) return showTip(ev, `<strong>${esc(name)}</strong><span class="note">Inclus dans « autres pays » par l'USGS</span>`);
  showTip(ev, `<strong>${esc(name)}</strong><span class="num">${nf(p[M.key])} kt · ${nf(share(f.id), 1)} %</span><br><span class="note">${esc(M.label)}</span>`);
}

function zoomTo(feature) {
  const el = $('#map'), [[x0, y0], [x1, y1]] = path.bounds(feature), W = el.clientWidth, H = el.clientHeight;
  const k = Math.min(8, 0.8 / Math.max((x1 - x0) / W, (y1 - y0) / H));
  svg.transition().duration(750).call(zoom.transform, d3.zoomIdentity.translate(W / 2, H / 2).scale(k).translate(-(x0 + x1) / 2, -(y0 + y1) / 2));
}
function zoomToPoint(lon, lat, k = 4) {
  const el = $('#map'), [x, y] = proj([lon, lat]);
  svg.transition().duration(750).call(zoom.transform, d3.zoomIdentity.translate(el.clientWidth / 2, el.clientHeight / 2).scale(k).translate(-x, -y));
}
function selectCountry(f) {
  sel = f.id;
  g.selectAll('.country').classed('sel', d => d.id === sel);
  zoomTo(f); closeEvent(false); overview();
}
function clearSel() { sel = null; g.selectAll('.country').classed('sel', false); overview(); }

/* ---------- panneau ---------- */
const fmtDate = d => d ? new Date(d + 'T12:00:00').toLocaleDateString('fr-FR', {day: 'numeric', month: 'long', year: 'numeric'}) : 'date inconnue';

function ranking(m) {
  const M = MODES[m];
  return D.production.filter(p => p.iso_num && p[M.key]).map(p => ({iso: p.iso_num, v: p[M.key], s: 100 * p[M.key] / totals[M.total]}))
    .sort((a, b) => b.v - a.v);
}

function overview() {
  const M = MODES[mode], top = ranking(mode).slice(0, 8), max = top[0].s;
  const p = sel && byIso[sel];
  const selName = sel ? (FR[sel] || world.objects.countries.geometries.find(x => x.id === sel)?.properties.name) : '';
  const evts = E.events.filter(e => !sel || e.event.country_iso === sel);
  const head = sel ? `
    <div class="sec"><div class="eyebrow">Pays sélectionné · <button class="ref" id="clr">Vue monde</button></div>
      <h2 style="font-size:26px">${esc(selName)}</h2>
      ${p ? `<div class="kpis">
        <div class="kpi"><b>${nf(share(sel, 'mine'), 1)} %</b><span>de la production minière (${nf(p.mine_2025e_kt)} kt)</span></div>
        <div class="kpi"><b>${nf(share(sel, 'refinery'), 1)} %</b><span>du raffinage (${nf(p.refinery_2025e_kt)} kt)</span></div>
        <div class="kpi"><b>${nf(share(sel, 'reserves'), 1)} %</b><span>des réserves</span></div></div>
        <p class="src">Évolution minière 2024 → 2025e : ${p.mine_2024_kt ? nf(100 * (p.mine_2025e_kt - p.mine_2024_kt) / p.mine_2024_kt, 1) + ' %' : 'n.d.'} · Source : <a href="${esc(p.source_url)}" target="_blank" rel="noopener">${esc(p.source_label)}</a></p>`
      : `<p class="src">L'USGS ne détaille pas ce pays : il est compté dans « autres pays ».</p>`}
    </div>` : `
    <div class="sec"><div class="eyebrow">Cuivre · données USGS 2025e · mis à jour ${esc(fmtDate(D.updated.slice(0, 10)))}</div>
      <h2 style="font-size:24px">La mine est au Chili, le raffinage est en Chine</h2>
      <div class="kpis">
        <div class="kpi"><b>${nf(totals.mine_2025e_kt / 1000, 0)} Mt</b><span>production minière mondiale</span></div>
        <div class="kpi"><b>${nf(share('152', 'mine'), 0)} %</b><span>Chili, 1er mineur</span></div>
        <div class="kpi"><b>${nf(share('156', 'refinery'), 0)} %</b><span>Chine, 1er raffineur</span></div>
      </div>
      ${E.market ? `<p class="src">Contexte prix : ${esc(E.market.label)} ${nf(E.market.value)} ${esc(E.market.unit)} le ${esc(fmtDate(E.market.date))} · <a href="${esc(E.market.url)}" target="_blank" rel="noopener">${esc(E.market.source)}</a></p>` : ''}
    </div>`;
  $('#overview').innerHTML = head + `
    <div class="sec"><h3 style="font-size:16px">Événements ${sel ? 'dans ce pays' : 'suivis'}</h3>
      ${E.seed ? '<p class="note">Amorcés à la main le 6 déc. 2026 et passés par les contrôles du pipeline ; remplacés au premier run automatique.</p>' : ''}
      <div class="list">${evts.length ? evts.map(e => `
        <button class="card" data-evt="${esc(e.event.id)}">
          <div class="meta">${chip(e.event.status)}<span>${esc(fmtDate(e.event.date))}</span></div>
          <h3>${esc(e.event.title)}</h3>
          <div class="meta"><span>${e.facts.length} faits</span><span>${e.brief ? 'Brève' : e.analysis ? 'Résumé + analyse' : 'Résumé seul'}</span><span>À relire</span></div>
        </button>`).join('') : '<p class="note">Aucun événement vérifié pour ce pays.</p>'}</div>
    </div>
    <div class="sec"><h3 style="font-size:16px">${esc(M.label)}</h3>
      <div class="rows">${top.map(r => `
        <button class="row ${r.iso === sel ? 'hi' : ''}" data-iso="${esc(r.iso)}">
          <span>${esc(FR[r.iso] || r.iso)}</span><span class="track"><span class="fill" style="width:${(100 * r.s / max).toFixed(1)}%;display:block"></span></span><span class="v">${nf(r.s, 1)} %</span>
        </button>`).join('')}</div>
      <p class="src">Source : <a href="https://pubs.usgs.gov/periodicals/mcs2026/mcs2026-copper.pdf" target="_blank" rel="noopener">USGS, Mineral Commodity Summaries 2026, cuivre</a> (2025 = estimations).</p>
    </div>`;
  $('#clr')?.addEventListener('click', clearSel);
  document.querySelectorAll('[data-evt]').forEach(b => b.onclick = () => openEvent(b.dataset.evt));
  document.querySelectorAll('[data-iso]').forEach(b => b.onclick = () => {
    const f = topojson.feature(world, world.objects.countries).features.find(x => x.id === b.dataset.iso);
    if (f) selectCountry(f);
  });
}

/* ---------- tiroir d'événement : résumé puis analyse ---------- */
function refsHtml(text, ctx) {
  return esc(text).replace(/\[([FDC]\d+)\]/g, (m, id) => ctx.has(id) ? `<button class="ref" data-ref="${id}" aria-expanded="false">${id}</button>` : m);
}

function openEvent(id) {
  const e = E.events.find(x => x.event.id === id);
  if (!e) return;
  activeEvt = e;
  d3.selectAll('.evt').classed('active', d => d.event.id === id);
  if (svg && e.event.lat != null) zoomToPoint(e.event.lon, e.event.lat, 4);
  else if (svg) { const f = feats.find(x => x.id === e.event.country_iso); if (f) zoomTo(f); }
  const ctx = new Map();
  e.facts.forEach(f => ctx.set(f.id, {t: 'F', f}));
  e.computed.forEach(c => ctx.set(c.id, {t: 'C', c}));
  D.datapoints.forEach(d => ctx.set(d.id, {t: 'D', d}));
  const a = e.analysis, s = e.summary;
  $('#drawer').innerHTML = `
    <div class="dhead">
      <button class="back" id="back">← Retour</button>
      <div class="meta">${chip(e.event.status)}<span>${esc(fmtDate(e.event.date))}</span><span>${esc(FR[e.event.country_iso] || '')}</span></div>
      <h2>${esc(e.event.title)}</h2>
      <nav class="steps"><a href="#r-sum">1. Résumé</a><a href="#r-ana">2. Analyse</a><a href="#r-src">3. Preuves</a></nav>
    </div>
    <div class="sec block" id="r-sum"><h3>Résumé <small>les faits, sans interprétation</small></h3>
      <ul class="bul">${s.bullets.map(b => `<li>${refsHtml(b, ctx)}</li>`).join('')}</ul></div>
    <div class="sec block" id="r-ana"><h3>Analyse <small>grille en 5 questions</small></h3>
      ${a ? `<div class="verdict">
          <div>Sens<b>${esc(a.impact_direction)}</b></div><div>Horizon<b>${esc(a.horizon)}</b></div>
          <div>Confiance<b>${nf(a.confidence * 100)} %</b><span class="meter"><i style="width:${a.confidence * 100}%"></i></span></div></div>
        ${a.sections.map(q => `<div class="q"><h4><em>${KEYS[q.key] || '•'}</em>${esc(q.title)}</h4><p>${refsHtml(q.text, ctx)}</p></div>`).join('')}
        ${e.computed.length ? `<table><thead><tr><th>Calcul exécuté par code</th><th>Formule</th><th>Résultat</th></tr></thead><tbody>
          ${e.computed.map(c => `<tr><td>${esc(c.id)} · ${esc(c.label)}</td><td><code>${esc(c.formula)}</code></td><td class="n">${nf(c.value, 2)} ${esc(c.unit)}</td></tr>`).join('')}</tbody></table>` : ''}`
      : `<p class="ctl">${esc(e.analysis_withheld_reason || 'Pas d\'analyse pour cet événement.')}</p>`}
    </div>
    <div class="sec block" id="r-src"><h3>Preuves <small>une citation vérifiée par source</small></h3>
      ${e.facts.map(f => `<div class="ev" id="ev-${esc(f.id)}">
        <div class="meta"><strong style="color:var(--ink)">${esc(f.id)}</strong>${chip(f.status)}<span>${new Set(f.evidence.map(x => x.origin)).size} origine(s)</span></div>
        <p style="margin:6px 0">${esc(f.claim)}</p>
        ${f.evidence.map(x => `<div class="who"><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.domain)}</a><span>origine : ${esc(x.origin)}</span></div><blockquote>« ${esc(x.quote)} »</blockquote>`).join('')}
      </div>`).join('')}
      <div class="ctl"><span>${e.control.passed ? '✓' : '✕'}</span><span>${e.control.passed
        ? 'Contrôles passés : citations retrouvées dans les pages, chiffres ancrés dans les sources, références existantes.'
        : 'Contrôle échoué : ' + esc([...e.control.issues, ...e.control.ungrounded_numbers, ...e.control.unknown_refs].join(' · '))}
        ${e.control.needs_human_review ? ' Relecture humaine requise avant diffusion.' : ''}</span></div>
    </div>`;
  const dr = $('#drawer');
  dr.classList.add('open'); dr.scrollTop = 0;
  $('#back').onclick = () => closeEvent(true);
  dr.querySelectorAll('.steps a').forEach(l => l.onclick = ev => { ev.preventDefault(); dr.querySelector(l.getAttribute('href')).scrollIntoView({behavior: 'smooth', block: 'start'}); });
  dr.querySelectorAll('[data-ref]').forEach(b => b.onclick = () => togglePop(b, ctx.get(b.dataset.ref)));
  try { history.replaceState(null, '', '#' + id); } catch (_) {}
  $('#back').focus({preventScroll: true});
}

function togglePop(btn, item) {
  const next = btn.nextElementSibling;
  if (next && next.classList.contains('pop')) { next.remove(); btn.setAttribute('aria-expanded', 'false'); return; }
  let html = '';
  if (item.t === 'F') html = `${chip(item.f.status)} ${esc(item.f.claim)}<br><q>${esc(item.f.evidence[0].quote)}</q> — <a href="${esc(item.f.evidence[0].url)}" target="_blank" rel="noopener">${esc(item.f.evidence[0].domain)}</a>`;
  if (item.t === 'D') html = `<strong>${esc(item.d.label)}</strong> : ${nf(item.d.value, 2)} ${esc(item.d.unit)}${item.d.formula ? ` (<code>${esc(item.d.formula)}</code>)` : ''}<br><a href="${esc(item.d.source_url)}" target="_blank" rel="noopener">${esc(item.d.source_label)}</a>`;
  if (item.t === 'C') html = `<strong>${esc(item.c.label)}</strong> : ${nf(item.c.value, 2)} ${esc(item.c.unit)}<br>Formule exécutée par code : <code>${esc(item.c.formula)}</code>`;
  const span = document.createElement('span');
  span.className = 'pop'; span.innerHTML = html;
  btn.after(span); btn.setAttribute('aria-expanded', 'true');
}

function closeEvent(resetZoom) {
  $('#drawer').classList.remove('open');
  activeEvt = null;
  d3.selectAll('.evt').classed('active', false);
  try { if (location.hash.startsWith('#E-')) history.replaceState(null, '', '#carte'); } catch (_) {}
  if (resetZoom && svg && !sel) svg.transition().duration(600).call(zoom.transform, d3.zoomIdentity);
}

/* ---------- vue méthode ---------- */
function pipeline() {
  const A = [
    ['Collecteur', 'Lit les flux RSS, filtre par mots-clés, déduplique et récupère le texte intégral.', 'code'],
    ['Extracteur', 'Transforme chaque article en faits atomiques, chacun avec une citation exacte.', 'LLM'],
    ['Vérificateur', 'Retrouve la citation dans la page, cherche une 2e origine indépendante.', 'code + LLM, prompt séparé'],
    ['Résumeur', 'Écrit le résumé factuel, à partir des seuls faits vérifiés.', 'LLM'],
    ['Analyste', 'Applique la grille en 5 questions ; ses calculs sont exécutés par code.', 'LLM + code'],
    ['Contrôleur', 'Bloque tout chiffre sans source, toute référence inconnue, toute extrapolation.', 'code + LLM'],
  ];
  $('#chain').innerHTML = A.map((a, i) => `<div class="agent"><div class="n">Agent ${i + 1}</div><h3>${a[0]}</h3><p>${a[1]}</p><span class="tag">${a[2]}</span></div>`).join('');
  $('#runlog').innerHTML = `<h3 style="font-size:16px;margin-bottom:8px">Dernier passage · ${esc(fmtDate(RUN.updated.slice(0, 10)))}</h3>
    <table><tbody>${RUN.trace.map(t => `<tr><td>${esc(t.agent)}</td><td>${esc(Object.entries(t).filter(([k]) => k !== 'agent').map(([k, v]) => k + ' : ' + v).join(' · '))}</td></tr>`).join('')}</tbody></table>
    <h3 style="font-size:16px;margin:16px 0 8px">Faits rejetés</h3>
    ${RUN.rejected.length ? `<table><tbody>${RUN.rejected.map(r => `<tr><td>${esc(r.claim)}</td><td>${esc(r.reason)}</td></tr>`).join('')}</tbody></table>` : '<p class="note">Aucun rejet sur ce passage.</p>'}`;
}

/* ---------- navigation ---------- */
function show(view) {
  document.querySelectorAll('[data-view]').forEach(t => t.setAttribute('aria-selected', t.dataset.view === view));
  $('#v-carte').hidden = view !== 'carte';
  $('#v-pipeline').hidden = view !== 'pipeline';
}
function route() {
  const h = location.hash.slice(1);
  if (h === 'pipeline') return show('pipeline');
  show('carte');
  if (h.startsWith('E-')) openEvent(h);
}
document.querySelectorAll('[data-view]').forEach(t => t.onclick = () => { show(t.dataset.view); try { history.replaceState(null, '', '#' + t.dataset.view); } catch (_) {} });
window.addEventListener('hashchange', route);

/* ---------- palette de commandes (Ctrl K) ---------- */
let items = [], idx = 0;
function openCmd() {
  if (!D) return;
  items = [
    ...E.events.map(e => ({label: e.event.title, sub: 'Événement', go: () => { show('carte'); openEvent(e.event.id); }})),
    ...D.sites.map(s => ({label: s.name, sub: 'Site · ' + (FR[s.iso_num] || s.country), go: () => { show('carte'); closeEvent(false); zoomToPoint(s.lon, s.lat, 5); }})),
    ...topojson.feature(world, world.objects.countries).features.map(f => ({label: FR[f.id] || f.properties.name, sub: byIso[f.id] ? 'Pays · ' + nf(share(f.id, 'mine'), 1) + ' % de la mine' : 'Pays', go: () => { show('carte'); selectCountry(f); }})),
  ];
  $('#cmd').classList.add('on'); $('#cmdq').value = ''; renderCmd(); $('#cmdq').focus();
}
const closeCmd = () => $('#cmd').classList.remove('on');
function renderCmd() {
  const q = $('#cmdq').value.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '');
  const res = items.filter(i => i.label.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '').includes(q)).slice(0, 8);
  idx = Math.min(idx, Math.max(res.length - 1, 0));
  $('#cmdres').innerHTML = res.map((r, i) => `<button role="option" data-i="${i}" aria-selected="${i === idx}"><span>${esc(r.label)}</span><small>${esc(r.sub)}</small></button>`).join('') || '<p class="note" style="padding:10px">Aucun résultat.</p>';
  $('#cmdres').querySelectorAll('button').forEach(b => b.onclick = () => { closeCmd(); res[+b.dataset.i].go(); });
  renderCmd.res = res;
}
$('#openCmd').onclick = openCmd;
$('#cmdq').addEventListener('input', () => { idx = 0; renderCmd(); });
$('#cmd').addEventListener('click', e => { if (e.target.id === 'cmd') closeCmd(); });
document.addEventListener('keydown', e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openCmd(); return; }
  if ($('#cmd').classList.contains('on')) {
    const res = renderCmd.res || [];
    if (e.key === 'Escape') closeCmd();
    if (e.key === 'ArrowDown') { idx = Math.min(idx + 1, res.length - 1); renderCmd(); e.preventDefault(); }
    if (e.key === 'ArrowUp') { idx = Math.max(idx - 1, 0); renderCmd(); e.preventDefault(); }
    if (e.key === 'Enter' && res[idx]) { closeCmd(); res[idx].go(); }
    return;
  }
  if (e.key === 'Escape' && activeEvt) closeEvent(true);
});
}
