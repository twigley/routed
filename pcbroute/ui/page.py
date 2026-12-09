PAGE = """<!doctype html><meta charset=utf-8><title>pcbroute</title>
<style>body{font:15px system-ui;max-width:820px;margin:2em auto;padding:0 1em}
input[type=text]{width:100%;padding:.4em}pre{background:#111;color:#ddd;padding:.7em;max-height:340px;overflow:auto;white-space:pre-wrap}
.ok{color:#080}.warn{color:#b60}.fail{color:#c00}button{padding:.5em 1.2em;font-size:1em}#ls a{display:block;cursor:pointer;color:#06c}</style>
<h1>pcbroute</h1>
<h3>1. Check this computer</h3><div id=doc>checking...</div>
<h3>2. Choose your board or schematic</h3>
<input type=text id=board placeholder="C:\\Users\\you\\Documents\\project\\board.kicad_pcb  (or a .kicad_sch)">
<p>Or browse: <input type=text id=dir style="width:60%" placeholder="folder (Windows or Linux path)"> <button onclick="ls($('dir').value)">Open</button></p>
<div id=ls></div>
<h3>3. Route</h3>
<label>Router <select id=router><option value=gpu>gpu (default, no engine needed)</option><option value=portfolio>portfolio (older; needs the KiCad 9 engine)</option></select></label>
<label>Time limit <input id=budget value=10m size=5></label>
<label><input type=checkbox id=agent> use Claude helper (costs a few cents)</label>
<p><button id=go onclick=run()>Route</button> <span id=msg></span></p>
<h3>Progress</h3><pre id=log>(nothing yet)</pre><pre id=sum></pre><div id=res></div>
<script>
const $=i=>document.getElementById(i);const T="__TOKEN__";
const esc=s=>s.replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
fetch('/doctor').then(r=>r.json()).then(rows=>{$('doc').innerHTML=rows.map(r=>`<div class=${r.level}><b>${r.level.toUpperCase()}</b> ${esc(r.name)}: ${esc(r.what)}${r.fix?'<br>&nbsp;&nbsp;-> '+esc(r.fix):''}</div>`).join('')});
function ls(d){fetch('/ls?dir='+encodeURIComponent(d)).then(r=>r.json()).then(j=>{
 if(j.error){$('ls').textContent=j.error;return}
 $('dir').value=j.dir;$('ls').innerHTML='';
 const mk=(t,f)=>{const a=document.createElement('a');a.textContent=t;a.onclick=f;$('ls').appendChild(a)};
 mk('.. (up)',()=>ls(j.parent));
 j.items.forEach(i=>mk((i.dir?'[folder] ':'')+i.name,()=>i.dir?ls(j.dir+'/'+i.name):($('board').value=j.dir+'/'+i.name)))})}
function run(){$('msg').textContent='';fetch('/run',{method:'POST',headers:{'X-Token':T},body:JSON.stringify({board:$('board').value,router:$('router').value,budget:$('budget').value,agent:$('agent').checked})})
 .then(r=>r.json()).then(j=>{if(j.error)$('msg').textContent=j.error;else poll()})}
function poll(){fetch('/status').then(r=>r.json()).then(s=>{
 $('log').textContent=s.log.join('\\n')||'(nothing yet)';$('log').scrollTop=1e9;
 $('go').disabled=s.running;$('msg').textContent=s.running?'running, '+s.elapsed+' s':'';
 if(s.running)setTimeout(poll,1500);else{$('sum').textContent=s.summary;
  $('res').innerHTML=s.results.map(f=>`<a href="/download?file=${encodeURIComponent(f)}">download ${esc(f.split('/').pop())}</a>`).join('<br>')}})}
poll();
</script>"""
