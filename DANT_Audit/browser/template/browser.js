"use strict";
const icon=(paths,filled=false)=>`<svg width="18" height="18" viewBox="0 0 24 24" fill="${filled?'currentColor':'none'}" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${paths}"/></svg>`;
const symbols={menu:'M3 4h18v16H3z M9 4v16',lens:'M17 10a7 7 0 1 1 -14 0a7 7 0 1 1 14 0M15 15l6 6',
  prev:'M20 12H4m7-7-7 7 7 7',next:'M4 12h16m-7-7 7 7-7 7',swap:'M3 8H21L16 3M21 16H3L8 21',
  star:'M12 2l3 6.6 7 .9-5.2 5 1.4 7L12 18l-6.2 3.5 1.4-7L2 9.5l7-.9z',
  note:'M5 3h14v12l-6 6H5z M13 21v-6h6M8 7h8M8 11h5'};
for(const [id,path] of Object.entries(symbols))$(id).innerHTML=icon(path);
const press=(el,active)=>el.setAttribute('aria-pressed',String(active));
const syncSegment=(id,key,value)=>$(id).querySelectorAll('button').forEach(b=>press(b,b.dataset[key]===String(value)));
const sortNames={score:'Pilot score',dist:'Distance',wave:'Waveform r',psth:'PSTH r',date:'Date',hz:'Rate',ch:'Channel',y:'Probe Y'};
const app={i:0,j:null,view:'candidates',target:'solo',variant:0,v:null,list:[],position:-1,shown:90,busy:0};
const skey='m2-pair-review-v1-'+C.rat;
let reviews={},stored=true;
function storeStatus() {
  const n=Object.keys(reviews).length;
  $('storage').textContent=stored?`${count(n)} saved locally`:'Local saving unavailable. Export before closing.';
  $('storage').classList.toggle('error',!stored);
}
try {
  reviews=JSON.parse(localStorage.getItem(skey)||'{}');
  localStorage.setItem(skey,JSON.stringify(reviews));
} catch {stored=false;}
function saveReviews() {
  try {localStorage.setItem(skey,JSON.stringify(reviews));stored=true;}catch{stored=false;}
  storeStatus();
}
function reviewKey(i,j){return [U[i].name,U[j].name].sort().join('|');}
function review(i=app.i,j=app.j){return j==null?{}:reviews[reviewKey(i,j)]||{};}
function reviewControls() {
  const r=review();
  $('review').hidden=app.j==null;
  press($('star'),!!r.star);
  $('star').innerHTML=icon(symbols.star,!!r.star);
  press($('note'),!!r.note);
  syncSegment('decision','d',r.decision||'');
  if(document.activeElement!==$('memo'))$('memo').value=r.note||'';
}
function mark(field,value){
  const {i,j}=app;if(j==null || !app.v)return;
  const key=reviewKey(i,j), old=review();
  const r={a:old.a||U[i].name,b:old.b||U[j].name,star:false,note:'',decision:'',...old,
           [field]:value,date:new Date().toISOString()};
  if(r.star||r.note.trim()||r.decision)reviews[key]=r;else delete reviews[key];
  saveReviews();reviewControls();refreshList(false);$('pairNote').hidden=true;
}
function csvCell(s) {return '"'+String(s??'').replaceAll('"','""')+'"';}
function exportReviews() {
  const rows=[['UnitA','UnitB','DANT_A','DANT_B','Decision','Reviewer','Evidence','ReviewDate','Starred','ClusterID_A','ClusterID_B']];
  for(const r of Object.values(reviews)){
    const a=U[names.get(r.a)],b=U[names.get(r.b)];
    if(a && b)rows.push([r.a,r.b,a.track,b.track,r.decision,r.reviewer||'',r.note,r.date,Number(r.star),a.cluster,b.cluster]);
  }
  const csv=rows.map(row=>row.map(csvCell).join(',')).join('\r\n')+'\r\n';
  const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
  link.download=C.rat+'_identity_reviews.csv';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000);
}
function parseCSV(text) {
  const out=[];let row=[],value='',quoted=false;
  for(let i=0;i<text.length;i++){
    const c=text[i];
    if(c==='"') {
      if(quoted && text[i+1]==='"'){value+='"';i++;}else quoted=!quoted;
    }else if(!quoted && c===','){row.push(value);value='';}
    else if(!quoted && (c==='\n' || c==='\r')) {
      if(row.length||value)out.push([...row,value]);row=[];value='';
    }else value+=c;
  }
  if(quoted)throw Error('Unclosed CSV quote');
  if(row.length||value)out.push([...row,value]);
  return out;
}
async function importReviews() {
  const file=$('file').files[0];if(!file)return;
  try {
    const [cols,...rows]=parseCSV((await file.text()).replace(/^\uFEFF/,''));
    if(!['UnitA','UnitB','Decision','Evidence'].every(f=>cols?.includes(f)))throw Error('Select a browser review CSV.');
    const additions={};let skipped=0;
    for(const line of rows) {
      const get=k=>line[cols.indexOf(k)]||'',a=get('UnitA'),b=get('UnitB');
      const i=names.get(a),j=names.get(b),decision=get('Decision'),star=/^(true|1|yes)$/i.test(get('Starred'));
      if(i==null||j==null||i===j||!['','Same','Different','Unsure'].includes(decision)||
          !(decision||star||get('Evidence').trim())){skipped++;continue;}
      const key=reviewKey(i,j);
      if(reviews[key]||additions[key]){skipped++;continue;}
      additions[key]={a,b,star,note:get('Evidence'),date:get('ReviewDate'),reviewer:get('Reviewer'),decision};
    }
    Object.assign(reviews,additions);saveReviews();reviewControls();refreshList(false);$('pairNote').hidden=true;
    alert(`Imported ${Object.keys(additions).length} reviews. Skipped ${skipped} existing or invalid entries.`);
  }catch(e){alert(e.message);}
  $('file').value='';
}
function compareRows(sort) {
  const column={score:2,dist:3,wave:4,psth:5}[sort];
  return (r,s)=>{
    if(sort==='date')return r[0]-s[0]||r[1]-s[1];
    if(r[column]==null || s[column]==null) return Number(r[column]==null)-Number(s[column]==null)||r[3]-s[3];
    return (sort==='dist'?1:-1)*(r[column]-s[column])||r[3]-s[3];
  };
}
function matchQuery(u,tokens){
  return tokens.every(part=>{
    if(/^dant:\d+$/.test(part))return +part.slice(5)===u.track;
    if(/^cluster:\d+$/.test(part))return +part.slice(8)===u.cluster;
    if(/^ch\d+$/.test(part))return +part.slice(2)===u.ch;
    if(/^u\d+$/.test(part))return +part.slice(1)===u.unit;
    return u.name.toLowerCase().includes(part);
  });
}
function filtered() {
  const {view,i,j}=app, day=$('day').value, sort=$('sort').value;
  const tokens=$('query').value.trim().toLowerCase().split(/\s+/);
  if(view==='units') {
    const ids=day?C.sessions[day].ids:allIDs;
    const avoid=app.target==='a'?j:app.target==='b'?i:null;
    return ids.filter(id=>id!==avoid && matchQuery(U[id],tokens)).sort((l,r)=>{
      const a=U[l],b=U[r];
      if(sort==='y')return b.xy[app.variant][1]-a.xy[app.variant][1];
      if(sort==='ch')return a.ch-b.ch||l-r;
      if(sort==='hz')return b.hz-a.hz;
      return a.date.localeCompare(b.date)||a.ch-b.ch||a.unit-b.unit;
    }).map(n=>[n,null]);
  }
  const selected=$('reviewFilter').value, rel=$('relation').value;
  const data=view==='candidates'?C.candidates:view==='dant'?window.dantLinks:neighbors(i,day);
  return data.filter(([a,b])=>{
    if(view!=='nearby' && day && U[a].date!==day && U[b].date!==day)return false;
    if(view==='nearby'){
      const same=U[a].track===U[b].track;
      if((rel==='same'&&!same)||(rel==='different'&&same)||(rel==='flag'&&!candidateRanks.has(keyOf(a,b))))return false;
    }
    if(!matchQuery(U[b],tokens) && (view==='nearby'||!matchQuery(U[a],tokens)))return false;
    if(!selected)return true;
    const r=review(a,b);
    return selected==='new'?!r.decision:selected==='note'?!!r.note:selected==='star'?r.star:r.decision===selected;
  }).sort(compareRows(sort));
}
const allIDs=U.map((_,i)=>i);
function configureDates(requested) {
  const near=app.view==='nearby';
  const dates=near?byDate.get(U[app.i].date)||[]:days;
  $('day').innerHTML=(near?'':option('','All sessions'))+dates.map(d=>option(d,dm(d)+', '+d.slice(0,4))).join('');
  if(dates.includes(requested))$('day').value=requested;
  else if(near && dates.length)$('day').value=dates.at(-1);
}
function changeView(view,requested,query='',target=null){
  app.view=view;
  $('listHelp').innerHTML={
    candidates:'<b>Adjacent-session screen</b> · DANT kept these pairs separate. Review each proposed link.',
    dant:'<b>Original DANT links</b> · The two recordings already share a track. No edit is proposed.',
    nearby:'A stays fixed. Choose a comparison date and check the source label on each row.',
    units:'Select A, B or Single unit. Search by date, channel, DANT track or full unit name.'
  }[view];
  if(target)app.target=target;
  syncSegment('views','view',view);syncSegment('target','t',app.target);
  const units=view==='units',near=view==='nearby';
  $('targetRow').hidden=!units;$('criteria').hidden=units;$('anchor').hidden=!near;$('relation').hidden=!near;
  $('sort').innerHTML=(units?['date','ch','hz','y']:['score','dist','wave','psth','date']).map(k=>option(k,sortNames[k])).join('');
  if(view==='dant')$('sort').value='date';
  $('reviewFilter').value='';$('relation').value='';$('query').value=query;
  configureDates(requested||U[app.j]?.date && near && U[app.j].date);
  refreshList(true);
  if(innerWidth<=830)$('workspace').classList.remove('folded');
}
function entry(i,k) {
  const u=U[i];
  return `<span class="entry">${dot(k)}<span class="muted">${dm(u.date)}</span><b>Ch${u.ch}</b> U${u.unit}</span>`;
}
function itemHTML(row,pos) {
  const [i,j,score,dist,w,p]=row,a=U[i],b=U[j],sort=$('sort').value;
  let body='',side='',label='';
  if(app.view==='units'){
    body=`<span class="entry"><span class="muted">${dm(a.date)}</span><b>Ch${a.ch}</b> U${a.unit}</span>
         <span class="small">${C.inferred?'Exported track '+a.cluster:'DANT '+a.track+' · Cluster '+a.cluster}</span>`;
    side=sort==='y'?fmt(a.xy[app.variant][1],0)+' µm':fmt(a.hz,1)+' Hz';label=a.name;
  } else {
    const r=review(i,j),status=[r.star?'★':'',r.decision,r.note?'✎':''].filter(Boolean).join(' ');
    body=app.view!=='nearby'?entry(i,0)+entry(j,1):entry(j,1)+
      `<span class="small">Track ${b.track} · ${fmt(dist,1)} µm</span>${relationTag(i,j)}`;
    const value=sort==='wave'?w:sort==='psth'?p:score;
    side=(app.view==='dant'&&sort==='date'?'#'+a.track:sort==='dist'?fmt(dist,1)+' µm':fmt(value))+(status?`<small>${esc(status)}</small>`:'');
    label=`${a.name} / ${b.name} · waveform r ${fmt(w)}, PSTH r ${fmt(p)}, corrected distance ${fmt(dist,1)} µm`;
  }
  return `<button class="item" data-position="${pos}" aria-current="${app.position===pos}" title="${esc(label)}">${body}<span class="score">${side}</span></button>`;
}
function refreshList(reveal=true) {
  const el=$('list'),{i,j,view}=app, prior=el.scrollTop;
  $('anchor').textContent=`A fixed · ${dm(U[i].date)} · ${shortName(U[i])}`;
  app.list=filtered();
  const unitTarget=app.target==='b'?j:i;
  app.position=app.list.findIndex(([a,b])=>view==='units'?a===unitTarget:j!=null && keyOf(a,b)===keyOf(i,j));
  const n=app.list.length;
  if(reveal) {
    app.first=(view==='units'||view==='dant')?Math.max(0,Math.floor(Math.max(0,app.position-40)/120)*120):0;
    app.shown=(view==='units'||view==='dant')?app.first+240:Math.max(90,app.position+35);
  }
  $('listcount').textContent=count(n)+(view==='units'?' unit':' pair')+(n===1?'':'s');
  const sort=$('sort').value;
  $('sortkey').textContent=view==='units'?(sort==='y'?'Probe Y':'Mean rate'):(sort==='date'?(view==='dant'?'DANT ID':'Pilot score'):sortNames[sort]);
  el.innerHTML=n?(app.first?'<button id="earlier">Previous results</button>':'')+app.list.slice(app.first,app.shown).map((r,n)=>itemHTML(r,n+app.first)).join(''):'<p class="empty">No matches. Try another date or clear the filters.</p>';
  if(n>app.shown)el.insertAdjacentHTML('beforeend','<button id="more">Load more</button>');
  $('counter').textContent=n?`${app.position<0?'—':count(app.position+1)} of ${count(n)}`:'No results';
  $('prev').disabled=app.position<=0;
  $('next').disabled=!n||app.position===n-1;
  el.scrollTop=prior;
  if(reveal){
    const active=el.querySelector('[aria-current=true]');
    if(active){
      const bound=el.getBoundingClientRect(),box=active.getBoundingClientRect();
      if(box.top<bound.top||box.bottom>bound.bottom)el.scrollTop+=box.top-bound.top-(el.clientHeight-box.height)/2;
    }else el.scrollTop=0;
  }
}
function choose(n) {
  if(!app.list[n])return;
  const [i,j]=app.list[n];
  if(app.view!=='units')selectPair(i,j);
  else if(app.target==='a')selectPair(i,app.j);
  else if(app.target==='b')selectPair(app.i,i);
  else selectPair(i,null);
  if(innerWidth<=830)$('workspace').classList.add('folded');
}
function step(n) {choose(app.position+n);}

function unitHeader(rec,k) {
  const id=k?'b':'a',el=$(id);
  if(!rec){
    el.innerHTML='<button id="addB">+ Compare with a second unit</button>';
    $('addB').onclick=()=>changeView('units',null,'','b');
    return;
  }
  const {u}=rec;
  el.innerHTML=`<div class="unitName color${k}">${dot(k)} <span>${k?'B':'A'} · ${esc(u.name)}</span><button class="plain edit" title="Select another unit">Change</button></div>
    <div class="unitLabel"><button class="track" title="Show all units from this DANT track">${C.inferred?'Exported track':'DANT'} ${u.track}</button>${C.inferred?'':'<span>Cluster '+u.cluster+'</span>'}<span>Shank ${u.shank}</span><span title="${count(u.spikes)} spikes">${fmt(u.hz,1)} Hz</span></div>`;
  el.querySelector('.edit').onclick=()=>{changeView('units',u.date,'',id);$('query').focus();};
  el.querySelector('.track').onclick=()=>changeView('units',null,'dant:'+u.track,k?'a':'b');
}
function showMatch(v) {
  const {a,b,record}=v, el=$('match');
  if(!b){el.innerHTML='<strong>Single unit</strong> · '+count(a.u.spikes)+' spikes';return;}
  const rank=candidateRanks.get(keyOf(a.id,b.id));
  const label=rank?'Suggestion '+rank+' / '+C.candidates.length:a.u.track===b.u.track?'Track '+a.u.track:record?'Nearby pair':'Manual comparison';
  let extra=record?`<span title="0.65 × corrected waveform r + 0.35 × matched PSTH r">Pilot score <strong>${fmt(record[2])}</strong></span>`:'<span>Outside the adjacent-session screen</span>';
  if(record && record[9]!=null)extra+=` <span title="Rank among different-ID matches in each opposing session">Ranks ${record[9]} / ${record[10]}</span>`;
  el.innerHTML=`<strong>${label}</strong><span class="soft">|</span>${extra} <button class="plain" id="solo">A only</button>`;
  $('solo').onclick=()=>{app.target='solo';syncSegment('target','t','solo');selectPair(a.id,null);};
}
function redraw() {
  if(!app.v || $('content').hidden)return;
  hideTip();
  const focus=drawWaves(app.v);drawRates(app.v);drawMap(app.v,focus);drawAlternatives(app.v);
}
function drawSelection() {
  app.v=compare(app.i,app.j,app.variant);
  const v=app.v;
  $('message').hidden=true;$('content').hidden=false;
  unitHeader(v.a,0);unitHeader(v.b,1);
  $('swap').hidden=!v.b;
  showMatch(v);showOrigin(v);reviewControls();showActiveChain();
  $('checkPair').hidden=!v.b;
  if($('pairNote').dataset.pair!==keyOf(app.i,app.j))$('pairNote').hidden=true;
  syncSegment('mode','mode',app.variant);
  refreshList(true);
  redraw();
}
function hashFor(i,j) {return '#'+U[i].name+(j==null?'':'~'+U[j].name);}
function parseHash(){
  const [a,b]=location.hash.slice(1).split('~');
  if(!names.has(a)||b&&(!names.has(b)||a===b))return null;
  return [names.get(a),b?names.get(b):null];
}
async function selectPair(i,j,updateHash=true){
  if(!U[i]||i===j||j!=null&&!U[j])return;
  const seq=++app.busy;
  hideTip();$('notes').hidden=true;
  app.i=i;app.j=j;app.v=null;
  if(app.view==='nearby')configureDates(U[j]?.date || $('day').value);
  const day=U[i].date,other=U[j]?.date;
  $('waveStyle').innerHTML='';
  $('psthStyle').dataset.user='pool';
  $('psthStyle').innerHTML='';
  $('main').scrollTop=0;
  if(updateHash && location.hash!==hashFor(i,j))location.replace(hashFor(i,j));
  const timer=setTimeout(()=>{
    if(seq===app.busy){$('message').textContent='Loading session data…';$('message').hidden=false;$('content').hidden=true;}
  },160);
  try{
    await Promise.all([loadDay(day),...(other?[loadDay(other)]:[]),...(byDate.get(day)||[]).map(d=>loadPairIndex(day,d))]);
    if(seq!==app.busy)return;
    drawSelection();
  }catch(e){
    if(seq!==app.busy)return;
    $('message').hidden=false;$('content').hidden=true;$('message').textContent=e.message+' — Check the data folder, then reload.';
    console.error(e);
  }finally{clearTimeout(timer);}
}
function toggleNote(){
  if(app.j==null)return;
  $('notes').hidden=!$('notes').hidden;
  if(!$('notes').hidden)$('memo').focus();
}
function help(){
  $('explanation').innerHTML=`<p><b>1. Check DANT first.</b> A (blue) and B (orange) are the two recordings. An original <b>DANT match</b> has one shared track ID. The DANT matches tab lists adjacent-session links within 500 µm. Click a track ID under the unit name to browse its other recordings.</p>
    <p><b>2. Check the audit.</b> A <b>suggested link</b> connects different DANT IDs. Choose <b>Analyze unmatched units</b> to search for chains across up to three session steps. The default shows links involving a single-session track. Choose <b>All separate tracks</b> to include fragmented multi-day tracks. Change the filters and click <b>Run analysis</b>. A proposed chain is a hypothesis. Inspect any overlapping dates before considering a change.</p>
    <p><b>3. Compare the evidence.</b> Top 10 sites shows shared contacts first, ordered by summed peak-to-peak amplitude. If fewer than ten are shared, A or B indicates a single recording. Check the probe location and PSTHs, then look for a better partner in Nearby.</p>
    <p><b>Check this pair</b> explains the two selected recordings, even if the chain list represents their tracks with a different pair. For same-session recordings, it reports spike-time coincidences.</p>
    <p><b>Waveform history</b> shows A’s original track, B’s track, both or a proposed chain. Choose a reference day and compare the same ten physical sites in raw and drift-corrected views. Raw full path shows the sites traversed over time. Click a date to change the reference or use Compare to open two days.</p>
    <p><b>Look for overlapping dates.</b> When both tracks occur in the same session, a warning links to the two recordings from that day. A convincing pair can still be a poor reason to join two entire tracks.</p>
    <p><b>4. Record your call.</b> Same means one neuron, Different means two, Unsure leaves the question open. Different and Unsure block a join in the next analysis. Same records your judgment without forcing a join. Export reviews to save a CSV.</p>
    <p><b>Audit suggestions</b> lists the ${C.candidates.length} adjacent-session pairs with different DANT IDs, corrected waveform r ≥ ${settings.waveform_threshold} and matched PSTH r ≥ ${settings.psth_threshold}. The review score weights these correlations 65% and 35%. It is a ranking aid. Identities remain open for review.</p>
    <p><b>Nearby</b> holds A fixed and shows neighbors within ${settings.radius_um} µm in the preceding or following recording. Distances, ranks and scores in the list always use corrected coordinates. <b>All units</b> lets you change either unit, inspect one unit or compare any two sessions. Search by full name, date, Ch285, U2, dant:39 or cluster:5621. Click a DANT ID to browse its track.</p>
    <p><b>Waveforms and probe</b> switch together between raw and drift-corrected data. Y is the positive probe coordinate. Corrected Y equals raw Y minus drift. The overview and close-up use different scales. Select <b>Probe layout</b> to see the traces arranged by contact coordinates. The waveform r uses all qualifying shared sites and a lag up to ±${settings.max_lag_samples} samples. Align shifts B for display. A dash means unavailable.</p>
    <p><b>PSTHs</b> show press, trigger and release. Each row uses the same task, cue, foreperiod and extra-tone settings across sessions. The headline r averages valid correlations across events and conditions. Pooled curves include all eligible correct cued trials and are for visual review only. Hover on curves for values.</p>
    <p><b>Keys</b> &nbsp; ← / → or K / J to browse, S to star, N to write notes and / to search. Bookmark the address to reopen a comparison.</p>
    <p><b>Review decisions</b> are local to this browser. Export a CSV for a durable copy. Import restores missing reviews without replacing existing entries. No data or identity assignments are edited.</p>
    <p><a href="README.md" target="_blank" rel="noopener">Methods and reproduction</a></p>`;
  $('guide').showModal();
}
function relationTag(i,j) {
  if(U[i].track===U[j].track)return '<span class="source dant">DANT match</span>';
  if(activeLink(i,j))return '<span class="source audit">Chain review</span>';
  return candidateRanks.has(keyOf(i,j))?'<span class="source audit">Suggested link</span>':'<span class="source quiet">Comparison only</span>';
}
function showOrigin({a,b}){
  const same=b&&a.u.track===b.u.track,flag=b&&candidateRanks.has(keyOf(a.id,b.id));
  $('origin').innerHTML=b?`<div class="originText"><b>${C.inferred?'Exported DANT':'Original DANT'}</b> ${same?'Matched · track '+a.u.track:'Separate tracks · '+a.u.track+' and '+b.u.track}</div><div class="originText"><b>Pilot audit</b> ${flag?'Review as a possible link':same?'Already linked':'Outside pilot list'} </div>${relationTag(a.id,b.id)}`:'';
  $('origin').hidden=!b;
  const tracks=[...new Set([a.u.track,b?.u.track].filter(x=>x!=null))];
  if(b&&!same){
    const at=new Map(U.filter(u=>u.track===a.u.track).map(u=>[u.date,u]));
    const both=U.filter(u=>u.track===b.u.track&&at.has(u.date));
    if(both.length){
      const date=both[0].date;
      const more=both.length>1?' and '+(both.length-1)+' more '+(both.length===2?'date':'dates'):'';
      $('origin').insertAdjacentHTML('beforeend',`<div class="trackOverlap">Both tracks appear on ${dm(date)}${more}. <a href="${hashFor(names.get(at.get(date).name),names.get(both[0].name))}">Compare the two recordings from ${dm(date)}</a> before joining tracks.</div>`);
    }
  }
  $('tracks').innerHTML='<h3>Original DANT tracks</h3><p class="caption">Select a date to inspect that recording.</p>'+tracks.map(t=>{
    const ids=allIDs.filter(i=>U[i].track===t);
    return `<details ${ids.length<16?'open':''}><summary>Track ${t} · ${ids.length} recording${ids.length===1?'':'s'}</summary><div class="chips">${ids.map(i=>`<button data-unit="${i}" title="${esc(U[i].name)}" class="${i===a.id?'blue':i===b?.id?'orange':''}">${dm(U[i].date)}</button>`).join('')}</div></details>`;
  }).join('');
  $('tracks').querySelectorAll('[data-unit]').forEach(button=>button.onclick=()=>{
    const k=+button.dataset.unit;
    if(k===a.id||k===b?.id)selectPair(k,null);
    else selectPair(a.u.track===U[k].track?a.id:b.id,k);
  });
}
function boot(){
  document.title=C.rat+' · dant_audit_agent';
  $('rat').textContent=C.rat;$('scope').textContent=`M2  ·  ${count(U.length)} units  ·  ${days.length} sessions`;
  storeStatus();
  const start=parseHash()||C.anchors[0]||C.candidates[0]?.slice(0,2)||[0,null];
  app.i=start[0];app.j=start[1];
  changeView(start[1]!=null && candidateRanks.has(keyOf(...start))?'candidates':
    start[1]!=null && U[start[0]].track===U[start[1]].track?'dant':'units');
  if(innerWidth<=830)$('workspace').classList.add('folded');
  $('menu').onclick=()=>$('workspace').classList.toggle('folded');
  $('export').onclick=exportReviews;$('import').onclick=()=>$('file').click();$('file').onchange=importReviews;
  $('help').onclick=help;$('closeHelp').onclick=()=>$('guide').close();
  $('star').onclick=()=>mark('star',!review().star);
  $('note').onclick=toggleNote;$('done').onclick=toggleNote;
  $('memo').oninput=()=>mark('note',$('memo').value);
  $('decision').onclick=e=>{
    const d=e.target.dataset.d;if(d)mark('decision',review().decision===d?'':d);
  };
  $('target').onclick=e=>{
    const t=e.target.dataset.t;if(!t)return;
    app.target=t;syncSegment('target','t',t);refreshList();
  };
  const lastPair = {};
  $('views').onclick=e=>{
    const view=e.target.dataset.view;
    if(!view)return;
    if(['candidates','dant'].includes(app.view) && app.position>=0)lastPair[app.view]=[app.i,app.j];
    changeView(view);
    if(!['candidates','dant'].includes(view) || app.position>=0 || !app.list.length)return;
    const current=[app.i,app.j],saved=lastPair[view];
    const next=app.list.find(([a,b])=>saved&&keyOf(a,b)===keyOf(...saved)) ||
      app.list.find(([a,b])=>current.includes(a)||current.includes(b)) || app.list[0];
    selectPair(next[0],next[1]);
  };
  $('mode').onclick=e=>{
    if(!app.v || !e.target.hasAttribute('data-mode'))return;
    app.variant=+e.target.dataset.mode;drawSelection();
  };
  $('swap').onclick=()=>{if(app.j!=null)selectPair(app.j,app.i);};
  $('clear').onclick=()=>changeView(app.view);
  for(const id of ['day','reviewFilter','sort','relation'])$(id).onchange=()=>refreshList();
  $('query').oninput=()=>refreshList();
  $('query').onkeydown=e=>{if(e.key==='Enter'){choose(0);$('query').blur();}};
  $('prev').onclick=()=>step(-1);$('next').onclick=()=>step(1);
  $('list').onclick=e=>{
    const item=e.target.closest('.item');
    if(item)choose(+item.dataset.position);
    else if(e.target.id==='more'){app.shown+=120;refreshList(false);}
    else if(e.target.id==='earlier'){
      const list=$('list'),height=list.scrollHeight;
      app.first=Math.max(0,app.first-120);refreshList(false);
      list.scrollTop+=list.scrollHeight-height;
    }
  };
  $('align').onchange=redraw;$('waveStyle').onchange=redraw;
  $('psthStyle').onchange=()=>{$('psthStyle').dataset.user=$('psthStyle').value;redraw();};
  $('main').onscroll=hideTip;
  window.addEventListener('hashchange',()=>{
    const ids=parseHash();if(ids && (ids[0]!==app.i||ids[1]!==app.j)){
      if(ids[1]!=null && candidateRanks.has(keyOf(...ids)) && app.view==='dant')changeView('candidates');
      selectPair(...ids,false);
    }
  });
  document.addEventListener('keydown',e=>{
    if(document.querySelector('dialog[open]')||e.ctrlKey||e.altKey||e.metaKey)return;
    if(e.key==='Escape'){if(!$('notes').hidden)toggleNote();else document.activeElement.blur();return;}
    if(['SELECT','TEXTAREA','INPUT'].includes(e.target.tagName))return;
    if(e.key==='ArrowLeft'||e.key.toLowerCase()==='k')step(-1);
    else if(e.key==='ArrowRight'||e.key.toLowerCase()==='j')step(1);
    else if(e.key.toLowerCase()==='s')$('star').click();
    else if(e.key.toLowerCase()==='n')toggleNote();
    else if(e.key==='/'){$('workspace').classList.remove('folded');$('query').focus();}
    else if(e.key==='?')help();
    else return;
    e.preventDefault();
  });
  let resizeTimer,lastWidth=0;
  const schedule=()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(redraw,80);};
  new ResizeObserver(entries=>{
    const width=entries[0].contentRect.width;
    if(width!==lastWidth){lastWidth=width;schedule();}
  }).observe($('main'));
  window.addEventListener('resize',schedule);
  matchMedia('(max-width:830px)').addEventListener('change',e=>$('workspace').classList.toggle('folded',e.matches));
  selectPair(...start);
}
// agent.js binds the cross-session controls before starting the unit browser.
