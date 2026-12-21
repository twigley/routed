# One self-contained page: no external resources. "__TOKEN__" is replaced per run by __main__.py.
# Convention: innerHTML is used only on lines marked "// safe:" (static strings); server text goes through textContent.
PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>pcbroute</title>
<style>
:root{--bg:#f5f5f2;--panel:#fff;--sunk:#ecece8;--hov:#eeeeea;--ink:#0f0f0f;--mute:#5c5c58;--line:#dedcd6;--line2:#c4c2ba;
--acc:#0f0f0f;--acc-h:#2c2c2a;--acc-ink:#dafa9c;--acc-soft:#eaf4cf;--ring:#0f0f0f;
--good:#0b6444;--good-bg:#e3f2e9;--warn:#7a4f00;--warn-bg:#faedcf;--bad:#ac2119;--bad-bg:#fae3e0;--code:#101010;--code-ink:#d6dfcd;
--r:12px;--rs:8px;--edge:24px;--mono:ui-monospace,"SF Mono","Cascadia Mono",Menlo,Consolas,monospace;--sans:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
@media(prefers-color-scheme:dark){:root{--bg:#0f0f0f;--panel:#1a1a1a;--sunk:#101010;--hov:#242424;--ink:#f4f4f2;--mute:#a0a09a;--line:#2b2b29;--line2:#42423e;
--acc:#dafa9c;--acc-h:#e9ffbd;--acc-ink:#0f0f0f;--acc-soft:#232b15;--ring:#dafa9c;
--good:#6ee0a8;--good-bg:#12291e;--warn:#efbd57;--warn-bg:#2b2310;--bad:#ff938a;--bad-bg:#341816;--code:#0a0a0a;--code-ink:#cfd9c6}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 var(--sans);-webkit-font-smoothing:antialiased}
header{border-bottom:1px solid var(--line);background:var(--panel)}
.hd{max-width:1060px;margin:0 auto;padding:16px var(--edge);display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.logo{width:28px;height:28px;color:var(--ink);flex:none}
h1{font-size:18px;margin:0;font-weight:600;letter-spacing:-.01em}
.tag{flex:1;min-width:160px;color:var(--mute);font-size:14px}
main{max-width:1060px;margin:0 auto;padding:32px var(--edge) 64px}
h2{font-size:17px;margin:0 0 4px;font-weight:600;letter-spacing:-.01em;display:flex;align-items:center;gap:12px}
.sub{color:var(--mute);margin:0 0 16px;max-width:62ch}.sub:empty{display:none}
svg{width:1.15em;height:1.15em;flex:none;vertical-align:-.2em}
.chip{display:inline-flex;align-items:center;gap:8px;border:1px solid var(--line2);border-radius:99px;padding:5px 14px;background:var(--bg);font-weight:600;font-size:13px;cursor:pointer;color:var(--ink);transition:background .15s,transform .1s}
.chip:hover{background:var(--hov)}.chip:active{transform:translateY(1px)}
.chip.ok svg{color:var(--good)}.chip.warn svg{color:var(--warn)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:var(--r);padding:24px;margin:0 0 24px}
.num{display:inline-grid;place-items:center;width:24px;height:24px;border-radius:var(--rs);background:var(--acc);color:var(--acc-ink);font-size:13px;font-weight:600;font-variant-numeric:tabular-nums}
button,input,select{font:inherit;color:inherit}
button{cursor:pointer}
:focus-visible{outline:2px solid var(--ring);outline-offset:3px;border-radius:var(--rs)}
.btn{border:1px solid var(--line2);background:var(--panel);border-radius:var(--rs);padding:8px 16px;display:inline-flex;gap:8px;align-items:center;justify-content:center;min-height:40px;font-weight:600;transition:background .15s,border-color .15s,transform .1s}
.btn:hover{border-color:var(--ink);background:var(--hov)}
.btn:active{transform:translateY(1px)}
.btn.pri{background:var(--acc);color:var(--acc-ink);border-color:var(--acc)}
.btn.pri:hover{background:var(--acc-h);border-color:var(--acc-h)}
.btn.big{font-size:16px;padding:12px 24px;width:100%;min-height:48px}
.btn:disabled{background:var(--sunk);color:var(--mute);border-color:var(--line);cursor:not-allowed;transform:none}
.btn.sm{padding:3px 12px;font-size:13px;min-height:28px}
input[type=text]{width:100%;border:1px solid var(--line2);background:var(--panel);border-radius:var(--rs);padding:8px 12px;font-family:var(--mono);font-size:14px;min-height:40px;transition:border-color .15s}
input[type=text]:hover{border-color:var(--ink)}
.picker{display:flex;gap:12px;flex-wrap:wrap}.picker .btn{flex:1 1 200px;width:auto}.pickmsg{min-height:1.2em;margin:12px 0 4px;color:var(--mute);font-size:14px}.pickmsg.err{color:var(--bad)}details.more{margin:8px 0 16px}details.more>summary{cursor:pointer;font-weight:600;font-size:14px;color:var(--mute);margin-bottom:8px}
summary{transition:color .15s}summary:hover{color:var(--ink)}
.row{display:flex;gap:8px;align-items:stretch}.row>input{flex:1}
.pick{display:grid;grid-template-columns:minmax(0,1fr) 360px;gap:24px;align-items:start}
.pick .panel{margin:0}.side{position:sticky;top:16px}
.crumbs{display:flex;flex-wrap:wrap;gap:2px;margin:16px 0 8px;font-size:13px;color:var(--mute);align-items:center;font-family:var(--mono)}
.crumbs:empty{display:none}
.crumbs button{background:linear-gradient(currentColor,currentColor) 8px 100%/0 1px no-repeat;border:0;padding:2px 8px;border-radius:6px;color:var(--ink);font:inherit;font-weight:600;transition:background-size .2s}
.crumbs button:hover{background-size:calc(100% - 16px) 1px}
.list{border:1px solid var(--line);border-radius:var(--rs);max-height:260px;overflow:auto;background:var(--panel)}
.list:empty{display:none}
.list button{display:flex;gap:12px;align-items:center;width:100%;text-align:left;background:none;border:0;border-bottom:1px solid var(--line);padding:8px 12px;min-height:40px;transition:background .15s}
.list button:last-child{border:0}
.list button:hover{background:var(--hov)}
.list .pro,.list .sch,.list .pcb{font-weight:600}
.list svg{color:var(--mute)}.list .pro svg,.list .sch svg,.list .pcb svg{color:var(--ink)}
.empty{padding:16px;color:var(--mute)}
.proj{margin-top:16px;border:1px solid var(--good);background:var(--sunk);border-radius:var(--rs);padding:16px}
.proj b{font-size:16px}
.proj ul{list-style:none;margin:8px 0 0;padding:0;display:grid;gap:4px}
.proj li{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.ok{color:var(--good)}.warn{color:var(--warn)}.fail{color:var(--bad)}
.notice{margin:0 0 16px;padding:12px 16px;border-radius:var(--rs);background:var(--warn-bg);color:var(--ink);border:1px solid var(--warn);display:flex;gap:12px}
.notice svg{color:var(--warn);margin-top:3px}
#proj .notice{margin-top:16px}
.opts{display:grid;gap:24px;padding:4px 0 24px}
.opts .lab{display:block;font-weight:600;font-size:14px}
.opts small{display:block;font-weight:400;color:var(--mute);font-size:13px;line-height:1.4}
.seg{display:flex;gap:0;margin-top:8px;align-items:center;flex-wrap:wrap}
.seg button{border:1px solid var(--line2);background:var(--panel);padding:4px 14px;min-height:36px;margin-right:-1px;font-weight:600;font-size:14px;transition:background .15s}
.seg button:first-child{border-radius:var(--rs) 0 0 var(--rs)}.seg button:last-of-type{border-radius:0 var(--rs) var(--rs) 0}.seg button:only-of-type{border-radius:var(--rs)}
.seg button:hover{background:var(--hov)}
.seg button[aria-pressed=true]{background:var(--acc);color:var(--acc-ink);border-color:var(--acc);position:relative}
.seg input{width:68px;min-height:36px;padding:4px 8px;margin-left:8px;text-align:center}
#presets{flex-wrap:nowrap}#presets button{padding:4px 12px}
.seg .det{margin-left:12px}#routers .det{margin:0}
.chk{display:flex;gap:12px;align-items:flex-start;font-weight:600;font-size:14px;cursor:pointer}
.chk input{margin-top:3px;width:18px;height:18px;accent-color:var(--acc);flex:none}
.err{color:var(--bad);margin:12px 0 0;font-weight:600}.err:empty{display:none}
table{width:100%;border-collapse:collapse}
td{padding:8px 8px 8px 0;border-top:1px solid var(--line);vertical-align:top}
td.i{width:28px}
code{font-family:var(--mono);font-size:13px;background:var(--sunk);padding:2px 6px;border-radius:6px;word-break:break-all}
.det{color:var(--mute);font-size:14px}
details.panel>summary{cursor:pointer;font-weight:600;list-style-position:inside}
details.panel[open]>summary{margin-bottom:12px}
.steps{display:flex;gap:0;margin:24px 0;padding:0;list-style:none}
.steps li{flex:1;text-align:center;position:relative;color:var(--mute);font-weight:600;font-size:14px}
.steps li::before{content:"";display:block;width:14px;height:14px;border-radius:50%;margin:0 auto 8px;background:var(--panel);border:2px solid var(--line2);position:relative;z-index:1}
.steps li::after{content:"";position:absolute;top:6px;left:calc(50% + 12px);right:calc(-50% + 12px);height:2px;background:var(--line2)}
.steps li:last-child::after{display:none}
.steps li.done{color:var(--ink)}.steps li.done::before{background:var(--acc);border-color:var(--acc)}.steps li.done::after{background:var(--acc)}
.steps li.now{color:var(--ink)}.steps li.now::before{border-color:var(--acc);background:var(--acc);animation:pulse 1.6s ease-in-out infinite}
@keyframes pulse{50%{box-shadow:0 0 0 7px var(--line)}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
.timer{font-size:40px;line-height:1.1;font-variant-numeric:tabular-nums;font-weight:600;letter-spacing:-.03em}
.bar{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}
.runproj{color:var(--mute);font-size:14px;font-family:var(--mono)}
details.log>summary{cursor:pointer;font-weight:600;font-size:14px}
pre.log{background:var(--code);color:var(--code-ink);font:12.5px/1.55 var(--mono);padding:16px;border-radius:var(--rs);max-height:320px;overflow:auto;white-space:pre-wrap;word-break:break-all;margin:12px 0 0;border:1px solid var(--line)}
.banner{border-radius:var(--r);padding:24px;margin:0 0 24px;display:flex;gap:16px;align-items:flex-start;border:1px solid}
.banner svg{width:30px;height:30px;margin-top:1px}
.banner .k{font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase}
.banner h2{font-size:24px;margin:2px 0 4px;display:block;line-height:1.25}
.banner p{margin:0;color:var(--ink);max-width:70ch}
.banner.good{background:var(--good-bg);color:var(--good);border-color:var(--good)}
.banner.warn{background:var(--warn-bg);color:var(--warn);border-color:var(--warn)}
.banner.bad{background:var(--bad-bg);color:var(--bad);border-color:var(--bad)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));margin:0 0 24px;border:1px solid var(--line);border-radius:var(--r);background:var(--panel);overflow:hidden}
.tile{padding:16px 24px;border-right:1px solid var(--line)}.tile:last-child{border-right:0}
.tile b{display:block;white-space:nowrap;font-size:22px;line-height:1.25;font-variant-numeric:tabular-nums}.tile span{color:var(--mute);font-size:13px}
.tile.flag b{color:var(--bad)}
.pic{background:var(--sunk);border:1px solid var(--line);border-radius:var(--r);padding:12px;margin:0 0 24px;min-height:80px;text-align:center;color:var(--mute)}
.pic img{max-width:100%;height:auto;border-radius:var(--rs);display:block;margin:0 auto}
.btns{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 24px}
.hint p:last-child{margin-bottom:0}.hint{color:var(--mute)}.hint ol{margin:8px 0 0;padding-left:20px;color:var(--ink)}.hint b,.hint p{color:var(--ink)}.hint p.det{color:var(--mute)}
.lost{background:var(--bad-bg);color:var(--bad);padding:12px var(--edge);font-weight:600;text-align:center;border-bottom:1px solid var(--bad)}
.foot{display:flex;gap:12px;flex-wrap:wrap}
.now{margin:0 0 24px;text-align:center;min-height:72px}.now b{font-size:18px}
.opens{margin:0;padding-left:20px;font-size:14px;overflow-wrap:anywhere}
[hidden]{display:none!important}
@media(max-width:820px){.pick{grid-template-columns:1fr}.side{position:static}}
@media(max-width:600px){:root{--edge:16px}.chip{margin-left:auto}.tag{order:3;flex-basis:100%}.panel{padding:16px}.banner{padding:16px}.timer{font-size:32px}.row{flex-wrap:wrap}.tile{border-right:0;border-bottom:1px solid var(--line)}.tile:last-child{border-bottom:0}.btns .btn,.foot .btn{flex:1 1 100%}}
</style></head>
<body>
<header><div class="hd"><svg class="logo" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="7" cy="8" r="2.6"/><circle cx="25" cy="24" r="2.6"/><path d="M9.6 8H18l4 5v8.4"/><path d="M7 10.6V19l4 4h11.4"/></svg>
<h1>pcbroute</h1><span class="tag">Schematic in, routed board out.</span><button class="chip" id="chip" aria-controls="setup" aria-expanded="false">Checking&hellip;</button></div></header>
<div class="lost" id="lost" role="alert" hidden>Connection lost. Is pcbroute still running in its window? Retrying&hellip;</div>
<main>
<details class="panel" id="setup"><summary>Setup check</summary><p class="sub" id="setupsub"></p><table id="rows"></table></details>

<div id="v-pick" class="pick">
 <section class="panel">
  <h2><span class="num">1</span>Pick your KiCad project</h2>
  <p class="sub">Choose a KiCad file or a project folder. A .kicad_pro, .kicad_sch, .kicad_pcb file or a folder with one of them works.</p>
  <div class="picker">
   <button class="btn pri big" type="button" id="pickfile"><span>Choose KiCad file&hellip;</span></button>
   <button class="btn" type="button" id="pickdir"><span>Choose folder&hellip;</span></button>
  </div>
  <p class="pickmsg" id="pickmsg" role="status"></p>
  <details class="more" id="more"><summary>Paste a path or browse folders here</summary>
   <form class="row" id="pathform"><input type="text" id="path" aria-label="Project path" placeholder="C:\Users\you\Documents\my-board" autocomplete="off" spellcheck="false"><button class="btn" type="submit">Look</button></form>
   <nav class="crumbs" id="crumbs" aria-label="Folder path"></nav>
   <div class="list" id="list"></div>
  </details>
  <div id="proj"></div>
 </section>
 <section class="panel side">
  <h2><span class="num">2</span>Route</h2>
  <p class="sub">pcbroute places the parts, routes the copper and checks the result. It never overwrites your files. The output goes to a new folder.</p>
  <div id="prewarn"></div>
  <div class="opts">
   <div role="group" aria-labelledby="l-budget"><span class="lab" id="l-budget">Time limit</span><small>How long the router may work. More time can route harder boards.</small>
    <div class="seg" id="presets"></div></div>
   <div role="group" aria-labelledby="l-fab"><span class="lab" id="l-fab">Fab minimums</span><small>The board is checked against this maker's limits.</small>
    <div class="seg" id="fabs"></div></div>
   <div id="routerbox" role="group" aria-labelledby="l-router"><span class="lab" id="l-router">Router</span><small>The GPU router is the default. Use it.</small>
    <div class="seg" id="routers"></div></div>
   <div id="keepbox" role="group" aria-labelledby="l-keep" hidden><span class="lab" id="l-keep">Tracks already on the board</span><small>Keep all of them, or keep only the ones you locked in KiCad. The router removes the others.</small>
    <div class="seg" id="keeps"></div></div>
   <label class="chk"><input type="checkbox" id="agent"><span>Use Claude for placement hints (costs a few cents)<small>Claude reads the schematic and suggests which parts belong together. It needs the claude command, signed in.</small></span></label>
  </div>
  <button class="btn pri big" id="go" disabled>Route my board</button>
  <p class="err" id="runerr" role="alert"></p>
 </section>
</div>

<div id="v-run" hidden>
 <section class="panel">
  <div class="bar"><div><div class="runproj" id="runproj"></div><div class="timer" id="timer" role="timer">0:00</div><div class="runproj" id="limit"></div></div><button class="btn" id="stop">Stop</button></div>
  <ol class="steps" id="steps" aria-label="Progress"></ol>
  <div class="now"><b id="nowtitle" role="status"></b><div id="nowmsg"></div><div class="det" id="nownext"></div></div>
  <div id="runwarn"></div>
  <details class="log" id="logbox" open><summary>Live log</summary><pre class="log" id="log" tabindex="0" aria-live="off"></pre></details>
 </section>
</div>

<div id="v-res" hidden>
 <div class="banner" id="banner" role="status"></div>
 <div id="reswarn"></div>
 <div class="tiles" id="tiles"></div>
 <div class="pic" id="pic" hidden></div>
 <div class="btns" id="btns"></div>
 <details class="panel" id="openbox" open hidden><summary id="opensum"></summary><ul class="opens" id="opens"></ul></details>
 <section class="panel hint" id="next"></section>
 <details class="panel" id="reslogbox"><summary>Log</summary><pre class="log" id="reslog" tabindex="0"></pre></details>
 <div class="foot"><button class="btn pri" id="again">Route another</button></div>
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
async function pickNative(kind){
 const bs=[$("pickfile"),$("pickdir")],m=$("pickmsg");bs.forEach(b=>b.disabled=true);m.className="pickmsg";m.textContent="Waiting for the file dialog. It may open behind this window.";
 try{const j=await api("/api/pick",{kind,start:$("path").value||""});
  if(j.ok&&j.path){m.textContent="";await ls(str(j.path))}
  else if(j.ok){m.textContent="No file chosen."}
  else{m.className="pickmsg err";m.textContent=str(j.error||"The file dialog did not open. Paste the path instead.");$("more").open=true}
 }catch(e){m.className="pickmsg err";m.textContent="The file dialog did not open. Paste the path instead.";$("more").open=true}
 bs.forEach(b=>b.disabled=false)}
$("pickfile").onclick=()=>pickNative("file");$("pickdir").onclick=()=>pickNative("folder");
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
 $("keepbox").hidden=!p.tracks;renderKeeps();
 warnBox($("prewarn"),p.note&&/track|replace/i.test(str(p.note))?[p.note]:[]);
}
$("pathform").onsubmit=e=>{e.preventDefault();ls($("path").value.trim())};

/* ---- options ---- */
let budget="10m",router="gpu",fab="jlcpcb",keep_tracks="all";
function renderPresets(){put($("presets"),["5m","10m","30m","1h"].map(b=>h("button",{type:"button","aria-pressed":String(budget===b),onclick:()=>{budget=b;renderPresets()}},b)),
 h("input",{type:"text",value:budget,"aria-label":"Time limit",size:"5",onchange:e=>{budget=e.target.value.trim()||"10m";renderPresets()}}))}
function renderFabs(){put($("fabs"),[["jlcpcb","JLCPCB"],["pcbway","PCBWay"],["none","None"]].map(([v,t])=>h("button",{type:"button","aria-pressed":String(fab===v),onclick:()=>{fab=v;renderFabs()}},t)))}
function renderKeeps(){put($("keeps"),[["all","Keep all tracks"],["locked","Keep locked tracks only"]].map(([v,t])=>h("button",{type:"button","aria-pressed":String(keep_tracks===v),onclick:()=>{keep_tracks=v;renderKeeps()}},t)))}
function renderRouters(){if(!engine){router="gpu";put($("routers"),h("span",{class:"det"},"GPU router. The older router needs the KiCad engine (see the setup check)."));return}
 put($("routers"),[["gpu","GPU router"],["portfolio","Older router"]].map(([v,t])=>h("button",{type:"button","aria-pressed":String(router===v),onclick:()=>{router=v;renderRouters()}},t)))}
function warnBox(el,ws){put(el,arr(ws).length?h("div",{class:"notice",role:"status"},ico("warn"),h("div",{},arr(ws).map(w=>h("div",{},str(w))))):null)}

/* ---- run ---- */
$("go").onclick=async()=>{$("runerr").textContent="";$("go").disabled=true;
 try{const r=await api("/api/run",{path:sel,router,budget,fab,keep_tracks,agent:$("agent").checked});
  if(!r.ok){$("runerr").textContent=str(r.error)||"Could not start.";$("go").disabled=false;return}
  pendingWarn=arr(r.warnings);poll()}
 catch(e){$("runerr").textContent="Could not reach pcbroute.";$("go").disabled=false}};
$("stop").onclick=async()=>{$("stop").disabled=true;try{await api("/api/stop",{})}catch(e){}poll()};
$("again").onclick=()=>{ignoreDone=true;show("pick")};
let pendingWarn=[],ignoreDone=false,t0=0,tick=null;
function show(v){for(const k of["pick","run","res"])$("v-"+k).hidden=k!==v}
const PHT={reading:"Reading",placing:"Placing parts",routing:"Routing",resolving:"Resolving conflicts",finishing:"Finishing",checking:"Checking"};
function renderNow(p){p=p||{};$("nowtitle").textContent=str(p.title)||"Starting";
 const m=str(p.message);$("nowmsg").textContent=m?m[0].toUpperCase()+m.slice(1)+".":"";
 $("nownext").textContent=p.next?"Next: "+str(p.next)+".":"";$("limit").textContent=p.budget_s?"of a "+fmt(p.budget_s)+" limit. Final checks can finish after it.":""}
function renderSteps(phase,sch){const PH=Object.keys(PHT).filter(p=>p!==(sch?"reading":"placing")),i=PH.indexOf(phase);put($("steps"),PH.map((p,k)=>h("li",{class:i<0?"":k<i?"done":k===i?"now":"","aria-current":k===i?"step":null},PHT[p])))}
function setLog(pre,lines){const near=pre.scrollTop+pre.clientHeight>=pre.scrollHeight-24;pre.textContent=lines.join("\n");if(near)pre.scrollTop=pre.scrollHeight}
function render(s){
 const st=str(s.state||"idle");
 if(st==="running"){ignoreDone=false;show("run");
  $("runproj").textContent=str((s.project||{}).name);t0=Date.now()-(+s.elapsed_s||0)*1000;$("stop").disabled=false;
  renderSteps(str(s.phase),!!(s.project||{}).sch);renderNow(s.progress);warnBox($("runwarn"),arr(s.warnings).length?s.warnings:pendingWarn);setLog($("log"),arr(s.log).map(str));
  if(!tick)tick=setInterval(()=>{$("timer").textContent=fmt((Date.now()-t0)/1000)},500);$("timer").textContent=fmt((Date.now()-t0)/1000);return}
 if(tick){clearInterval(tick);tick=null}
 if(st==="idle"||ignoreDone){if(st==="idle")ignoreDone=false;show("pick");$("go").disabled=!(cur&&cur.project);return}
 show("res");renderResult(s,st)}
function renderResult(s,st){const r=s.result||null;let tone,kind,verdict,head;
 if(st==="stopped"){tone="warn";kind="Stopped";verdict="You stopped the run";head="Nothing is finished. You can route again at any time."}
 else if(st!=="done"||!r){tone="bad";kind="Error";verdict="The run failed";head=r&&r.headline?str(r.headline):"The run ended before a board came out. The last log lines usually say why."}
 else if(r.routed===false||r.verdict==="INCOMPLETE"){tone="bad";kind="Incomplete";verdict="Not fully routed";head=str(r.headline)}
 else if(r.fab_ok===false){tone="bad";kind="Routed";verdict="Not ready to order";head=str(r.headline).replace(/^NOT READY TO ORDER:\s*/i,"")}
 else if(r.tone==="good"){tone="good";kind="Routed";verdict="Ready to order";head=str(r.headline)}
 else{tone="warn";kind="Routed";verdict="Check the board in KiCad";head=str(r.headline)}
 const b=$("banner");b.className="banner "+tone;put(b,ico(tone==="good"?"ok":tone==="warn"?"warn":"fail"),h("div",{},h("div",{class:"k"},kind),h("h2",{},verdict),h("p",{},head)));
 warnBox($("reswarn"),s.warnings);
 const tiles=[];
 if(r){const n=(v,l,bad)=>{if(v!=null)tiles.push(h("div",{class:"tile"+(bad&&v>0?" flag":"")},h("b",{},String(v)),h("span",{},l)))};
  n(r.unrouted,"unrouted connections",1);n(r.drv,"design-rule problems",1);n(r.vias,"vias");
  if(Array.isArray(r.size_mm)&&r.size_mm.length===2)n(r.size_mm.map(x=>Math.round(+x*10)/10).join(" \u00d7 "),"board size (mm)");
  if(r.seconds!=null)n(fmt(r.seconds),"time taken")}
 put($("tiles"),tiles);$("tiles").hidden=!tiles.length;
 const open_=arr(r&&r.open_connections),hid=+(r&&r.open_hidden)||0;$("openbox").hidden=!open_.length;
 $("opensum").textContent="Open connections ("+(open_.length+hid)+")";
 put($("opens"),open_.map(x=>h("li",{},str(x))),hid?h("li",{},hid+" more not shown. See open_connections in "+str(r.report)):null);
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
 const fix=st==="done"&&r&&(r.routed===false||r.fab_ok===false);
 if(st==="done"&&!fix)put($("next"),h("b",{},"What next"),h("ol",{},h("li",{},"Open the board in KiCad."),h("li",{},"Run Inspect > Design Rules Checker (DRC) and read anything it flags."),h("li",{},"Check the silkscreen text and part labels. Then order or export.")),
  r&&r.board_win?h("p",{class:"det"},"Board file: ",h("code",{},str(r.board_win))):null);
 else if(fix)put($("next"),h("b",{},"What next"),h("p",{style:"margin:4px 0 0"},"Do not order this board yet. Open it in KiCad and read the check results. Give the router more time, enlarge the outline or move parts apart. Then route again."),
  r&&r.board_win?h("p",{class:"det"},"Board file: ",h("code",{},str(r.board_win))):null);
 else put($("next"),h("b",{},"What next"),h("p",{style:"margin:4px 0 0"},"Read the log. Check that the setup check is green. Then try again. A longer time limit helps on hard boards."));
 const lg=arr(s.log).map(str);const box=$("reslogbox");if(st!=="done")box.open=true;setLog($("reslog"),st==="done"?lg:lg.slice(-25));box.hidden=!lg.length}

/* ---- polling ---- */
let timer=null,failures=0;
async function poll(){clearTimeout(timer);
 try{const s=await api("/api/status");failures=0;$("lost").hidden=true;render(s||{});timer=setTimeout(poll,s&&s.state==="running"?1000:5000)}
 catch(e){if(++failures>=2)$("lost").hidden=false;timer=setTimeout(poll,3000)}}
renderPresets();renderRouters();renderFabs();doctor();
let saved="";try{saved=localStorage.getItem("pcbroute.path")||""}catch(e){}
ls(saved);poll();
</script></body></html>
"""
