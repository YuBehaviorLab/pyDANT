"use strict";
const $ = id => document.getElementById(id);
let busy=false, active=false, timer, revision=0;
const dates=()=>[...$("rows").querySelectorAll("input:checked")].map(e=>e.value);
const values=()=>Object.fromEntries(["folder","rat","region","qc","max_lag_samples","mode","behavior","shank","low","high","reference","output"].map(id=>[id,$(id).value.trim()]));
async function api(path,data={}){
  const res=await fetch("/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-DANT":"1"},body:JSON.stringify(data)});
  const obj=await res.json();
  if(!res.ok) throw Error(obj.error||"The local server did not respond.");
  return obj;
}
function error(message=""){
  $("error").textContent=message;
  $("error").hidden=!message;
  if(message) $("error").scrollIntoView({block:"nearest"});
}
function update(){
  const n=dates().length;
  $("go").disabled=busy||active||n<2;
  $("scan").disabled=busy;
  $("rat").disabled=busy;
  $("total").textContent=n+" of "+$("rows").children.length+" sessions";
  $("chosen").textContent=n?$("rat").value+" · "+n+" sessions":"Select at least two dates";
  $("toggleAll").textContent=n?"Clear all":"Select all";
}
async function work(fn){
  if(busy) return;
  busy=true;
  error();
  update();
  try{await fn()}catch(e){error(e.message)}
  finally{busy=false;update()}
}
function clear(){
  revision++;
  $("rows").replaceChildren();
  $("shank").replaceChildren(new Option("All",""));
  $("coverage").textContent="";
  update();
}
async function inspect(){
  clear();
  const current=revision;
  $("coverage").textContent="Reading session metadata…";
  const result=await api("inspect",values());
  if(current!==revision)return;
  for(const v of result.shanks) $("shank").add(new Option("Shank "+v,v));
  for(const r of result.rows){
    const row=$("rows").insertRow(),label=document.createElement("label"),cb=document.createElement("input");
    cb.type="checkbox";cb.checked=r.good>0;cb.value=r.date;cb.disabled=!r.good;
    label.append(cb,r.date.slice(0,4)+"-"+r.date.slice(4,6)+"-"+r.date.slice(6));
    row.insertCell().append(label);
    for(const k of ["good","sites","correct"])row.insertCell().textContent=r[k];
  }
  $("coverage").textContent=result.sites+" sites shared by all listed dates. Shared sites are recalculated for the selected dates at run time.";
}
async function scan(){
  clear();
  const current=revision;
  $("selection").hidden=true;
  const res=await api("rats",values());
  if(current!==revision)return;
  $("rat").replaceChildren(...Object.entries(res.rats).map(([rat,n])=>new Option(rat+" · "+n+" dates",rat)));
  $("selection").hidden=false;
  await inspect();
}
$("folder").oninput=()=>{clear();$("selection").hidden=true};
$("folder").onkeydown=e=>{if(e.key==="Enter"){e.preventDefault();work(scan)}};
$("rat").onchange=()=>work(inspect);
$("scan").onclick=()=>work(scan);
$("rows").onchange=update;
$("toggleAll").onclick=()=>{
  const on=!dates().length;
  for(const cb of $("rows").querySelectorAll("input:not(:disabled)"))cb.checked=on;
  update();
};
for(const btn of document.querySelectorAll("[data-pick]"))btn.onclick=()=>work(async()=>{
  const id=btn.dataset.pick,{path}=await api("picker",{file:["behavior","reference"].includes(id)});
  if(path){$(id).value=path;if(id==="folder")await scan()}
});
$("mode").onchange=()=>{
  const mode=$("mode").value;
  $("csv").hidden=mode!=="csv";
  $("explain").textContent={raw:"Use correct presses, correct releases and valve onsets. Missing event blocks disable behavioral features for the entire run.",
    csv:"The CSV can include multiple rats. Event times must use the same millisecond clock as the spikes. Incomplete event blocks disable behavioral features.",
    off:"Use autocorrelograms and multichannel waveforms. No trial file is required."}[mode];
};
$("mode").onchange();
function render(s){
  clearTimeout(timer);
  active=s.state==="running";update();
  if(s.state==="idle")return;
  $("last").textContent=active?"Current run":"Latest run";
  $("state").className=s.state;
  $("state").textContent=({running:"Running",complete:"Complete",failed:"Stopped",unknown:"Check log"})[s.state];
  $("msg").textContent=s.state==="complete"?s.rat+" · "+s.sessions+" sessions":s.message;
  $("metrics").replaceChildren();
  $("compare").hidden=true;
  $("checks").hidden=$("viewer").hidden=!s.qc;
  if(s.qc){
    const c=s.qc;
    $("checks").textContent="Waveforms · "+c.screened+" checked, "+c.eligible+" eligible. "+c.repaired+" repairs in "+c.units+" recordings. "+c.review+" dips left for review.";
  }
  if(s.state==="complete"){
    for(const [n,label] of [[s.units,"Recordings"],[s.sites,"Shared sites"],[s.repeated,"Multi-session tracks"],[s.singletons,"Singletons"]]){
      const el=document.createElement("div"),v=document.createElement("strong");
      v.textContent=n;el.append(v,label);$("metrics").append(el);
    }
    let note=s.peth?"Used behavioral responses for motion estimation.":"Behavioral responses omitted. Used waveforms and autocorrelograms.";
    if(s.max_lag_samples!=null) note+=" Waveform correlation · "+(s.max_lag_samples?"best lag within ±"+s.max_lag_samples+" samples.":"zero lag.");
    const r=s.reference;
    if(r)note+=" On "+r.common+" shared units, "+r.both+" pairs agree, "+r.only_python+" occur only in pyDANT and "+r.only_reference+" only in the reference. See ReferencePairs.csv.";
    $("compare").textContent=note+(s.comparison_warning?" Reference unavailable. "+s.comparison_warning:"");
    $("compare").hidden=false;
  }
  $("saved").hidden=!s.path;$("path").textContent=s.path||"";
  $("log").textContent=s.log||"";
  if(active||s.state==="unknown")timer=setTimeout(poll,1800);
}
async function poll(){
  try{render(await api("status"))}catch(e){error("Cannot reach the local server. Reopen DANT App to check progress.")}
}
$("setup").onsubmit=e=>{
  e.preventDefault();
  if($("go").disabled)return;
  work(async()=>{
    render(await api("run",{...values(),dates:dates(),ci:$("ci").checked}));
    $("last").scrollIntoView({block:"nearest"});
  });
};
$("viewer").onclick=()=>work(()=>api("viewer"));
$("reveal").onclick=()=>work(()=>api("show"));
$("copy").onclick=()=>work(async()=>{
  await navigator.clipboard.writeText($("path").textContent);
  $("copy").textContent="Copied";
  setTimeout(()=>$("copy").textContent="Copy path",1600);
});
work(async()=>{const s=await api("settings");$("output").placeholder=s.output;$("engine").textContent=s.engine;
  const lag=$("max_lag_samples"), help=$("lagHelp");
  if(s.max_lag_samples==null){
    help.textContent="This pyDANT version has no selectable waveform lag.";
  }else{
    lag.replaceChildren();
    for(const n of new Set([2,1,0,s.max_lag_samples])){
      const label=n?"Best lag · ±"+n+(n===1?" sample":" samples"):"Zero lag · full waveform";
      lag.add(new Option(label,String(n)));
    }
    lag.value=String(s.max_lag_samples);
    lag.disabled=false;
    help.textContent="One time shift applies to all sites in a pair. Zero lag reproduces the original comparison.";
  }
  await poll()});
