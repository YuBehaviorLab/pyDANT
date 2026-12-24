"use strict";
const roster=window.agentRoster, subject=roster.rats[C.rat];
const sortedTracks=new Map();
U.forEach((u,i)=>{
  if(!sortedTracks.has(u.track))sortedTracks.set(u.track,[]);
  sortedTracks.get(u.track).push(i);
});
const stamp=d=>d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6);
const inferred=C.inferred?'Drift inferred from session waveforms and exported depth. Track numbers use ClusterID.':'Saved DANT motion';
const states={suggested:'Proposed link',overlap:'Date conflict',held:'Review hold',support:'Supports chain'};
let result=null, selected=null, visibleEdges=[], fetchedFilters=null, triggerHistory=new URLSearchParams(location.search).get('history')==='1', triggerPair=new URLSearchParams(location.search).get('pair')==='1';
function activeLink(i,j){return selected&&j!=null&&keyOf(i,j)===keyOf(selected.a,selected.b)?selected:null;}
function showActiveChain(){
  const el=$('chainBanner'),r=activeLink(app.i,app.j);
  el.hidden=!r;
  if(r){
    const g=result.chains[r.group];
    el.innerHTML=`<b>Chain analysis · ${states[r.state]}</b> <span>q+ ${fmt(r.q,4)} &nbsp; · &nbsp; ACG r ${fmt(r.acg)} &nbsp; · &nbsp; ${r.hits} qualifying pair${r.hits===1?'':'s'}</span>
      <div class="spacer"></div>${g?`<button id="showChain">View chain · ${g.days} days</button>`:''}
      <button id="returnLinks">Back to results</button>`;
    if(g)$('showChain').onclick=()=>historyFor(app.i,g.tracks);
    $('returnLinks').onclick=()=>{$('chainDialog').showModal();renderResults(true);};
  }
  if(triggerPair){
    triggerPair=false;
    const url=new URL(location.href);url.searchParams.delete('pair');history.replaceState(null,'',url);
    setTimeout(()=>$('checkPair').click(),0);
  }
  if(triggerHistory){
    triggerHistory=false;
    const url=new URL(location.href);url.searchParams.delete('history');history.replaceState(null,'',url);
    setTimeout(()=>historyFor(app.i),0);
  }
}
async function post(action,body){
  const response=await fetch(action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const obj=await response.json();
  if(!response.ok)throw new Error(obj.error||'Could not load the requested data.');
  return obj;
}
function settingsForGraph(){
  return {seed:app.i,gap:+$('gap').value,radius:+$('radius').value,scope:$('chainScope').value,
    tier:$('tier').value,wf:+$('wfCut').value,acg:+$('acgCut').value,psth:+$('psthCut').value,
    needp:$('needp').checked,reviews:Object.values(reviews).filter(r=>r.decision).map(({a,b,decision})=>({a,b,decision}))};
}
function stale(){
  $('chainStats').textContent='Settings or decisions changed. Run analysis to apply them.';
  $('downloadEdges').disabled=true;
}
async function analyze(){
  $('runGraph').disabled=true;$('downloadEdges').disabled=true;
  $('results').innerHTML='';$('chainStats').textContent='Checking track histories and review decisions…';
  $('chainRat').textContent=C.rat+'  ·  '+count(subject.tracks)+' original tracks  ·  '+count(subject.singletons)+' single-session units';
  $('chainKey').textContent='The source table stays unchanged. The Python analysis runs on this computer.';
  const filters=settingsForGraph();
  try{
    result=await post('analyze',filters);
    selected=null;fetchedFilters=filters;showActiveChain();if(app.v)showOrigin(app.v);
    $('searchLinks').value='';renderResults();
    $('chainKey').innerHTML=`<b>How to read this list</b> &nbsp; Each row shows the strongest qualifying pair between two tracks. A chain can include additional tracks. Overlap flags are shown separately from the q+ filter. Screened ${count(result.tried)} eligible pairs within three session steps. q+ is an empirical screening estimate with a one-count correction. ACG measures spike autocorrelation. Date conflicts cannot join, and Different or Unsure blocks a join on the next run. ${C.inferred?esc(inferred):''}`;
  }catch(e){$('chainStats').textContent=e.message;}
  finally{$('runGraph').disabled=false;}
}
const shortUnit=i=>`<div class="edgeUnit"><b>${stamp(U[i].date)}</b> &nbsp; ${shortName(U[i])}<br><small>Track ${U[i].track} · ${sortedTracks.get(U[i].track).length} session${sortedTracks.get(U[i].track).length===1?'':'s'}</small></div>`;
function renderResults(keep=false){
  if(!result)return;
  const query=$('searchLinks').value.trim().toLowerCase().split(/\s+/);
  visibleEdges=result.rows.filter(r=>{
    const name=[U[r.a].name,U[r.b].name,r.x,r.y,stamp(U[r.a].date),stamp(U[r.b].date),states[r.state]].join(' ').toLowerCase();
    return query.every(q=>name.includes(q));
  });
  const container=$('results'),oldY=keep?container.scrollTop:0;
  const total=result.rows.length;
  $('chainStats').innerHTML=`<b>${count(result.proposals)} proposed links</b> · ${count(Object.keys(result.chains).length)} chains · ${count(result.overlaps)} conflicts &nbsp; | &nbsp; ${visibleEdges.length} of ${total} rows`;
  $('downloadEdges').disabled=!visibleEdges.length;
  if(!visibleEdges.length){
    container.innerHTML=`<div class="blankState"><b>${total?'No search matches':'No qualifying track pairs'}</b>
    <p>${total?'Try another date, track or channel.':'Try all separate tracks, a larger session gap or the exploratory threshold.'}</p></div>`;
  }else{
    container.innerHTML=`<table id="edgeTable"><thead><tr>
      <th>Audit result</th><th>Recording A</th><th>Recording B</th><th>Gap</th><th>µm</th><th>Wave r</th><th>PSTH r</th><th>ACG r</th><th>q+</th><th>Review</th>
      </tr></thead><tbody></tbody></table><div id="moreEdges"></div>`;
    let shown=0;
    const more=()=>{
      const next=Math.min(shown+150,visibleEdges.length);
      const html=visibleEdges.slice(shown,next).map((r,i)=>{
        const group=result.chains[r.group],actual=review(r.a,r.b).decision;
        return `<tr data-n="${shown+i}" class="${selected===r?'activeRow':''}">
          <td><b class="${r.state}">${states[r.state]}</b><br><small>${group?group.tracks.length+' tracks · '+group.days+' days':r.conflict?'Overlap '+stamp(U[r.conflict[0]].date):'Check reviews'}${actual?' · '+esc(actual):''}</small></td>
          <td class="color0">${shortUnit(r.a)}</td><td class="color1">${shortUnit(r.b)}</td><td>${r.gap}</td><td>${fmt(r.dist,1)}</td>
          <td>${fmt(r.wf)}</td><td>${fmt(r.psth)}<br><small>${esc(r.source)}</small></td><td>${fmt(r.acg)}</td>
          <td title="Empirical q+ · ${r.hits} qualifying pair(s)">${r.q!=null&&r.q<.0001?'&lt;.0001':fmt(r.q,4)}</td>
          <td><button data-action="inspect">Inspect pair</button> ${group?'<button data-action="chain">View chain</button>':r.conflict?'<button data-action="conflict">Check date</button>':''}</td></tr>`;
      }).join('');
      $('edgeTable').tBodies[0].insertAdjacentHTML('beforeend',html);
      shown=next;$('moreEdges').innerHTML=shown<visibleEdges.length?'<button>Show 150 more rows</button>':'';
    };
    $('moreEdges').onclick=more;more();
    if(keep&&selected)while(shown<=visibleEdges.indexOf(selected))more();
    container.scrollTop=oldY;
  }
  const latest=settingsForGraph();
  if(latest.scope!=='focus')latest.seed=fetchedFilters.seed;
  if(JSON.stringify(latest)!==JSON.stringify(fetchedFilters))stale();
}
function inspectDays(i,j){
  for(const d of document.querySelectorAll('dialog[open]'))d.close();
  changeView('units',U[i].date,U[i].name,'solo');
  selectPair(i,j);
}
$('results').onclick=e=>{
  const act=e.target.dataset.action;if(!act)return;
  const r=visibleEdges[+e.target.closest('tr').dataset.n];
  if(act==='chain')historyFor(r.a,result.chains[r.group].tracks);
  else if(act==='conflict'){selected=null;inspectDays(...r.conflict);}
  else{selected=r;inspectDays(r.a,r.b);}
};
$('downloadEdges').onclick=()=>{
  const csv=[['Rat','UnitA','UnitB','TrackA','TrackB','SessionGap','Distance_um','Waveform_r','PSTH_r','PSTH_source','ACG_r','q_plus_one','Score','QualifyingPairs','Audit','ProposedTracks','ConflictSession','Decision','Filter'],
    ...visibleEdges.map(r=>[C.rat,U[r.a].name,U[r.b].name,U[r.a].track,U[r.b].track,r.gap,r.dist,r.wf,r.psth,r.source,r.acg,r.q,r.score,r.hits,r.state,result.chains[r.group]?.tracks.join(' '),r.conflict?U[r.conflict[0]].date:'',review(r.a,r.b).decision,JSON.stringify({...fetchedFilters,reviews:undefined,seed:U[fetchedFilters.seed].name})])];
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([csv.map(row=>row.map(csvCell).join(',')).join('\r\n')+'\r\n'],{type:'text/csv;charset=utf-8'}));
  link.download=C.rat+'_audit_candidates.csv';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000);
};
$('searchLinks').oninput=()=>renderResults();
$('tier').onchange=()=>{$('customRules').hidden=$('tier').value!=='custom';};
$('needp').onchange=()=>{$('psthCut').disabled=!$('needp').checked;};
$('analyze').onclick=()=>{
  $('chainScope').options[2].textContent='Track of A · '+U[app.i].track;
  $('chainDialog').showModal();analyze();
};
$('runFilter').oninput=stale;
$('runFilter').onsubmit=e=>{e.preventDefault();analyze();};


// A reference fixes the same physical contacts for every session in the matrix.
const stages={AutoShaping:['AS','#777e89'],LeverPress:['LP','#1f6ab2'],Wait1:['W1','#ce8912'],Wait2:['W2','#aa5e06'],SRT:['SRT','#8e247d'],SelfTimed:['ST','#293a48'],Flash:['Flash','#226d71'],DoubleTone:['DT','#6e53a5'],VariedTone:['VT','#6e53a5']};
let sets=[],matrix=null,waveRequest=0;
function historyFor(i,proposal=null){
  const {j}=app;
  const one=k=>[U[k].track];
  sets=[];
  if(proposal)sets.push({label:'Proposed chain · '+proposal.length+' tracks',tracks:proposal,ref:i});
  if(proposal){
    proposal.forEach(t=>sets.push({label:'Original track '+t,tracks:[t],ref:U[i].track===t?i:sortedTracks.get(t)[0]}));
  }else{
    sets.push({label:'A · track '+U[i].track,tracks:one(i),ref:i});
    if(j!=null&&j!==i){
      sets.push({label:'B · track '+U[j].track,tracks:one(j),ref:j});
      if(U[i].track!==U[j].track&&U[i].shank===U[j].shank)
        sets.push({label:'A and B · compare histories',tracks:[...one(i),...one(j)],ref:i});
    }
    const link=activeLink(i,j),group=link&&result.chains[link.group];
    if(group)sets.push({label:'Proposed chain · '+group.tracks.length+' tracks',tracks:group.tracks,ref:i});
  }
  $('trackSet').innerHTML=sets.map((s,k)=>option(k,s.label)).join('');
  $('traceMode').value='corrected';
  $('waveDialog').showModal();
  selectTracks();
}
function selectTracks(){
  const {tracks,ref}=sets[+$('trackSet').value];
  const ids=tracks.flatMap(k=>sortedTracks.get(k)).sort((a,b)=>a-b);
  $('reference').innerHTML=ids.map(k=>option(k,stamp(U[k].date)+' · Ch'+U[k].ch+' U'+U[k].unit)).join('');
  $('reference').value=ref;
  fetchWaves(true);
}
async function fetchWaves(reset=false){
  const n=++waveRequest,mode=$('traceMode').value,ref=+$('reference').value,set=sets[+$('trackSet').value];
  const y=reset?0:$('traces').scrollTop;
  matrix=null;
  $('waveRat').textContent=C.rat+'  ·  '+subject.probe+'  ·  shank '+U[ref].shank;
  $('locate').disabled=true;
  $('historyInfo').textContent='Reading mean waveforms from the session files…';
  $('traces').innerHTML='';$('waveKey').textContent='';
  try{
    const m=await post('history',{ref,tracks:set.tracks,span:mode==='span',raw:mode==='raw'});
    if(n!==waveRequest)return;
    matrix=m;$('locate').disabled=false;renderMatrix();
    $('traces').scrollTop=y;
    if(m.span)$('traces').scrollLeft=0;
  }catch(e){if(n===waveRequest)$('historyInfo').textContent='Unable to load this history. '+e.message;}
}
function renderMatrix(){
  if(!matrix)return;
  const {labels,rows,ref,span,raw,peak}=matrix, table=$('traces'),normalize=$('normalize').value==='own',overlay=$('overlay').checked;
  const prevY=table.scrollTop,prevX=table.scrollLeft;
  const refIndex=rows.findIndex(row=>row.id===ref);
  const absMax=arr=>Math.max(1,...arr.map(v=>v?Math.max(...v.map(Math.abs)):0));
  const amps=rows.map(row=>absMax(row.waves)),top=Math.ceil(Math.max(...amps)/10)*10;
  const gains=amps.map(a=>normalize?a:top);
  const label=sets[+$('trackSet').value].label;
  const clashes=rows.some(r=>r.conflict);
  $('historyInfo').innerHTML=`<b>${rows.length} recording${rows.length>1?'s':''}</b> &nbsp; · &nbsp; ${labels.length} sites &nbsp; · &nbsp; Reference <b>${stamp(U[ref].date)} · Ch${U[ref].ch} U${U[ref].unit}${peak===U[ref].ch?'':' · peak site '+peak}</b> &nbsp; · &nbsp; ${normalize?'Per-day peak = 1':'Shared range ±'+top+' µV'} &nbsp; · &nbsp; 2.1 ms per trace
    ${clashes?' &nbsp; <b class="overlap">Overlapping dates</b>':''}${label.startsWith('Proposed')?' &nbsp; <b class="suggested">Audit proposal only</b>':''}`;
  const cols=labels.map((p,k)=>`<th class="${p.ch===peak?'peak':''} ${!span&&k===5?'split':''}" title="x ${p.x}, y ${p.y} µm · reference-day contact">
    ${p.ch==null?'—':'Ch'+p.ch}<small>x ${p.x}</small><small>Δy ${signed(p.dy,0)}</small></th>`).join('');
  function path(values,gain){
    return values.map((v,j)=> (j?'L':'M')+(2+96*j/(values.length-1)).toFixed(1)+' '+(29-26*v/gain).toFixed(2)).join('');
  }
  const ghost=rows[refIndex].waves.map(v=>v?path(v,gains[refIndex]):'');
  let width=span?62:79;
  table.innerHTML=`<table id="waveTable" style="min-width:${363+width*labels.length}px">
    <thead><tr><th>Recording <small>Day · task · track</small></th>${cols}<th>Shift<small>µm</small></th><th>r<small>vs ref.</small></th><th>Pair</th></tr></thead>
    <tbody>${rows.map((row,index)=>{
      const i=row.id,u=U[i],s=C.sessions[u.date],atRef=i===ref;
      const [stage,color]=stages[s.stage]||[s.stage,'#364f6a'];
      const cells=row.waves.map((w,k)=>{
        const site=labels[k],isPeak=site.ch===peak,own=span&&row.own===site.dy;
        const title=stamp(u.date)+' · x '+site.x+', y '+site.y+' µm · '+(!w?'unavailable':'peak-to-peak '+fmt(Math.max(...w)-Math.min(...w),1)+' µV');
        return `<td class="trace ${isPeak?'peak':''} ${own?'localPeak':''} ${!span&&k===5?'split':''}" title="${esc(title)}">
          ${w?`<svg viewBox="0 0 100 58" preserveAspectRatio="none" aria-label="${esc(title)}" role="img">
            <path d="M1 29H99" stroke="#e7eced"/>
            ${!atRef&&overlay&&ghost[k]?`<path stroke="#b3bcc4" stroke-width="1.3" d="${ghost[k]}"/>`:''}
            <path d="${path(w,gains[index])}" stroke="${color}" stroke-width="${atRef?2:1.55}"/></svg>`:'<span class="soft">—</span>'}
        </td>`;
      }).join('');
      return `<tr data-unit="${i}" class="${atRef?'refDay':''} ${row.conflict?'dayConflict':''}">
        <td><button class="dayClick" data-ref="${i}" title="${esc(u.name)} · ${esc(s.task)} · Click to make reference">
          <b style="color:${color}">${stamp(u.date)} &nbsp; Ch${u.ch} U${u.unit}</b>
          <small>Day ${s.day} · ${esc(stage)} · Track ${u.track}${row.conflict?' !':''}</small>${u.ch===row.peak?'':`<small>Peak site ${row.peak}</small>`}</button></td>
        ${cells}<td>${signed(span?row.own:row.shift,1)}</td><td>${fmt(row.r,2)}</td>
        <td>${atRef?'<b class="refTag">Ref.</b>':`<button data-compare="${i}">Compare</button>`}</td>
      </tr>`;
    }).join('')}</tbody></table>`;
  table.scrollTop=prevY;table.scrollLeft=prevX;
  const present=[...new Set(rows.map(r=>C.sessions[U[r.id].date].stage))];
  const key=present.map(stage=>`<b style="color:${stages[stage]?.[1]||'#364f6a'}">${esc(stages[stage]?.[0]||stage)}</b>`).join(' &nbsp; ');
  $('waveKey').innerHTML=`${key} &nbsp; · &nbsp; Click a date to re-center. ${overlay?'Gray shows the reference. ':''}Rows use Units.csv IDs. Columns use reference-day sites and Δy (µm). ${span?'Shift is the change in raw peak depth. The highlighted path marks peak depth.':'Shift is drift relative to the reference. Each group of five shows one contact per depth.'} r compares ${raw?'raw':'corrected'} traces at the ten fixed sites. A dash means unavailable. ${C.inferred?esc(inferred):''}`;
}
$('traces').onclick=e=>{
  const button=e.target.closest('button');if(!button)return;
  if(button.dataset.ref!=null){$('reference').value=button.dataset.ref;fetchWaves();}
  if(button.dataset.compare!=null)inspectDays(+$('reference').value,+button.dataset.compare);
};
$('locate').onclick=()=>{
  const el=document.querySelector('#waveTable .refDay');
  if(el)$('traces').scrollTop=el.offsetTop-$('traces').clientHeight*.45;
  const pk=document.querySelector('#waveTable th.peak');
  if(pk&&matrix.span)$('traces').scrollLeft=pk.offsetLeft-$('traces').clientWidth*.45;
};
$('waveDialog').onclose=()=>{waveRequest++;};
$('historyBtn').onclick=()=>historyFor(app.i);
$('reference').onchange=()=>fetchWaves();
$('trackSet').onchange=selectTracks;
$('traceMode').onchange=()=>fetchWaves();
$('normalize').onchange=renderMatrix;
$('overlay').onchange=renderMatrix;
$('checkPair').onclick=async()=>{
  const {i,j}=app,panel=$('pairNote'),key=keyOf(i,j);
  if(j==null)return;
  if(!panel.hidden&&panel.dataset.pair===key){panel.hidden=true;return;}
  panel.dataset.pair=key;panel.hidden=false;panel.textContent='Checking these two recordings…';
  try{
    const facts=await post('pair',{a:i,b:j,reviews:settingsForGraph().reviews});
    if(key!==keyOf(app.i,app.j)||panel.hidden)return;
    let extra=[];
    if(facts.coincident){
      extra.push(`A / B · ${facts.spikes.map(count).join(' / ')} spikes`,`${count(facts.exact)} exact shared times`);
      for(const ms of [.1,.5,1,2])extra.push(`±${ms} ms · ${count(facts.coincident[ms])} pairs`);
    }else{
      extra.push(`Session gap ${facts.gap}`,`Corrected distance ${fmt(facts.dist,1)} µm`);
      if(facts.source)extra.push(`Waveform r ${fmt(facts.wf_r)}`,`PSTH r ${fmt(facts.psth_r)} (${esc(facts.source)})`,`ACG r ${fmt(facts.acg_r)}`,`q+ ${fmt(facts.q_plus_one,5)}`);
    }
    panel.innerHTML=`<button class="plain" id="closePair">Close</button><b>${esc(facts.reason)}</b><div>${extra.join(' &nbsp; | &nbsp; ')}</div>`;
    if(facts.chain){
      panel.insertAdjacentHTML('beforeend',`<div class="chainInfo">The default screen places both tracks in one proposed chain. <button id="defaultGroup">View ${facts.chain.days} days · ${facts.chain.tracks.length} tracks</button></div>`);
      $('defaultGroup').onclick=()=>historyFor(i,facts.chain.tracks);
    }else if('chain' in facts)panel.insertAdjacentHTML('beforeend','<div class="chainInfo">The default screen keeps these tracks separate.</div>');
    $('closePair').onclick=()=>panel.hidden=true;
  }catch(e){panel.textContent=e.message;}
};
$('ratSelect').innerHTML=Object.keys(roster.rats).map(r=>option(r,r)).join('');
$('ratSelect').value=C.rat;
$('ratSelect').onchange=()=>location.assign('/r/'+encodeURIComponent($('ratSelect').value)+'/');
$('sourceLabel').textContent=subject.probe+'  ·  '+inferred+(roster.unavailable.length?'  ·  Unavailable '+roster.unavailable.join(', '):'');
$('sourceLabel').title='Input '+roster.file;
for(const button of document.querySelectorAll('[data-close]'))button.onclick=()=>button.closest('dialog').close();
boot();
