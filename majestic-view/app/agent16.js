'use strict';
/* Majestic View 16 — autonomous / custom switch, duration wheel, social formats, budget, credits with lights,
   official MCP sign-in per service, job pause / resume / stop, split view of parallel browser agents. */
(() => {
  const FORMATS = [
    { id: '', label: 'לפי הבקשה', icon: '✨', ratio: '' },
    { id: 'reels', label: 'Reels', icon: '📱', ratio: '9:16' }, { id: 'tiktok', label: 'TikTok', icon: '🎵', ratio: '9:16' },
    { id: 'shorts', label: 'YouTube Shorts', icon: '▶️', ratio: '9:16' }, { id: 'story', label: 'סטורי', icon: '⭕', ratio: '9:16' },
    { id: 'youtube', label: 'YouTube', icon: '📺', ratio: '16:9' }, { id: 'facebook', label: 'פייסבוק וידאו', icon: '📘', ratio: '16:9' },
    { id: 'feed', label: 'פיד אינסטגרם / פייסבוק', icon: '🖼️', ratio: '4:5' }, { id: 'square', label: 'ריבוע', icon: '⬛', ratio: '1:1' },
    { id: 'linkedin', label: 'LinkedIn', icon: '💼', ratio: '1:1' }, { id: 'x', label: 'X', icon: '✖️', ratio: '16:9' }];
  const M = window.MV16 = { agent: localStorage.getItem('mv_agent') || 'auto', seconds: 0, platform: '', ratio: '', budget: '' };
  const LIGHT_HE = { green: 'יש מספיק', yellow: 'מתמעט', red: 'נגמר / כמעט נגמר', unknown: 'לא ידוע' };
  const SRC_HE = { live: 'חי מהספק', manual: 'הוזן ידנית', estimated: 'הערכה אחרי שימוש', free: 'חינם' };
  const fmtT = s => { s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return h ? `${h}:${String(m).padStart(2, '0')}:${String(x).padStart(2, '0')}` : `${m}:${String(x).padStart(2, '0')}`; };

  /* ---------- prompt bar ---------- */
  function bar() {
    const row = document.querySelector('.chips-row'); if (!row || $('agentSw')) return;
    row.insertAdjacentHTML('afterbegin', `
      <div class="sw16" id="agentSw" role="switch" tabindex="0" title="אוטונומי: הסוכן בוחר בעצמו את הכלים לפי התאמה, קרדיטים ותקציב. מותאם אישית: אתם קובעים.">
        <span data-v="auto">🤖 אוטונומי</span><span data-v="custom">✍️ מותאם אישית</span><i></i></div>
      <button type="button" class="chip16" id="durChip" title="משך הסרטון — גללו את הגלגלת">⏱ <b id="durTxt">לפי הבקשה</b></button>
      <button type="button" class="chip16" id="fmtChip" title="לאן הסרטון — רזולוציה ויחס">📐 <b id="fmtTxt">לפי הבקשה</b></button>
      <label class="chip16 budget16" id="budWrap" title="כמה קרדיטים מותר להפקה הזאת לבזבז (סה״כ). ריק = בלי תקרה">💳 <input id="budget16" inputmode="decimal" placeholder="תקציב"></label>
      <select class="chip16" id="cap16" title="איפה יופיעו הכתוביות"><option value="bottom">💬 כתוביות למטה</option><option value="middle">💬 באמצע</option><option value="top">💬 למעלה</option><option value="off">💬 בלי כתוביות</option></select>
      <span class="lights16" id="lights16" title="קרדיטים בשירותים"></span>`);
    row.insertAdjacentHTML('afterend', `<div class="pop16" id="durPop" hidden><div class="wheel16">${col('h', 5, 'שעות')}${col('m', 60, 'דקות')}${col('s', 60, 'שניות')}</div>
        <div class="row"><input id="durType" placeholder="או כתבו: 40 שניות / 2 דקות" style="flex:1"><button type="button" class="btn" id="durOk">אישור</button><button type="button" class="btn sec" id="durClr">לפי הבקשה</button></div></div>
      <div class="pop16" id="fmtPop" hidden><div class="fmts16">${FORMATS.map(f => `<button type="button" data-id="${f.id}">${f.icon} ${esc(f.label)}${f.ratio ? ` <small dir="ltr">${f.ratio}</small>` : ''}</button>`).join('')}</div></div>`);
    $('cap16').value = localStorage.getItem('mv_cap') || 'bottom';
    $('agentSw').onclick = () => setAgent(M.agent === 'auto' ? 'custom' : 'auto');
    $('agentSw').onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('agentSw').click(); } };
    $('durChip').onclick = () => { $('fmtPop').hidden = true; $('durPop').hidden = !$('durPop').hidden; if (!$('durPop').hidden) setWheel(M.seconds || 30); };
    $('fmtChip').onclick = () => { $('durPop').hidden = true; $('fmtPop').hidden = !$('fmtPop').hidden; };
    $('durOk').onclick = () => { const t = $('durType').value.trim(); if (t) { $('length').value = t; M.seconds = 0; $('durTxt').textContent = t; } else { M.seconds = Math.max(3, readWheel()); $('length').value = ''; $('durTxt').textContent = fmtT(M.seconds); } $('durPop').hidden = true; };
    $('durClr').onclick = () => { M.seconds = 0; $('length').value = ''; $('durTxt').textContent = 'לפי הבקשה'; $('durPop').hidden = true; };
    document.querySelectorAll('#fmtPop button').forEach(b => b.onclick = () => { const f = FORMATS.find(x => x.id === b.dataset.id); M.platform = f.id; M.ratio = f.ratio; $('fmtTxt').textContent = f.id ? `${f.label} ${f.ratio}` : 'לפי הבקשה'; $('fmtPop').hidden = true; });
    $('budget16').oninput = () => M.budget = $('budget16').value.replace(/[^\d.]/g, '');
    $('length').closest('label').style.display = 'none';   // the wheel chip replaces the old length box (typing still works in the wheel)
    document.querySelectorAll('.wcol16').forEach(c => c.addEventListener('scroll', () => { clearTimeout(c._t); c._t = setTimeout(() => snap(c), 90); }));
    setAgent(M.agent); lights();
  }
  const col = (k, n, label) => `<div class="wc16"><div class="wcol16" data-k="${k}"><div class="wpad"></div>${Array.from({ length: n }, (_, i) => `<div class="wit">${String(i).padStart(2, '0')}</div>`).join('')}<div class="wpad"></div></div><small>${label}</small></div>`;
  const IH = 36;
  function snap(c) { const i = Math.round(c.scrollTop / IH); c.scrollTo({ top: i * IH, behavior: 'smooth' }); c.querySelectorAll('.wit').forEach((x, j) => x.classList.toggle('on', j === i)); }
  function setWheel(sec) { const v = { h: Math.floor(sec / 3600), m: Math.floor(sec % 3600 / 60), s: Math.round(sec % 60) }; document.querySelectorAll('.wcol16').forEach(c => { c.scrollTop = v[c.dataset.k] * IH; snap(c); }); }
  function readWheel() { const v = {}; document.querySelectorAll('.wcol16').forEach(c => v[c.dataset.k] = Math.round(c.scrollTop / IH)); return v.h * 3600 + v.m * 60 + v.s; }
  function setAgent(v) {
    M.agent = v; localStorage.setItem('mv_agent', v); const sw = $('agentSw'); sw.dataset.v = v; sw.setAttribute('aria-checked', v === 'auto');
    $('budWrap').hidden = v !== 'auto'; if (v === 'auto') $('spendWrap').classList.remove('hidden'); else modeChanged();
    // custom: you pick code / combined / generative and the route; autonomous: the agent decides (you can still name tools in the text)
    ['modeSeg', 'routeSeg'].forEach(id => $(id).classList.toggle('dim16', v === 'auto'));
    $('msg').placeholder = v === 'auto' ? 'מה ליצור? הסוכן יבחר לבד כלים, שירותים ותקציב (אפשר גם לציין כלים)' : 'מה ליצור ובאילו כלים? למשל: "סרטון משולב עם Kling ו-Veo, מוזיקה מ-Suno"';
  }
  M.overrides = o => {
    const cp = document.getElementById('cap16'); if (cp) { localStorage.setItem('mv_cap', cp.value); o.caption_position = cp.value; }
    o.agent_mode = M.agent;
    if (M.seconds) o.seconds = M.seconds;
    if (M.ratio) { o.ratio = M.ratio; o.platform = M.platform; }
    if (M.agent === 'auto') { delete o.mode; if (o.route === 'auto') delete o.route; const b = parseFloat(M.budget); if (b > 0) o.budget = b; o.authorized = $('authorized').checked; }
  };

  /* ---------- credits ---------- */
  async function lights() {
    let r; try { r = await api('/api/credits'); } catch { return; }
    const known = r.credits.filter(c => c.balance !== null && c.source !== 'free');
    $('lights16').innerHTML = known.slice(0, 8).map(c => `<i class="l16" data-l="${c.light}" title="${esc(c.name || c.provider)}: ${c.balance} ${esc(c.unit)} · ${LIGHT_HE[c.light]}"></i>`).join('') || '<small title="הזינו יתרות במסך החיבורים">💳 —</small>';
    const box = $('credits16'); if (box) box.innerHTML = r.credits.map(c => `<div class="cr16"><i class="l16" data-l="${c.light}"></i><b>${esc(c.name || c.provider)}</b>
      <span>${c.source === 'free' ? 'חינם' : c.balance === null ? 'לא ידוע' : `${c.balance} ${esc(c.unit)}${c.full ? ` / ${c.full}` : ''}`}</span>
      <small>${c.clips_left !== null ? `≈${c.clips_left} שוטים · ` : ''}${c.cost_per_clip} לשוט (הערכה)${c.source ? ' · ' + (SRC_HE[c.source] || c.source) : ''}</small>
      <button class="btn sec" data-p="${esc(c.provider)}">✏️</button></div>`).join('');
    box && box.querySelectorAll('button[data-p]').forEach(b => b.onclick = () => editCredit(r.credits.find(c => c.provider === b.dataset.p)));
  }
  function editCredit(c) {
    const d = $('dlg'); $('dlgForm').innerHTML = `<h3>💳 ${esc(c.name || c.provider)}</h3><p class="sub">מעתיקים את היתרה מלוח הבקרה של השירות. אחרי כל שוט הסוכן מוריד הערכה, עד העדכון הבא.</p>
      <label>יתרה עכשיו <input id="cB" inputmode="decimal" value="${c.balance ?? ''}"></label><label>מלא (המכסה החודשית, לרמזור) <input id="cF" inputmode="decimal" value="${c.full ?? ''}"></label>
      <label>עלות לשוט של 5 שניות <input id="cC" inputmode="decimal" value="${c.cost_per_clip}"></label><label>יחידה <input id="cU" value="${esc(c.unit)}"></label>
      <div class="row"><button class="btn" id="cOk">שמור</button><button class="btn sec" value="x">ביטול</button></div>`;
    d.showModal(); const n = id => { const v = $(id).value.trim(); return v === '' ? undefined : +v; };
    $('cOk').onclick = e => { e.preventDefault(); api('/api/credits', { provider: c.provider, balance: n('cB'), full: n('cF'), cost_per_clip: n('cC'), unit: $('cU').value.trim() }).then(() => { d.close(); lights(); toast('נשמר'); }).catch(er => toast(er.message)); };
  }

  /* ---------- built-in Hebrew voice (Chatterbox Multilingual) ---------- */
  async function cbBox() {
    const box = $('cb16'); if (!box) return; let st; try { st = await api('/api/voice/chatterbox', { action: 'status' }); } catch (e) { box.innerHTML = `<div class="warn">${esc(e.message)}</div>`; return; }
    const ins = st.install || {};
    box.innerHTML = `<p class="note">מודל קוד פתוח (Resemble AI, רישיון MIT) שתומך בעברית. כשהוא מותקן, הקריינות של כל הסרטונים נעשית בו. בלי כרטיס גרפי הוא איטי יותר, אבל עובד. ההתקנה כבדה (PyTorch, כמה GB) והמודל יורד פעם אחת (~2GB). בטלפון שמחובר למנוע הקריינות נעשית בקול הזה.</p>
      <div class="row"><span class="${st.installed ? 'ok16' : 'no16'}">${st.installed ? `✓ מותקן${st.device ? ' · ' + (st.device === 'cpu' ? 'מעבד (CPU)' : st.device.toUpperCase()) : ''}` : ins.state === 'running' ? '⏳ מתקין… (עשוי לקחת 10–30 דקות)' : 'לא מותקן'}</span>
        ${!st.installed && ins.state !== 'running' ? '<button class="btn" id="cbIns">⬇️ התקן</button>' : ''}
        ${st.installed ? `<button class="btn sec" id="cbTog">${st.enabled ? 'כבה (חזרה לקול החינמי ברשת)' : 'הפעל לקריינות'}</button><button class="btn sec" id="cbTry">▶️ השמע דוגמה</button>` : ''}</div>
      ${st.installed ? `<div class="row"><label>הבעה <input type="range" id="cbEx" min="0.25" max="1.5" step="0.05" value="${st.exaggeration}"></label>
        <label class="btn sec">🎤 הקול שלי (דגימה של 5–30 שניות)<input type="file" id="cbOwn" accept="audio/*,.m4a,.wav,.mp3" hidden></label>${st.own_voice ? '<span class="ok16">✓ הקול שלכם שמור</span>' : ''}</div>` : ''}
      ${ins.state === 'error' ? `<div class="warn">${esc(ins.error)}</div>` : ''}<audio id="cbAud" controls hidden></audio>`;
    if ($('cbIns')) $('cbIns').onclick = async () => { await api('/api/voice/chatterbox', { action: 'install' }); toast('ההתקנה התחילה ברקע'); const t = setInterval(async () => { const s2 = await api('/api/voice/chatterbox', { action: 'status' }); if ((s2.install || {}).state !== 'running') { clearInterval(t); cbBox(); } }, 10000); cbBox(); };
    if ($('cbTog')) $('cbTog').onclick = async () => { await api('/api/voice/chatterbox', { action: st.enabled ? 'disable' : 'enable' }); cbBox(); };
    if ($('cbEx')) $('cbEx').onchange = () => api('/api/voice/chatterbox', { action: 'settings', exaggeration: +$('cbEx').value });
    if ($('cbTry')) $('cbTry').onclick = async () => { $('cbTry').disabled = true; $('cbTry').textContent = 'מייצר… (בפעם הראשונה המודל נטען)'; try { const r = await api('/api/voice/say', { text: 'שלום! זה הקול העברי המובנה של מג׳סטיק וויו. כך תישמע הקריינות בסרטונים שלכם.', language: 'he' }); const a = $('cbAud'); a.src = 'data:audio/wav;base64,' + r.wav; a.hidden = false; a.play(); } catch (e) { toast(e.message); } $('cbTry').disabled = false; $('cbTry').textContent = '▶️ השמע דוגמה'; };
    if ($('cbOwn')) $('cbOwn').onchange = async e => { const f = e.target.files[0]; if (!f) return; if (!confirm('זה הקול שלכם? מותר להשתמש רק בקול שלכם (או של מי שנתן לכם רשות מפורשת).')) return;
      try { const up = await api('/api/upload', f, true); await api('/api/voice/chatterbox', { action: 'own_voice', upload_id: up.audio_id, consent: true }); toast('✓ הקריינות תהיה בקול שלכם'); cbBox(); } catch (er) { toast(er.message); } };
  }

  /* ---------- Sign in with OpenRouter (more brains) ---------- */
  const OR = [['anthropic/claude-sonnet-4.5', 'Claude Sonnet 4.5'], ['google/gemini-2.5-flash', 'Gemini 2.5 Flash'], ['google/gemini-2.5-pro', 'Gemini 2.5 Pro'], ['x-ai/grok-4', 'Grok 4'], ['perplexity/sonar', 'Perplexity Sonar (חיפוש ברשת)'], ['openai/gpt-4.1-mini', 'GPT-4.1 mini'], ['deepseek/deepseek-chat', 'DeepSeek']];
  async function orBox() {
    const box = $('or16'); if (!box) return; let st = {}, c = {}; try { st = await api('/api/brain/openrouter/status'); c = await api('/api/connections'); } catch (e) { }
    const act = c.llm_active || {}, m = act.provider === 'openrouter' ? act.model || '' : '', base = m.replace(/:online$/, '');
    box.innerHTML = `<p class="note">השימוש נספר בקרדיט שלכם ב-OpenRouter (לא במנוי Claude / Gemini). את המפתח רואים ומבטלים בהגדרות של OpenRouter. בכנות: ל-Claude, ל-Gemini ול-Perplexity אין "התחברות עם המנוי" לאפליקציות אחרות. אפשר גם מפתח API ישיר של כל ספק (ל-Gemini יש שכבה חינמית), או העברה ידנית.</p>
      <div class="row"><span class="${st.signed_in ? 'ok16' : 'no16'}">${st.signed_in ? '✓ מחובר' : st.state === 'waiting' ? '⏳ ממתין לאישור בדף של OpenRouter' : 'לא מחובר'}</span>
        <button class="btn" id="orGo16">${st.signed_in ? 'התחבר מחדש' : 'התחבר עם OpenRouter'}</button></div>
      ${st.signed_in ? `<div class="row"><select id="orM16">${OR.map(([v, n]) => `<option value="${v}" ${v === base ? 'selected' : ''}>${n}</option>`).join('')}</select>
        <label><input type="checkbox" id="orOn16" ${/:online$/.test(m) ? 'checked' : ''}> 🌐 המוח מחפש ברשת</label><button class="btn sec" id="orUse16">${act.provider === 'openrouter' ? 'עדכן' : 'הפוך למוח'}</button></div>` : ''}
      ${st.state === 'error' && st.error ? `<div class="warn">${esc(st.error)}</div>` : ''}`;
    $('orGo16').onclick = async () => { try { const r = await api('/api/brain/openrouter/start', {}); window.open(r.auth_url, '_blank', 'noopener'); toast('התחברו בדף של OpenRouter וחזרו לכאן');
      for (let i = 0; i < 150; i++) { await new Promise(x => setTimeout(x, 2000)); const s2 = await api('/api/brain/openrouter/status'); if (s2.state !== 'waiting') break; } orBox(); } catch (e) { toast(e.message); } };
    if ($('orUse16')) $('orUse16').onclick = async () => { await api('/api/connections/llm', { service: 'openrouter', model: $('orM16').value + ($('orOn16').checked ? ':online' : '') }); toast('המוח: ' + $('orM16').selectedOptions[0].text); orBox(); };
  }

  /* ---------- official MCP per service ---------- */
  async function mcpList() {
    const box = $('mcp16'); if (!box) return; let r; try { r = await api('/api/mcp/presets'); } catch (e) { box.innerHTML = `<div class="warn">${esc(e.message)}</div>`; return; }
    box.innerHTML = r.presets.map(p => `<div class="mc16 ${p.connected ? 'on' : ''}"><div><b>${esc(p.name)}</b> <small>${esc(p.kind)}</small>
        ${p.connected ? `<span class="ok16">✓ מחובר · ${p.tools} כלים${p.tool ? ' · ' + esc(p.tool) : ''}</span>` : p.url || p.stdio ? '<span class="no16">לא מחובר</span>' : '<span class="na16">אין MCP רשמי</span>'}</div>
      ${p.url ? `<code dir="ltr">${esc(p.url)}</code>` : ''}<small>${esc(p.reason || p.note || '')}</small>${p.source ? `<small class="src16">מקור: ${esc(p.source)}</small>` : ''}
      ${p.flow && p.flow.state === 'error' ? `<div class="warn">${esc(p.flow.error)}</div>` : ''}
      <div class="row">${p.connected ? `<button class="btn sec" data-a="disconnect" data-s="${p.id}">נתק</button>` : ''}
        ${!p.connected && p.url ? `<button class="btn" data-a="oauth" data-s="${p.id}">🔐 התחבר עם החשבון</button>` : ''}
        ${!p.connected && (p.id === 'fal' || p.auth === 'auto') ? `<button class="btn sec" data-a="key" data-s="${p.id}">🔑 עם מפתח</button>` : ''}
        ${!p.connected && p.stdio && p.own ? `<button class="btn" data-a="ownkey" data-s="${p.id}">🔑 חבר עם מפתח API</button>` : ''}
        ${!p.connected && p.stdio && !p.own ? `<button class="btn sec" data-a="stdio" data-s="${p.id}">⚙️ שרת מקומי</button>` : ''}
        ${!p.connected && p.custom && p.auth === 'none' ? `<button class="btn" data-a="plain" data-s="${p.id}">🔌 התחבר</button>` : ''}
        ${!p.connected && p.custom && p.auth === 'key' ? `<button class="btn" data-a="plain" data-s="${p.id}">🔑 התחבר עם המפתח שנשמר</button>` : ''}
        ${p.custom ? `<button class="btn sec" data-a="remove" data-s="${p.id}">🗑 הסר</button>` : ''}</div></div>`).join('') + `
      <details class="mc16 add16"><summary>➕ MCP משלכם (כל שרת MCP: כתובת או פקודה מקומית)</summary>
        <label>שם <input id="cmN" maxlength="40" placeholder="למשל: המחולל שלי"></label>
        <label>כתובת השרת <input id="cmU" dir="ltr" placeholder="https://example.com/mcp"></label>
        <div class="row"><label>תעבורה <select id="cmT"><option value="http">HTTP (Streamable)</option><option value="sse">SSE</option><option value="stdio">פקודה מקומית (stdio)</option></select></label>
          <label>התחברות <select id="cmA"><option value="oauth">חשבון (OAuth)</option><option value="key">מפתח API</option><option value="none">בלי התחברות</option></select></label>
          <label>סוג <select id="cmK"><option value="video">וידאו</option><option value="image">תמונה</option><option value="music">מוזיקה</option><option value="voice">קול</option><option value="tool">כלי אחר</option></select></label></div>
        <label id="cmKeyL" hidden>מפתח (נשמר רק במנוע, בהרשאה 600) <input id="cmKey" type="password" autocomplete="off" dir="ltr"></label>
        <label id="cmCmdL" hidden>פקודה (רק מהמחשב הזה) <input id="cmCmd" dir="ltr" placeholder="npx -y @org/server-mcp"></label>
        <div class="row"><button class="btn" id="cmAdd">הוסף</button></div></details>`;
    const sync = () => { $('cmKeyL').hidden = $('cmA').value !== 'key'; const st = $('cmT').value === 'stdio'; $('cmCmdL').hidden = !st; $('cmU').parentElement.hidden = st; };
    $('cmA').onchange = $('cmT').onchange = sync;
    $('cmAdd').onclick = async () => {
      const t = $('cmT').value, au = $('cmA').value, cmd = $('cmCmd').value.trim().split(/\s+/).filter(Boolean);
      try { const r = await api('/api/mcp/custom', { action: 'add', name: $('cmN').value, url: t === 'stdio' ? '' : $('cmU').value.trim(), transport: t, auth: t === 'stdio' ? 'local' : $('cmA').value, kind: $('cmK').value,
          key: $('cmA').value === 'key' ? $('cmKey').value.trim() : undefined, command: cmd[0], args: cmd.slice(1) });
        $('cmKey').value = ''; toast('נוסף. עכשיו התחברו אליו'); await mcpList(); if (au === 'oauth' && t !== 'stdio') mcpAct('oauth', r.service);
      } catch (e) { toast(e.message); } };
    box.querySelectorAll('button[data-a]').forEach(b => b.onclick = () => mcpAct(b.dataset.a, b.dataset.s));
  }
  async function mcpAct(a, svc) {
    try {
      if (a === 'disconnect') { await api('/api/mcp/disconnect', { service: svc }); return mcpList(); }
      if (a === 'remove') { if (!confirm('להסיר את השרת?')) return; await api('/api/mcp/custom', { action: 'remove', service: svc }); return mcpList(); }
      const body = { service: svc };
      if (a === 'key') { const k = prompt('הדביקו את מפתח ה-API של השירות (נשמר רק במנוע, בהרשאה 600):'); if (!k) return; body.key = k.trim(); }
      if (a === 'stdio') body.mode = 'stdio';
      if (a === 'ownkey') { const k = prompt('הדביקו את מפתח ה-API של השירות (נשמר רק במנוע, בהרשאה 600; ריק = להשתמש במפתח שכבר שמור):'); if (k === null) return; if (k.trim()) body.key = k.trim(); body.mode = 'stdio'; }
      if (a === 'plain') body.mode = 'plain';
      toast('מתחבר…'); const r = await api('/api/mcp/connect', body);
      if (r.state === 'waiting_signin') { window.open(r.auth_url, '_blank', 'noopener'); toast('נפתח דף ההתחברות של השירות — התחברו שם וחזרו לכאן'); }
      if (r.state === 'error') toast('❌ ' + r.error);
      for (let i = 0; i < 90 && r.state !== 'error'; i++) { await new Promise(x => setTimeout(x, 2000)); const l = await api('/api/mcp/presets'); const p = l.presets.find(x => x.id === svc);
        if (p.connected || (p.flow && p.flow.state === 'error')) break; }
      mcpList();
    } catch (e) { toast(e.message); }
  }
  function connBlocks() {
    const page = document.querySelector('#view-connections .page'); if (!page || $('credits16')) return;
    page.insertAdjacentHTML('afterbegin', `<section class="block"><h3>💳 קרדיטים בשירותים <small>ירוק = יש מספיק · צהוב = מתמעט · אדום = נגמר · אפור = לא ידוע</small></h3><div id="credits16" class="crs16"></div>
        <p class="note">יתרה "חי" נקראת מהספק כשיש לו ממשק יתרה. אחרת מזינים ידנית מלוח הבקרה, והסוכן מוריד הערכה אחרי כל שוט. אין מספרים מומצאים. במצב אוטונומי הסוכן מדלג על שירות אדום ומחלק את העבודה לפי מה שנשאר.</p></section>
      <section class="block"><h3>🎙️ קול עברי מובנה — Chatterbox <small>ריאליסטי, רץ במחשב הזה, בלי אינטרנט אחרי ההורדה הראשונה</small></h3><div id="cb16"></div></section>
      <section class="block"><h3>⬇️ הורדה מקישורים <small>YouTube, TikTok, Instagram, Facebook, X ועוד כ-1800 אתרים</small></h3>
        <p class="note">מדביקים קישור בצ'אט. אתר שמציג רק למחוברים: מתחברים אליו בעצמכם בדפדפן של האפליקציה (לשונית "דפדפן"), והאפליקציה תשאל אם להשתמש בהתחברות הזו להורדה. אתרים משתנים כל הזמן, אז כשמשהו מפסיק לעבוד, לוחצים על "עדכן".</p>
        <div class="row"><button class="btn sec" id="ytdlUp16">🔄 עדכן רכיב הורדה</button></div></section>
      <section class="block"><h3>🧠 Claude · Gemini · Grok · Perplexity — התחברות אחת <small>דרך OpenRouter: נכנסים בדף שלהם (אפשר עם Google), והמנוע מקבל מפתח אישי שלכם</small></h3><div id="or16"></div></section>
      <section class="block"><h3>🔌 MCP רשמי לכל שירות <small>מתחברים עם החשבון שלכם בדף של השירות. אין סיסמה ואין מפתח שמועתק לכאן</small></h3><div id="mcp16" class="mcs16"></div></section>`);
    lights(); mcpList(); orBox(); cbBox();
    const up = $('ytdlUp16'); if (up) up.onclick = async () => { up.disabled = true; up.textContent = 'מעדכן…'; try { const r = await api('/api/web-video/update', {}); toast('✓ רכיב ההורדה עודכן ' + (r.version || '')); } catch (e) { toast(e.message); } up.disabled = false; up.textContent = '🔄 עדכן רכיב הורדה'; };
  }

  /* ---------- job controls ---------- */
  M.controls = (id, bubble, s) => {
    if (!s.control || ['done', 'error', 'stopped'].includes(s.state)) return;
    let c = bubble.querySelector('.jobctl');
    if (!c) { bubble.querySelector('.progress:last-of-type').insertAdjacentHTML('beforebegin', '<div class="jobctl"></div>'); c = bubble.querySelector('.jobctl'); c.onclick = e => { const a = e.target.dataset.a; if (a) api(`/api/jobs/${id}/control`, { action: a }).catch(er => toast(er.message)); }; }
    const b = s.budget || {};
    c.innerHTML = (s.control === 'paused' ? '<button data-a="resume" class="btn">▶️ המשך</button><span>⏸ מושהה — שום דבר לא נשלח לשירותים</span>' : '<button data-a="pause" class="btn sec">⏸ השהה</button>')
      + '<button data-a="stop" class="btn sec">⏹ עצור</button>' + (b.cap ? `<span>💳 ${b.used}/${b.cap} קרדיטים</span>` : b.used ? `<span>💳 ${b.used} קרדיטים (הערכה)</span>` : '');
  };

  /* ---------- split view of parallel browser agents ---------- */
  M.tabs = st => {
    const tabs = st.tabs || []; let b = $('lvSplit');
    if (!b) { $('lvFull').insertAdjacentHTML('beforebegin', '<button class="lvchip" id="lvSplit" hidden title="כל הסוכנים במסך מפוצל">🔲 פיצול</button>'); b = $('lvSplit'); b.onclick = () => setGrid(!LV.grid); }
    b.hidden = tabs.length < 2; b.textContent = LV.grid ? `🔳 לשונית אחת` : `🔲 פיצול (${tabs.length} סוכנים)`;
    if (tabs.length < 2 && LV.grid) setGrid(false);
  };
  function setGrid(on) { LV.grid = on; $('lvImg').src = `/api/live/stream?q=60${on ? '&grid=1' : ''}&_=${Date.now()}`; M.tabs(LV.st); }
  M.gridClick = e => {
    const img = $('lvImg'), r = img.getBoundingClientRect(), n = (LV.st.tabs || []).length, cols = n <= 4 ? 2 : 3, rows = Math.ceil(n / cols);
    const k = img.naturalWidth / img.naturalHeight, w = Math.min(r.width, r.height * k), h = w / k, x = e.clientX - r.left - (r.width - w) / 2, y = e.clientY - r.top - (r.height - h) / 2;
    if (x < 0 || y < 0 || x > w || y > h) return; const i = Math.floor(y / (h / rows)) * cols + Math.floor(x / (w / cols));
    if (i < n) api('/api/live/focus', { i }).then(s => { LV.st = s; setGrid(false); toast(`לשונית ${i + 1}: ${s.agent_service || ''}`); }).catch(er => toast(er.message));
  };

  document.addEventListener('DOMContentLoaded', () => setTimeout(() => { bar(); connBlocks(); setInterval(() => !document.hidden && lights(), 30000); }, 0));
})();

// Warnings and errors fade away by themselves (longer when they hold a link or a button); ✕ closes them at once.
new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => {
  const ws = n.nodeType === 1 ? (n.matches('.warn') ? [n] : [...n.querySelectorAll('.warn')]) : [];
  ws.forEach(w => { if (w._t || !w.closest('.bubble,.msg,#feed')) return; const x = document.createElement('button'); x.type = 'button'; x.className = 'wx'; x.textContent = '✕'; x.setAttribute('aria-label', 'סגור'); x.onclick = () => w.remove(); w.prepend(x);
    w._t = setTimeout(() => { w.style.transition = 'opacity .4s'; w.style.opacity = '0'; setTimeout(() => w.remove(), 450); }, w.querySelector('a,button:not(.wx)') ? 30000 : 9000); });
}))).observe(document.body, { childList: true, subtree: true });

/* ===== v17: the agent's internet tools in the chat — "חפש …", links to YouTube / TikTok / Instagram / Facebook / files ===== */
window.MV17 = (() => {
  const AUDIO_WORDS = /(סאונד|צליל|שיר|מוזיקה|אודיו|פסקול|רק את הקול|רק קול|audio|sound|song|music|mp3)/i;
  const wait = ms => new Promise(r => setTimeout(r, ms));
  function attach(kind, id, name) {
    if (kind === 'audio') { S.musicId = id; S.musicName = name; } else S.images.push({ id, name });
    renderAtt();
  }
  async function job(id) { for (;;) { await wait(1500); const st = await api('/api/jobs/' + id); if (st.state === 'done') return st; if (st.state === 'error') throw new Error(st.error || 'ההורדה נכשלה'); } }
  const FILE_RX = /\.(mp4|mov|webm|m4v|mkv|mp3|wav|m4a|aac|ogg|opus|flac|png|jpe?g|webp|gif|heic)(\?|$)/i;
  async function link(url, text) {
    const host = new URL(url).hostname, audio = AUDIO_WORDS.test(text);
    if (FILE_RX.test(new URL(url).pathname)) {
      toast('⬇️ מוריד את הקובץ…');
      const r = await api('/api/web-media/fetch', { url }); attach(r.kind, r.upload_id, (r.kind === 'audio' ? '🎵 ' : r.kind === 'video' ? '🎞️ ' : '🖼️ ') + host); return r.kind;
    }
    if (!confirm(`להוריד ${audio ? 'את הסאונד' : 'את הסרטון'} מ-${host} ולשלב בסרטון?\n\nרק כשיש לכם זכות להשתמש בתוכן (שלכם, ברישיון, או שהיוצר התיר).`)) return null;
    const run = async use_session => { toast(`⬇️ מוריד מ-${host}…`); return job((await api('/api/web-video/download', { url, authorized: true, audio, use_session })).id); };
    let st;
    try { st = await run(false); }
    catch (e) {
      if (!/מחוברים|התחברו|חסם/.test(e.message) || !confirm(`${e.message}\n\nלהשתמש בהתחברות שלכם לאתר ${host} מהדפדפן של האפליקציה? (התחברו שם קודם בעצמכם. רק העוגיות של האתר הזה נמסרות להורדה הזו, ונמחקות אחריה)`)) throw e;
      st = await run(true);
    }
    const kind = st.asset_kind || (audio ? 'audio' : 'video');
    attach(kind, st.upload_id, (kind === 'audio' ? '🎵 ' : '🎞️ ') + host); return kind;
  }
  async function search(q, bubble) {
    const r = await api('/api/research', { query: q, images: true });
    bubble.innerHTML = `<div class="who">🔎 חיפוש · ${esc(r.engine || '')}</div>` + (r.results || []).map(x => `<p><b><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a></b><br><small>${esc(x.snippet || '')}</small></p>`).join('')
      + ((r.images || []).length ? `<div class="refs17">${r.images.map((x, i) => `<figure><img src="${esc(x.url)}" alt="" loading="lazy" referrerpolicy="no-referrer"><figcaption>${esc(x.license)} · ${esc((x.author || '').slice(0, 30))}<button type="button" class="btn sec" data-i="${i}">📎 צרף</button></figcaption></figure>`).join('')}</div>` : '')
      + '<p class="sub">אפשר לצרף תמונות ייחוס לסרטון, או לכתוב "תעשה סרטון על זה" — הסוכן ישתמש במידע עם המקורות.</p>';
    bubble.querySelectorAll('[data-i]').forEach(b => b.onclick = async () => { b.disabled = true; try { const x = r.images[+b.dataset.i]; const f = await api('/api/web-media/fetch', { url: x.url, kind: 'image' }); attach('image', f.upload_id, '🖼️ ' + (x.title || 'תמונה').slice(0, 20)); b.textContent = '✓ צורף'; } catch (e) { b.disabled = false; toast(e.message); } });
  }
  async function pre(text) {
    const m = text.match(/^(?:חפש|תחפש|חיפוש|search)\s*[:：]?\s+(.+)/i);
    if (m) { addMsg('me', esc(text)); const b = addMsg('ai', '<p>🔎 מחפש ברשת…</p>'); try { await search(m[1], b); } catch (e) { b.innerHTML = `<div class="warn block">${esc(e.message)}</div>`; } return true; }
    const urls = text.match(/https:\/\/[^\s<>"']+/g) || [];
    for (const u of urls.slice(0, 5)) { try { await link(u, text); } catch (e) { toast(e.message); } }
    return false;
  }
  return { pre, link, search };
})();
