# One self-contained page: no external resources. "__TOKEN__" is replaced per run by __main__.py.
# Convention: innerHTML is used only on lines marked "// safe:" (static strings); server text goes through textContent.
PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>pcbroute</title>
<style>
:root{--bg:#f4f5f2;--card:#fff;--ink:#1c2420;--mute:#5d6b63;--line:#dde2dc;--acc:#0f7a55;--acc-ink:#fff;--acc-soft:#e1f2ea;
--good:#0b6b4a;--good-bg:#e3f3ec;--warn:#855600;--warn-bg:#fbf0d9;--bad:#b3261e;--bad-bg:#fbe5e3;--code:#14201a;--code-ink:#d7e6dd;
--r:12px;--mono:ui-monospace,"Cascadia Mono",Consolas,Menlo,monospace}
@media(prefers-color-scheme:dark){:root{--bg:#101512;--card:#18201b;--ink:#e6ede8;--mute:#9aaba0;--line:#2b372f;--acc:#3fc790;--acc-ink:#07261a;--acc-soft:#173326;
--good:#4fd39a;--good-bg:#12301f;--warn:#e8b64a;--warn-bg:#2f2610;--bad:#ff8a80;--bad-bg:#3a1a18;--code:#0a0f0c;--code-ink:#c9dacf}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,"Segoe UI",sans-serif}
main{max-width:860px;margin:0 auto;padding:0 20px 60px}
header{display:flex;align-items:center;gap:12px;padding:22px 0 14px;flex-wrap:wrap}
h1{font-size:22px;margin:0;letter-spacing:-.01em}
.tag{color:var(--mute);flex:1;min-width:160px}
h2{font-size:17px;margin:0 0 4px}
.sub{color:var(--mute);margin:0 0 14px}.sub:empty{display:none}
svg{width:1.15em;height:1.15em;flex:none;vertical-align:-.2em}
.chip{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line);border-radius:99px;padding:4px 12px;background:var(--card);font-weight:600;font-size:13px;cursor:pointer;color:var(--ink)}
.chip.ok{color:var(--good)}.chip.warn{color:var(--warn)}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:20px;margin:0 0 16px}
.num{display:inline-grid;place-items:center;width:24px;height:24px;border-radius:50%;background:var(--acc);color:var(--acc-ink);font-size:13px;font-weight:700;margin-right:8px}
button,input,select{font:inherit;color:inherit}
button{cursor:pointer}
:focus-visible{outline:3px solid var(--acc);outline-offset:2px}
.btn{border:1px solid var(--line);background:var(--card);border-radius:8px;padding:8px 14px;display:inline-flex;gap:8px;align-items:center}
.btn:hover{border-color:var(--acc)}
.btn.pri{background:var(--acc);color:var(--acc-ink);border-color:var(--acc);font-weight:700}
.btn.big{font-size:18px;padding:14px 28px;border-radius:10px;width:100%;justify-content:center}
.btn:disabled{opacity:.5;cursor:not-allowed}
.btn.sm{padding:3px 9px;font-size:13px}
input[type=text]{width:100%;border:1px solid var(--line);background:var(--bg);border-radius:8px;padding:9px 12px;font-family:var(--mono);font-size:14px}
.row{display:flex;gap:8px;align-items:stretch}.row>input{flex:1}
.crumbs{display:flex;flex-wrap:wrap;gap:2px;margin:12px 0 6px;font-size:13px;color:var(--mute);align-items:center}
.crumbs button{background:none;border:0;padding:2px 6px;border-radius:5px;color:var(--acc)}
.crumbs button:hover{background:var(--acc-soft)}
.list{border:1px solid var(--line);border-radius:8px;max-height:240px;overflow:auto}
.list button{display:flex;gap:10px;align-items:center;width:100%;text-align:left;background:none;border:0;border-bottom:1px solid var(--line);padding:8px 12px}
.list button:last-child{border:0}
.list button:hover{background:var(--acc-soft)}
.list .pro,.list .sch,.list .pcb{font-weight:600}
.list svg{color:var(--mute)}.list .pro svg,.list .sch svg,.list .pcb svg{color:var(--acc)}
.empty{padding:14px;color:var(--mute)}
.proj{margin-top:14px;border:1px solid var(--acc);background:var(--acc-soft);border-radius:10px;padding:14px}
.proj b{font-size:16px}
.proj ul{list-style:none;margin:8px 0 0;padding:0;display:grid;gap:3px}
.proj li{display:flex;gap:8px;align-items:center}
.ok{color:var(--good)}.warn{color:var(--warn)}.fail{color:var(--bad)}
.notice{margin:12px 0 16px;padding:10px 14px;border-radius:8px;background:var(--warn-bg);color:var(--ink);border-left:4px solid var(--warn);display:flex;gap:10px}
.notice svg{color:var(--warn);margin-top:3px}
details.adv{margin:16px 0}
summary{cursor:pointer;font-weight:600;padding:4px 0}
.opts{display:grid;gap:14px;padding:12px 0 0}
.opts label{display:block;font-weight:600}
.opts small{display:block;font-weight:400;color:var(--mute)}
.seg{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;align-items:center}
.seg button{border:1px solid var(--line);background:var(--bg);border-radius:99px;padding:3px 12px}
.seg button[aria-pressed=true]{background:var(--acc);color:var(--acc-ink);border-color:var(--acc)}
.seg input{width:90px}
.chk{display:flex;gap:10px;align-items:flex-start;font-weight:600}
.chk input{margin-top:5px;width:16px;height:16px;accent-color:var(--acc)}
.err{color:var(--bad);margin:10px 0 0;font-weight:600}
table{width:100%;border-collapse:collapse}
td{padding:9px 6px;border-top:1px solid var(--line);vertical-align:top}
td.i{width:28px}
code{font-family:var(--mono);font-size:13px;background:var(--bg);padding:2px 6px;border-radius:5px;word-break:break-all}
.det{color:var(--mute);font-size:14px}
.steps{display:flex;gap:0;margin:8px 0 18px;padding:0;list-style:none}
.steps li{flex:1;text-align:center;position:relative;color:var(--mute);font-weight:600;font-size:14px}
.steps li::before{content:"";display:block;width:14px;height:14px;border-radius:50%;margin:0 auto 6px;background:var(--line);position:relative;z-index:1}
.steps li::after{content:"";position:absolute;top:6px;left:calc(50% + 10px);right:calc(-50% + 10px);height:2px;background:var(--line)}
.steps li:last-child::after{display:none}
.steps li.done{color:var(--ink)}.steps li.done::before,.steps li.done::after{background:var(--acc)}
.steps li.now{color:var(--acc)}.steps li.now::before{background:var(--acc);animation:pulse 1.6s ease-in-out infinite}
@keyframes pulse{50%{box-shadow:0 0 0 7px var(--acc-soft)}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
.timer{font-size:34px;font-variant-numeric:tabular-nums;font-weight:700;letter-spacing:-.02em}
.bar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
pre.log{background:var(--code);color:var(--code-ink);font:12.5px/1.5 var(--mono);padding:12px;border-radius:8px;max-height:300px;overflow:auto;white-space:pre-wrap;word-break:break-all;margin:8px 0 0}
.banner{border-radius:var(--r);padding:18px 20px;margin:0 0 16px;display:flex;gap:14px;align-items:flex-start;border:1px solid transparent}
.banner svg{width:28px;height:28px;margin-top:2px;flex:none}
.banner h2{font-size:20px;margin:0}.banner p{margin:2px 0 0;color:var(--ink)}
.banner.good{background:var(--good-bg);color:var(--good);border-color:var(--good)}
.banner.warn{background:var(--warn-bg);color:var(--warn);border-color:var(--warn)}
.banner.bad{background:var(--bad-bg);color:var(--bad);border-color:var(--bad)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:0 0 16px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.tile b{display:block;font-size:22px;white-space:nowrap;font-variant-numeric:tabular-nums}.tile span{color:var(--mute);font-size:13px}
.pic{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:10px;margin:0 0 16px;min-height:80px;text-align:center;color:var(--mute)}
.pic img{max-width:100%;height:auto;border-radius:6px;background:#fff}
.btns{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 16px}
.hint{color:var(--mute)}.hint ol{margin:6px 0 0;padding-left:20px}
.lost{background:var(--bad-bg);color:var(--bad);padding:8px 14px;border-radius:8px;margin:0 0 12px;font-weight:600}
[hidden]{display:none!important}
@media(max-width:700px){main{padding:0 12px 40px}.card{padding:14px}.row{flex-wrap:wrap}.timer{font-size:28px}}
</style></head>
<body><main>
<header><h1>pcbroute</h1><span class="tag">Schematic in, routed board out.</span><button class="chip" id="chip" aria-controls="setup" aria-expanded="false">Checking&hellip;</button></header>
<div class="lost" id="lost" role="alert" hidden>Connection lost. Is pcbroute still running in its window? Retrying&hellip;</div>

<details class="card" id="setup"><summary>Setup check</summary><p class="sub" id="setupsub"></p><table id="rows"></table></details>

<div id="v-pick">
 <section class="card">
  <h2><span class="num">1</span>Pick your KiCad project</h2>
  <p class="sub">Paste a path (Windows, \\wsl.localhost\&hellip; or Linux) or browse. A project folder, .kicad_pro, .kicad_sch or .kicad_pcb all work.</p>
  <form class="row" id="pathform"><input type="text" id="path" aria-label="Project path" placeholder="C:\Users\you\Documents\my-board" autocomplete="off" spellcheck="false"><button class="btn" type="submit">Look</button></form>
  <nav class="crumbs" id="crumbs" aria-label="Folder path"></nav>
  <div class="list" id="list"></div>
  <div id="proj"></div>
 </section>
 <section class="card">
  <h2><span class="num">2</span>Route</h2>
  <p class="sub">pcbroute places the parts, routes the copper and checks the result. Your project files are not overwritten; the output goes to a new folder.</p>
  <div id="prewarn"></div>
  <details class="adv"><summary>Advanced</summary><div class="opts">
   <div><label>Time limit<small>How long the router may work. Longer can route harder boards.</small></label>
    <div class="seg" id="presets"></div></div>
   <div id="routerbox"><label>Router<small>The GPU router is the default and the one to use.</small></label>
    <div class="seg" id="routers"></div></div>
   <label class="chk"><input type="checkbox" id="agent"><span>Use Claude for placement hints (costs a few cents)<small>Claude reads the schematic and suggests which parts belong together. Needs the claude command installed and signed in.</small></span></label>
  </div></details>
  <button class="btn pri big" id="go" disabled>Route my board</button>
  <p class="err" id="runerr" role="alert"></p>
 </section>
</div>

<div id="v-run" hidden>
 <section class="card">
  <div class="bar"><div><div class="hint" id="runproj"></div><div class="timer" id="timer">0:00</div></div><button class="btn" id="stop">Stop</button></div>
  <ol class="steps" id="steps" aria-label="Progress"></ol>
  <div id="runwarn"></div>
  <details id="logbox" open><summary>Live log</summary><pre class="log" id="log" tabindex="0"></pre></details>
 </section>
</div>

<div id="v-res" hidden>
 <div class="banner" id="banner"></div>
 <div id="reswarn"></div>
 <div class="tiles" id="tiles"></div>
 <div class="pic" id="pic" hidden></div>
 <div class="btns" id="btns"></div>
 <section class="card hint" id="next"></section>
 <details class="card" id="reslogbox"><summary>Log</summary><pre class="log" id="reslog" tabindex="0"></pre></details>
 <button class="btn pri" id="again">Route another</button>
</div>
</main>
<script>
"use strict";
const T="__TOKEN__";
const $=i=>document.getElementById(i);
const ICONS={ok:'<path d="M20 6 9 17l-5-5"/>',warn:'<path d="M12 3 2 21h20zM12 10v5m0 3v.01"/>',fail:'<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m0-6-6 6"/>',
dir:'<path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
sch:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h4"/>',
pcb:'<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8" cy="10" r="1.5"/><circle cx="16" cy="14" r="1.5"/><path d="M9.5 10H13l1.5 4"/>',
pro:'<path d="M12 2 3 7v10l9 5 9-5V7z"/><path d="M12 12 3 7m9 5 9-5m-9 5v10"/>',
copy:'<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8"/>',
open:'<path d="M14 4h6v6m0-6L10 14M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'};
ICONS.folder=ICONS.dir;
function ico(n){const s=document.createElementNS("http://www.w3.org/2000/svg","svg");
 for(const [k,v] of Object.entries({viewBox:"0 0 24 24",fill:"none",stroke:"currentColor","stroke-width":"2","stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":"true"}))s.setAttribute(k,v);
 s.innerHTML=ICONS[n]||"";return s} // safe: ICONS is a static table, no server text
function h(tag,a,...kids){const e=document.createElement(tag);for(const k in a||{}){if(k==="class")e.className=a[k];else if(k.startsWith("on"))e.addEventListener(k.slice(2),a[k]);else if(a[k]!=null)e.setAttribute(k,a[k])}
 for(const c of kids.flat())if(c!=null&&c!==false)e.append(c.nodeType?c:document.createTextNode(String(c)));return e}
function put(el,...kids){el.replaceChildren(...kids.flat().filter(k=>k!=null&&k!==false));return el}
const arr=x=>Array.isArray(x)?x:[];
const str=x=>x==null?"":String(x);
async function api(p,body){const o=body===undefined?{headers:{"X-Token":T}}:{method:"POST",headers:{"X-Token":T,"Content-Type":"application/json"},body:JSON.stringify(body)};
 const r=await fetch(p,o);return r.json()}
function copy(text,btn){const done=()=>{const o=btn.lastChild.textContent;btn.lastChild.textContent="Copied";setTimeout(()=>btn.lastChild.textContent=o,1500)};
 if(navigator.clipboard&&window.isSecureContext)navigator.clipboard.writeText(text).then(done,()=>{});
 else{const t=h("textarea",{});t.value=text;document.body.append(t);t.select();try{document.execCommand("copy");done()}catch(e){}t.remove()}}
function copyBtn(text,label){const b=h("button",{class:"btn sm",type:"button","aria-label":label||"Copy"},ico("copy"),"Copy");b.addEventListener("click",()=>copy(text,b));return b}
const fmt=s=>{s=Math.max(0,Math.floor(s||0));const m=Math.floor(s/60);return m>=60?Math.floor(m/60)+":"+String(m%60).padStart(2,"0")+":"+String(s%60).padStart(2,"0"):m+":"+String(s%60).padStart(2,"0")};
const base=s=>str(s).split(/[\\\/]/).pop();

/* ---- setup check ---- */
let engine=false;
async function doctor(){
 try{const d=await api("/api/doctor");const rows=arr(d.rows);const ready=d.ready!==undefined?!!d.ready:rows.every(r=>r.status!=="fail");
  engine=d.engine!==undefined?!!d.engine:rows.some(r=>/engine/i.test(str(r.name))&&r.status==="ok");
  const chip=$("chip");chip.className="chip "+(ready?"ok":"warn");put(chip,ico(ready?"ok":"warn"),ready?"Ready":"Needs attention");
  put($("rows"),rows.map(r=>{const s=r.status==="ok"||r.status==="warn"?r.status:"fail";
   return h("tr",{},h("td",{class:"i "+s},ico(s)),
   h("td",{},h("b",{},str(r.name)," ",h("span",{class:s},s==="ok"?"":s==="warn"?"(warning)":"(problem)")),h("div",{class:"det"},str(r.detail)),
    r.fix?h("div",{},h("code",{},str(r.fix))," ",copyBtn(str(r.fix),"Copy fix command")):null))}));
  $("setupsub").textContent=ready?"Everything pcbroute needs is in place.":"Fix the items marked below, then reload this page.";
  if(!ready)$("setup").open=true;renderRouters();
 }catch(e){}}
$("chip").onclick=()=>{$("setup").open=!$("setup").open};
$("setup").addEventListener("toggle",()=>$("chip").setAttribute("aria-expanded",String($("setup").open)));

/* ---- project picker ---- */
let cur=null,sel="";
async function ls(p){
 try{const j=await api("/api/ls?path="+encodeURIComponent(p));if(j.error&&!j.entries){put($("proj"),h("div",{class:"notice"},ico("warn"),h("div",{},str(j.error))));return}
  cur=j;sel=str(j.path);$("path").value=str(j.display||j.path);try{localStorage.setItem("pcbroute.path",$("path").value)}catch(e){}
  const trail=str(j.display||j.path);
  put($("crumbs"),j.parent!=null?h("button",{type:"button",onclick:()=>ls(j.parent)},"\u2191 Up"):null,
   trail.split(/[\\\/]+/).filter(Boolean).slice(-4).map((s,i)=>h("span",{},i||j.parent!=null?" / ":"",s)));
  const es=arr(j.entries);
  put($("list"),es.length?es.map(e=>h("button",{type:"button",class:str(e.kind),onclick:()=>ls(str(e.path))},ico(["dir","sch","pcb","pro"].includes(e.kind)?e.kind:"dir"),str(e.name))):h("div",{class:"empty"},"Nothing here."));
  renderProj(j.project);
 }catch(e){put($("proj"),h("div",{class:"notice"},ico("warn"),h("div",{},"Could not read that folder.")))}}
function renderProj(p){
 $("go").disabled=!p;
 if(!p){put($("proj"),h("div",{class:"hint",style:"margin-top:12px"},"No KiCad project here yet. Open a folder that has a .kicad_sch or .kicad_pcb file."));return}
 const row=(ok,t,sub)=>h("li",{},ico(ok?"ok":"warn"),h("span",{class:ok?"":"warn"},t),sub?h("span",{class:"det"}," "+sub):null);
 put($("proj"),h("div",{class:"proj"},h("b",{},str(p.name)),h("ul",{},row(!!p.sch,p.sch?"Schematic found":"No schematic found",p.sch?base(p.sch):""),
  row(!!p.pcb,p.pcb?"Floorplan board found":"No floorplan board found",p.pcb?base(p.pcb):"")),
  p.note?h("p",{class:"det",style:"margin:10px 0 0"},str(p.note)):null));
 warnBox($("prewarn"),p.note&&/track|replace/i.test(str(p.note))?[p.note]:[]);
}
$("pathform").onsubmit=e=>{e.preventDefault();ls($("path").value.trim())};

/* ---- options ---- */
let budget="10m",router="gpu";
function renderPresets(){put($("presets"),["5m","10m","30m","1h"].map(b=>h("button",{type:"button","aria-pressed":String(budget===b),onclick:()=>{budget=b;renderPresets()}},b)),
 h("input",{type:"text",value:budget,"aria-label":"Time limit",size:"5",onchange:e=>{budget=e.target.value.trim()||"10m";renderPresets()}}))}
function renderRouters(){const o=[["gpu","GPU router"]];if(engine)o.push(["portfolio","Older router"]);else router="gpu";
 put($("routers"),o.map(([v,t])=>h("button",{type:"button","aria-pressed":String(router===v),onclick:()=>{router=v;renderRouters()}},t)),
  engine?null:h("span",{class:"det"},"The older router needs the KiCad engine (see the setup check)."))}
function warnBox(el,ws){put(el,arr(ws).length?h("div",{class:"notice",role:"status"},ico("warn"),h("div",{},arr(ws).map(w=>h("div",{},str(w))))):null)}

/* ---- run ---- */
$("go").onclick=async()=>{$("runerr").textContent="";$("go").disabled=true;
 try{const r=await api("/api/run",{path:sel,router,budget,agent:$("agent").checked});
  if(!r.ok){$("runerr").textContent=str(r.error)||"Could not start.";$("go").disabled=false;return}
  pendingWarn=arr(r.warnings);poll()}
 catch(e){$("runerr").textContent="Could not reach pcbroute.";$("go").disabled=false}};
$("stop").onclick=async()=>{$("stop").disabled=true;try{await api("/api/stop",{})}catch(e){}poll()};
$("again").onclick=()=>{ignoreDone=true;show("pick")};
let pendingWarn=[],ignoreDone=false,t0=0,tick=null;
function show(v){for(const k of["pick","run","res"])$("v-"+k).hidden=k!==v}
const PH=["placing","routing","checking"],PHT={placing:"Placing parts",routing:"Routing",checking:"Checking"};
function renderSteps(phase){const i=PH.indexOf(phase);put($("steps"),PH.map((p,k)=>h("li",{class:i<0?"":k<i?"done":k===i?"now":"","aria-current":k===i?"step":null},PHT[p])))}
function setLog(pre,lines){const near=pre.scrollTop+pre.clientHeight>=pre.scrollHeight-24;pre.textContent=lines.join("\n");if(near)pre.scrollTop=pre.scrollHeight}
function render(s){
 const st=str(s.state||"idle");
 if(st==="running"){ignoreDone=false;show("run");
  $("runproj").textContent=str((s.project||{}).name);t0=Date.now()-(+s.elapsed_s||0)*1000;$("stop").disabled=false;
  renderSteps(str(s.phase));warnBox($("runwarn"),arr(s.warnings).length?s.warnings:pendingWarn);setLog($("log"),arr(s.log).map(str));
  if(!tick)tick=setInterval(()=>{$("timer").textContent=fmt((Date.now()-t0)/1000)},500);$("timer").textContent=fmt((Date.now()-t0)/1000);return}
 if(tick){clearInterval(tick);tick=null}
 if(st==="idle"||ignoreDone){if(st==="idle")ignoreDone=false;show("pick");$("go").disabled=!(cur&&cur.project);return}
 show("res");renderResult(s,st)}
function renderResult(s,st){const r=s.result||null;const tone=st==="done"&&r?(["good","warn","bad"].includes(r.tone)?r.tone:"warn"):st==="stopped"?"warn":"bad";
 const verdict=st==="done"&&r?str(r.verdict):st==="stopped"?"Stopped":"Something went wrong";
 const head=st==="done"&&r?str(r.headline):st==="stopped"?"You stopped the run. Nothing is finished; you can route again any time.":"The run ended before a board came out. The last log lines below usually say why.";
 const b=$("banner");b.className="banner "+tone;put(b,ico(tone==="good"?"ok":tone==="warn"?"warn":"fail"),h("div",{},h("h2",{},verdict),h("p",{},head)));
 warnBox($("reswarn"),s.warnings);
 const tiles=[];
 if(r){const n=(v,l)=>{if(v!=null)tiles.push(h("div",{class:"tile"},h("b",{},String(v)),h("span",{},l)))};
  n(r.unrouted,"unrouted connections");n(r.drv,"design-rule problems");n(r.vias,"vias");
  if(Array.isArray(r.size_mm)&&r.size_mm.length===2)n(r.size_mm.map(x=>Math.round(+x*10)/10).join(" \u00d7 ")+" mm","board size");
  if(r.seconds!=null)n(fmt(r.seconds),"time taken")}
 put($("tiles"),tiles);$("tiles").hidden=!tiles.length;
 const pic=$("pic"),key=str(s.image)+"|"+str(s.out);
 if(s.image&&st==="done"){if(pic.dataset.src!==key){pic.dataset.src=key;pic.hidden=false;put(pic,h("span",{},"Rendering the picture\u2026"));
   const img=new Image();img.alt="The routed board";img.onload=()=>put(pic,img);img.onerror=()=>put(pic,h("span",{},"No picture available."));
   img.src=str(s.image)+(str(s.image).includes("?")?"&":"?")+"t="+Date.now()}}
 else{pic.hidden=true;pic.dataset.src=""}
 const bt=[];const open=what=>async e=>{const bb=e.currentTarget;try{const j=await api("/api/open",{what});if(!j.ok)bb.lastChild.textContent="Could not open; copy the path instead"}catch(x){}};
 if(st==="done"&&(s.out||r)){bt.push(h("button",{class:"btn pri",type:"button",onclick:open("folder")},ico("folder"),"Open output folder"));
  bt.push(h("button",{class:"btn",type:"button",onclick:open("board")},ico("open"),"Open board in KiCad"));
  if(r&&r.board_win)bt.push(h("button",{class:"btn",type:"button",onclick:e=>copy(str(r.board_win),e.currentTarget)},ico("copy"),"Copy board path"))}
 put($("btns"),bt);$("btns").hidden=!bt.length;
 if(st==="done")put($("next"),h("b",{},"What next"),h("ol",{},h("li",{},"Open the board in KiCad."),h("li",{},"Run Inspect > Design Rules Checker (DRC) and read anything it flags."),h("li",{},"Look over the silkscreen text and part labels, then order or export.")),
  r&&r.board_win?h("p",{class:"det"},"Board file: ",h("code",{},str(r.board_win))):null);
 else put($("next"),h("b",{},"What next"),h("p",{style:"margin:4px 0 0"},"Check the log, make sure the setup check is green, then try again. Longer time limits help on hard boards."));
 const lg=arr(s.log).map(str);const box=$("reslogbox");if(st!=="done")box.open=true;setLog($("reslog"),st==="done"?lg:lg.slice(-25));box.hidden=!lg.length}

/* ---- polling ---- */
let timer=null,failures=0;
async function poll(){clearTimeout(timer);
 try{const s=await api("/api/status");failures=0;$("lost").hidden=true;render(s||{});timer=setTimeout(poll,s&&s.state==="running"?1000:5000)}
 catch(e){if(++failures>=2)$("lost").hidden=false;timer=setTimeout(poll,3000)}}
renderPresets();renderRouters();doctor();
let saved="";try{saved=localStorage.getItem("pcbroute.path")||""}catch(e){}
ls(saved);poll();
</script></body></html>
"""
