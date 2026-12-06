/* Tender Brief front end. No framework, no build step.
   SECURITY: every piece of tender text is inserted with textContent (through h() below), never
   as HTML, so a malicious document cannot inject script into this page. */
(() => {
  'use strict';

  // ---------- tiny DOM helpers ----------
  const $ = (sel, root = document) => root.querySelector(sel);
  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'text') el.textContent = v;
      else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid == null || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  const clear = (el) => { while (el.firstChild) el.removeChild(el.firstChild); return el; };
  const pill = (text, kind, title) => h('span', { class: `pill ${kind || ''}`, title }, text);
  const chip = (text, title) => h('span', { class: 'chip', title }, text);
  const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 3 });
  const fmtNum = (n) => nf.format(n);
  const prettyUnit = (u) => (u || '').replace(/m3/g, 'm³').replace(/cm2/g, 'cm²').replace(/\bdeg ?C\b/g, '°C');
  const fmtSize = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
  const plural = (n, one, many) => `${n} ${n === 1 ? one : (many || one + 's')}`;

  // ---------- wording shown to the user ----------
  const NAV = [['overview', 'Upload & Pack Overview'], ['pumps', 'Pumps (Part A)'], ['conditions', 'Conditions (Part B)'],
               ['issues', 'Conflicts & Missing Data'], ['export', 'Export & Security']];
  const ROLE = { main_tender: 'Main tender', corrigendum: 'Corrigendum', annexure: 'Annexure', boq: 'Bill of quantities', drawing: 'Drawing', other: 'Other' };
  const GROUPS = [['duty', 'Duty and operation'], ['fluid', 'Liquid handled'], ['construction', 'Construction and materials'],
                  ['drive', 'Motor and electrical'], ['site', 'Site conditions'], ['standards', 'Standards'], ['other', 'Other parameters']];
  // Used only to open results saved by older versions, which had no "group" field.
  const KEY_GROUP = { flow_rate: 'duty', total_head: 'duty', design_pressure: 'duty', npsh_available: 'duty', suction_condition: 'duty', suction_lift: 'duty',
    pump_speed: 'duty', operating_hours: 'duty', duty_standby: 'duty', fluid_type: 'fluid', fluid_temperature: 'fluid', specific_gravity: 'fluid', viscosity: 'fluid',
    ph: 'fluid', solids_content: 'fluid', max_solid_size: 'fluid', chloride_content: 'fluid', pump_configuration: 'construction', orientation: 'construction',
    number_of_stages: 'construction', material_casing: 'construction', material_impeller: 'construction', material_shaft: 'construction', shaft_seal: 'construction',
    motor_power: 'drive', motor_speed: 'drive', voltage: 'drive', frequency: 'drive', phase: 'drive', motor_enclosure: 'drive', starting_method: 'drive',
    min_efficiency: 'drive', ambient_temperature: 'site', site_altitude: 'site', standards: 'standards' };
  const SPECIAL = { approved_makes: 'Approved makes', testing_inspection: 'Testing and inspection', performance_guarantee: 'Performance guarantees',
                    accessories_scope: 'Accessories and scope', spares_service: 'Spares and after-sales service', noise_vibration: 'Noise and vibration',
                    operation_control: 'Operation and control', construction_detail: 'Construction details', other: 'Other requirements' };
  const COND_SECTIONS = [
    ['All deadlines and time limits', ['deadline']], ['Money: deposits and fees', ['deposit_fee']], ['Who can bid', ['eligibility']],
    ['Documents to submit', ['documents']], ['Penalties', ['penalty']], ['Payment and contract terms', ['payment', 'contract_terms']],
    ['Site and delivery', ['site_delivery']], ['Legal and other', ['legal', 'other']]];
  const CRIT_TYPE = { disqualification: 'Can disqualify', deadline: 'Hard deadline', money: 'Money at stake', compliance: 'Must comply' };
  const CONFLICT_SECTIONS = [
    [['corrigendum_change'], 'Changed by corrigendum', 'The tender was amended. Values elsewhere in this report already use the amended version.'],
    [['internal_inconsistency', 'cross_file_mismatch'], 'Documents disagree', 'Two places in the tender say different things, or something refers to a missing item. Ask the buyer before bidding.'],
    [['unrealistic_value'], 'Values that look unrealistic', 'These numbers are outside what is physically plausible, which usually means a typing error in the tender.'],
    [['superseded_source'], 'Old or superseded sources', 'These sources are marked as drafts or not to be used. They were ignored.']];
  const CHECK_TEXT = {
    unverified_quote: 'The quoted text could not be found in the uploaded documents. Check this value in the original.',
    value_not_in_quote: 'This number does not appear in its own quote. It may be calculated or misread.',
    no_evidence: 'No source was given for this value.',
    unit_unclear: 'The unit is missing or not recognised, so the value could not be converted to a standard unit.',
    out_of_range: 'This value looks unrealistic. Check it against the tender.' };
  const EXPORTS = [
    ['json', 'Everything (JSON)', 'The full structured result with sources. Best for databases and other software.', 'tender_result.json'],
    ['pumps', 'Pump specifications (CSV)', 'One row per parameter with value, unit, standard unit and source. Opens in Excel.', 'pump_specifications.csv'],
    ['conditions', 'Bid conditions (CSV)', 'One row per condition with severity, amount or date, and source.', 'bid_conditions.csv'],
    ['issues', 'Issues and missing data (CSV)', 'Corrigendum changes, conflicts, values not stated and items left out.', 'issues_and_missing_data.csv']];
  const STEPS = ['Read the files', 'Read scanned pages', 'Map the tender pack', 'Extract pumps and conditions', 'Look for conflicts', 'Check every value'];

  // ---------- state ----------
  const S = { phase: 'idle', view: 'overview', files: [], rejected: [], result: null, session: null, config: null,
              job: { stage: '', pct: 0 }, error: '', q: '', sev: 'all', file: 'all', pump: 0, fromFile: false, lastFocus: null, t0: 0, timer: null };

  // ---------- API ----------
  function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers, S.session ? { 'X-Session-Id': S.session } : {});
    return fetch(path, Object.assign({}, opts, { headers }));
  }
  function toast(text) {
    const t = $('#toast'); t.textContent = text; t.classList.add('show');
    clearTimeout(toast.timer); toast.timer = setTimeout(() => t.classList.remove('show'), 3200);
  }
  function saveBlob(data, name, type) {
    const blob = data instanceof Blob ? data : new Blob([data], { type });
    const a = h('a', { href: URL.createObjectURL(blob), download: name });
    document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1500);
  }
  const elapsed = () => { const s = Math.floor((Date.now() - S.t0) / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
  function startTimer() { stopTimer(); S.t0 = Date.now(); S.timer = setInterval(() => { const e = $('#elapsed'); if (e) e.textContent = elapsed(); }, 1000); }
  function stopTimer() { if (S.timer) clearInterval(S.timer); S.timer = null; }

  // ---------- upload flow ----------
  const OK_EXT = ['.pdf', '.xlsx', '.png', '.jpg', '.jpeg'];
  function addFiles(list) {
    const max = S.config ? S.config.max_files : 15, maxMb = S.config ? S.config.max_file_mb : 60;
    for (const f of list) {
      const ext = '.' + (f.name.split('.').pop() || '').toLowerCase();
      if (!OK_EXT.includes(ext)) { S.rejected.push({ name: f.name, reason: 'Only PDF, Excel (.xlsx), PNG and JPG files can be used.' }); continue; }
      if (f.size > maxMb * 1048576) { S.rejected.push({ name: f.name, reason: `This file is larger than ${maxMb} MB.` }); continue; }
      if (S.files.length >= max) { S.rejected.push({ name: f.name, reason: `A pack can have at most ${max} files.` }); continue; }
      if (!S.files.some((x) => x.name === f.name && x.size === f.size)) S.files.push(f);
    }
    renderView();
  }
  async function analyse() {
    S.error = ''; S.rejected = []; S.phase = 'uploading'; S.job = { stage: 'Uploading your files', pct: 1 }; startTimer(); renderView();
    try {
      const fd = new FormData(); S.files.forEach((f) => fd.append('files', f, f.name));
      const up = await fetch('/api/upload', { method: 'POST', body: fd });
      const j = await up.json();
      S.rejected = j.rejected || [];
      if (!up.ok || !j.session_id) { stopTimer(); S.phase = 'idle'; S.error = 'None of the files could be used. See the notes below.'; return renderView(); }
      S.session = j.session_id; renderChrome();
      const st = await api('/api/analyze', { method: 'POST' });
      if (!st.ok) throw new Error('start');
      S.phase = 'running'; poll();
    } catch (e) { stopTimer(); S.phase = 'idle'; S.error = 'Could not reach the app. Check that it is still running, then try again.'; renderView(); }
  }
  async function poll() {
    try {
      const r = await api('/api/status');
      if (r.status === 404) { stopTimer(); S.phase = 'idle'; S.session = null; S.error = 'This session expired. Please upload your files again.'; return renderAll(); }
      const s = await r.json();
      S.job = { stage: s.stage, pct: s.pct };
      if (s.state === 'done') {
        stopTimer(); const res = await api('/api/result'); S.result = await res.json(); S.phase = 'done'; S.view = 'pumps'; S.pump = 0; S.files = [];
        return renderAll();
      }
      if (s.state === 'error') { stopTimer(); S.phase = 'idle'; S.error = s.error || 'The analysis failed. Please try again.'; return renderView(); }
      renderView(); setTimeout(poll, 1500);
    } catch (e) { stopTimer(); S.phase = 'idle'; S.error = 'Lost contact with the app. Check that it is still running.'; renderView(); }
  }
  async function purge(silent) {
    if (!silent && !confirm('Delete all uploaded data and results from this session?')) return;
    stopTimer();
    if (S.session) { try { await api('/api/session', { method: 'DELETE' }); } catch (e) { /* session may be gone already */ } }
    Object.assign(S, { phase: 'idle', view: 'overview', files: [], rejected: [], result: null, session: null, error: '', q: '', sev: 'all', file: 'all', pump: 0, fromFile: false });
    closeDrawer(); renderAll(); window.scrollTo({ top: 0 }); if (!silent) toast('Session cleared. Everything was deleted from memory.');
  }
  function loadSaved(file) {
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const obj = JSON.parse(reader.result);
        if (!obj || !Array.isArray(obj.pumps) || !Array.isArray(obj.conditions)) throw new Error('shape');
        for (const k of ['conflicts', 'missing_data', 'excluded_items', 'non_pump_items', 'common_requirements', 'warnings', 'files']) obj[k] = obj[k] || [];
        obj.tender = obj.tender || {};
        // Be forgiving about older files: fill in anything the newer screens expect.
        const fix = (o) => { o.evidence = o.evidence || []; return o; };
        obj.pumps.forEach((p) => {
          p.quantity = fix(p.quantity || {}); p.parameters = p.parameters || []; p.special_requirements = p.special_requirements || [];
          p.parameters.forEach((x) => { fix(x); x.checks = x.checks || []; x.group = x.group || KEY_GROUP[x.key] || 'other'; x.label = x.label || x.key; });
          p.special_requirements.forEach(fix);
        });
        ['conditions', 'conflicts', 'excluded_items', 'non_pump_items', 'common_requirements'].forEach((k) => obj[k].forEach(fix));
        obj.files = obj.files.map((f) => Object.assign({ role: 'other', status: 'ok', message: '' }, f));
        Object.assign(S, { result: obj, phase: 'done', view: 'pumps', pump: 0, fromFile: true, session: null, error: '' }); renderAll();
      } catch (e) { S.error = 'That file is not a result saved by this tool.'; renderView(); }
    };
    reader.readAsText(file);
  }

  // ---------- value formatting ----------
  function valueNode(p, withStd = true) {
    const hasV = p.value != null, hasM = p.value_max != null;
    let main = '';
    if (hasV && hasM) main = `${fmtNum(p.value)} to ${fmtNum(p.value_max)}`;
    else if (hasM) main = `up to ${fmtNum(p.value_max)}`;
    else if (hasV) main = fmtNum(p.value);
    if (p.value_text) main = main ? `${main} (${p.value_text})` : p.value_text;
    const u = prettyUnit(p.unit), us = prettyUnit(p.unit_std);
    let std = null;
    const sameNumbers = (p.value_std == null || p.value_std === p.value) && (p.value_max_std == null || p.value_max_std === p.value_max);
    if (withStd && us && us !== u && !sameNumbers && (p.value_std != null || p.value_max_std != null)) {   // skip when only the spelling differs (m3/hr vs m3/h)
      const lo = p.value_std, hi = p.value_max_std;
      std = lo != null && hi != null ? `${fmtNum(lo)} to ${fmtNum(hi)}` : fmtNum(lo != null ? lo : hi);
    }
    return h('span', {}, main, (hasV || hasM) && u ? h('span', { class: 'u' }, u) : null, std ? h('span', { class: 's' }, `Standard unit: ${std} ${us}`) : null);
  }
  const plainValue = (p) => [p.value != null ? fmtNum(p.value) : '', p.value_max != null ? `to ${fmtNum(p.value_max)}` : '', p.value_text || '', prettyUnit(p.unit)].filter(Boolean).join(' ');

  // ---------- filters ----------
  const matchesFile = (o) => S.file === 'all' || (o.evidence || []).some((e) => e.file_name === S.file);
  const matchesText = (...parts) => !S.q || parts.join(' ').toLowerCase().includes(S.q.toLowerCase());

  // ---------- evidence drawer ----------
  function openDrawer(spec) {
    S.lastFocus = document.activeElement;
    const d = clear($('#drawer'));
    d.append(
      h('div', { class: 'drawer-head' }, h('div', {}, h('h2', { text: spec.title }), spec.subtitle ? h('p', { text: spec.subtitle }) : null),
        h('button', { class: 'x-btn', type: 'button', 'aria-label': 'Close', onclick: closeDrawer }, '×')),
      h('div', { class: 'drawer-body' },
        spec.value ? h('div', { class: 'd-value' }, h('b', {}, spec.value), spec.valueNote ? h('small', { text: spec.valueNote }) : null) : null,
        spec.badges && spec.badges.length ? h('div', { class: 'chips' }, spec.badges) : null,
        spec.note ? h('p', { class: 'note', text: spec.note }) : null,
        spec.checks && spec.checks.length ? h('div', { class: 'd-why' }, h('b', {}, 'Worth a second look'), h('ul', {}, spec.checks.map((c) => h('li', { text: CHECK_TEXT[c] || c })))) : null,
        h('h3', { class: 'sub-title', text: (spec.evidence || []).length ? 'Where this came from' : 'No source recorded' }),
        (spec.evidence || []).map(evidenceCard)));
    $('#scrim').hidden = false; d.classList.add('open'); d.setAttribute('aria-hidden', 'false'); d.focus();
  }
  function closeDrawer() {
    const d = $('#drawer'); if (!d.classList.contains('open')) return;
    d.classList.remove('open'); d.setAttribute('aria-hidden', 'true'); $('#scrim').hidden = true;
    if (S.lastFocus && document.contains(S.lastFocus)) S.lastFocus.focus();
  }
  function evidenceCard(e) {
    const status = e.verified
      ? (e.match === 'approximate' ? pill('Found approximately', 'check soft', 'This text was read from an image, so the match is not exact.') : pill('Found in the document', 'ok soft'))
      : pill('Not found in the documents', 'check soft', 'Check this quote manually.');
    return h('div', { class: 'ev' + (e.verified ? '' : ' unverified') },
      h('div', { class: 'ev-top' }, h('span', { class: 'ev-file', text: e.file_name || 'Unknown file' }),
        e.locator ? chip(e.locator) : null, e.clause ? chip(`Clause ${e.clause}`) : null, status),
      h('blockquote', { text: e.snippet }));
  }
  function paramFlags(p) {
    const out = [];
    if (p.status === 'amended') out.push(pill('Amended', 'amend soft', 'Changed by a corrigendum'));
    if (p.status === 'conflicting') out.push(pill('Conflicting', 'check soft', 'Sources disagree'));
    if ((p.checks || []).length) out.push(pill('Check', 'check soft', 'Click to see why'));
    return out;
  }
  function openParam(p, pump) {
    openDrawer({ title: p.label + (p.qualifier ? ` (${p.qualifier})` : ''), subtitle: pump.pump_type,
      value: p.status === 'not_stated' ? 'NOT STATED IN TENDER' : plainValue(p),
      valueNote: p.unit_std && p.unit_std !== p.unit && p.value_std != null && p.value_std !== p.value ? `Standard unit: ${fmtNum(p.value_std)} ${prettyUnit(p.unit_std)}` : null,
      badges: paramFlags(p), note: p.note, checks: p.checks, evidence: p.evidence });
  }

  // ---------- chrome: app bar, tender head, tabs, filters ----------
  function setView(v) { S.view = v; S.q = ''; S.sev = 'all'; S.file = 'all'; closeDrawer(); renderAll(); window.scrollTo({ top: 0 }); }
  function stats() {
    const r = S.result;
    const flagged = r.pumps.reduce((n, p) => n + p.parameters.filter((x) => (x.checks || []).length).length, 0)
      + r.conditions.filter((c) => c.evidence.length && c.evidence.every((e) => !e.verified)).length;
    return { types: r.pumps.length, units: r.pumps.reduce((n, p) => n + (p.quantity.value || 0), 0),
             critical: r.conditions.filter((c) => c.severity === 'CRITICAL').length, total: r.conditions.length,
             missing: r.missing_data.length, conflicts: r.conflicts.length, amended: r.conflicts.filter((c) => c.kind === 'corrigendum_change').length, flagged };
  }
  function renderChrome() {
    $('#clear-session').hidden = !(S.result || S.session);
    const r = S.result, head = clear($('#head')), tabs = clear($('#tabs'));
    tabs.hidden = !r;
    if (!r) return;
    const s = stats();
    const cell = (k, v, cls, sub, view) => h('button', { class: 'cell', type: 'button', onclick: () => setView(view) }, h('span', { class: 'k', text: k }), h('span', { class: `v ${cls}`, text: v }), h('span', { class: 's', text: sub }));
    head.append(
      h('div', { class: 'eyebrow', text: [r.tender.tender_number ? `Tender no. ${r.tender.tender_number}` : 'Tender', r.tender.issuer].filter(Boolean).join('  ·  ') }),
      h('h1', { text: r.tender.title || 'Untitled tender', title: r.tender.title || '' }),
      h('div', { class: 'titleblock' },
        cell('Pump types', s.types, '', `${fmtNum(s.units)} units in total`, 'pumps'),
        cell('Critical conditions', s.critical, s.critical ? 'pink' : '', `of ${s.total} bid conditions`, 'conditions'),
        cell('Not stated', s.missing, s.missing ? 'orange' : '', 'values the tender omits', 'issues'),
        cell('Conflicts and changes', s.conflicts, s.amended ? 'soft' : '', `${s.amended} from corrigendum`, 'issues'),
        cell('To double-check', s.flagged, s.flagged ? 'orange' : '', 'not fully verified', 'pumps')));
    for (const [id, label] of NAV) {
      const count = ({ pumps: r.pumps.length, conditions: r.conditions.length, issues: r.conflicts.length + r.missing_data.length })[id];
      tabs.append(h('button', { class: 'tab', type: 'button', 'aria-current': S.view === id ? 'page' : null, onclick: () => setView(id) }, label, count != null ? h('span', { class: 'n', text: count }) : null));
    }
  }
  function renderFilters() {
    const box = clear($('#filters')); box.className = ''; const r = S.result;
    if (!r || !['pumps', 'conditions', 'issues'].includes(S.view)) return;
    box.className = 'toolbar';
    box.append(h('input', { class: 'field', id: 'search', type: 'search', placeholder: 'Search this page  (press / to jump here)', 'aria-label': 'Search', value: S.q,
      oninput: (e) => { S.q = e.target.value; renderView(); } }));
    if (S.view === 'conditions') {
      const seg = h('div', { class: 'seg', role: 'group', 'aria-label': 'Severity' });
      for (const [val, label] of [['all', 'All'], ['CRITICAL', 'Critical'], ['ROUTINE', 'Routine']])
        seg.append(h('button', { type: 'button', 'aria-pressed': String(S.sev === val), onclick: () => { S.sev = val; renderFilters(); renderView(); } }, label));
      box.append(seg);
    }
    const names = (r.files || []).map((f) => f.name);
    if (names.length > 1) box.append(h('select', { class: 'field', 'aria-label': 'Filter by source file', onchange: (e) => { S.file = e.target.value; renderView(); } },
      h('option', { value: 'all', text: 'All source files' }), names.map((n) => h('option', { value: n, text: n, selected: S.file === n }))));
  }
  function renderView() {
    const v = clear($('#view'));
    if (!S.result && S.view === 'export') v.append(h('div', { class: 'row-actions' }, h('button', { class: 'btn', type: 'button', onclick: () => setView('overview') }, 'Back')), viewExport());
    else if (!S.result || S.view === 'overview') v.append(S.result ? viewPackOverview(S.result) : viewUpload());
    else if (S.view === 'pumps') v.append(viewPumps());
    else if (S.view === 'conditions') v.append(viewConditions());
    else if (S.view === 'issues') v.append(viewIssues());
    else v.append(viewExport());
  }
  function renderAll() { renderChrome(); renderFilters(); renderView(); }

  // ---------- upload / progress ----------
  function stepIndex(stage) {
    const s = (stage || '').toLowerCase();
    if (s.includes('checking') || s.includes('done')) return 5;
    if (s.includes('conflicts')) return 4;
    if (s.includes('finding') || s.includes('specifications')) return 3;
    if (s.includes('mapping')) return 2;
    if (s.includes('scanned')) return 1;
    return 0;
  }
  function viewUpload() {
    if (S.phase === 'uploading' || S.phase === 'running') {
      const idx = stepIndex(S.job.stage), fill = h('i'); fill.style.width = `${Math.max(3, S.job.pct)}%`;   // CSSOM is allowed by our CSP, style="" attributes are not
      return h('div', { class: 'panel accent progress' },
        h('div', { class: 'eyebrow', text: 'Analysing' }), h('div', { class: 'stage-text', text: S.job.stage || 'Working' }),
        h('div', { class: 'bar', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': S.job.pct }, fill),
        h('p', { class: 'note' }, 'Elapsed ', h('span', { id: 'elapsed', text: elapsed() }), '. A full pack usually takes a few minutes. You can leave this page open.'),
        h('ol', { class: 'steps' }, STEPS.map((t, i) => h('li', { class: i < idx ? 'done' : i === idx ? 'now' : '', text: t }))));
    }
    const keyMissing = S.config && !S.config.key_configured;
    const input = h('input', { type: 'file', multiple: true, hidden: true, accept: '.pdf,.xlsx,.png,.jpg,.jpeg', onchange: (e) => { addFiles(e.target.files); e.target.value = ''; } });
    const saved = h('input', { type: 'file', hidden: true, accept: '.json,application/json', onchange: (e) => { if (e.target.files[0]) loadSaved(e.target.files[0]); e.target.value = ''; } });
    const drop = h('div', { class: 'drop', ondragover: (e) => { e.preventDefault(); drop.classList.add('is-over'); }, ondragleave: () => drop.classList.remove('is-over'),
      ondrop: (e) => { e.preventDefault(); drop.classList.remove('is-over'); addFiles(e.dataTransfer.files); } },
      h('strong', {}, 'Drop all the tender files here'), h('span', {}, 'PDF, Excel, PNG or JPG. Scanned pages and photos of drawings are fine.'),
      h('button', { class: 'btn', type: 'button', onclick: () => input.click() }, 'Choose files'), input);
    return h('div', { class: 'hero' },
      h('div', { class: 'stack' }, h('div', { class: 'eyebrow', text: 'Tender requirement extraction' }),
        h('h2', {}, 'Tenders in.', h('em', {}, 'Requirements out.')),
        h('p', { text: 'Add every file from the tender. You get each pump with its quantity and specifications, every bid condition with the critical ones flagged, and the changes, conflicts and missing values.' }),
        h('div', { class: 'pills' }, pill(`${S.config ? S.config.max_files : 15} files per pack`), pill('PDF, Excel, images'), pill('Nothing is guessed'))),
      h('div', { class: 'panel upload-card' }, drop,
        S.files.length ? h('ul', { class: 'file-list' }, S.files.map((f, i) => h('li', { class: 'file-item' }, h('span', { class: 'tag', text: (f.name.split('.').pop() || '').slice(0, 4) }),
          h('span', { class: 'name', text: f.name }), h('span', { class: 'size', text: fmtSize(f.size) }),
          h('button', { class: 'x-btn', type: 'button', 'aria-label': `Remove ${f.name}`, onclick: () => { S.files.splice(i, 1); renderView(); } }, '×')))) : null,
        S.error ? h('div', { class: 'notice err', role: 'alert', text: S.error }) : null,
        S.rejected.length ? h('div', { class: 'notice warn' }, 'Some files were not used:', h('ul', {}, S.rejected.map((x) => h('li', { text: `${x.name}: ${x.reason}` })))) : null,
        keyMissing ? h('div', { class: 'notice warn', text: 'No Gemini API key was found. Add GEMINI_API_KEY to the .env file and restart the app (see the README).' }) : null,
        h('div', { class: 'row-actions' },
          h('button', { class: 'btn primary', type: 'button', disabled: !S.files.length || keyMissing, onclick: analyse }, S.files.length ? `Analyse ${plural(S.files.length, 'file')}` : 'Analyse tender pack'),
          h('button', { class: 'btn quiet', type: 'button', onclick: () => saved.click() }, 'Open a saved result.json'), saved,
          h('span', { class: 'note', text: S.config ? `Up to ${S.config.max_files} files, ${S.config.max_file_mb} MB each` : '' }))));
  }

  // ---------- pack overview ----------
  function readNote(f) {
    if (f.status === 'failed') return [pill('Could not be read', 'check soft'), f.message ? ` ${f.message}` : ''];
    const parts = [];
    if (f.pages) parts.push(plural(f.pages, 'page'));
    if (f.ai_read_pages) parts.push(`${f.ai_read_pages} read by AI from images`);
    if (f.unread_pages) parts.push(`${f.unread_pages} with no readable text`);
    return [f.unread_pages ? pill('Partly read', 'check soft') : pill('Read', 'ok soft'), parts.length ? ` ${parts.join(', ')}` : '', f.message ? ` ${f.message}` : ''];
  }
  function viewPackOverview(r) {
    const warnings = r.warnings || [];
    return h('div', { class: 'stack' },
      h('div', {}, h('div', { class: 'sec-head' }, h('h2', { class: 'sec-title', text: 'Files in this pack' }), h('span', { class: 'note', text: `${plural(r.files.length, 'file')} analysed` })),
        h('div', { class: 'panel table-wrap' }, h('table', { class: 'table' },
          h('thead', {}, h('tr', {}, h('th', { text: 'File' }), h('th', { text: 'Role' }), h('th', { text: 'How it was read' }))),
          h('tbody', {}, r.files.map((f) => h('tr', {}, h('td', {}, h('span', { class: 'fname', text: f.name })), h('td', {}, chip(ROLE[f.role] || 'Other')), h('td', { class: 'note' }, readNote(f)))))))),
      warnings.length ? h('div', { class: 'notice warn' }, 'Things to know about this analysis:', h('ul', {}, warnings.map((w) => h('li', { text: w })))) : null,
      h('div', { class: 'row-actions' }, h('button', { class: 'btn primary', type: 'button', onclick: () => purge(true) }, 'Analyse another tender')));
  }

  // ---------- pumps ----------
  function pick(p, key) {
    const c = p.parameters.filter((x) => x.key === key && x.status !== 'not_stated' && (x.value != null || x.value_max != null || x.value_text));
    return c.find((x) => /rated|design|normal/i.test(x.qualifier || '')) || c.find((x) => !x.qualifier) || c[0] || null;
  }
  const cellVal = (prm) => (prm ? plainValue(prm) : h('span', { class: 'pill missing soft', text: 'Not stated' }));
  function viewPumps() {
    const r = S.result;
    if (!r.pumps.length) return h('div', { class: 'stack' }, h('div', { class: 'panel empty' }, h('strong', {}, 'No pumps to be supplied were found'),
      h('p', { text: 'The files may only hold reference information (for example existing pumps), or some pages may not have been readable. Check how each file was read.' }),
      h('button', { class: 'btn', type: 'button', onclick: () => setView('overview') }, 'See how the files were read')), leftOut(r));
    S.pump = Math.min(S.pump, r.pumps.length - 1);
    const rows = r.pumps.map((p, i) => {
      const warn = p.parameters.filter((x) => (x.checks || []).length).length, head = pick(p, 'total_head') || pick(p, 'design_pressure');
      const select = () => { S.pump = i; renderView(); };
      return h('tr', { 'aria-selected': String(i === S.pump), onclick: select },
        h('td', {}, h('button', { class: 'rowbtn', type: 'button', onclick: (e) => { e.stopPropagation(); select(); } }, h('span', { class: 'pname', text: p.pump_type }), p.tags ? h('span', { class: 'ptags', text: p.tags }) : null)),
        h('td', { class: 'num' }, p.quantity.value != null ? fmtNum(p.quantity.value) : h('span', { class: 'pill missing soft', text: 'Not stated' })),
        h('td', {}, cellVal(pick(p, 'flow_rate'))), h('td', {}, cellVal(head)), h('td', {}, cellVal(pick(p, 'motor_power'))),
        h('td', {}, warn ? pill(`${warn} to check`, 'check soft') : ''));
    });
    return h('div', { class: 'stack' },
      h('div', {}, h('div', { class: 'sec-head' }, h('h2', { class: 'sec-title' }, 'Pump ', h('em', {}, 'schedule')), h('span', { class: 'note', text: 'Select a pump to see all of its requirements' })),
        h('div', { class: 'panel table-wrap' }, h('table', { class: 'table schedule' },
          h('thead', {}, h('tr', {}, ['Pump', 'Qty', 'Flow', 'Head or pressure', 'Motor', ''].map((t, i) => h('th', { class: i === 1 ? 'num' : '', text: t })))), h('tbody', {}, rows)))),
      pumpDetail(r, r.pumps[S.pump]), leftOut(r));
  }
  function pumpDetail(r, p) {
    const q = p.quantity, idx = S.pump + 1;
    const head = h('div', { class: 'detail-head' },
      h('div', {}, h('div', { class: 'eyebrow', text: `Pump type ${idx}` }), h('h3', { text: p.pump_type }),
        h('div', { class: 'meta' }, p.tags ? chip(p.tags) : null, p.data_sheet_ref ? chip(p.data_sheet_ref) : null, p.application ? chip(p.application) : null)),
      q.value != null ? h('button', { class: 'qty', type: 'button', title: 'Where this quantity came from', onclick: () => openDrawer({ title: 'Quantity', subtitle: p.pump_type, value: `${fmtNum(q.value)} ${q.unit || ''}`, evidence: q.evidence }) },
        h('span', { text: 'Qty' }), h('b', { text: fmtNum(q.value) }), h('span', { text: q.unit || '' })) : pill('Quantity not stated', 'missing'));
    const groups = GROUPS.map(([id, title]) => {
      const rows = p.parameters.filter((x) => x.group === id && matchesFile(x) && matchesText(x.label, x.qualifier, plainValue(x), x.value_text));
      if (!rows.length) return null;
      rows.sort((a, b) => (a.status === 'not_stated') - (b.status === 'not_stated'));
      return h('section', { class: 'group' }, h('h4', { text: title }), rows.map((x) => paramRow(x, p)));
    }).filter(Boolean);
    const own = p.special_requirements.filter((s) => !s.common && matchesFile(s) && matchesText(s.text, SPECIAL[s.category]));
    const shared = (r.common_requirements || []).filter((c) => c.pump_ids.includes(p.pump_id) && matchesText(c.text));
    const reqs = own.length || shared.length ? h('div', {}, h('h3', { class: 'sub-title', text: 'Special requirements' }), h('div', { class: 'reqs' },
      Object.keys(SPECIAL).map((cat) => {
        const items = own.filter((s) => (SPECIAL[s.category] ? s.category : 'other') === cat);
        return items.length ? h('div', { class: 'req-group' }, h('h4', { text: SPECIAL[cat] }), items.map((s) => h('button', { class: 'req', type: 'button',
          onclick: () => openDrawer({ title: SPECIAL[s.category] || 'Requirement', subtitle: p.pump_type, value: s.text, evidence: s.evidence }) }, s.text))) : null;
      }),
      shared.length ? h('details', { class: 'fold' }, h('summary', {}, `${plural(shared.length, 'clause')} shared with other pumps`),
        h('div', {}, shared.map((c) => h('button', { class: 'req', type: 'button', onclick: () => openDrawer({ title: SPECIAL[c.category] || 'Shared requirement',
          subtitle: `Applies to ${c.pump_ids.length} pumps`, value: c.text, evidence: c.evidence }) }, c.text)))) : null)) : null;
    return h('section', { class: 'panel accent detail' }, head,
      groups.length ? h('div', { class: 'groups' }, groups) : (reqs ? null : h('p', { class: 'note', text: 'Nothing matches your search or file filter.' })), reqs);
  }
  function paramRow(p, pump) {
    const missing = p.status === 'not_stated';
    return h('button', { class: 'prow', type: 'button', onclick: () => openParam(p, pump) },
      h('span', { class: 'l' }, p.label, p.qualifier ? h('span', { class: 'q', text: p.qualifier }) : null),
      h('span', { class: 'v' }, missing ? pill('Not stated in tender', 'missing') : valueNode(p), paramFlags(p)));
  }
  function leftOut(r) {
    const ex = r.excluded_items || [], np = r.non_pump_items || [];
    if (!ex.length && !np.length) return null;
    return h('div', { class: 'stack' }, h('div', { class: 'sec-head' }, h('h2', { class: 'sec-title' }, 'Left out of the pump list ', h('em', {}, 'on purpose'))),
      ex.length ? h('details', { class: 'fold', open: !r.pumps.length }, h('summary', {}, `${plural(ex.length, 'item')} that are not requirements`),
        h('div', {}, ex.map((x) => h('button', { class: 'req', type: 'button', onclick: () => openDrawer({ title: x.name, subtitle: 'Not treated as a requirement', value: x.reason, evidence: x.evidence }) }, `${x.name}: ${x.reason}`)))) : null,
      np.length ? h('details', { class: 'fold' }, h('summary', {}, `${plural(np.length, 'item')} of other equipment (valves, cranes, panels...)`),
        h('div', {}, np.map((x) => h('button', { class: 'req', type: 'button', onclick: () => openDrawer({ title: x.name, subtitle: 'Not a pump', value: x.quantity_text || x.name, evidence: x.evidence }) }, x.name)))) : null);
  }

  // ---------- conditions ----------
  function parseDate(text) {
    const m = /(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})/.exec(text || ''); if (!m) return null;
    return new Date(+m[3], +m[2] - 1, +m[1]);
  }
  function relDate(d) {
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const n = Math.round((d - today) / 864e5);
    return n < 0 ? pill('Date has passed', 'soft') : n === 0 ? pill('Today', 'crit soft') : pill(`In ${plural(n, 'day')}`, n <= 7 ? 'check soft' : 'soft');
  }
  const fmtDate = (d) => d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  function condItem(c) {
    const crit = c.severity === 'CRITICAL', d = parseDate(c.value_text);
    const open = () => openDrawer({ title: c.title, subtitle: `${crit ? 'Critical' : 'Routine'} condition`, value: c.summary, valueNote: crit ? c.severity_reason : null,
      badges: [pill(crit ? 'Critical' : 'Routine', crit ? 'crit' : ''), crit && CRIT_TYPE[c.critical_type] ? chip(CRIT_TYPE[c.critical_type]) : null], evidence: c.evidence });
    return h('button', { class: 'item' + (crit ? ' is-crit' : ''), type: 'button', onclick: open },
      h('span', { class: 'tbadge' }, pill(crit ? 'Critical' : 'Routine', crit ? 'crit' : ''), crit && CRIT_TYPE[c.critical_type] ? h('span', { class: 'note', text: CRIT_TYPE[c.critical_type] }) : null),
      h('span', {}, h('span', { class: 't', text: c.title }), h('span', { class: 's', text: c.summary }),
        crit && c.severity_reason ? h('span', { class: 'why' }, h('b', {}, 'If missed: '), c.severity_reason) : null),
      h('span', { class: 'val' }, c.value != null ? h('span', { class: 'amt', text: `${fmtNum(c.value)} ${prettyUnit(c.unit || '')}`.trim() }) : null,
        c.value_text && c.value_text.length <= 48 ? h('span', { class: c.value != null ? 'when' : 'amt', text: c.value_text }) : null, d ? relDate(d) : null));
  }
  function viewConditions() {
    const r = S.result, shown = r.conditions.filter((c) => (S.sev === 'all' || c.severity === S.sev) && matchesFile(c) && matchesText(c.title, c.summary, c.value_text, c.category));
    if (!shown.length) return h('div', { class: 'panel empty' }, h('strong', {}, 'No conditions match'), h('p', { text: 'Try a different search, severity or source file.' }));
    const dated = shown.filter((c) => c.category === 'deadline' && parseDate(c.value_text)).sort((a, b) => { const t = new Date().setHours(0, 0, 0, 0), da = parseDate(a.value_text), db = parseDate(b.value_text);
      return (da < t) - (db < t) || da - db; }).slice(0, 4);   // upcoming dates first, passed ones last
    const keyDates = dated.length ? h('section', {}, h('div', { class: 'sec-head' }, h('h2', { class: 'sec-title' }, 'Key ', h('em', {}, 'dates'))),
      h('div', { class: 'dates' }, dated.map((c) => h('button', { class: 'date', type: 'button', onclick: () => openDrawer({ title: c.title, subtitle: 'Deadline', value: c.summary, evidence: c.evidence }) },
        h('span', { class: 'k', text: c.title }), h('span', { class: 'd', text: fmtDate(parseDate(c.value_text)) }),
        h('span', { class: 't' }, (/(\d{1,2}[:.]\d{2})/.exec(c.value_text) || [])[1] ? `at ${(/(\d{1,2}[:.]\d{2})/.exec(c.value_text))[1]}  ` : '', relDate(parseDate(c.value_text))))))) : null;
    return h('div', { class: 'stack' }, keyDates, COND_SECTIONS.map(([title, cats]) => {
      const items = shown.filter((c) => cats.includes(c.category)); if (!items.length) return null;
      const crit = items.filter((c) => c.severity === 'CRITICAL'), rest = items.filter((c) => c.severity !== 'CRITICAL');
      return h('section', {}, h('div', { class: 'sec-head' }, h('h2', { class: 'sec-title', text: title }), h('span', { class: 'note', text: `${crit.length} critical, ${rest.length} routine` })),
        h('div', { class: 'list' }, crit.map(condItem), rest.map(condItem)));
    }));
  }

  // ---------- conflicts and missing data ----------
  function viewIssues() {
    const r = S.result, blocks = [];
    for (const [kinds, title, note] of CONFLICT_SECTIONS) {
      const items = r.conflicts.filter((c) => kinds.includes(c.kind) && matchesFile(c) && matchesText(c.description));
      if (!items.length) continue;
      blocks.push(h('section', {}, h('div', { class: 'sec-head' }, h('div', {}, h('h2', { class: 'sec-title', text: title }), h('p', { class: 'note', text: note })), pill(String(items.length))),
        h('div', { class: 'list' }, items.map((c) => h('button', { class: 'item issue', type: 'button', onclick: () => openDrawer({ title, subtitle: 'Conflict or change', value: c.description, evidence: c.evidence }) },
          h('p', { text: c.description }), c.evidence.length ? h('span', { class: 'note', text: `${plural(c.evidence.length, 'source')}` }) : null)))));
    }
    const byPump = {};
    for (const m of r.missing_data) (byPump[m.pump_id] = byPump[m.pump_id] || []).push(m);
    const missing = r.pumps.filter((p) => byPump[p.pump_id] && matchesText(p.pump_type, byPump[p.pump_id].map((m) => m.label).join(' ')));
    if (missing.length) blocks.push(h('section', {}, h('div', { class: 'sec-head' }, h('div', {}, h('h2', { class: 'sec-title' }, 'Not stated ', h('em', {}, 'in the tender')),
      h('p', { class: 'note', text: 'Nothing was guessed. Ask the buyer if you need these values for pump selection.' })), pill(String(r.missing_data.length), 'missing')),
      h('div', { class: 'list' }, missing.map((p) => h('div', { class: 'missing-row' }, h('span', { class: 'pn', text: p.pump_type }),
        h('span', { class: 'chips' }, byPump[p.pump_id].map((m) => pill(m.label, 'missing soft'))),
        h('button', { class: 'link', type: 'button', onclick: () => { S.pump = r.pumps.indexOf(p); setView('pumps'); } }, 'Open pump'))))));
    return blocks.length ? h('div', { class: 'stack' }, blocks) : h('div', { class: 'panel empty' }, h('strong', {}, 'Nothing to show'), h('p', { text: 'No conflicts or missing values match your filters.' }));
  }

  // ---------- export and security ----------
  async function download(kind, name) {
    if (kind === 'json' && (S.fromFile || !S.session)) return saveBlob(JSON.stringify(S.result, null, 2), name, 'application/json');
    try {
      const res = await api(`/api/export/${kind}`);
      if (!res.ok) throw new Error('x');
      saveBlob(await res.blob(), name);
    } catch (e) { toast('Could not create that file. Please try again.'); }
  }
  function viewExport() {
    const ready = !!S.result, csvOk = ready && !!S.session && !S.fromFile, model = S.config ? S.config.model : 'Gemini';
    return h('div', { class: 'two' },
      h('section', {}, h('div', { class: 'sec-head' }, h('h2', { class: 'sec-title' }, 'Download the ', h('em', {}, 'results')), h('span', { class: 'note', text: ready ? '' : 'Analyse a tender pack first' })),
        h('div', { class: 'panel' }, EXPORTS.map(([kind, title, desc, name]) => h('div', { class: 'dl' }, h('div', {}, h('b', { text: title }), h('span', { class: 'note', text: desc })),
          h('button', { class: 'btn', type: 'button', disabled: !(kind === 'json' ? ready : csvOk), onclick: () => download(kind, name) }, 'Download')))),
        ready && !csvOk ? h('p', { class: 'note', text: 'CSV files are created while the session is open. A result opened from a saved file can only be downloaded as JSON.' }) : null),
      h('section', {}, h('div', { class: 'sec-head' }, h('h2', { class: 'sec-title' }, 'How your files are ', h('em', {}, 'handled'))),
        h('div', { class: 'panel' }, h('div', { class: 'detail' }, h('ul', { class: 'facts' },
          h('li', {}, h('b', {}, 'Kept in memory only. '), 'Uploaded files and results are never saved to disk by this app. The web server may briefly use a temporary file for a very large upload until it finishes.'),
          h('li', {}, h('b', {}, 'Deleted when the analysis ends. '), `The original files are dropped as soon as the result exists. The result stays until you clear the session or ${S.config ? S.config.session_minutes : 60} idle minutes pass.`),
          h('li', {}, h('b', {}, 'Sent to Google to be read. '), `Page text and images go to Google's ${model} service. The free tier may use submitted content to improve Google's products, so use a paid key for real confidential tenders.`),
          h('li', {}, h('b', {}, 'Documents cannot give orders. '), 'Text from tenders is treated as data. Hidden instructions are ignored, and every extracted value is checked against the original text.'),
          h('li', {}, h('b', {}, 'No tender text in logs. '), 'Only error types and counts are logged, never document contents or your API key.')),
          h('div', { class: 'row-actions' }, h('button', { class: 'btn danger', type: 'button', disabled: !(S.result || S.session), onclick: () => purge(false) }, 'Clear session and delete data'))))));
  }

  // ---------- boot ----------
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeDrawer();
    if (e.key === '/' && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { const s = $('#search'); if (s) { e.preventDefault(); s.focus(); } }
  });
  $('#scrim').addEventListener('click', closeDrawer);
  $('#privacy-more').addEventListener('click', () => setView('export'));
  $('#clear-session').addEventListener('click', () => purge(false));
  renderAll();
  fetch('/api/config').then((r) => r.json()).then((c) => { S.config = c; renderView(); }).catch(() => { /* config is optional */ });
  window.__tenderBrief = { loadSaved, state: S };   // handy for testing and demos
})();
