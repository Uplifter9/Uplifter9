'use strict';
/* Majestic View 6 — prompt-first studio UI (vanilla JS, RTL). */
const $ = id => document.getElementById(id);
const state = { catalog: null, plan: null, mode: null, images: [], audioId: null, manual: {}, job: null, timer: null };
const STYLE_HE = { title: 'פתיח', aurora: 'כותרת זורמת', kinetic: 'טיפוגרפיה קינטית', infographic: 'אינפוגרפיקה', listicle: 'פריט ברשימה', quote: 'ציטוט', kenburns: 'תמונה בתנועה',
  lyrics: 'ליריקה', news: 'מבזק', timeline: 'ציר זמן', compare: 'השוואה', countdown: 'ספירה לאחור', cinema3d: 'תלת-ממד', cardboard: 'תיאטרון קרטון', painted: 'מצויר', explainer: 'הסבר', music: 'ויזואלייזר', '3d': 'קובייה תלת-ממדית' };
const STAGE_HE = { queued: 'ממתין בתור', planning: 'הסוכן מתכנן סצנות', media: 'מפיק שוטים אצל ספק ה-AI', audio: 'מכין שמע', rendering: 'מרנדר סצנות', quality: 'בדיקת איכות', done: 'הסרטון מוכן', error: 'שגיאה' };
const EXAMPLES = [
  'סרטון הסבר על איך עובדת בינה מלאכותית, דקה וחצי, עם קריינות',
  'ריל טיקטוק על 5 טיפים לשינה טובה, 30 שניות, רק קוד',
  'דוקומנטרי של 20 דקות על תולדות המחשב, משולב עם Veo דרך MCP',
  'פרסומת למאפייה שלי, אנכי, 20 שניות\nתסריט: לחם טרי כל בוקר. 30 סוגי מאפים. משלוח עד הבית.',
  'אינפוגרפיקה על מכירות השנה\nתסריט: מכירות לפי רבעון: 120, 180, 260, 410. צמיחה של 240%. תודה לצוות!',
  'הזמנה מונפשת ליום הולדת 40 של דנה, ריבועי, ערכת זהב',
  'שיעור של חצי שעה על יסודות הצילום, אופקי, 1080',
  'קליפ מוזיקלי לשיר שלי, אנכי'];

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({ error: 'תשובה לא תקינה מהשרת' }));
  if (!r.ok || data.error) throw new Error(data.error || ('HTTP ' + r.status));
  return data;
}
function toast(msg) { const t = $('toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 4200); }
function esc(s) { return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }

/* ---------- typing placeholder ---------- */
function typePlaceholder() {
  const ta = $('prompt'); let i = 0, j = 0, del = false;
  const tick = () => {
    if (document.activeElement === ta || ta.value) { ta.placeholder = 'תארו את הסרטון: נושא, סוג, אורך, יחס, מצב…'; return setTimeout(tick, 900); }
    const text = EXAMPLES[i].split('\n')[0];
    ta.placeholder = text.slice(0, j) + (j % 2 ? '▍' : ' ');
    if (!del && j++ >= text.length) { del = true; return setTimeout(tick, 1600); }
    if (del && j-- <= 0) { del = false; i = (i + 1) % EXAMPLES.length; }
    setTimeout(tick, del ? 18 : 42);
  };
  tick();
}
function autosize() { const ta = $('prompt'); ta.style.height = 'auto'; ta.style.height = Math.min(280, ta.scrollHeight) + 'px'; }

/* ---------- catalog ---------- */
async function loadCatalog() {
  const c = state.catalog = await api('/api/formats');
  $('fmtSel').innerHTML = '<option value="">זיהוי אוטומטי</option>' + c.formats.map(f => `<option value="${f.id}">${f.icon} ${esc(f.name)}</option>`).join('');
  $('themeSel').innerHTML += c.themes.map(t => `<option value="${t.id}">${esc(t.name)}</option>`).join('');
  $('provSel').innerHTML = c.video_providers.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join('');
  $('typeGrid').innerHTML = c.formats.map((f, k) => `<button class="type reveal" style="transition-delay:${(k % 8) * 40}ms" data-fmt="${f.id}"><span class="ic">${f.icon}</span><b>${esc(f.name)}</b><small>${esc(f.desc)}</small><span class="meta"><span>${f.ratio}</span><span>${f.seconds >= 60 ? Math.round(f.seconds / 60) + ' דק׳' : f.seconds + ' שנ׳'}</span></span></button>`).join('');
  $('typeGrid').querySelectorAll('.type').forEach(b => b.onclick = () => {
    const f = c.formats.find(x => x.id === b.dataset.fmt); $('prompt').value = `${f.name} על `; state.manual = { format: f.id }; $('fmtSel').value = f.id;
    window.scrollTo({ top: 0, behavior: 'smooth' }); setTimeout(() => { $('prompt').focus(); autosize(); }, 400);
  });
  observe();
}
function renderExamples() {
  $('examples').innerHTML = EXAMPLES.slice(0, 5).map((e, k) => `<button type="button" data-k="${k}">${esc(e.split('\n')[0].slice(0, 46))}${e.length > 46 ? '…' : ''}</button>`).join('');
  $('examples').querySelectorAll('button').forEach(b => b.onclick = () => { $('prompt').value = EXAMPLES[b.dataset.k]; autosize(); plan(); });
}

/* ---------- plan ---------- */
function overrides() {
  const o = { ...state.manual };
  const map = { fmtSel: 'format', lenSel: 'seconds', ratioSel: 'ratio', voiceSel: 'voice', themeSel: 'theme', resSel: 'resolution' };
  for (const [id, key] of Object.entries(map)) { const v = $(id).value; if (v) o[key] = key === 'seconds' || key === 'resolution' ? Number(v) : v; else if (key !== 'format') delete o[key]; }
  if (!$('fmtSel').value) delete o.format;
  if (state.mode) o.mode = state.mode;
  if (o.mode && o.mode !== 'code') { o.video_provider = $('provSel').value; o.route = $('routeSel').value; o.generated_percent = Number($('pctRange').value); o.max_generations = Number($('capInput').value); }
  o.authorized = $('authorized').checked; o.director = $('director').checked; o.images = state.images.map(x => x.id);
  return o;
}
async function plan(ev) {
  ev && ev.preventDefault();
  const prompt = $('prompt').value.trim(); if (!prompt) { $('prompt').focus(); return toast('כתבו קודם מה תרצו ליצור'); }
  $('planBtn').classList.add('busy');
  try {
    const r = await api('/api/prompt/plan', { prompt, overrides: overrides() }); state.plan = r; showPlan(r);
  } catch (e) { toast(e.message); } finally { $('planBtn').classList.remove('busy'); }
}
function showPlan(r) {
  const p = r.plan, s = r.settings;
  $('planCard').classList.remove('hidden');
  $('planSummary').textContent = `${p.format_name} · ${p.duration_text} · ${p.scenes} סצנות` + (p.chapters > 1 ? ` · ${p.chapters} פרקים` : '');
  $('notes').innerHTML = r.notes.map((n, k) => { const [a, ...b] = n.split(':'); return `<span class="chip" style="animation-delay:${k * 50}ms"><b>${esc(a)}:</b>${esc(b.join(':'))}</span>`; }).join('');
  setMode(s.mode, false);
  if (!state.manual.format) $('fmtSel').value = '';
  $('provSel').value = s.video_provider; $('routeSel').value = s.route;
  const blocks = p.warnings.map(w => `<div class="warn ${/לא מחובר|אישור הוצאה/.test(w) ? 'block' : ''}">${esc(w)}</div>`).join('');
  $('warnings').innerHTML = blocks;
  $('storyboard').innerHTML = p.storyboard.slice(0, 120).map((sc, k) => `<div class="scene ${sc.generative ? 'gen' : ''}" style="animation-delay:${Math.min(k, 20) * 35}ms"><div class="n"><span>#${k + 1}${p.chapters > 1 ? ' · פרק ' + sc.chapter : ''}</span><span>${sc.seconds}ש׳</span></div><span class="st">${sc.generative ? '✨ AI' : '⌨️ ' + esc(STYLE_HE[sc.style] || sc.style)}</span><p>${esc(sc.text)}</p></div>`).join('') + (p.storyboard.length > 120 ? `<div class="scene"><p>ועוד ${p.scenes - 120} סצנות…</p></div>` : '');
  $('renderBtn').disabled = !p.can_render;
  $('renderBtn').querySelector('span').textContent = p.can_render ? 'צור סרטון' : 'נדרש חיבור / אישור';
  $('planCard').scrollIntoView({ behavior: 'smooth', block: 'start' });
}
function setMode(mode, replan = true) {
  state.mode = mode; const btns = [...$('modeSeg').querySelectorAll('button')]; const i = btns.findIndex(b => b.dataset.mode === mode);
  btns.forEach(b => b.setAttribute('aria-checked', b.dataset.mode === mode));
  $('modeSeg').querySelector('.thumb').style.transform = `translateX(${-i * 100}%)`;
  $('genBox').classList.toggle('hidden', mode === 'code');
  if (mode === 'generative') $('pctRange').value = 100;
  $('pctOut').textContent = $('pctRange').value + '%';
  if (replan) plan();
}

/* ---------- render & job ---------- */
async function render() {
  const btn = $('renderBtn'); btn.disabled = true;
  try {
    const body = { prompt: $('prompt').value.trim(), overrides: overrides() }; if (state.audioId) body.audio_id = state.audioId;
    const job = await api('/api/prompt/render', body); watch(job.id, $('prompt').value.trim().split('\n')[0].slice(0, 80));
  } catch (e) { toast(e.message); btn.disabled = false; }
}
function watch(id, title) {
  state.job = id; $('jobCard').classList.remove('hidden', 'error'); $('result').classList.add('hidden'); $('jobTitle').textContent = title || 'מפיק…';
  $('jobCard').scrollIntoView({ behavior: 'smooth', block: 'center' });
  const gen = state.plan && state.plan.plan && state.plan.plan.generative_scenes;
  const order = gen ? ['planning', 'media', 'rendering', 'quality', 'done'] : ['planning', 'rendering', 'quality', 'done'];
  clearInterval(state.timer);
  state.timer = setInterval(async () => {
    let s; try { s = await api('/api/jobs/' + id); } catch { return; }
    const pct = Math.max(2, Math.min(100, s.progress || 0)); $('jobPct').textContent = pct + '%'; $('ringBar').style.strokeDashoffset = 327 - 327 * pct / 100;
    let stage = STAGE_HE[s.state] || s.state; if (s.chapters_total > 1 && s.state === 'rendering') stage += ` — פרק ${s.chapters_done}/${s.chapters_total}`;
    if (s.scenes_total && s.state === 'rendering') stage += ` — ${s.scenes_done}/${s.scenes_total} סצנות`;
    $('jobStage').textContent = stage;
    const idx = order.indexOf(s.state);
    $('jobSteps').innerHTML = order.map((o, k) => `<span class="step ${k < idx || s.state === 'done' ? 'done' : k === idx ? 'on' : ''}">${STAGE_HE[o]}</span>`).join('');
    if (s.state === 'done') { clearInterval(state.timer); showResult(id, s); loadJobs(); $('renderBtn').disabled = false; }
    if (s.state === 'error') { clearInterval(state.timer); $('jobCard').classList.add('error'); $('jobStage').textContent = 'שגיאה: ' + (s.error || ''); $('renderBtn').disabled = false; loadJobs(); }
  }, 1200);
}
function showResult(id, s) {
  $('result').classList.remove('hidden'); $('player').src = s.video + '?t=' + Date.now();
  const q = (s.report && s.report.qa) || {}; const gen = (s.report && s.report.generative) || [];
  const fall = gen.filter(g => g.state === 'fallback_code').length;
  $('jobTitle').textContent = 'הסרטון מוכן ✨';
  $('jobStage').innerHTML = `<bdi dir="ltr">${q.width}×${q.height}</bdi> · ${Math.round(q.actual_seconds || 0)} שניות` + (s.report && s.report.chapters > 1 ? ` · ${s.report.chapters} פרקים` : '') + (fall ? ` · ${fall} סצנות AI נכשלו ורונדרו בקוד` : '');
  const files = [['final.mp4', '⬇️ MP4'], ['captions.srt', 'כתוביות SRT'], ['project.json', 'פרויקט JSON'], ['report.json', 'דוח איכות']];
  if (s.hook) files.push(['hook.mp4', 'הוק 15 שנ׳'], ['reel.mp4', 'ריל 50 שנ׳']);
  $('downloads').innerHTML = files.map(([f, l]) => `<a href="/files/${id}/${f}" download>${l}</a>`).join('');
}

/* ---------- uploads ---------- */
async function upload(file, path) {
  if (file.size > 100e6) throw new Error('קובץ עד 100MB');
  const r = await fetch(path, { method: 'POST', body: file }); const d = await r.json(); if (!r.ok) throw new Error(d.error || 'העלאה נכשלה'); return d.audio_id;
}
function renderAttachments() {
  $('attachments').innerHTML = state.images.map((im, k) => `<span class="att"><img src="${im.url}" alt="">${esc(im.name.slice(0, 18))}<button type="button" data-k="${k}" aria-label="הסר">×</button></span>`).join('') +
    (state.audioId ? `<span class="att">🎵 ${esc(state.audioName)}<button type="button" data-a="1" aria-label="הסר">×</button></span>` : '');
  $('attachments').querySelectorAll('button').forEach(b => b.onclick = () => { if (b.dataset.a) state.audioId = null; else state.images.splice(+b.dataset.k, 1); renderAttachments(); });
}

/* ---------- side panels ---------- */
async function loadEngine() {
  try { const r = await api('/api/readiness'); $('engine').classList.add('ok'); $('engine').querySelector('span').textContent = 'מנוע מקומי פעיל' + (r.demucs_installed ? ' · Demucs' : ''); }
  catch { $('engine').querySelector('span').textContent = 'המנוע לא זמין'; }
}
async function loadProviders() {
  try {
    const list = await api('/api/agent/catalog'); const he = { mcp: 'MCP', browser: 'דפדפן', api: 'API' };
    $('providers').innerHTML = list.map((p, k) => `<div class="prov reveal" style="transition-delay:${(k % 6) * 40}ms"><h4>${esc(p.provider.replace('_', ' '))}<a href="${esc(p.browser_url)}" target="_blank" rel="noopener noreferrer">אתר ↗</a></h4><div class="routes">${Object.entries(p.routes).map(([r, v]) => `<span class="route ${v.ready ? 'ready' : ''}" title="${esc(v.detail)}">${v.ready ? '✓' : '○'} ${he[r]}</span>`).join('')}</div></div>`).join('');
    observe();
  } catch (e) { $('providers').innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}
async function loadJobs() {
  try {
    const list = await api('/api/jobs');
    $('jobList').innerHTML = list.length ? list.slice(0, 20).map((j, k) => `<div class="jobrow" style="animation-delay:${k * 30}ms"><span>${esc(j.title || j.id)}</span><span><span class="s ${j.state}">${STAGE_HE[j.state] || j.state}</span> ${j.video && j.state === 'done' ? `<a href="#" data-id="${j.id}">צפייה</a>` : ''}</span></div>`).join('') : '<div class="empty">עוד לא הופקו סרטונים. כתבו פרומפט למעלה ✨</div>';
    $('jobList').querySelectorAll('a[data-id]').forEach(a => a.onclick = async e => { e.preventDefault(); const s = await api('/api/jobs/' + a.dataset.id); $('jobCard').classList.remove('hidden'); $('jobTitle').textContent = s.title; $('jobPct').textContent = '100%'; $('ringBar').style.strokeDashoffset = 0; $('jobSteps').innerHTML = ''; showResult(a.dataset.id, s); $('jobCard').scrollIntoView({ behavior: 'smooth' }); });
  } catch { }
}
let io;
function observe() {
  io = io || new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } }), { threshold: .12 });
  document.querySelectorAll('.reveal:not(.in)').forEach(el => io.observe(el));
}

/* ---------- wire ---------- */
document.addEventListener('DOMContentLoaded', () => {
  typePlaceholder(); renderExamples(); observe();
  $('prompt').addEventListener('input', autosize);
  $('prompt').addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) plan(e); });
  $('promptForm').addEventListener('submit', plan);
  $('modeSeg').querySelectorAll('button').forEach(b => b.onclick = () => setMode(b.dataset.mode));
  ['fmtSel', 'lenSel', 'ratioSel', 'voiceSel', 'themeSel', 'resSel', 'provSel', 'routeSel', 'capInput', 'authorized', 'director'].forEach(id => $(id).addEventListener('change', () => { if (id === 'fmtSel') state.manual.format = $(id).value || undefined; plan(); }));
  $('pctRange').addEventListener('input', () => $('pctOut').textContent = $('pctRange').value + '%');
  $('pctRange').addEventListener('change', () => plan());
  $('editBtn').onclick = () => { window.scrollTo({ top: 0, behavior: 'smooth' }); setTimeout(() => $('prompt').focus(), 400); };
  $('renderBtn').onclick = render;
  $('images').onchange = async e => {
    for (const f of e.target.files) { try { const id = await upload(f, '/api/upload-visual'); state.images.push({ id, name: f.name, url: URL.createObjectURL(f) }); renderAttachments(); } catch (err) { toast(err.message); } }
    e.target.value = ''; toast(`${state.images.length} תמונות מצורפות`);
  };
  $('audio').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    try { state.audioId = await upload(f, '/api/upload'); state.audioName = f.name; renderAttachments(); toast('השיר הועלה — מתאים לקליפ מוזיקלי'); } catch (err) { toast(err.message); }
    e.target.value = '';
  };
  loadCatalog().catch(e => toast(e.message)); loadEngine(); loadProviders(); loadJobs();
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => { });
});
