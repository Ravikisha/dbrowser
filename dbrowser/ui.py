"""HTML pages served by the backend: task console (/) and cost + calibration dashboard (/dashboard).
Both read ?token=... from their own URL and send it as x-db-token."""

UI_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>dbrowser</title>
<style>
 body{font:14px/1.45 system-ui,sans-serif;margin:0;background:#f6f6f4;color:#191919}
 main{max-width:980px;margin:24px auto;padding:0 16px}
 h1{font-size:18px;margin:0 0 12px} a{color:#1757ac}
 form{display:grid;grid-template-columns:1fr 1fr;gap:8px;background:#fff;padding:12px;border:1px solid #ddd;border-radius:8px}
 textarea,input{font:inherit;padding:8px;border:1px solid #ccc;border-radius:6px;width:100%;box-sizing:border-box}
 textarea{grid-column:1/3;height:64px}
 .row{grid-column:1/3;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
 button{font:inherit;padding:7px 14px;border:0;border-radius:6px;background:#191919;color:#fff;cursor:pointer}
 button.ghost{background:#fff;color:#191919;border:1px solid #ccc} button.ok{background:#15803d} button.no{background:#b91c1c}
 .muted{color:#666;font-size:12px}
 .job{background:#fff;border:1px solid #ddd;border-radius:8px;margin-top:12px;padding:12px}
 .head{display:flex;justify-content:space-between;gap:12px;align-items:baseline}
 .st{font-weight:600}.st.running{color:#b45309}.st.awaiting_approval{color:#6a4ce2}.st.success,.st.finished{color:#15803d}
 .st.error,.st.max_steps,.st.needs_user,.st.rejected,.st.blocked,.st.cancelled{color:#b91c1c}
 .appr{margin:8px 0;padding:10px;border:2px solid #6a4ce2;border-radius:8px;background:#f5f3ff}
 table{width:100%;border-collapse:collapse;margin-top:8px;font-size:13px}
 td,th{text-align:left;padding:4px 6px;border-top:1px solid #eee;vertical-align:top} th{font-weight:600;color:#555}
 .src{display:inline-block;padding:0 6px;border-radius:4px;font-size:12px}
 .src.decision{background:#dcfce7}.src.llm{background:#fee2e2}.src.cache,.src.replay{background:#dbeafe}.src.user{background:#ede9fe}
 .usage{display:flex;gap:14px;flex-wrap:wrap;margin-top:6px;font-variant-numeric:tabular-nums}
 .wf{display:flex;gap:8px;align-items:center;padding:4px 0;border-top:1px solid #eee}
</style></head><body><main>
<h1>dbrowser <span class="muted" id="info"></span> · <a id="dash" href="/dashboard">dashboard</a></h1>
<form id="f">
 <textarea id="goal" placeholder="What should the browser do? e.g. Search for 'usb c hub' and add the cheapest one to cart"></textarea>
 <input id="url" placeholder="Start URL (optional)">
 <input id="extract" placeholder="Then extract (optional): e.g. product names and prices">
 <div class="row"><button>Run</button><span class="muted">Typed values are pulled from the prompt automatically.</span></div>
</form>
<div class="job"><b>Saved workflows</b><div id="wfs" class="muted">none yet - run a task, then "Save as workflow"</div></div>
<div id="jobs"></div>
</main><script>
const $ = s => document.querySelector(s);
const TOKEN = new URLSearchParams(location.search).get('token') || '';
const H = Object.assign({'content-type':'application/json'}, TOKEN ? {'x-db-token': TOKEN} : {});
if (TOKEN) $('#dash').href = '/dashboard?token=' + encodeURIComponent(TOKEN);
const api = (p, o={}) => fetch(p, Object.assign({headers: H}, o)).then(r => r.json());
const esc = s => String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
api('/health').then(h=>{$('#info').textContent=`${h.extension?'your Chrome connected':'built-in browser'} · decision ${h.decision_model} · fallback ${h.llm_model}`});
$('#f').onsubmit = async e => {
  e.preventDefault();
  const r = await api('/tasks',{method:'POST', body:JSON.stringify({goal:$('#goal').value, start_url:$('#url').value||null,
    extract:$('#extract').value||null})});
  watch(r.id);
};
async function loadWfs(){
  const ws = await api('/workflows'); if (!Array.isArray(ws) || !ws.length) return;
  $('#wfs').innerHTML = ws.map(w=>`<div class="wf"><button class="ghost" data-run="${w.id}">Run</button>
    <span><b>${esc(w.name)}</b> · ${w.steps} steps · ${w.runs} runs <span class="muted">${esc(JSON.stringify(w.slots))}</span></span></div>`).join('');
  document.querySelectorAll('[data-run]').forEach(b=>b.onclick=async()=>{const r=await api(`/workflows/${b.dataset.run}/run`,{method:'POST',body:'{}'}); watch(r.id);});
}
loadWfs();
function act(a){ if(!a) return ''; let s=a.kind; if(a.ref!=null) s+=` [${a.ref}]`; if(a.text) s+=` "${a.text}"`; if(a.option) s+=` "${a.option}"`;
  if(a.url) s+=` ${a.url}`; if(a.kind==='scroll') s+=` ${a.direction}`; if(a.answer) s+=`: ${a.answer}`; return s;}
function dataTable(d){ if(!d||!d.columns) return d&&d.error?`<p class="muted">extract error: ${esc(d.error)}</p>`:'';
  return `<table><tr>${d.columns.map(c=>`<th>${esc(c)}</th>`).join('')}</tr>${d.rows.slice(0,50).map(r=>`<tr>${d.columns.map(c=>`<td>${esc(r[c])}</td>`).join('')}</tr>`).join('')}</table>`;}
function watch(id){
  const box = document.createElement('div'); box.className='job'; $('#jobs').prepend(box);
  const tick = async () => {
    const j = await api('/tasks/'+id); const u = j.usage||{}; const r = j.result||{};
    const steps = r.steps||j.steps||[];
    const ap = j.approval;
    box.innerHTML = `<div class="head"><div>${esc(j.goal)}</div><div class="st ${j.status}">${j.status}</div></div>
      ${ap?`<div class="appr"><b>${esc(ap.title)}</b><div>${esc(ap.detail)}</div><div class="muted">${esc(ap.url)}</div>
        <div style="margin-top:6px">${ap.options.map(o=>`<button class="${o==='reject'?'no':'ok'}" data-dec="${o}">${o[0].toUpperCase()+o.slice(1)}</button>`).join(' ')}</div></div>`:''}
      <div class="usage muted"><span>steps ${steps.length}</span><span>decision calls ${u.decision_calls??0}</span>
      <span>LLM calls ${u.llm_calls??0}</span><span>in ${u.input_tokens??0} tok</span><span>out ${u.output_tokens??0} tok</span>
      <span>cost $${(u.cost_usd??0).toFixed(5)}</span>${r.slots&&Object.keys(r.slots).length?`<span>values ${esc(JSON.stringify(r.slots))}</span>`:''}</div>
      ${r.answer?`<p><b>Answer:</b> ${esc(r.answer)}</p>`:''}
      ${dataTable(r.data)}
      ${r.data&&r.data.columns?`<a href="/tasks/${id}/data.csv${TOKEN?'?token='+encodeURIComponent(TOKEN):''}">download CSV</a>`:''}
      <table><tr><th>#</th><th>action</th><th>by</th><th>why / error</th><th>page</th><th>ms</th><th title="Was this decision right? (calibration labels for the paper)">right?</th></tr>
      ${steps.map(s=>`<tr><td>${s.step}</td><td>${esc(act(s.action))}</td>
        <td><span class="src ${s.action.source}">${s.action.source}${s.action.confidence!=null?' '+Math.round(s.action.confidence*100)+'%':''}</span></td>
        <td>${esc(s.error||s.approval||s.escalated||'')}</td><td class="muted">${esc((s.url||'').slice(0,60))}</td>
        <td>${Math.round(s.ms)}</td>
        <td>${s.action.source==='decision'?`<button class="ghost" data-lab="${s.step}:1" title="Right">✓</button> <button class="ghost" data-lab="${s.step}:0" title="Wrong">✗</button>`:''}</td></tr>`).join('')}</table>
      ${['finished','success'].includes(j.status)&&j.kind==='task'?'<button class="ghost" data-save>Save as workflow</button>':''}
      ${['running','awaiting_approval'].includes(j.status)?'<button class="ghost" data-stop>Stop</button>':''}`;
    box.querySelectorAll('[data-dec]').forEach(b=>b.onclick=()=>api(`/tasks/${id}/approval`,{method:'POST',body:JSON.stringify({decision:b.dataset.dec})}));
    box.querySelectorAll('[data-lab]').forEach(b=>b.onclick=async()=>{const [st,ok]=b.dataset.lab.split(':');
      await api('/stats/label',{method:'POST',body:JSON.stringify({task_id:id,step:+st,ok:ok==='1'})}); b.parentElement.textContent=ok==='1'?'✓ labelled':'✗ labelled';});
    const st = box.querySelector('[data-stop]'); if (st) st.onclick=()=>api(`/tasks/${id}/cancel`,{method:'POST'});
    const sv = box.querySelector('[data-save]'); if (sv) sv.onclick=async()=>{const n=prompt('Workflow name', j.goal.slice(0,40)); if(!n) return;
      await api(`/tasks/${id}/save_workflow`,{method:'POST',body:JSON.stringify({name:n})}); loadWfs(); sv.textContent='Saved'; sv.disabled=true;};
    if (['running','awaiting_approval'].includes(j.status)) setTimeout(tick, 800);
  };
  tick();
}
</script></body></html>"""


DASHBOARD_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>dbrowser dashboard</title>
<style>
 :root{--surface:#ffffff;--page:#f6f6f4;--text:#191919;--text2:#666666;--grid:#e6e6e6;--series:#257de0;--ref:#9c9c9c;--line:#dddddd}
 @media (prefers-color-scheme: dark){:root{--surface:#191919;--page:#111111;--text:#efefef;--text2:#9c9c9c;--grid:#2c2c2c;--series:#338ced;--ref:#6b6b6b;--line:#333333}}
 body{font:14px/1.45 system-ui,sans-serif;margin:0;background:var(--page);color:var(--text)}
 main{max-width:1040px;margin:24px auto;padding:0 16px;display:grid;gap:16px}
 h1{font-size:18px;margin:0} h2{font-size:14px;margin:0 0 8px} a{color:var(--series)}
 .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}
 .tile,.card{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:12px 14px}
 .tile .k{color:var(--text2);font-size:12px} .tile .v{font-size:26px;font-weight:600;font-variant-numeric:tabular-nums}
 .tile .s{color:var(--text2);font-size:12px}
 table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
 th,td{text-align:right;padding:5px 8px;border-top:1px solid var(--grid)} th:first-child,td:first-child{text-align:left}
 th{color:var(--text2);font-weight:600}
 .muted{color:var(--text2);font-size:12px}
 .two{display:grid;grid-template-columns:minmax(320px,440px) 1fr;gap:16px;align-items:start}
 svg text{fill:var(--text2);font:11px system-ui,sans-serif}
 .hit:hover + .dot, .dot:hover{r:7}
 #tip{position:fixed;pointer-events:none;background:var(--text);color:var(--surface);padding:4px 8px;border-radius:4px;font-size:12px;display:none}
</style></head><body><main>
<h1>dbrowser dashboard <span class="muted">· <a id="home" href="/">console</a> · <a id="csv" href="/stats/calibration.csv">calibration CSV</a></span></h1>
<div class="tiles" id="tiles"></div>
<div class="card"><h2>Per client</h2><div id="clients" class="muted">no tasks yet</div></div>
<div class="two">
  <div class="card"><h2>Decision 1 calibration</h2>
    <div class="muted" id="ece"></div>
    <svg id="rel" viewBox="0 0 400 320" width="100%" role="img" aria-label="Reliability diagram: target confidence vs observed accuracy"></svg>
    <div class="muted">x: confidence of the chosen element · y: share of those steps that worked · dashed: perfect calibration</div>
  </div>
  <div class="card"><h2>Calibration table</h2><div id="bins" class="muted">no decision steps yet</div>
    <p class="muted" id="label"></p></div>
</div>
<div id="tip"></div>
</main><script>
const $ = s => document.querySelector(s);
const TOKEN = new URLSearchParams(location.search).get('token') || '';
const q = TOKEN ? '?token=' + encodeURIComponent(TOKEN) : '';
$('#home').href = '/' + q; $('#csv').href = '/stats/calibration.csv' + q;
const api = p => fetch(p + q).then(r => r.json());
const esc = s => String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const pct = x => (x*100).toFixed(1) + '%';
const usd = x => '$' + Number(x||0).toFixed(4);
function tile(k, v, s){ return `<div class="tile"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s||''}</div></div>`; }
(async () => {
  const st = await api('/stats'); const t = st.total || {};
  const steps = (st.clients||[]).reduce((a,c)=>a+c.steps,0);
  const cheap = (st.clients||[]).reduce((a,c)=>a+c.cheap_step_share*c.steps,0);
  $('#tiles').innerHTML = tile('Tasks', t.tasks||0, `${t.succeeded||0} finished`)
    + tile('Success rate', t.tasks ? pct(t.succeeded/t.tasks) : '–', 'finished or verified')
    + tile('Total cost', usd(t.cost_usd), t.tasks ? usd(t.cost_usd/t.tasks) + ' per task' : '')
    + tile('Cheap steps', steps ? pct(cheap/steps) : '–', 'decided by Decision 1, cache or replay')
    + tile('Tokens', ((t.input_tokens||0)+(t.output_tokens||0)).toLocaleString(), `${(t.output_tokens||0).toLocaleString()} generated`);
  if ((st.clients||[]).length) $('#clients').innerHTML = `<table><tr><th>client</th><th>tasks</th><th>success</th><th>steps</th>
    <th>cheap steps</th><th>decision calls</th><th>LLM calls</th><th>input tok</th><th>output tok</th><th>cost</th><th>per task</th></tr>
    ${st.clients.map(c=>`<tr><td>${esc(c.client)}</td><td>${c.tasks}</td><td>${pct(c.success_rate)}</td><td>${c.steps}</td>
    <td>${pct(c.cheap_step_share)}</td><td>${c.decision_calls}</td><td>${c.llm_calls}</td><td>${c.input_tokens.toLocaleString()}</td>
    <td>${c.output_tokens.toLocaleString()}</td><td>${usd(c.cost_usd)}</td><td>${usd(c.cost_per_task)}</td></tr>`).join('')}</table>`;
  const cal = await api('/stats/calibration');
  $('#label').textContent = 'Label: ' + cal.label;
  $('#ece').textContent = `${cal.acted} decision-made steps · expected calibration error ${cal.ece==null?'–':cal.ece}`;
  if (cal.bins.length) $('#bins').innerHTML = `<table><tr><th>confidence</th><th>steps</th><th>mean conf</th><th>accuracy</th></tr>
    ${cal.bins.map(b=>`<tr><td>${b.bin}</td><td>${b.n}</td><td>${b.mean_conf.toFixed(3)}</td><td>${pct(b.accuracy)}</td></tr>`).join('')}</table>`;
  drawRel(cal.bins);
})();
function drawRel(bins){
  const W=400,H=320,L=44,R=12,T=12,B=36, x=v=>L+v*(W-L-R), y=v=>H-B-v*(H-T-B);
  let s = '';
  for (const v of [0,.25,.5,.75,1]) {
    s += `<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--grid)" stroke-width="1"/>`;
    s += `<text x="${L-6}" y="${y(v)+4}" text-anchor="end">${v*100}%</text>`;
    s += `<text x="${x(v)}" y="${H-B+16}" text-anchor="middle">${v.toFixed(2)}</text>`;
  }
  s += `<line x1="${x(0)}" y1="${y(0)}" x2="${x(1)}" y2="${y(1)}" stroke="var(--ref)" stroke-width="1.5" stroke-dasharray="4 4"/>`;
  if (bins.length > 1) s += `<polyline fill="none" stroke="var(--series)" stroke-width="2" points="${bins.map(b=>`${x(b.mean_conf)},${y(b.accuracy)}`).join(' ')}"/>`;
  for (const b of bins) {
    const tip = `confidence ${b.bin}: ${b.n} steps, mean ${b.mean_conf.toFixed(3)}, worked ${pct(b.accuracy)}`;
    s += `<circle class="hit" cx="${x(b.mean_conf)}" cy="${y(b.accuracy)}" r="14" fill="transparent" data-tip="${tip}"/>`;
    s += `<circle class="dot" cx="${x(b.mean_conf)}" cy="${y(b.accuracy)}" r="${Math.min(4+Math.sqrt(b.n),9)}" fill="var(--series)" stroke="var(--surface)" stroke-width="2" pointer-events="none"/>`;
  }
  s += `<text x="${(L+W-R)/2}" y="${H-4}" text-anchor="middle">Decision 1 confidence</text>`;
  s += `<text transform="translate(11 ${(T+H-B)/2}) rotate(-90)" text-anchor="middle">steps that worked</text>`;
  if (!bins.length) s += `<text x="${(L+W-R)/2}" y="${(T+H-B)/2}" text-anchor="middle">no decision steps yet</text>`;
  const svg = $('#rel'); svg.innerHTML = s;
  const tipEl = $('#tip');
  svg.querySelectorAll('.hit').forEach(c => {
    c.addEventListener('mousemove', e => { tipEl.textContent = c.dataset.tip; tipEl.style.display='block';
      tipEl.style.left = (e.clientX + 12) + 'px'; tipEl.style.top = (e.clientY + 12) + 'px'; });
    c.addEventListener('mouseleave', () => { tipEl.style.display='none'; });
  });
}
</script></body></html>"""
