'use strict';
/* Majestic View 7 — agent chat UI (RTL). One prompt line at the bottom; the agent produces and edits full videos. */
const $ = id => document.getElementById(id);
const S = { mode: 'code', route: 'auto', videoId: null, videoTitle: '', images: [], musicId: null, musicName: '', catalog: null, conn: null, busy: false };
const STYLE_HE = { title: 'פתיח', aurora: 'כותרת', kinetic: 'קינטי', infographic: 'גרף', listicle: 'רשימה', quote: 'ציטוט', kenburns: 'תמונה', lyrics: 'ליריקה', news: 'מבזק',
  timeline: 'ציר זמן', compare: 'השוואה', countdown: 'ספירה', illustration: 'איור', process: 'תהליך', cinema3d: 'תלת-ממד', cardboard: 'קרטון', painted: 'ציור' };
const STAGE_HE = { queued: 'בתור', planning: 'הסוכן מתכנן', media: 'אוסף תמונות ושוטים', audio: 'מכין שמע', rendering: 'מרנדר', quality: 'מיקס סאונד ובדיקת איכות', done: 'מוכן', error: 'שגיאה' };
const EXAMPLES = ['סרטון הסבר על מחזור המים, דקה, עם קריינות', 'ריל אנרגטי על 5 טיפים לשינה טובה, 30 שניות', 'סרטון מאויר על טיול בהרים בשקיעה, 45 שניות, מוזיקה רגועה',
  'דוקומנטרי של 10 דקות על תולדות התעופה, עם קריינות', 'אינפוגרפיקה על מכירות השנה\nתסריט: מכירות לפי רבעון: 120, 180, 260, 410. צמיחה של 240%. תודה לצוות!', 'ריאליסטי מתמונות אמיתיות על פריז, דקה, קריינות'];

async function api(path, body, raw) {
  const opt = body === undefined ? {} : raw ? { method: 'POST', body } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  const r = await fetch(path, opt); const d = await r.json().catch(() => ({ error: 'תשובה לא תקינה מהשרת' }));
  if (!r.ok || d.error) throw new Error(d.error || 'HTTP ' + r.status); return d;
}
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function toast(m) { const t = $('toast'); t.textContent = m; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 4500); }
function scrollDown() { const f = $('feed'); requestAnimationFrame(() => f.scrollTop = f.scrollHeight); }

/* ---------- feed ---------- */
function addMsg(who, html) {
  $('empty')?.remove();
  const m = document.createElement('div'); m.className = 'msg ' + who;
  m.innerHTML = `<div class="bubble">${who === 'ai' ? '<div class="who">✨ הסוכן</div>' : ''}${html}</div>`;
  $('feed').appendChild(m); scrollDown(); return m.querySelector('.bubble');
}
function notesHtml(notes) { return notes && notes.length ? `<div class="chips">${notes.map(n => `<span class="chip">${esc(n)}</span>`).join('')}</div>` : ''; }
function boardHtml(plan) {
  if (!plan || !plan.storyboard) return '';
  const src = { ai: 'תסריט נכתב ע״י מודל AI', script: 'לפי התסריט שלכם', outline: 'שלד כותרות (אין מודל AI מחובר)' }[plan.script_source] || '';
  return `<div class="hint">🎞️ סטוריבורד: ${plan.scenes} סצנות · ${esc(plan.duration_text)}${plan.chapters > 1 ? ' · ' + plan.chapters + ' פרקים' : ''}${src ? ' · ' + src : ''}</div>
    <div class="board">${plan.storyboard.slice(0, 80).map((s, i) => `<div class="scene ${s.generative ? 'g' : s.photo ? 'p' : ''}" style="animation-delay:${Math.min(i, 15) * 30}ms"><b>#${i + 1} · ${s.generative ? 'AI' : esc(STYLE_HE[s.style] || s.style)}</b><span>${esc(s.text)}</span></div>`).join('')}</div>`;
}
function warnHtml(plan) { return plan && plan.warnings ? plan.warnings.map(w => `<div class="warn ${/לא מחובר|אישור הוצאה/.test(w) ? 'block' : ''}">${esc(w)}</div>`).join('') : ''; }
function resultHtml(id, s) {
  const q = (s.report && s.report.qa) || {}; const files = [['final.mp4', '⬇️ MP4'], ['thumbnail.jpg', '🖼️ תמונה ממוזערת'], ['description.txt', '📝 תיאור + פרקים'], ['captions.srt', 'כתוביות'], ['project.json', 'פרויקט']];
  if ((s.report && s.report.photos || []).some(p => p.state === 'photo')) files.push(['credits.txt', 'קרדיטים לתמונות']);
  const gen = (s.report && s.report.generative) || []; const fb = gen.filter(g => g.state === 'fallback_code').length;
  return `<video controls playsinline preload="metadata" src="${esc(s.video)}" ${s.thumbnail ? `poster="${esc(s.thumbnail)}"` : ''}></video>
    <div class="stage"><span><bdi dir="ltr">${q.width}×${q.height}</bdi> · ${Math.round(q.actual_seconds || 0)} שניות${s.report && s.report.chapters > 1 ? ' · ' + s.report.chapters + ' פרקים' : ''}</span><span>${fb ? fb + ' סצנות AI נכשלו ורונדרו בקוד' : ''}</span></div>
    <div class="dl">${files.map(([f, l]) => `<a href="/files/${id}/${f}" download>${l}</a>`).join('')}</div>
    <div class="hint">✏️ רוצים לשנות? כתבו למטה, למשל: "תקצר את סצנה 2", "מוזיקה אפית", "בלי קריינות", "תעשה את זה 2 דקות", "תעשה הכל ציורי".</div>`;
}
function watch(id, bubble, head) {
  bubble.insertAdjacentHTML('beforeend', `<div class="progress"><div class="bar"><i></i></div><div class="stage"><span class="st">מתחיל…</span><span class="pc">0%</span></div></div>`);
  const bar = bubble.querySelector('.progress:last-of-type .bar i'), st = bubble.querySelector('.progress:last-of-type .st'), pc = bubble.querySelector('.progress:last-of-type .pc');
  let shownPlan = !!head; S.busy = true;
  const t = setInterval(async () => {
    let s; try { s = await api('/api/jobs/' + id); } catch { return; }
    const p = Math.max(2, Math.min(100, s.progress || 0)); bar.style.width = p + '%'; pc.textContent = p + '%';
    let label = STAGE_HE[s.state] || s.state; if (s.chapters_total > 1 && s.state === 'rendering') label += ` · פרק ${s.chapters_done}/${s.chapters_total}`;
    if (s.scenes_total && s.state === 'rendering') label += ` · ${s.scenes_done}/${s.scenes_total}`; if (s.stage_note && s.state !== 'done') label += ' · ' + s.stage_note;
    st.textContent = label;
    if (window.MV16) MV16.controls(id, bubble, s);
    if (s.steps) {   // orchestra: one line per sub-agent with its real state
      let o = bubble.querySelector('.orch'); if (!o) { bubble.querySelector('.progress:last-of-type').insertAdjacentHTML('beforebegin', '<div class="orch"></div>'); o = bubble.querySelector('.orch'); }
      const IC = { pending: '⏳', running: '⚙️', done: '✅', partial: '🟡', fallback: '↩️', error: '❌' };
      o.innerHTML = '<b>🎼 התזמורת</b>' + s.steps.map(x => `<div class="orow ${x.state}">${IC[x.state] || '•'} <span>${esc(x.agent)}</span> — ${esc(x.title)}${x.route ? ` <small>(${esc(x.route)})</small>` : ''}${x.detail ? ` · <small>${esc(x.detail)}</small>` : ''}</div>`).join('');
    }
    if (!shownPlan && s.plan) { shownPlan = true; bubble.querySelector('.progress').insertAdjacentHTML('beforebegin', boardHtml(s.plan)); scrollDown(); }
    if (s.state === 'done' || s.state === 'error' || s.state === 'stopped') {
      clearInterval(t); S.busy = false; bubble.querySelector('.progress:last-of-type').remove(); bubble.querySelector('.jobctl')?.remove();
      if (s.state === 'stopped') { bubble.insertAdjacentHTML('beforeend', `<div class="warn">⏹ ${esc(s.stage_note || 'ההפקה נעצרה')}</div><div class="row"><button class="btn" data-cont>↻ המשך מאיפה שנעצר</button></div>`);
        bubble.querySelector('[data-cont]').onclick = e => { e.target.parentElement.remove(); api('/api/jobs/' + id + '/control', { action: 'continue' }).then(() => watch(id, bubble, true)).catch(er => toast(er.message)); }; }
      else if (s.state === 'error') { bubble.insertAdjacentHTML('beforeend', `<div class="warn block">${esc(s.error || 'שגיאה')}</div>`); }
      else if (!s.video) { bubble.insertAdjacentHTML('beforeend', `<p>${esc(s.reply || 'אין שינוי')}</p>`); }
      else { if (s.reply) bubble.insertAdjacentHTML('beforeend', `<p>${esc(s.reply)}</p>`); bubble.insertAdjacentHTML('beforeend', resultHtml(id, s)); setContext(id, s.title); }
      scrollDown(); $('send').disabled = false;
    }
  }, 1300);
}
function setContext(id, title) { S.videoId = id; S.videoTitle = title || ''; $('context').classList.toggle('hidden', !id); $('ctxTitle').textContent = title || ''; $('msg').placeholder = id ? 'מה לשנות בסרטון? (או "סרטון חדש")' : 'למשל: סרטון הסבר על מחזור המים, דקה, עם קריינות'; }

async function send(ev) {
  ev && ev.preventDefault(); const text = $('msg').value.trim(); if (!text) return $('msg').focus();
  if (S.busy) return toast('הסוכן עדיין עובד על הסרטון — רגע…');
  if (/^(סרטון חדש|חדש|new video)$/.test(text)) { newChat(); $('msg').value = ''; return; }
  if (window.MV17 && !S.videoId) { $('send').disabled = true; let done = false; try { done = await MV17.pre(text); } finally { $('send').disabled = false; } if (done) { $('msg').value = ''; autosize(); return; } }
  addMsg('me', esc(text)); $('msg').value = ''; autosize(); $('send').disabled = true;
  const bubble = addMsg('ai', S.videoId ? '<p>מעדכן את הסרטון…</p>' : '<p>מבין את הבקשה…</p>');
  try {
    if (S.videoId) { const j = await api('/api/agent/chat', { message: text, video_id: S.videoId }); bubble.innerHTML = '<div class="who">✨ הסוכן</div><p>עורך את הסרטון ומרנדר רק מה שהשתנה…</p>'; watch(j.id, bubble, true); return; }
    const o = { mode: S.mode, route: S.route, images: S.images.map(x => x.id) };
    if ($('length').value.trim()) o.seconds = $('length').value.trim();
    if (S.mode !== 'code') { o.video_provider = $('provider').value; o.authorized = $('authorized').checked; }
    if (S.musicId) o.music_id = S.musicId;
    if ($('watermark').checked) o.watermark = true;
    if (window.MV16) MV16.overrides(o);
    const j = await api('/api/agent/chat', { message: text, overrides: o, audio_id: S.musicId || undefined });
    if (j.kind === 'blocked') {
      bubble.innerHTML = `<div class="who">✨ הסוכן</div>${notesHtml(j.notes)}${boardHtml(j.plan)}${warnHtml(j.plan)}<div class="dl"><a href="#" onclick="showView('connections');return false">פתחו חיבורים</a></div>`;
      $('send').disabled = false; return;
    }
    bubble.innerHTML = `<div class="who">✨ הסוכן</div><p>${j.kind === 'music' ? 'מפיק קליפ מוזיקלי.' : 'הבנתי. בונה סטוריבורד ומפיק סרטון מלא עם סאונד.'}</p>${notesHtml(j.notes)}${j.plan ? boardHtml(j.plan) + warnHtml({ warnings: (j.plan.warnings || []).filter(w => !/לא מחובר|אישור/.test(w)) }) : ''}`;
    S.images = []; S.musicId = null; renderAtt(); watch(j.id, bubble, !!j.plan);
  } catch (e) { bubble.innerHTML = `<div class="who">✨ הסוכן</div><div class="warn block">${esc(e.message)}</div>`; $('send').disabled = false; }
}
function newChat() { setContext(null); $('feed').innerHTML = ''; $('feed').appendChild(emptyEl.cloneNode(true)); wireEmpty(); }

/* ---------- composer ---------- */
function autosize() { const t = $('msg'); t.style.height = 'auto'; t.style.height = Math.min(200, t.scrollHeight) + 'px'; }
function seg(id, key, cb) {
  $(id).querySelectorAll('button').forEach(b => b.onclick = () => { $(id).querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); S[key] = b.dataset.v; cb && cb(); });
}
function modeChanged() { const gen = S.mode !== 'code'; $('provider').classList.toggle('hidden', !gen); $('spendWrap').classList.toggle('hidden', !gen); }
function renderAtt() {
  $('attachments').innerHTML = S.images.map((x, i) => `<span class="att">🖼️ ${esc(x.name.slice(0, 16))}<button type="button" data-i="${i}">×</button></span>`).join('') + (S.musicId ? `<span class="att">🎵 ${esc(S.musicName.slice(0, 18))}<button type="button" data-m="1">×</button></span>` : '');
  $('attachments').querySelectorAll('button').forEach(b => b.onclick = () => { if (b.dataset.m) S.musicId = null; else S.images.splice(+b.dataset.i, 1); renderAtt(); });
}
async function upload(file, path) { if (file.size > 100e6) throw new Error('קובץ עד 100MB'); const d = await api(path, file, true); return d.audio_id; }

/* ---------- voice ---------- */
let rec = null, mediaRec = null;
function mic() {
  const btn = $('mic'); const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (rec) { rec.stop(); return; } if (mediaRec) { mediaRec.stop(); return; }
  if (SR) {
    rec = new SR(); rec.lang = /[a-z]/i.test($('msg').value) && !/[א-ת]/.test($('msg').value) ? 'en-US' : 'he-IL'; rec.interimResults = true; rec.continuous = true;
    const base = $('msg').value ? $('msg').value + ' ' : ''; let finalText = '';
    rec.onresult = e => { let interim = ''; for (let i = e.resultIndex; i < e.results.length; i++) { const r = e.results[i]; if (r.isFinal) finalText += r[0].transcript + ' '; else interim += r[0].transcript; } $('msg').value = base + finalText + interim; autosize(); };
    rec.onend = () => { rec = null; btn.classList.remove('rec'); if ($('msg').value.trim()) toast('הקלטה הסתיימה — בדקו ושלחו'); };
    rec.onerror = e => { toast('שגיאת מיקרופון: ' + e.error); };
    rec.start(); btn.classList.add('rec'); toast('מקשיב… לחצו שוב לסיום');
  } else if (navigator.mediaDevices && window.MediaRecorder) {
    navigator.mediaDevices.getUserMedia({ audio: true }).then(stream => {
      const chunks = []; mediaRec = new MediaRecorder(stream); mediaRec.ondataavailable = e => chunks.push(e.data);
      mediaRec.onstop = async () => { stream.getTracks().forEach(t => t.stop()); btn.classList.remove('rec'); mediaRec = null; toast('מתמלל…');
        try { const r = await fetch('/api/transcribe', { method: 'POST', body: new Blob(chunks), headers: { 'X-Lang': 'he' } }); const d = await r.json(); if (!r.ok) throw new Error(d.error); $('msg').value += (($('msg').value ? ' ' : '') + d.text); autosize(); } catch (e) { toast(e.message); } };
      mediaRec.start(); btn.classList.add('rec'); toast('מקליט… לחצו שוב לסיום');
    }).catch(e => toast('אין גישה למיקרופון: ' + e.message));
  } else toast('הדפדפן לא תומך בהקלטה');
}

/* ---------- connections ---------- */
async function loadConn() {
  try { S.conn = await api('/api/connections'); } catch (e) { return toast(e.message); }
  const c = S.conn;
  const act = c.llm_active || {}; $('connDot').classList.toggle('ok', !!act.provider);
  $('llmGrid').innerHTML = c.services.filter(s => s.kind === 'llm').map(s => {
    const on = act.provider === s.id; const keyOk = s.routes.api;
    return `<div class="card ${on ? 'active' : ''}" data-id="${s.id}"><h4>${esc(s.name)} ${s.id !== 'ollama' ? `<a href="${esc(s.site)}" target="_blank" rel="noopener">קבלת מפתח ↗</a>` : `<a href="${esc(s.site)}" target="_blank" rel="noopener">הורדה ↗</a>`}</h4>
      <div class="badges"><span class="badge ${keyOk ? 'ok' : ''}">${s.id === 'ollama' ? 'מקומי, חינם' : keyOk ? '✓ מפתח שמור' : 'אין מפתח'}</span>${on ? '<span class="badge ok">✓ פעיל</span>' : ''}${s.id === 'claude' ? '<span class="badge">גם דרך MCP במנוי</span>' : ''}</div>
      ${s.can_key ? `<div class="row"><input type="password" placeholder="מפתח API" data-key></div>` : ''}
      <div class="row"><input placeholder="מודל" value="${esc(on ? act.model : (c.llm_defaults[s.id] || ''))}" data-model><button class="btn" data-act="use">${on ? 'עדכן' : 'הפעל'}</button><button class="btn sec" data-act="test">בדוק</button></div></div>`;
  }).join('');
  $('llmGrid').querySelectorAll('.card').forEach(card => card.querySelectorAll('[data-act]').forEach(b => b.onclick = async () => {
    const id = card.dataset.id, key = card.querySelector('[data-key]'), model = card.querySelector('[data-model]').value.trim();
    try { if (key && key.value.trim()) { await api('/api/connections/key', { service: id, key: key.value.trim() }); key.value = ''; }
      const r = await api('/api/connections/llm', { service: id, model, test: b.dataset.act === 'test' });
      toast(b.dataset.act === 'test' ? (r.ok ? '✓ החיבור עובד' : 'החיבור נכשל: ' + (r.error || '')) : 'המודל הופעל'); loadConn();
    } catch (e) { toast(e.message); }
  }));
  renderSvc(document.querySelector('#filters .on').dataset.k); renderSiwc(); renderCli(); renderHealth(); wireLive();
  $('provider').innerHTML = c.services.filter(s => s.kind === 'video' || s.kind === 'image').map(s => `<option value="${s.id}" ${c.video_provider === s.id ? 'selected' : ''}>${esc(s.name)}${Object.values(s.routes).some(Boolean) ? ' ✓' : ''}</option>`).join('');
}
function renderSvc(kind) {
  const c = S.conn; if (!c) return; const he = { browser: 'דפדפן', mcp: 'MCP', api: 'API' };
  $('svcGrid').innerHTML = c.services.filter(s => s.kind !== 'llm' && (kind === 'all' || s.kind === kind)).map(s => `<div class="card" data-id="${s.id}">
    <h4>${esc(s.name)}<a href="${esc(s.site)}" target="_blank" rel="noopener">אתר ↗</a></h4>
    <div class="badges">${Object.entries(s.routes).map(([r, ok]) => `<span class="badge ${ok ? 'ok' : ''}">${ok ? '✓' : '○'} ${he[r]}</span>`).join('')}</div>
    ${s.warning ? `<div class="warn-s">⚠️ ${esc(s.warning)}</div>` : ''}
    ${s.can_browser ? `<div class="row"><button class="btn br" data-act="connect">🌐 התחבר בדפדפן</button><button class="btn sec" data-act="check">בדוק חיבור</button></div>` : ''}
    ${s.can_key ? `<div class="row"><input type="password" placeholder="מפתח API" data-key><button class="btn sec" data-act="key">שמור</button></div>` : ''}
    ${s.can_mcp ? `<div class="row"><button class="btn sec" data-act="mcp">⚙️ הגדר MCP</button></div>` : ''}</div>`).join('');
  $('svcGrid').querySelectorAll('.card').forEach(card => card.querySelectorAll('[data-act]').forEach(b => b.onclick = () => svcAction(card.dataset.id, b.dataset.act, card)));
}
async function svcAction(id, act, card) {
  try {
    if (act === 'connect') { const r = await api('/api/connections/browser', { service: id, action: 'connect' }); toast(r.headless ? 'אין מסך גרפי בשרת — הריצו את האולפן על המחשב שלכם כדי לראות את החלון' : 'נפתח חלון התחברות — היכנסו ואז לחצו "בדוק חיבור"'); }
    if (act === 'check') { toast('בודק…'); const r = await api('/api/connections/browser', { service: id, action: 'check' }); toast(r.connected ? '✓ מחובר — הסוכן יכול לעבוד בשירות הזה' : 'עדיין לא מחובר. היכנסו בחלון הדפדפן של האולפן.'); loadConn(); }
    if (act === 'key') { const k = card.querySelector('[data-key]').value.trim(); if (!k) return toast('הדביקו מפתח'); await api('/api/connections/key', { service: id, key: k }); toast('המפתח נשמר'); loadConn(); }
    if (act === 'mcp') mcpDialog(id);
  } catch (e) { toast(e.message); }
}
function mcpDialog(id) {
  const f = $('dlgForm');
  f.innerHTML = `<h3 style="margin-top:0">MCP · ${esc(id)}</h3><p class="sub">הדביקו את פרטי שרת ה-MCP הרשמי של השירות (או שרת שאתם מריצים). שם הכלי ושדה התוצאה — מתוך תיעוד השרת.</p>
    <div class="row"><input id="mUrl" placeholder="https://.../mcp" style="direction:ltr"></div><br>
    <div class="row"><input id="mTool" placeholder="שם הכלי (tool)"><input id="mField" placeholder="שדה תוצאה (למשל content.0.text)"></div><br>
    <div class="row"><select id="mKind"><option value="url">התוצאה היא קישור לקובץ</option><option value="base64">התוצאה היא base64</option></select></div><br>
    <div class="row"><button class="btn" value="ok" id="mSave">שמור</button><button class="btn sec" value="cancel">ביטול</button><button class="btn sec" id="mDel" type="button">הסר</button></div>`;
  $('dlg').showModal();
  $('mSave').onclick = async e => { e.preventDefault(); try { await api('/api/connections/mcp', { service: id, transport: 'http', url: $('mUrl').value.trim(), tool: $('mTool').value.trim(), result_field: $('mField').value.trim(), result_kind: $('mKind').value }); $('dlg').close(); toast('MCP נשמר'); loadConn(); } catch (er) { toast(er.message); } };
  $('mDel').onclick = async () => { await api('/api/connections/mcp', { service: id, remove: true }); $('dlg').close(); loadConn(); };
}

/* ---------- ChatGPT plan (Sign in with ChatGPT) ---------- */
let siwcPoll = null;
/* ---------- live browser (studio side; same engine endpoints the phone uses) ---------- */
let LV_PROVIDERS = [];   // from /api/providers (studio/provider_registry.json)
const LV = { st: { open: false, width: 1024, height: 700 }, wired: false, q: Promise.resolve() };
function lvSend(ev) { LV.q = LV.q.then(() => api('/api/live/input', ev)).then(s => { LV.st = s; if (s.url) $('lvUrl').value = s.url; lvBar(); }).catch(e => toast(e.message)); }
const LV_STATE = { connected: 'מחובר — נמצאה התחברות בדפדפן', expired: 'החיבור פג תוקף', not_connected: 'לא מחובר', unknown: 'אין בדיקה אוטומטית לשירות הזה' };
function lvBar() {   // who drives (agent / you), file requests, downloads
  const st = LV.st, a = $('lvAgent'); a.hidden = !st.agent;
  if (st.agent) a.innerHTML = st.takeover ? '✋ אתם שולטים — הסוכן עצר' : `🤖 הסוכן עובד ב-${esc(st.agent_service || 'דפדפן')} <button id="lvTake">✋ קח שליטה</button>`;
  if (window.MV16) MV16.tabs(st);
  const tk = $('lvTake'); if (tk) tk.onclick = () => api('/api/live/control', { take: true }).then(s => { LV.st = s; lvBar(); }).catch(e => toast(e.message));
  $('lvNative').hidden = !(st.backend && st.backend !== 'local');
  $('lvUp').hidden = !st.chooser; const dl = st.downloads || []; $('lvDl').hidden = !dl.length; $('lvDl').textContent = `📥 ${dl.length} קבצים ירדו לתיקיית browser-downloads`; $('lvDl').title = dl.map(d => d.name).join('\n');
}
async function lvAccounts() { try { const r = await api('/api/live/accounts', {}); document.querySelectorAll('.lvp').forEach(b => { const s = r.states[b.dataset.id] || 'unknown'; b.querySelector('.dot').dataset.s = s; b.title = LV_STATE[s]; }); } catch (e) { } }
function lvPoint(e) {
  if (LV.grid) return null; const img = $('lvImg'), r = img.getBoundingClientRect(), st = LV.st, k = Math.min(r.width / st.width, r.height / st.height), w = st.width * k;
  const x = (e.clientX - r.left - (r.width - w) / 2) / k, y = (e.clientY - r.top) / k; return x >= 0 && y >= 0 && x <= st.width && y <= st.height ? { x: Math.round(x), y: Math.round(y) } : null; }
async function lvOpen(id, url) {
  document.querySelectorAll('.lvp').forEach(b => b.classList.toggle('on', b.dataset.id === id)); $('lvMsg').textContent = '⏳ פותח…'; $('lvMsg').hidden = false;
  try { const scr = $('lvScreen'), w = Math.min(1280, Math.max(800, scr.clientWidth)), h = Math.round(w * scr.clientHeight / scr.clientWidth);
    LV.st = await api('/api/live/open', id ? { provider: id, width: w, height: h } : { url, width: w, height: h }); $('lvUrl').value = LV.st.url || '';
    if (!$('lvImg').src) $('lvImg').src = '/api/live/stream?q=70&_=' + Date.now(); $('lvMsg').hidden = true; $('lvScreen').focus();
  } catch (e) { $('lvMsg').textContent = '❌ ' + e.message; }
}
/* switchable browsers: engine Chromium, Steel, Browserbase, Hyperbrowser, Anchor, Browserless, your own CDP (keys stay on the engine) */
const LV_FIELDS = { steel: ['STEEL_API_KEY'], browserbase: ['BROWSERBASE_API_KEY', 'BROWSERBASE_PROJECT_ID'], hyperbrowser: ['HYPERBROWSER_API_KEY'], anchor: ['ANCHOR_API_KEY'], browserless: ['BROWSERLESS_TOKEN'], cdp: ['MV_CDP_URL'] };
async function lvBackends(r) {
  try { r = r || await api('/api/live/backends', {}); } catch (e) { return; }
  const run = r.state && r.state.running ? r.state.backend : '';
  $('lvEngines').innerHTML = r.backends.map(b => `<button class="lve${b.id === r.active ? ' on' : ''}${b.id === run ? ' run' : ''}" data-b="${b.id}" title="${esc(b.free + ' · ' + b.persist)}">${b.icon} ${esc(b.name)}<b class="dot" data-s="${b.configured ? 'connected' : 'not_connected'}"></b></button>`).join('')
    + (r.state && r.state.error ? `<span class="hint">⚠️ ${esc(r.state.error)}</span>` : '');
  document.querySelectorAll('.lve').forEach(x => x.onclick = () => { const b = r.backends.find(y => y.id === x.dataset.b); b.configured ? lvSwitch(b.id) : lvKeyForm(b); });
}
function lvKeyForm(b) {
  const k = $('lvKey'); k.hidden = false;
  k.innerHTML = `<b>${b.icon} ${esc(b.name)}</b>${(LV_FIELDS[b.id] || []).map(f => `<input data-k="${f}" type="${/PROJECT|CDP/.test(f) ? 'text' : 'password'}" placeholder="${f}" autocomplete="off">`).join('')}
    <button class="btn" id="lvKeyGo">שמור והפעל</button>${b.signup ? `<a class="btn sec" href="${b.signup}" target="_blank" rel="noopener">פתיחת חשבון ↗</a>` : ''}<button class="btn sec" id="lvKeyX">✕</button>
    <span class="hint">${esc(b.free)} · המפתח נשמר רק במנוע (הרשאה 600)${b.configured ? ' · <a href="#" id="lvKeyDel">מחק מפתח</a>' : ''}</span>`;
  $('lvKeyX').onclick = () => k.hidden = true;
  const del = $('lvKeyDel'); if (del) del.onclick = e => { e.preventDefault(); api('/api/live/backend', { id: b.id, remove: true }).then(r => { k.hidden = true; lvBackends(r); }).catch(er => toast(er.message)); };
  $('lvKeyGo').onclick = () => { const keys = {}; k.querySelectorAll('input[data-k]').forEach(i => { if (i.value.trim()) keys[i.dataset.k] = i.value.trim(); });
    lvSwitch(b.id, keys).then(ok => { if (ok) k.hidden = true; }); };
}
async function lvSwitch(id, keys) {
  $('lvMsg').textContent = '🔀 מחליף דפדפן…'; $('lvMsg').hidden = false;
  try { const r = await api('/api/live/backend', keys ? { id, keys, select: true } : { id, select: true }); lvBackends(r);
    LV.st = await api('/api/live/state', {}); $('lvMsg').hidden = !!LV.st.open; if (!LV.st.open) $('lvMsg').textContent = '✅ הדפדפן מוכן — בחרו שירות';
    if (LV.st.open && !$('lvImg').src) $('lvImg').src = '/api/live/stream?q=70&_=' + Date.now(); lvBar(); toast('✅ הדפדפן הוחלף'); return true;
  } catch (e) { $('lvMsg').textContent = '❌ ' + e.message; lvBackends(); return false; }
}
function wireLive() {
  if (LV.wired) return; LV.wired = true;
  lvBackends();
  $('lvNative').onclick = () => api('/api/live/native', {}).then(r => window.open(r.url, '_blank', 'noopener,noreferrer')).catch(e => toast(e.message));
  const b = p => `<button class="lvp" data-id="${p.id}" title="${p.google ? 'כניסה בדף הרשמי (כולל Google)' : 'כניסה בדף הרשמי'}">${p.icon} ${esc(p.name)}<b class="dot" data-s="unknown"></b></button>`;
  api('/api/providers').then(r => { LV_PROVIDERS = r.providers;
    $('lvTop').innerHTML = LV_PROVIDERS.filter(p => p.cat === 'chat').map(b).join(''); $('lvBot').innerHTML = LV_PROVIDERS.filter(p => p.cat !== 'chat').map(b).join('');
    document.querySelectorAll('.lvp').forEach(x => x.onclick = () => lvOpen(x.dataset.id).then(() => setTimeout(lvAccounts, 4000))); lvAccounts(); }).catch(e => toast(e.message));
  $('lvFull').onclick = () => document.fullscreenElement ? document.exitFullscreen() : $('lvScreen').requestFullscreen().catch(() => { });
  $('lvUp').onclick = () => $('lvUpFile').click();
  $('lvUpFile').onchange = async e => { const f = e.target.files[0]; e.target.value = ''; if (!f) return; if (f.size > 50e6) return toast('עד 50MB');
    const data = await new Promise(r => { const rd = new FileReader(); rd.onload = () => r(String(rd.result).split(',')[1]); rd.readAsDataURL(f); });
    api('/api/live/upload', { name: f.name, data }).then(s => { LV.st = s; lvBar(); toast('✅ הקובץ נשלח לאתר'); }).catch(er => toast(er.message)); };
  setInterval(() => { if (document.hidden || !LV.st.open) return; api('/api/live/state', {}).then(s => { LV.st = s; if (s.url && document.activeElement !== $('lvUrl')) $('lvUrl').value = s.url; lvBar(); }).catch(() => { }); }, 2500);
  const img = $('lvImg'), scr = $('lvScreen');
  img.onerror = () => { if (LV.st.open) setTimeout(() => img.src = '/api/live/stream?q=70&_=' + Date.now(), 1500); };
  scr.addEventListener('click', e => { if (e.target.closest('.lvover')) return; if (LV.grid && window.MV16) return MV16.gridClick(e); const p = lvPoint(e); if (p && LV.st.open) { scr.focus(); lvSend({ type: 'click', ...p }); } });
  scr.addEventListener('wheel', e => { if (!LV.st.open) return; e.preventDefault(); const p = lvPoint(e) || { x: 50, y: 50 }; lvSend({ type: 'scroll', ...p, dy: Math.round(e.deltaY) }); }, { passive: false });
  scr.addEventListener('keydown', e => { if (!LV.st.open || e.ctrlKey || e.metaKey) return;
    if (e.key.length === 1) { e.preventDefault(); lvSend({ type: 'type', text: e.key }); }
    else if (['Enter','Backspace','Tab','Escape','ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Delete','Home','End','PageUp','PageDown'].includes(e.key)) { e.preventDefault(); lvSend({ type: 'key', key: e.key }); } });
  scr.addEventListener('paste', e => { const t = e.clipboardData.getData('text'); if (t) { e.preventDefault(); lvSend({ type: 'type', text: t }); } });
  $('lvType').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); const v = $('lvType').value; $('lvType').value = ''; if (v) lvSend({ type: 'type', text: v }); lvSend({ type: 'key', key: 'Enter' }); } });
  $('lvBack').onclick = () => LV.st.open && lvSend({ type: 'back' }); $('lvReload').onclick = () => LV.st.open && lvSend({ type: 'reload' });
  $('lvUrl').addEventListener('keydown', e => { if (e.key === 'Enter') { const u = $('lvUrl').value.trim(); if (u) lvOpen(null, /^https?:\/\//.test(u) ? u : 'https://' + u); } });
  api('/api/live/state', {}).then(s => { LV.st = s; if (s.open) { $('lvUrl').value = s.url; img.src = '/api/live/stream?q=70&_=' + Date.now(); $('lvMsg').hidden = true; } }).catch(() => { });
}
async function renderHealth() {
  let h; try { h = await api('/api/engine/health'); } catch (e) { $('healthCard').innerHTML = `<div class="warn block">${esc(e.message)}</div>`; return; }
  const req = ['ffmpeg', 'ffprobe', 'pillow'];
  $('healthCard').innerHTML = `<div class="badges">${Object.entries(h.checks).map(([k, v]) => `<span class="badge ${v ? 'ok' : (req.includes(k) ? 'bad' : '')}" title="${req.includes(k) ? 'חובה' : 'אופציונלי'}">${v ? '✓' : (req.includes(k) ? '✗' : '○')} ${esc(h.labels[k] || k)}</span>`).join('')}</div>
    <p class="sub">${h.render_ready ? '🎬 רינדור מוכן' : '⚠️ חסר לרינדור: ' + esc(h.missing_required.join(', '))} · ${h.browser_ready ? '🌐 דפדפן אוטונומי מוכן' : '🌐 דפדפן אוטונומי: <code>pip install playwright && playwright install chromium</code>'} · ${h.narration_ready ? '🎙️ קריינות טבעית מוכנה' : '🎙️ לקריינות טבעית: <code>pip install edge-tts</code>'}</p>`;
  $('remoteState').innerHTML = h.remote.enabled ? '✅ הצימוד הפרטי פעיל במנוע הזה' + (h.remote.paired_request ? ' (אתם מחוברים עכשיו מרחוק)' : '') : '○ הצימוד כבוי. הפעילו אותו עם הפקודה בשלב 2.';
}
async function wvInspect() {
  const url = $('wvUrl').value.trim(); if (!url) return toast('הדביקו קישור לסרטון'); $('wvInfo').textContent = '⏳ בודק…'; $('wvDownload').disabled = true;
  try {
    const r = await api('/api/web-video/inspect', { url }); S.wv = r;
    $('wvInfo').innerHTML = `${r.metadata_verified ? '✅' : 'ℹ️'} <b>${esc(r.title || r.provider)}</b>${r.author ? ' · ' + esc(r.author) : ''}<br><small dir="ltr">${esc(r.url)}</small><br>${esc(r.detail || '')}${r.download_available ? '' : '<br>⚠️ להורדה התקינו במחשב: <code>pip install -U yt-dlp</code>'}`;
    $('wvDownload').disabled = !r.download_available;
  } catch (e) { $('wvInfo').innerHTML = `<div class="warn block">${esc(e.message)}</div>`; }
}
async function wvDownload() {
  if (!S.wv) return; if (!$('wvRights').checked) return toast('סמנו קודם את אישור הזכויות');
  $('wvDownload').disabled = true; $('wvInfo').textContent = '⏳ מוריד וממיר…';
  try {
    const j = await api('/api/web-video/download', { url: S.wv.url, authorized: true });
    const poll = setInterval(async () => {
      let st; try { st = await api('/api/jobs/' + j.id); } catch { return; }
      if (st.state === 'done') { clearInterval(poll); S.images.push({ id: st.upload_id, name: '🎞️ ' + (S.wv.title || S.wv.provider) }); renderAtt(); $('wvInfo').innerHTML = `✅ הקטע מוכן ומצורף לבקשה הבאה. <a href="/files/${j.id}/agent.mp4" target="_blank">צפייה</a>`; toast('הקטע צורף — כתבו בצ\'אט מה לעשות איתו'); }
      if (st.state === 'error') { clearInterval(poll); $('wvInfo').innerHTML = `<div class="warn block">${esc(st.error)}</div>`; $('wvDownload').disabled = false; }
    }, 1500);
  } catch (e) { $('wvInfo').innerHTML = `<div class="warn block">${esc(e.message)}</div>`; $('wvDownload').disabled = false; }
}
async function renderSiwc() {
  let st; try { st = await api('/api/siwc/status'); } catch (e) { return; }
  const c = $('siwcCard');
  const accts = st.accounts.map((a, i) => `<div class="row" style="align-items:center"><span class="badge ${a.active ? 'ok' : ''}">${esc(a.email || 'חשבון')}${a.active ? ' · פעיל' : ''}${a.plan_enabled ? '' : ' · בלי הרשאת מנוי'}</span><button class="btn sec" data-reauth="${i}">${a.signed_in ? 'החלף לחשבון' : 'התחבר שוב'}</button></div>`).join('');
  c.innerHTML = `<h4>ChatGPT <span class="badge ${st.signed_in && st.plan_enabled ? 'ok' : ''}">${st.signed_in ? (st.plan_enabled ? '✓ מחובר עם מנוי' : 'מחובר — שימוש במנוי לא אושר') : st.pending ? 'ממתין לאישור בדפדפן…' : 'לא מחובר'}</span></h4>
    ${st.signed_in ? `<div class="row"><select id="siwcModel"><option value="">טוען מודלים מהחשבון…</option></select><button class="btn" id="siwcTest">בדוק חיבור</button><button class="btn sec" id="siwcOut">התנתק</button></div>` : ''}
    <div class="row"><button class="btn siwc-btn" id="siwcGo">${st.accounts.length ? 'הוסף חשבון ChatGPT' : 'Continue with ChatGPT'}</button></div>
    ${accts}
    <p class="sub">נפתח דף ההתחברות הרשמי של OpenAI בדפדפן. אתם מאשרים שם (לא מקלידים סיסמה באולפן). האסימונים נשמרים רק במחשב (‎~/.config/majestic-view/siwc‎, הרשאות בעלים בלבד). המודלים נשלפים מהחשבון שלכם; זמינות אינה מובטחת. במנוי Plus מגבלת 5 השעות משותפת לכל האפליקציות. מעקב והגבלה: ChatGPT ← Settings ← Usage. אין מעבר אוטומטי ל-API בתשלום.</p>`;
  $('siwcGo').onclick = () => siwcStart(null);
  c.querySelectorAll('[data-reauth]').forEach(b => b.onclick = () => siwcStart(+b.dataset.reauth));
  if (st.signed_in) {
    $('siwcOut').onclick = async () => { const r = await api('/api/siwc/signout', {}); toast(r.revoked ? 'התנתקתם והסשן בוטל' : 'התנתקתם מקומית; ביטול מרחוק לא אושר — אפשר לנתק ב-ChatGPT Settings'); renderSiwc(); loadConn(); };
    $('siwcTest').onclick = async () => { toast('בודק…'); const r = await api('/api/siwc/test', {}); toast(r.ok ? '✓ ChatGPT עונה דרך המנוי' : 'נכשל: ' + (r.error || '')); };
    if (st.plan_enabled) api('/api/siwc/models', {}).then(r => { const sel = $('siwcModel'); sel.innerHTML = r.models.map(m => `<option value="${esc(m.slug)}" ${m.slug === st.model ? 'selected' : ''}>${esc(m.display_name)}</option>`).join('') || '<option>אין מודלים זמינים</option>';
      sel.onchange = async () => { await api('/api/siwc/model', { model: sel.value }); toast('המודל נבחר — ChatGPT הוא מוח הסוכן'); loadConn(); }; if (!st.model && r.models[0]) sel.onchange(); }).catch(e => { $('siwcModel').innerHTML = `<option>${esc(e.message)}</option>`; });
  }
}
async function siwcStart(index) {
  try {
    const r = await api('/api/siwc/start', { account_index: index, open_browser: false });
    window.open(r.authorize_url, '_blank', 'noopener'); toast('אשרו בדף של OpenAI וחזרו לכאן');
    clearInterval(siwcPoll); let n = 0;
    siwcPoll = setInterval(async () => { const st = await api('/api/siwc/status').catch(() => null); if (++n > 100 || (st && !st.pending)) { clearInterval(siwcPoll); renderSiwc(); loadConn(); } }, 2000);
    renderSiwc();
  } catch (e) { toast(e.message); }
}
async function renderCli() {
  let list; try { list = await api('/api/cli/status'); } catch { return; }
  const act = (S.conn && S.conn.llm_active) || {}; const idMap = { codex: 'codex', claude_code: 'claude_code', agy: 'agy', grok: 'grok_cli', qwen: 'qwen' };
  $('cliGrid').innerHTML = list.map(c => `<div class="card ${act.provider === idMap[c.id] ? 'active' : ''}"><h4>${esc(c.name)}<a href="${esc(c.doc)}" target="_blank" rel="noopener">תיעוד ↗</a></h4>
    <div class="badges"><span class="badge ${c.installed ? 'ok' : ''}">${c.installed ? '✓ מותקן' : 'לא מותקן'}</span><span class="badge ${c.enabled ? 'ok' : ''}">${c.enabled ? '✓ מופעל' : 'כבוי'}</span></div>
    <p class="sub" style="margin:0">התחברות בכלי: <code>${esc(c.login)}</code><br>הפעלה: <code>${esc(c.env)}=1</code> לפני <code>python app/server.py</code></p>
    <div class="row"><button class="btn" data-cli="${idMap[c.id]}" ${c.installed && c.enabled ? '' : 'disabled'}>השתמש כמוח</button><button class="btn sec" data-clitest="${idMap[c.id]}" ${c.installed && c.enabled ? '' : 'disabled'}>בדוק</button></div></div>`).join('');
  $('cliGrid').querySelectorAll('[data-cli]').forEach(b => b.onclick = async () => { await api('/api/connections/llm', { service: b.dataset.cli }); toast('הסוכן ישתמש בכלי הזה'); loadConn(); });
  $('cliGrid').querySelectorAll('[data-clitest]').forEach(b => b.onclick = async () => { toast('בודק…'); const r = await api('/api/connections/llm', { service: b.dataset.clitest, test: true }); toast(r.ok ? '✓ עובד' : 'נכשל: ' + (r.error || '')); });
}
async function manualCopy() {
  const req = $('manReq').value.trim() || $('msg').value.trim(); if (!req) return toast('כתבו קודם מה הסרטון');
  try { const r = await api('/api/agent/manual-prompt', { message: req }); await navigator.clipboard.writeText(r.prompt).catch(() => { }); $('manJson').placeholder = 'ההנחיה הועתקה. הדביקו אותה בצ\'אט, ואת התשובה (JSON) כאן'; toast('ההנחיה הועתקה — הדביקו בצ\'אט שלכם'); S.manualPrompt = r.prompt; }
  catch (e) { toast(e.message); }
}
async function manualImport() {
  const req = $('manReq').value.trim() || $('msg').value.trim(); const js = $('manJson').value.trim(); if (!req || !js) return toast('צריך גם בקשה וגם JSON');
  try {
    const j = await api('/api/agent/import', { message: req, json: js });
    showView('agent'); addMsg('me', esc(req) + '\n📋 (סטוריבורד שיובא מצ\'אט חיצוני)');
    const b = addMsg('ai', `<p>ייבאתי את הסטוריבורד ומפיק סרטון מלא עם סאונד.</p>${notesHtml(j.notes)}${boardHtml(j.plan)}${j.kind === 'blocked' ? warnHtml(j.plan) : ''}`);
    if (j.id) watch(j.id, b, true);
  } catch (e) { toast(e.message); }
}

/* ---------- library ---------- */
async function loadLib() {
  try {
    const list = (await api('/api/jobs')).filter(j => j.video && j.state === 'done');
    $('lib').innerHTML = list.length ? list.map(j => `<div class="item" data-id="${j.id}">${j.thumbnail ? `<img src="${esc(j.thumbnail)}" alt="">` : `<video src="${esc(j.video)}#t=1" muted preload="metadata"></video>`}<div>${esc(j.title)}<small>${Math.round((j.report && j.report.qa && j.report.qa.actual_seconds) || 0)} שניות</small></div></div>`).join('') : '<p class="sub">עוד אין הפקות.</p>';
    $('lib').querySelectorAll('.item').forEach(el => el.onclick = async () => { const s = await api('/api/jobs/' + el.dataset.id); showView('agent'); $('empty')?.remove(); const b = addMsg('ai', `<p>${esc(s.title)}</p>`); b.insertAdjacentHTML('beforeend', resultHtml(el.dataset.id, s)); setContext(el.dataset.id, s.title); });
  } catch (e) { toast(e.message); }
}

/* ---------- views & wiring ---------- */
function showView(v) {
  document.querySelectorAll('.view').forEach(x => x.classList.toggle('on', x.id === 'view-' + v));
  document.querySelectorAll('.tab[data-view]').forEach(x => x.classList.toggle('on', x.dataset.view === v));
  if (v === 'connections') loadConn(); if (v === 'library') loadLib();
}
window.showView = showView;
let emptyEl;
function wireEmpty() {
  const ex = document.querySelector('#feed #examples'), ty = document.querySelector('#feed #types'); if (!ex) return;
  ex.innerHTML = EXAMPLES.map((e, i) => `<button type="button" data-i="${i}">${esc(e.split('\n')[0])}</button>`).join('');
  ex.querySelectorAll('button').forEach(b => b.onclick = () => { $('msg').value = EXAMPLES[b.dataset.i]; autosize(); $('msg').focus(); });
  if (S.catalog) { ty.innerHTML = S.catalog.formats.map(f => `<button type="button" data-n="${esc(f.name)}" title="${esc(f.desc)}">${f.icon} ${esc(f.name)}</button>`).join(''); ty.querySelectorAll('button').forEach(b => b.onclick = () => { $('msg').value = b.dataset.n + ' על '; autosize(); $('msg').focus(); }); }
}
document.addEventListener('DOMContentLoaded', async () => {
  emptyEl = $('empty').cloneNode(true);
  try { S.catalog = await api('/api/formats'); } catch { }
  wireEmpty();
  seg('modeSeg', 'mode', modeChanged); seg('routeSeg', 'route', () => api('/api/connections/prefs', { default_route: S.route }).catch(() => { }));
  $('composer').onsubmit = send; $('msg').addEventListener('input', autosize);
  $('msg').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
  $('mic').onclick = mic; $('newChat').onclick = newChat; $('ctxNew').onclick = e => { e.preventDefault(); newChat(); };
  $('provider').onchange = () => api('/api/connections/prefs', { video_provider: $('provider').value }).catch(() => { });
  $('attach').onchange = async e => {
    for (const f of e.target.files) { try { if (f.type.startsWith('audio') || /\.(mp3|wav|m4a|aac|flac|ogg|opus|wma|aiff?)$/i.test(f.name)) { S.musicId = await upload(f, '/api/upload'); S.musicName = f.name; } else { S.images.push({ id: await upload(f, '/api/upload-visual'), name: f.name }); } } catch (er) { toast(er.message); } }
    e.target.value = ''; renderAtt();
  };
  document.querySelectorAll('.tab[data-view]').forEach(t => t.onclick = () => showView(t.dataset.view));
  $('filters').querySelectorAll('button').forEach(b => b.onclick = () => { $('filters').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); renderSvc(b.dataset.k); });
  $('manCopy').onclick = manualCopy; $('manImport').onclick = manualImport;
  $('wvInspect').onclick = wvInspect; $('wvDownload').onclick = wvDownload; $('wvUrl').oninput = () => { $('wvDownload').disabled = true; S.wv = null; };
  loadConn();
  try { const c = await api('/api/connections'); S.route = c.default_route || 'auto'; $('routeSeg').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.v === S.route)); } catch { }
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => { });
});
