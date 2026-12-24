'use strict';
const $=id=>document.getElementById(id);
const fmt=n=>Number(n).toLocaleString('en-US');
const fixed=(v,n=3)=>v===''||v==null?'—':Number(v).toFixed(n);
const stamp=date=>new Date(date).toLocaleString('en-GB',{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'});
const esc=v=>String(v??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const qs=new URLSearchParams(location.search);
const rat=qs.get('rat');
if(location.port==='8768'){
  $('port').hidden=false;
  $('port').textContent='You are on port 8768. Reviews are stored per port. To bring in prior decisions, export reviews on 8767 and import the CSV in a pair view here.';
}
const filters=['search','gap','rule','decision'];
const limit=40;
let roster,timer,active,all=[],run,shown=[],page=0;
const reviewKey='m2-pair-review-v1-'+rat;
const decisions=new Set(['Same','Different','Unsure']);
const ref=(r,k)=>'/?rat='+encodeURIComponent(r)+'&run='+encodeURIComponent(k);
function alertUser(e){
  $('notice').textContent=e.message||String(e);
  $('notice').hidden=false;
}
async function api(url,options){
  const res=await fetch(url,options);
  if(!res.ok)throw Error((await res.json()).error||'Request failed');
  return res.json();
}
let chosen=null,proof=null;
const keys=['ephys','prepared','features'];
const view=qs.get('view');
for(const el of document.querySelectorAll('.avatar'))el.append(document.querySelector('.brand svg').cloneNode(true));
$('newAudit').onclick=()=>location.assign('/?view=recompute');
$('useAudit').onclick=()=>location.assign('/?view=saved');
$('change').onclick=()=>location.assign('/?view=recompute');
const chooseURL=r=>'/?view=recompute&animal='+encodeURIComponent(r);
function statusText(r,data){
  const running=data.job?.name===r.name;
  return '<span class="tag '+(running?'running':r.status)+'">'+
    (running?'Running':r.status==='ready'?'Full screen saved':r.status==='stale'?'Check inputs':'Pilot only')+'</span>';
}
function begin(data){
  $('begin').hidden=false;
  const n=data.rats.filter(r=>r.status==='ready').length;
  $('previewText').textContent=data.job?data.job.name+' is running. Use existing audit to view progress.':
    n+' of '+data.rats.length+' rats have saved all-session results. The pilot covers adjacent sessions.';
  $('listPreview').innerHTML=data.rats.map(r=>'<div><b>'+esc(r.name)+'</b><span>'+r.sessions+' sessions</span><span>'+fmt(r.pilot)+' pilot pairs</span>'+statusText(r,data)+'</div>').join('');
  clearTimeout(timer);timer=setTimeout(refresh,data.job?1300:20000);
}
function invalidate(){
  proof=null;
  $('checked').hidden=true;
  $('calculate').hidden=true;
  $('check').disabled=false;
}
function restore(){
  for(const k of keys)$(k).value=chosen.paths[k];
  invalidate();
}
function wizard(data){
  $('recompute').hidden=false;
  chosen=data.rats.find(r=>r.name===qs.get('animal'));
  if(data.job){
    $('message').innerHTML=esc(data.job.name)+' · '+esc(data.job.message)+' · <a href="/?view=saved">View progress</a>';
    $('chooseRat').hidden=true;
    return;
  }
  if(!chosen){
    $('chooseRat').innerHTML=data.rats.map(r=>'<button type="button" data-choice="'+esc(r.name)+'"><b>'+esc(r.name)+'</b><small>'+
          fmt(r.sessions)+' sessions · '+fmt(r.records)+' units</small>'+statusText(r,data)+'</button>').join('');
    $('chooseRat').onclick=e=>{const b=e.target.closest('[data-choice]');if(b)location.assign(chooseURL(b.dataset.choice));};
    return;
  }
  $('chooseRat').hidden=true;
  $('locations').hidden=false;
  $('selectedRat').textContent=chosen.name+' · '+chosen.sessions+' sessions';
  $('fileQuestion').textContent='Where are the files for '+chosen.name+'?';
  restore();
}
for(const key of keys)$(key).oninput=invalidate;
$('resetPaths').onclick=restore;
function sourceRequest(action,req){
  return api('/r/'+encodeURIComponent(chosen.name)+'/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Audit':'pair'},body:JSON.stringify(req)});
}
$('fileForm').onsubmit=async e=>{
  e.preventDefault();invalidate();
  $('notice').hidden=true;
  const paths=Object.fromEntries(keys.map(k=>[k,$(k).value]));
  $('check').textContent='Checking files…';
  $('check').disabled=true;
  try{
    const p=await sourceRequest('screen-files',{paths});
    if(keys.some(k=>$(k).value!==paths[k]))return;
    $('checked').hidden=false;
    $('fileStatus').textContent=p.ok?'The inputs match. Ready to run?':'Please check these files';
    $('checklist').innerHTML=p.checks.map(v=>'<span class="tag '+(v.missing.length?'stale':'')+'">'+
      esc(v.label)+' · '+(v.count-v.missing.length)+' / '+v.count+'</span>').join('');
    const missing=p.checks.flatMap(v=>v.missing.slice(0,4));
    $('ready').textContent=p.ok?'I found '+fmt(p.units)+' recordings. I’ll recheck the adjacent pilot and compare all '+fmt(p.date_pairs)+
      ' session pairs using drift-corrected distance.'+(chosen.runs.length?' This creates a new run and keeps your earlier results.':''):
      p.error+(missing.length?' Missing or unreadable files include '+missing.join(', ')+'.':'');
    document.querySelector('.dest').hidden=!p.ok;
    $('savePath').textContent=roster.destination+'/'+chosen.name+'/';
    $('calculate').hidden=!p.ok;
    if(p.ok){
      proof=p.token;
      $('calculate').disabled=false;
      $('calculate').textContent=(chosen.runs.length?'Redo screen for ':'Run screen for ')+chosen.name;
    }
    $('checked').scrollIntoView({block:'nearest',behavior:'smooth'});
  }catch(err){alertUser(err);$('notice').scrollIntoView({block:'nearest'});}
  finally{$('check').disabled=false;$('check').textContent='Check files';}
};
$('calculate').onclick=async()=>{
  if(!chosen||!proof)return;
  $('calculate').disabled=true;
  try{
    await sourceRequest('screen-job',{action:chosen.runs.length?'redo':'start',previous:chosen.runs[0]?.run,token:proof});
    location.replace('/?view=saved&running='+encodeURIComponent(chosen.name));
  }catch(e){
    invalidate();alertUser(e);$('notice').scrollIntoView({block:'nearest'});
  }
};

// Count original Step 4 UnitIDs once. Replaying without votes gives a separate
// automatic baseline, including recordings restored by a manual veto.
function retained(rows,s){
  return rows.reduce((n,r)=>n+Number(!s.states.get(r.name)?.removed),0);
}
function localPost(action,body){
  return api('/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Audit':'pair'},body:JSON.stringify(body)});
}
const saveKey='dant-last-curation-'+location.port;
let saving=false,lastSave=null;
function canFinalize(c){
  return c?.kept>0&&c.needed===0&&c.pending===0&&c.conflicts===0;
}
function showSaveLocation(data){
  if(saving||view==='recompute')return;
  const status=$('saveStatus'),start=!rat&&view!=='saved';
  const file=data.finalCSV;
  if(start&&!file)return;
  try{lastSave=JSON.parse(localStorage.getItem(saveKey)||'null')||lastSave;}catch{}
  let complete=false,matches=false;
  if(!start&&populationAudit.data&&data.finalPath){
    try{
      complete=canFinalize(populationTotals(data).total);
      if(file&&!file.error&&file.selection===populationAudit.data.token){
        const s=populationAudit.allRats();
        matches=file.mask===populationAudit.data.rows.map(r=>s.states.get(r.name)?.removed?'0':'1').join('');
      }
    }catch{} // The review table reports unavailable inputs separately.
  }
  for(const b of document.querySelectorAll('.saveCuration')){
    b.textContent=complete?'Save final CSV':'Save curation CSV';
    b.title=complete?'Update the all-rat figure CSV and save a dated copy with the full audit':
      'Save a dated snapshot for all rats. The final figure CSV stays unchanged.';
    b.dataset.final=complete?'yes':'no';
  }
  status.hidden=false;
  const path=file?.file||data.finalPath||lastSave?.file||data.saveDirectory;
  if(!path){status.textContent='Restart the local audit server to save CSV files.';return;}
  let info='Final CSV destination · All rats',note=complete?'Click Save final CSV to write the figure input and a dated backup.':
    'Save curation CSV writes a dated copy. Save final CSV becomes available when decisions, pending votes and groups are resolved.';
  if(file?.error){
    info='Check final CSV';note=file.error;
  }else if(file){
    info='Final CSV for figures · '+fmt(file.kept)+' units · All rats · '+stamp(file.saved);
    note=start?'Open the saved audit to review or update this file.':
      (matches?'Saved UnitIDs match this selection.':'The current selection differs from the saved CSV.')+
      (complete?' Each final save keeps a dated backup.':' A draft save leaves the final CSV unchanged.');
    if(file.outside)note+=' '+fmt(file.outside)+' retained units were outside the audit catalogs.';
  }else if(!data.finalPath){
    info='Curation CSV · All rats';note='Save curation CSV writes a dated copy to disk.';
  }
  const draft=lastSave?.file&&!lastSave.final&&(!file||lastSave.saved>file.saved);
  status.innerHTML='<div><b>'+esc(info)+'</b><code>'+esc(path)+'</code><small>'+esc(note)+'</small>'+
    (draft?'<small>Last dated save · '+fmt(lastSave.kept)+' kept</small><code>'+esc(lastSave.file)+'</code>':'')+
    '</div><button type="button" id="copyCsvPath">Copy CSV path</button><button type="button" id="copyCsvFolder">Copy folder path</button>';
  function copy(b,value){
    b.onclick=async()=>{try{await navigator.clipboard.writeText(value);b.textContent='Copied';}
                         catch{b.textContent='Select the path to copy';}};
  }
  copy($('copyCsvPath'),path);copy($('copyCsvFolder'),data.saveDirectory||path.slice(0,path.lastIndexOf('/')));
}
async function saveCuration(event){
  if(saving||!roster)return;
  const status=$('saveStatus'),buttons=document.querySelectorAll('.saveCuration');
  buttons.forEach(b=>b.disabled=true);
  saving=true;status.hidden=false;status.textContent='Saving and checking all selected units…';
  try{
    const {data,s}=screeningData(roster);
    const final=event.currentTarget.dataset.final==='yes'&&canFinalize(data.counts['All rats']);
    const result=await localPost('save-curation',{screening:data,ledger:populationAudit.csvText(false,s),final});
    if(result.final)roster.finalCSV=result.final;
    lastSave=result;
    try{localStorage.setItem(saveKey,JSON.stringify(result));}catch{}
    saving=false;
    showSaveLocation(roster);
  }catch(e){
    status.textContent='CSV save failed. '+e.message;
  }finally{
    saving=false;buttons.forEach(b=>b.disabled=false);
    status.scrollIntoView({block:'nearest'});
  }
}
document.querySelectorAll('.saveCuration').forEach(b=>b.onclick=saveCuration);
function heatButton(name){
  const label=name==='all'?'All rats heatmap':'Heatmap';
  return '<button type="button" class="heatButton" data-heat="'+esc(name)+'" aria-label="Population heatmap for '+
    esc(name==='all'?'all rats':name)+'">'+label+'</button>';
}
let heatScope,heatSequence=0;
function openHeatmap(name){
  heatScope=name;
  $('psthRef').value='original';
  $('psthDialog').showModal();
  drawHeatmap();
}
$('home').addEventListener('click',e=>{
  const button=e.target.closest('[data-heat]');
  if(button)openHeatmap(button.dataset.heat);
});
$('psthRun').onclick=drawHeatmap;
$('psthRef').onchange=drawHeatmap;
async function drawHeatmap(){
  const seq=++heatSequence,scope=heatScope,all=scope==='all',ref=$('psthRef').value;
  const status=$('psthState'),image=$('psthImage'),links=$('psthLinks');
  $('psthTitle').textContent=(all?'All rats':scope)+' · Population PSTH';
  image.hidden=true;links.replaceChildren();$('psthFolder').textContent='';
  $('psthRef').disabled=$('psthRun').disabled=true;
  try{
    const p=populationAudit,m=p.data,s=p.allRats(),auto=p.summarize({});
    const stats=populationTotals(roster);
    const selected=m.rows.filter(r=>all||r.rat===scope);
    const outside=all?stats.uncovered:stats.byRat.has(scope)?0:selected.length;
    const c=all?stats.total:stats.byRat.get(scope)||{n:selected.length,kept:retained(selected,s),
      auto:null,needed:null,pending:null,conflicts:null};
    const ids=state=>selected.filter(r=>!state.states.get(r.name)?.removed).map(r=>r.name);
    $('psthCounts').textContent='Before '+fmt(c.n)+' → After '+fmt(c.kept)+' units';
    status.textContent=ref==='original'?'Generating both rows from validated Python firing rates…':'Recalculating both rows from spike times with shared subset landmarks…';
    const result=await localPost('population-psth',{scope,reference:ref,token:m.token,rule:s.rule,
      kept:ids(s),auto:c.auto===null?null:ids(auto),needed:c.needed,pending:c.pending,
      conflicts:c.conflicts,uncovered:outside});
    if(seq!==heatSequence)return;
    const notes=[fmt(result.plotted[0])+' → '+fmt(result.plotted[1])+' plotted'];
    if(result.plotted[0]!==result.before||result.plotted[1]!==result.kept)notes.push('Units without a valid rank stay in the CSV');
    if(c.needed)notes.push(c.needed+' decisions remaining');
    if(c.pending)notes.push(c.pending+' Same pending');
    if(c.conflicts)notes.push(c.conflicts+' group(s) to check');
    if(outside)notes.push(fmt(outside)+' outside catalogs included');
    status.textContent=notes.join(' · ');
    for(const ext of ['pdf','png','csv','md','json']){
      const link=document.createElement('a');
      link.className='button';link.href=result.prefix+'.'+ext;
      link.download=result.stem+'.'+ext;link.textContent=({csv:'Unit ranks CSV',md:'Methods',json:'Run details'})[ext]||ext.toUpperCase();
      links.append(link);
    }
    image.src=result.prefix+'.png';image.hidden=false;
    $('psthFolder').textContent='Saved in '+result.folder;
  }catch(e){status.textContent='Heatmap unavailable. '+e.message;}
  finally{if(seq===heatSequence)$('psthRef').disabled=$('psthRun').disabled=false;}
}

function populationTotals(data){
  const p=populationAudit,m=p.data;
  if(!m)throw Error(p.error||'Loading selection…');
  const curated=p.allRats(),auto=p.summarize({}),models=p.models();
  const byRat=new Map();
  for(const r of data.rats){
    const rows=m.rows.filter(x=>x.rat===r.name),model=models?.[r.name];
    const edges=model?.edges.filter(e=>e.number)||[];
    // Numbered edges correspond to the exact Step 4 pairs in the pinned run.
    // Exclude extra model hits. Use the inspector's classification verbatim.
    const ready=model&&r.runs.some(v=>v.run===model.run)&&edges.length===model.stats.direct;
    const pending=[...curated.pending].filter(k=>p.member(k.split('|')[0])?.rat===r.name).length;
    const conflicts=new Set(rows.map(x=>curated.states.get(x.name)?.group).filter(g=>g?.reason)).size;
    const needed=ready?edges.filter(e=>p.pairState(curated,e.a,e.b)==='needed').length:null;
    byRat.set(r.name,{n:rows.length,auto:ready?retained(rows,auto):null,kept:retained(rows,curated),needed,pending,conflicts,run:model?.run});
  }
  const all=[...byRat.values()],ok=all.every(r=>r.needed!==null);
  return {byRat,total:{n:m.rows.length,auto:ok?retained(m.rows,auto):null,kept:retained(m.rows,curated),
    needed:ok?all.reduce((a,r)=>a+r.needed,0):null, pending:curated.pending.size,conflicts:curated.held},
    uncovered:m.rows.length-all.reduce((n,r)=>n+r.n,0)};
}
function countCells(c,name){
  if(!c)return '<td colspan="4">Counts unavailable</td>';
  const target=name&&c.run?ref(name,c.run):'';
  const link=(text,scope)=>target?'<a href="'+esc(target+scope)+'">'+text+'</a>':text;
  const pending=c.pending?'<small>'+link(fmt(c.pending)+' Same pending','&scope=population&decision=Confirm')+'</small>':'';
  const conflicts=c.conflicts?'<small>'+link(fmt(c.conflicts)+(c.conflicts===1?' group to check':' groups to check'),'&scope=population&decision=Hold')+'</small>':'';
  return '<td>'+fmt(c.n)+'</td><td>'+(c.auto===null?'—':fmt(c.auto))+'</td><td class="kept"><b>'+fmt(c.kept)+'</b><small>'+fmt(c.n-c.kept)+' excluded</small></td>'+
    '<td class="remaining">'+(c.needed===null?'Unavailable':c.needed?link(fmt(c.needed)+(target?' →':''),'&scope=needed'):'<strong>0</strong>')+pending+conflicts+'</td>';
}
function homepage(data){
  $('home').hidden=false;
  if(!data.job&&qs.get('running')&&!data.errors[qs.get('running')]&&data.rats.some(r=>r.name===qs.get('running')&&r.status==='ready')){
    $('message').textContent=qs.get('running')+' screen complete. The results are saved below.';
  }
  const {rats,job,errors}=data;
  let finished=rats.filter(row=>row.status==='ready').length;
  $('totals').innerHTML=finished+' of '+rats.length+' full screens complete<div id="segments">'+rats.map((_,i)=>'<span class="'+(i<finished?'done':'')+'"></span>').join('')+'</div>';
  $('running').hidden=!job;
  if(job)$('running').innerHTML='<b>'+esc(job.name)+'</b><span>'+esc(job.message)+'</span><progress max="100" value="'+Number(job.percent)+'"></progress>'+Number(job.percent)+'%';
  let counts;
  try{
    counts=populationTotals(data);
    populationAudit.control($('homeMode'),()=>{homepage(data);showSaveLocation(data);});
    const other=$('outsideRats');
    other.hidden=!counts.uncovered;
    const extra=populationAudit.data.rows.filter(r=>!counts.byRat.has(r.rat));
    const otherNames=[...new Set(extra.map(r=>r.rat))].sort();
    other.innerHTML='<summary>Other rats · '+fmt(counts.uncovered)+' units included without a duplicate screen</summary>'+
      '<div class="actions">'+otherNames.map(name=>'<button type="button" class="heatButton" data-heat="'+esc(name)+'">'+
        esc(name)+' heatmap · '+fmt(extra.filter(r=>r.rat===name).length)+'</button>').join('')+'</div>';
    $('studyTotals').innerHTML='<tr><th>All rats</th>'+countCells(counts.total)+
      '<td><small>'+fmt(counts.uncovered)+' outside catalogs kept</small></td><td>'+heatButton('all')+'</td></tr>';
  }catch(e){$('studyTotals').textContent=e.message;}
  const previous=roster?.job;
  if(previous&&!job&&!errors[previous.name]){
    $('message').textContent=previous.name+(previous.action==='verify'?' pilot verified.':' screen complete. Open results below.');
  }
  if(!roster || !previous || !job || previous.name!==job.name){
    $('roster').innerHTML=rats.map(r=>{
      const name=esc(r.name), items=r.runs, saved=items[0];
      const running=job?.name===r.name;
      const label=running?'Running':saved?'Complete':r.status==='stale'?'Recheck inputs':'Not run';
      const openPilot='/r/'+encodeURIComponent(r.name)+'/';
      const action=(kind,text,css='')=>'<button type="button" class="'+css+'" data-job="'+kind+'" data-rat="'+name+'" aria-label="'+text+' for '+name+'" '+(job?'disabled':'')+'>'+text+'</button>';
      return '<tr><td title="'+esc(r.probe)+'"><b>'+name+'</b><small>'+fmt(r.sessions)+' sessions · '+fmt(r.records)+' recordings</small></td>'+
        countCells(counts?.byRat.get(r.name),r.name)+
        '<td><span title="'+(saved?esc(stamp(saved.finished)):'')+'" class="tag '+(running?'running':r.status)+'">'+label+'</span> '+(saved?fmt(saved.review)+' pairs':'')+
        '<small><a href="'+openPilot+'" aria-label="Open '+name+' pilot">Pilot · '+fmt(r.pilot)+' ↗</a> · '+action('verify','Recheck','link')+' '+(r.checked?'✓':'')+'</small></td>'+
        '<td><div class="actions">'+(saved?'<a class="button primary" href="'+ref(name,saved.run)+'" aria-label="View results for '+name+'">View results</a>'+action('redo','Redo screen'):action('start','Run screen','primary')+'<a class="button" href="'+openPilot+'">Open pair</a>')+heatButton(r.name)+'</div></td></tr>';
    }).join('');
  }
  $('coverage').textContent=fmt(rats.reduce((n,r)=>n+r.records,0))+' recordings · '+fmt(rats.reduce((n,r)=>n+r.sessions,0))+' sessions · '+rats.length+' prepared rats';
  $('checkInfo').textContent=rats.filter(r=>r.checked).length+' of '+rats.length+' adjacent pilots verified';
  $('bad').textContent=[...Object.entries(data.unavailable).map(([k,v])=>k+' unavailable · '+v),
    ...rats.filter(r=>r.notice).map(r=>r.name+' · '+r.notice), ...Object.keys(errors).map(n=>n+' · '+errors[n])].join('   ');
  clearTimeout(timer);
  timer=setTimeout(refresh,job?1200:15000);
}
$('roster').onclick=e=>{
  const b=e.target.closest('[data-job]');
  if(!b||b.disabled)return;
  const r=roster.rats.find(v=>v.name===b.dataset.rat);
  const action=b.dataset.job;
  if(action!=='verify'){location.assign(chooseURL(r.name));return;}
  $('confirmTitle').textContent='Recheck the '+r.name+' pilot?';
  $('details').textContent='Recompute the adjacent comparisons from corrected waveforms and spike data. Check all ranks and suggested pairs against the original pilot.';
  $('approve').textContent='Recheck';
  $('confirm').returnValue='';
  $('confirm').onclose=()=>{if($('confirm').returnValue==='yes')start(r,action);};
  $('confirm').showModal();
};
async function start(r,action){
  $('notice').hidden=true;
  $('message').textContent='';
  clearTimeout(timer);
  try{
    await api('/r/'+encodeURIComponent(r.name)+'/screen-job',{method:'POST',headers:{'Content-Type':'application/json','X-Audit':'pair'},
        body:JSON.stringify({action,previous:r.runs[0]?.run})});
    await refresh();
  }catch(e){alertUser(e);await refresh();}
}
// Use the pair viewer’s order-independent recording names. Two dates on the
// same tracks can have different decisions. A star or note alone is a bookmark.
// Look up each recording by its full name. An edit on a different day of
// either track must never make this pair look reviewed or joined.
const editKey='m2-track-edits-v1-'+rat;
function editIndex(){
  const map=new Map(),raw=localStorage.getItem(editKey);
  if(raw===null)return map;
  const data=JSON.parse(raw);
  if(![1,2].includes(data?.version)||data.rat!==rat||!Array.isArray(data.edits))throw Error();
  const validID=t=>Number.isSafeInteger(t)||typeof t==='string'&&/^\d+[A-Z]+$/.test(t);
  function move(name,from,to,kind){
    if(typeof name!=='string'||!name.startsWith(rat+'_')||!validID(from)||to!==null&&!validID(to))throw Error();
    const old=map.get(name);
    if(old&&old.to!==from)throw Error();
    map.set(name,{from:old?old.from:from,to,kind,lastSource:from});
  }
  for(const e of data.edits){
    if(e.before)move(e.before,e.track,null,'remove');
    if(e.after)move(e.after,e.source,e.track,'move');
  }
  if(data.version===2)for(const g of data.groups){
    if(!['merge','split'].includes(g.kind)||!Array.isArray(g.moved))throw Error();
    for(const name of g.moved)move(name,g.source,g.target,g.kind);
  }
  return map;
}
function changesFor(row,index){
  if(!index)return null;
  const orig=[row.TrackA,row.TrackB].map(String);
  const edits=[index.get(row.UnitA),index.get(row.UnitB)];
  if(edits.some((e,k)=>e&&String(e.from)!==orig[k]))return {stale:true};
  const ids=edits.map((e,k)=>e?e.to==null?null:String(e.to):orig[k]);
  const moves=edits.map((e,k)=>{
    if(!e||ids[k]===orig[k])return '';
    const who=k?'B':'A',other=k?'A':'B';
    if(ids[k]===null)return who+' removed from track '+orig[k];
    if(e.kind==='merge')return 'Track '+e.lastSource+' merged into '+ids[k];
    return who+' moved from track '+orig[k]+' to '+(ids[k]===ids[1-k]&&ids[k]===orig[1-k]?other+'’s ':'')+'track '+ids[k];
  }).filter(Boolean);
  if(!moves.length)return null;
  return {together:ids[0]!=null&&ids[0]===ids[1],ids,moves:[...new Set(moves)]};
}
function editLabel(e){
  if(!e)return '';
  if(e.stale)return '<small class="warning">Check edits against this run</small>';
  return '<small class="changeNote">'+esc(e.moves.join(' · '))+'</small>';
}
const titles={needed:'Decision needed',extra:'Extra pairs',auto:'Auto Same',rest:'Check rest',population:'Pseudopopulation',quick:'Quick scan',figure:'Fig. 2E',indirect:'Other dates',all:'Full screen'};
const notes={
  needed:'Both Step 4 recordings remain in the audited copy. No vote is saved and the automatic rule has not passed. Previously opened pairs stay here until decided.',
  extra:'Additional selected pairs outside the original list. They pass the hard rule or a model threshold above 80%. Use this list to revisit any overrides.',
  auto:'Pairs above the active threshold without a human decision. Inspect date conflicts first. Labels apply automatically. Press Next to move on. D or U overrides it.',
  rest:'Both Step 4 recordings remain in the audited copy. This includes saved votes and protected groups. Choose Decision needed for outstanding pair votes.',
  population:'Both recordings are in the Step 4 SRT population. One row per pair of selected units. All session gaps are included.',
  quick:'Both selected recordings pass the matched waveform and PSTH rule and q+ < 0.05. Start here, then check the remaining population pairs.',
  figure:'Both selected recordings appear in the Fig. 2E trigger-modulated population. The list includes only directly flagged pairs.',
  indirect:'One example per additional track pair. The two selected recordings did not pass together. Evidence comes from other dates. Inspect the representatives separately.',
  all:'All flagged recording pairs, including units outside the population. Use this view to investigate a specific track or fill gaps.'
};
let membership,scope='population',sets={},pool=[],populationIDs=new Set();
const validScope=id=>Object.hasOwn(sets,id);
function setupPopulation(payload){
  all=Array.isArray(payload)?payload:payload.rows;
  const original=all.slice();
  const hasAuto=populationAudit.extend(all,payload.membership,rat,run.run);
  all.forEach((v,k)=>{v.number=k+1;});
  membership=payload.membership;
  sets={};
  populationIDs=new Set(membership?.picks?.population||[]);
  if(membership?.picks){
    if(populationAudit.data)sets.needed=[];
    if(hasAuto){sets.rest=[];sets.auto=[];}
    for(const id of ['population','quick','figure','indirect']){
      if(id==='figure'&&!membership.figure_available)continue;
      sets[id]=membership.picks[id].map(n=>all[n-1]);
    }
    $('overview').textContent=fmt(Object.keys(membership.reps).length)+' selected SRT recordings in '+rat+' · '+fmt(membership.total)+' across the study · '+fmt(run.all_dates)+' date pairs screened';
  }
  sets.all=original;
  if(hasAuto)sets.extra=all.slice(original.length);
  const requested=qs.get('scope');
  scope=validScope(requested)?requested:sets.population?'population':'all';
  if(!requested&&/^#(row|pair)\d+$/.test(location.hash))scope='all';
  $('stats').innerHTML=Object.entries(sets).map(([id,rows])=>'<button data-set="'+id+'" aria-pressed="false"><span>'+titles[id]+'</span><strong>'+fmt(rows.length)+'</strong></button>').join('');
  function switchList(id,filter='any'){
    scope=id;
    for(const k of filters)$(k).value=k==='search'?'':'any';
    $('decision').value=filter;
    page=0;updateScope();readVotes();apply();
  }
  $('stats').onclick=e=>{
    const b=e.target.closest('[data-set]');if(b)switchList(b.dataset.set);
  };
  $('protectedPairs').onclick=()=>switchList('population','Protected');
  $('groupChecks').onclick=()=>switchList('population','Hold');
  updateScope();
}
function updateScope(){
  pool=sets[scope];
  for(const b of $('stats').querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.set===scope));
  $('scopeHelp').classList.toggle('warning',!membership?.picks);
  $('scopeHelp').title=membership?.source||'';
}
function person(v,side){
  const t=v['Track'+side],u=v['Unit'+side],rep=membership?.reps?.[t];
  if(!rep)return '';
  if(rep.name===u){
    const r=populationAudit.member(u),excluded=v['out'+side];
    return '<small class="popMark" title="Step 4 #'+rep.row+' · '+(rep.heat?'Heatmap #'+rep.heat:'No heatmap row')+' · Step 7a '+esc(rep.result)+'">'+
      (excluded?'Excluded':'✓ Selected')+(r?' · '+r.total+' correct':'')+(rep.fig?'<br>Fig. 2E #'+rep.fig:'')+'</small>';
  }
  if(scope!=='indirect')return '';
  const [,d,ch,n]=rep.name.split('_');
  return '<small class="popAlt" title="'+esc(rep.name)+'">Selected · '+esc(d.slice(4,6)+'/'+d.slice(6,8)+' '+ch+' U'+n.slice(4))+'</small>';
}
function compareReps(v){
  if(scope!=='indirect')return '';
  const a=membership.reps[v.TrackA].name,b=membership.reps[v.TrackB].name;
  return '<small><a target="_blank" rel="noopener" href="/r/'+encodeURIComponent(rat)+'/?scan='+run.run+'&scope=indirect#'+encodeURIComponent(a)+'~'+encodeURIComponent(b)+'">Compare selected units ↗</a></small>';
}
function downloadRows(){
  const columns=['PairNumber','Rat','Run','Scope','UnitA','UnitB','TrackA','TrackB','RepresentativeA','RepresentativeB',
    'PopulationRowA','PopulationRowB','Fig2ERowA','Fig2ERowB','SessionSteps','Intervening','CalendarDays','Corrected_um',
    'Waveform_r','ACG_r','PSTH_r','PSTH_source','LDA','q_plus','Rule','Coexist','Vote','Seen','EditedTrackA','EditedTrackB','EditSummary','SelectedA','SelectedB','CorrectA','CorrectB','PopulationAction','BayesP','AutoSame','DirectRemoval','AutoMode','PairDecisionStatus'];
  const cell=x=>'"'+String(x??'').replaceAll('"','""')+'"';
  const body=[columns,...shown.map(v=>{
    const a=membership?.reps?.[v.TrackA],b=membership?.reps?.[v.TrackB];
    return [v.number,rat,run.run,scope,v.UnitA,v.UnitB,v.TrackA,v.TrackB,a?.name,b?.name,a?.row,b?.row,a?.fig,b?.fig,
      ...columns.slice(14,25).map(k=>v[k]),v.call,v.seen?'Yes':'',...(v.change?.ids||[v.TrackA,v.TrackB]),v.change?.moves?.join(' · '),populationAudit.data?Number(!!populationAudit.member(v.UnitA)):'',populationAudit.data?Number(!!populationAudit.member(v.UnitB)):'',populationAudit.member(v.UnitA)?.total,populationAudit.member(v.UnitB)?.total,v.action,v.bayes,v.automatic,v.autoUsed,populationAudit.mode(),v.pairState];
  })].map(row=>row.map(cell).join(',')).join('\r\n')+'\r\n';
  const url=URL.createObjectURL(new Blob([body],{type:'text/csv'})),a=document.createElement('a');
  a.href=url;a.download=rat+'_'+run.run+'_'+scope+'_review.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),4000);
}
$('downloadShown').onclick=downloadRows;


function showPopulation(){
  const pop=populationAudit;
  $('cohortBar').hidden=false;
  $('ratHeat').disabled=$('keptCSV').disabled=$('ledgerCSV').disabled=$('handoff').disabled=true;
  try{
    const s=pop.allRats(),m=pop.data;
    $('autoRow').hidden=false;
    pop.control($('autoMode'),()=>{page=0;readVotes();apply();if(roster)showSaveLocation(roster);});
    $('autoSummary').textContent=m.automatic?.error||(!sets.auto?'Use the pinned run to inspect Auto Same pairs.':
      fmt(s.auto.size)+' automatic pairs · '+fmt(s.autoRemoved)+' direct exclusions across all rats · manual votes take priority');
    if(sets.needed){
      const lists=pop.lists(all,membership.picks,s);
      for(const id of ['needed','auto','rest']){
        if(!sets[id])continue;
        sets[id]=lists[id].map(n=>all[n-1]);
        $('stats').querySelector('[data-set="'+id+'"] strong').textContent=fmt(sets[id].length);
      }
      pool=sets[scope];
      const held=new Set(sets.population.flatMap(v=>[v.UnitA,v.UnitB]).map(id=>s.states.get(id)?.group).filter(g=>g?.reason));
      $('groupChecks').hidden=!held.size;
      $('groupChecks').textContent=fmt(held.size)+(held.size===1?' group to check':' groups to check');
      $('protectedPairs').hidden=!lists.protectedPairs.length;
      $('protectedPairs').textContent='Rule met, both kept · '+fmt(lists.protectedPairs.length);
      $('queueInfo').hidden=false;
      $('queueCount').textContent='Decision needed for '+fmt(sets.needed.length)+' of '+fmt(sets.population.length)+' pseudopopulation pairs';
    }
    const available=m.rows.filter(r=>m.catalogs.includes(r.rat)).length;
    const here=m.rows.filter(r=>r.rat===rat);
    const dropped=here.filter(r=>s.states.get(r.name)?.removed).length;
    const pending=[...s.pending].filter(k=>pop.member(k.split('|')[0])?.rat===rat).length;
    const conflicts=new Set(here.map(r=>s.states.get(r.name)?.group).filter(g=>g?.reason)).size;
    $('ratCount').textContent=rat+' · '+fmt(here.length-dropped)+' kept of '+fmt(here.length)+' · '+fmt(dropped)+' excluded'+
      (pending?' · '+pending+' Same pending':'')+(conflicts?' · '+conflicts+(conflicts===1?' group to check':' groups to check'):'');
    $('cohortCount').textContent='Study copy · '+fmt(m.rows.length-s.excluded)+' kept of '+fmt(m.rows.length)+' · '+fmt(s.excluded)+' excluded'+
      (s.pending.size?' · '+s.pending.size+' Same pending':'')+(s.held?' · '+s.held+(s.held===1?' group to check':' groups to check'):'');
    $('cohortNote').textContent='All rats in this browser · '+fmt(m.rows.length-available)+' outside available catalogs stay in the copy. Original files stay unchanged.';
    $('handoff').disabled=$('ratHeat').disabled=false;
    for(const id of ['keptCSV','ledgerCSV']){
      $(id).disabled=false;
      $(id).onclick=()=>{try{pop.download(id==='keptCSV');}catch(e){$('cohortNote').textContent=e.message;}};
    }
    return s;
  }catch(e){
    $('queueInfo').hidden=true;
    if(scope==='needed')pool=[];
    $('ratCount').textContent='';$('cohortCount').textContent=e.message;$('cohortNote').textContent='';return null;
  }
}
function readVotes(){
  const summary=showPopulation();
  let reviews;
  try{
    reviews=JSON.parse(localStorage.getItem(reviewKey)||'{}');
    if(!reviews||typeof reviews!=='object'||Array.isArray(reviews))throw Error();
  }catch{
    reviews=null;
  }
  let index;
  try{index=editIndex();}catch{index=null;}
  let seen=null;
  try{
    const numbers=JSON.parse(localStorage.getItem('dant-seen-'+rat+'-'+run.run)||'[]');
    if(Array.isArray(numbers))seen=new Set(numbers);
  }catch{}
  let done=0,edited=0,together=0;
  for(const row of pool){
    const key=[row.UnitA,row.UnitB].sort().join('|');
    const vote=reviews?.[key]?.decision;
    row.call=decisions.has(vote)?vote:'';
    const a=summary?.states.get(row.UnitA),b=summary?.states.get(row.UnitB);
    row.outA=!!a?.removed;row.outB=!!b?.removed;
    row.automatic=summary?.auto.has(key);
    row.pairState=summary&&populationIDs.has(row.number)?populationAudit.pairState(summary,row.UnitA,row.UnitB):'';
    row.autoUsed=summary?.active.has(key);
    row.pending=summary?.pending.has(key);
    row.hold=!!(a?.group?.reason||b?.group?.reason);
    row.action=row.pending?'Same pending':row.hold?'Check group':row.outA&&row.outB?'A and B excluded':row.outA?'A excluded':row.outB?'B excluded':'';
    row.change=changesFor(row,index);
    if(row.change&&!row.change.stale)edited++;
    if(row.change?.together)together++;
    row.seen=seen?.has(row.number);
    row.unseen=!!(seen&&index&&reviews)&&!row.seen&&!row.call&&!row.change?.together&&(!row.automatic||scope==='auto');
    if(row.call)done++;
  }
  $('decision').disabled=!reviews;
  $('seenProgress').textContent=seen&&index&&reviews?fmt(pool.filter(v=>v.unseen).length)+' unseen':'Visit status unavailable';
  const labeled=pool.filter(v=>v.automatic).length;
  const countState=id=>pool.filter(v=>v.pairState===id).length;
  if(summary&&reviews&&sets.needed&&['needed','rest','population','quick','figure'].includes(scope)){
    $('reviewProgress').textContent=scope==='needed'?
      (pool.length?fmt(pool.length)+(pool.length===1?' pair needs a vote':' pairs need a vote'):'No pair votes outstanding'):
      [[done,'manual'],[labeled,'Auto Same'],[countState('excluded'),'already excluded elsewhere'],
       [countState('protected'),'rule met, both kept'],[countState('needed'),'decision needed']]
        .filter(([n,label])=>n||label==='decision needed').map(([n,label])=>fmt(n)+' '+label).join(' · ');
  }else $('reviewProgress').textContent=reviews?(labeled?
    fmt(done)+' manual · '+fmt(labeled)+' Auto Same · '+fmt(pool.length-done-labeled)+' without a decision':

    fmt(done)+' of '+fmt(pool.length)+' reviewed · '+fmt(pool.length-done)+' remaining'+(index?(edited?' · '+fmt(edited)+' affected by edits · '+fmt(together)+' together after edits':''):' · Edits unavailable')):
    'Browser reviews unavailable. Check local storage before reviewing.';
}
function matchesReview(row,filter){
  if($('decision').disabled||filter==='any')return true;
  if(filter==='Needed')return row.pairState==='needed';
  if(filter==='Protected')return row.pairState==='protected';
  if(filter==='Auto')return row.automatic;
  if(filter==='Confirm')return !!row.pending;
  if(filter==='Hold')return row.hold;
  if(filter==='Edited')return !!row.change&&!row.change.stale;
  if(filter==='Together')return !!row.change?.together;
  if(filter==='Pending')return !row.call&&!row.change?.together;
  if(filter==='Seen')return row.seen&&!row.call;
  if(filter==='Unseen')return row.unseen;
  if(filter==='Reviewed')return !!row.call;
  if(filter==='Unreviewed')return !row.call&&!row.automatic;
  return row.call===filter;
}
function reviewMark(vote,change,state){
  if(change&&!change.stale&&!vote)return '<span class="editFlag" title="No pair vote. '+esc(change.moves.join(' · '))+'">'+(change.together?'Edited':'Unit edited')+'</span>';
  if(['auto','excluded','protected'].includes(state))return '<span class="skipMark" title="No pair vote needed" aria-label="No pair vote needed">—</span>';
  const unknown=$('decision').disabled;
  const title=unknown?'Review unavailable':vote?'Reviewed · '+vote:'Unreviewed';
  const check='<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m3 8 3 3 7-7" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="2.3"/></svg>';
  return '<span role="img" class="reviewMark'+(vote?' done':'')+'" aria-label="'+title+'" title="'+title+'">'+
         (unknown?'?':vote?check:'')+'</span>';
}
function pairBadge(row){
  if(row.automatic)return '<small class="autoBadge">Auto Same'+(row.autoUsed?'':' · covered elsewhere')+'</small>';
  if(row.pairState==='protected')return '<small class="protectedBadge" title="No pair vote needed. A manual group or saved decision prevents automatic exclusion.">Rule met · both kept</small>';
  if(row.pairState==='excluded')return '<small class="popMark">No decision needed</small>';
  return row.pairState==='needed'?'<small class="neededBadge">Decision needed</small>':'';
}
const gTest={any:()=>true,adj:n=>n===0,non:n=>n>0,mid:n=>n>0&&n<3,long:n=>n>=3};
function byRule(v,f){
  const match=v.Rule==='True', sig=v.q_plus!==''&&+v.q_plus<.05;
  return f==='any'||f==='both'&&match&&sig||f==='stat'&&sig||f==='matched'&&match||f==='conflict'&&v.Coexist==='True';
}
function rec(name,id){
  const [,date,ch,u]=name.split('_');
  return esc(date.slice(0,4)+'-'+date.slice(4,6)+'-'+date.slice(6))+'<small>'+esc(ch+' · '+u.replace('Unit','U')+' · Track '+id)+'</small>';
}
function apply(){
  const filter=$('decision').value;
  $('scopeHelp').textContent=(membership?.picks?'':(membership?.error||'Population list unavailable.')+' ')+
    (filter==='Protected'?'The rule passed. A saved decision or group constraint prevents automatic removal. Resolve the group separately. No new pair vote is required.':
     filter==='Needed'?notes.needed:
     scope==='auto'&&populationAudit.mode()==='off'?'Manual only is active. Choose an automatic rule to populate this list.':notes[scope]);
  let terms=$('search').value.toLowerCase().trim().split(/\s+/);
  shown=pool.filter(v=>gTest[$('gap').value](+v.Intervening) && byRule(v,$('rule').value)
    && matchesReview(v,$('decision').value)
    && terms.every(t=>t.startsWith('#')?v.number===Number(t.slice(1).replaceAll(',','')):(v.UnitA+' '+v.UnitB+' '+v.TrackA+' '+v.TrackB).toLowerCase().includes(t.replaceAll('-',''))));
  page=Math.min(page,Math.max(0,Math.ceil(shown.length/limit)-1));
  draw();
}
function rememberQueue(number){
  history.replaceState(null,'','#pair'+number);
  try{
    sessionStorage.setItem('dant-pair-number-'+run.run,number);
    sessionStorage.setItem('dant-return-'+run.run,location.href);
    const allShown=shown.length===pool.length&&$('decision').value!=='Needed';
    sessionStorage.setItem('dant-order-'+run.run,JSON.stringify(allShown?[]:shown.map(v=>v.number)));
  }catch{}
}
function lastViewed(){
  try{return Number(sessionStorage.getItem('dant-pair-number-'+run.run));}catch{return 0;}
}
function draw(){
  $('downloadShown').disabled=!shown.length;
  const last=lastViewed();
  const voting=scope==='needed'||$('decision').value==='Needed';
  const targetScope=voting?'needed':scope;
  const eligible=v=>voting?v.pairState==='needed':v.unseen;
  const next=shown.find(v=>v.number>last&&eligible(v))||shown.find(eligible);
  const btn=$('listUnseen');
  btn.disabled=!next;
  btn.textContent=voting?(next?'Next decision · #'+next.number:'No decisions here'):(next?'Next unseen · #'+next.number:'No unseen pairs here');
  $('seenProgress').hidden=voting;
  btn.onclick=()=>{
    if(!next)return;
    rememberQueue(next.number);
    location.href='/r/'+encodeURIComponent(rat)+'/?scan='+run.run+'&scope='+targetScope+'#'+encodeURIComponent(next.UnitA)+'~'+encodeURIComponent(next.UnitB);
  };
  const n=shown.length,offset=page*limit;
  $('found').textContent=n===pool.length?'':fmt(n)+' of '+fmt(pool.length)+' pairs match filters';
  $('range').textContent=(n?fmt(offset+1):0)+'–'+fmt(Math.min(offset+limit,n))+' of '+fmt(n);
  $('prev').disabled=page===0;$('next').disabled=offset+limit>=n;
  $('rows').innerHTML=shown.slice(offset,offset+limit).map((v,i)=>{
    const link='/r/'+encodeURIComponent(rat)+'/?scan='+run.run+'&scope='+targetScope+'#'+encodeURIComponent(v.UnitA)+'~'+encodeURIComponent(v.UnitB);
    const why=[v.extra?'Additional pair':'',v.Rule==='True'?'Matched rule':'',v.q_plus!==''&&+v.q_plus<.05?'q+':''].filter(Boolean).join(' · ');
    return '<tr id="pair'+v.number+'"'+(v.number===last?' class="lastViewed"':'')+'><td class="pairID"><b>#'+v.number+'</b>'+
      (v.number===last?'<small>Last viewed</small>':'')+'</td><td class="reviewed">'+reviewMark(v.call,v.change,v.pairState)+(v.seen&&!v.call?'<small class="seenTag">Seen</small>':'')+(v.call&&v.change&&!v.change.stale?'<span class="editFlag">'+(v.change.together?'Edited':'Unit edited')+'</span>':'')+'</td>'+
      '<td class="unitA">'+rec(v.UnitA,v.TrackA)+person(v,'A')+'</td><td class="unitB">'+rec(v.UnitB,v.TrackB)+person(v,'B')+'</td><td>'+v.Intervening+'</td><td>'+v.CalendarDays+
      '</td><td>'+fixed(v.Corrected_um,1)+'</td><td>'+fixed(v.Waveform_r)+'</td><td>'+fixed(v.ACG_r)+'</td><td>'+fixed(v.PSTH_r)+
      '<small>'+esc(v.PSTH_source)+'</small></td><td>'+fixed(v.q_plus,5)+'</td><td>'+why+(v.bayes!=null?'<small class="modelScore">P(same) '+populationAudit.pct(v.bayes)+'</small>':'')+(v.Coexist==='True'?'<small class="warning">Date conflict</small>':'')+
      '</td><td><a href="'+link+'" data-row="'+v.number+'" class="button">Inspect pair</a>'+compareReps(v)+editLabel(v.change)+pairBadge(v)+(v.action?'<small class="popMark">'+v.action+'</small>':'')+(v.call?'<small class="savedCall '+v.call+'">'+v.call+'</small>':'')+'</td></tr>';
  }).join('')||'<tr><td colspan="13">'+(scope==='needed'&&!pool.length?($('queueInfo').hidden?'Decision list unavailable. Check the saved reviews.':'No outstanding pair votes at this setting. Check any pending votes or group conflicts separately.'):'No pairs match these filters. Try Reset.')+'</td></tr>';
  const url=new URL(ref(rat,run.run),location.origin);
  url.searchParams.set('scope',scope);
  for(const k of filters)if($(k).value&&$(k).value!=='any')url.searchParams.set(k,$(k).value);
  if(page)url.searchParams.set('page',page+1);
  if(location.hash==='#pair'+last&&$('pair'+last))url.hash=location.hash;
  history.replaceState(null,'',url);
}
// Export just the decisions involving selected recordings, in one local file.
function screeningData(roster){
    const pop=populationAudit, table=pop.data, s=pop.allRats(), decisions=[], groups=new Set();
    const now=new Date().toISOString();
    const baseline=pop.summarize({}),summary=populationTotals(roster);
    const counts=Object.fromEntries(summary.byRat);
    counts['All rats']=summary.total;
    for(const ratName of new Set(table.rows.map(r=>r.rat))){
      const entries=JSON.parse(localStorage.getItem('m2-pair-review-v1-'+ratName)||'{}');
      for(const [id,v] of Object.entries(entries)){
        if(pop.member(v?.a)?.rat!==ratName||pop.member(v?.b)?.rat!==ratName||id!==pop.key(v.a,v.b))continue;
        decisions.push({rat:ratName,a:v.a,b:v.b,vote:v.decision||'',reviewer:v.reviewer||'',date:v.date,star:!!v.star,note:v.note||'',
          confirmed:pop.valid(v),pending:s.pending.has(id),keepOverride:pop.valid(v)?v.population.keep:''});
      }
    }
    const rows=table.rows.map(r=>{
      const g=s.states.get(r.name)?.group;
      if(g)groups.add(g);
      return {unit:r.name,cluster:r.cluster,rat:r.rat,session:r.session,correct750:r.fp750,correct1500:r.fp1500,
        autoKeep:pop.models()?!baseline.states.get(r.name)?.removed:null,keep:!s.states.get(r.name)?.removed,representative:g?.keep||r.name,held:g?.reason||'',catalog:table.catalogs.includes(r.rat)};
    });
    const data={schema:'DANT_Audit.population.v1',created:now,selection:table.token,counts,
      source:'Units_M2_SRT_selected.csv',availableRuns:roster.rats.map(r=>({rat:r.name,runs:r.runs.map(v=>v.run)})),
      original:rows.length,excluded:s.excluded,kept:rows.length-s.excluded,pending:s.pending.size,holds:s.held,decisions,automatic:pop.details(s),
      groups:[...groups].map(g=>({members:g.names,keep:g.keep,hold:g.reason,links:g.links,overrides:[...g.explicit],automatic:!!g.automatic})),rows};
    return {data,s};
}
function exportScreening(roster){
  try{
    const {data}=screeningData(roster),now=data.created;
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)+'\n'],{type:'application/json'}));
    a.download='M2_SRT_screening_'+now.slice(0,19).replaceAll(':','-')+'Z.json';
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),4000);
  }catch(e){$('cohortNote').textContent='Export unavailable. '+e.message;}
}


async function results(data){
  $('handoff').onclick=()=>exportScreening(data);
  $('ratHeat').onclick=()=>openHeatmap(rat);
  $('home').hidden=true;$('results').hidden=false;
  const r=data.rats.find(v=>v.name===rat);
  run=r?.runs.find(v=>v.run===qs.get('run'))||(!qs.has('run')&&r?.runs[0]);
  if(!run)throw Error('This saved run is unavailable. Choose an up-to-date screen from All rats.');
  const root='/saved/'+encodeURIComponent(rat)+'/'+run.run+'/';
  $('ratName').textContent=rat+' · Review pairs';
  document.title=rat+' · All sessions';
  $('versions').innerHTML=r.runs.map(d=>'<option value="'+d.run+'">'+stamp(d.finished)+'</option>').join('');
  $('versions').value=run.run;
  $('versions').onchange=()=>{location.href=ref(rat,$('versions').value);};
  $('overview').textContent=fmt(run.all_dates)+' date pairs checked across '+r.sessions+' sessions · '+fmt(run.review_tracks)+' distinct track pairs flagged';
  $('export').href=root+'candidates.csv'; $('export').download=rat+'_'+run.run+'_candidates.csv';
  $('qc').href=root+'coverage.csv';$('qc').download=rat+'_'+run.run+'_coverage.csv';
  $('meta').href=root+'summary.json';
  $('pilotFile').href=root+'adjacent_pilot.csv'; $('pilotFile').download=rat+'_'+run.run+'_adjacent_pilot.csv';
  $('runPath').textContent=data.destination+'/'+rat+'/'+run.run;
  $('copyPath').onclick=async()=>{
    try{await navigator.clipboard.writeText($('runPath').textContent);$('copyPath').textContent='Copied';}
    catch{window.getSelection().selectAllChildren($('runPath'));$('copyPath').textContent='Press Command-C';}
  };
  const [saved]=await Promise.all([api(root+'pairs?view=population'),populationAudit.ready]);
  setupPopulation(saved);
  for(const k of filters){
    const v=qs.get(k);
    if(v&&(k==='search'||[...$(k).options].some(o=>o.value===v)))$(k).value=v;
    $(k).oninput=()=>{page=0;apply();};
  }
  $('prev').onclick=()=>{if(page>0){page--;draw();$('found').scrollIntoView();}};
  $('next').onclick=()=>{if((page+1)*limit<shown.length){page++;draw();$('found').scrollIntoView();}};
  $('clear').onclick=()=>{for(const k of filters)$(k).value=k==='search'?'':'any';page=0;apply();};
  page=Math.max(0,parseInt(qs.get('page'),10)-1||0);
  const anchor=location.hash;
  readVotes();apply();
  if(/^#pair\d+$/.test(anchor)){
    const number=Number(anchor.slice(5)),index=shown.findIndex(v=>v.number===number);
    if(index>=0){
      page=Math.floor(index/limit);draw();
      history.replaceState(null,'',anchor);
      $('pair'+number)?.scrollIntoView({block:'center'});
    }
  }
  $('rows').onclick=e=>{
    const a=e.target.closest('a[data-row]');
    if(a){
      rememberQueue(+a.dataset.row);
    }
  };
  if(/^#row\d+$/.test(anchor))$('pair'+shown[Number(anchor.slice(4))]?.number)?.scrollIntoView({block:'center'});
}
async function refresh(){
  try{
    const data=await api('/screens');
    $('mode').textContent=data.ready?'Astra available · local screening':'Local only';
    if(rat)await results(data);
    else if(view==='recompute')wizard(data);
    else if(view==='saved'){await populationAudit.ready;homepage(data);}
    else begin(data);
    roster=data;
    showSaveLocation(data);
  }catch(e){alertUser(e);if(!rat)timer=setTimeout(refresh,10000);}
}
document.querySelector('[data-help]').onclick=()=>$('help').showModal();
window.addEventListener('storage',event=>{
  if(event.key===saveKey&&roster){
    api('/screens').then(fresh=>{roster.finalCSV=fresh.finalCSV;showSaveLocation(roster);}).catch(alertUser);
  }else if(roster&&(!event.key||event.key.startsWith('m2-pair-review-v1-')||event.key===populationAudit.pref()))showSaveLocation(roster);
  if(!rat&&view==='saved'&&roster&&(!event.key||event.key.startsWith('m2-pair-review-v1-')||event.key===populationAudit.pref()))homepage(roster);
  if(rat&&all.length&&(event.key?.startsWith('m2-pair-review-v1-')||event.key===populationAudit.pref()||event.key===editKey||event.key==='dant-seen-'+rat+'-'+run.run||event.key===null)){readVotes();apply();}
});
window.addEventListener('pageshow',e=>{if(e.persisted){if(rat){readVotes();apply();}else refresh();}});
refresh();
