'use strict';
let lib,region='',job='',overview,chain,selected='',section='members',selectedRow=0,anchor=null,options=[],visible=[],searchSet=null;
let serial=0,loadId=0,waveId=0,clearMessage,searchToken=0;
const limit=()=>Math.min(overview.sessions.length,$('window').value==='all'?Infinity:Number($('window').value));
const when=u=>date(overview.sessions[u.date]);
const activeTrack=()=>overview.tracks.find(t=>t.track===selected);
const trackText=v=>v?'cluster '+esc(v):'unassigned';

function notice(text,error=false){
  clearTimeout(clearMessage);$('message').hidden=false;$('message').className=error?'error':'';
  $('message').textContent=text;clearMessage=setTimeout(()=>$('message').hidden=true,error?9000:3600);
}
async function api(path,data={}){
  const res=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Chain':'1'},body:JSON.stringify(path==="configure"?data:{key:job,...data})});
  const result=await res.json();
  if(!res.ok)throw Error(result.error);
  return result;
}
window.addEventListener('unhandledrejection',e=>{notice(e.reason.message||String(e.reason),true);console.error(e.reason)});
function modal(title,body){
  $('modalTitle').textContent=title;$('modalBody').innerHTML=body;
  if(!$('modal').open)$('modal').showModal();
}
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('loading').oncancel=e=>e.preventDefault();
$('help').onclick=()=>modal('How to review a chain',
  '<ol><li>Choose a rat and region. Each cluster comes from <b>Units.csv</b>. Search by ClusterID or UnitName.</li>'+
  '<li>The top timeline row shows chain status. The lower row shows behavior. Split colors indicate mixed sessions. Hover or focus to see the protocol. Select a member as B. Use <b>Session A</b> to compare any other date, or the buttons for immediate neighbors. <b>Whole chain</b> shows all member waveforms, PSTHs and rasters. Orange marks weak consecutive links. A weak link alone cannot tell which side is wrong.</li>'+
  '<li>Use <b>Find misses</b> to rank the strongest candidate for each vacant session across the recording set. Use <b>Gaps</b>, <b>Before</b> or <b>After</b> to look for other recordings. Gaps show the lower of the two flanking scores for sorting. Compare both sides and inspect the donor history.</li>'+
  '<li><b>Detach</b> leaves a recording unassigned. <b>Move</b> transfers only the chosen unit. No cluster is merged automatically.</li>'+
  '<li>Press <b>A</b> or select <b>✓ Approve A–B</b> to date the displayed link. <b>Remove check</b> clears it. The check appears on the later recording beside the link to its previous neighbor.</li><li>Use <b>Mark reviewed</b> for the entire chain. Both dates use your local calendar. Edits save to disk immediately. <b>Undo</b> reverses the last action for this recording set. <b>Export CSV</b> writes a dated copy.</li></ol>'+
  '<p>In <b>Position across sessions</b>, compare the two XY maps or choose <b>By session</b>. A date has the same color in both panels. Select a dot or date bar to inspect that recording. An outlined B without a filled center is a candidate.</p>'+
  '<p>In <b>Spike waveforms</b>, choose a site to enlarge it. <b>Aligned</b> shifts B by the lag that maximizes correlation over five offsets from −2 to +2 samples. In <b>Whole chain → Waveforms</b>, choose <b>Overlay</b> to compare dates. Hover over a date to highlight it and uncheck it to hide it. <b>Separate</b> restores the individual plots. Display controls leave scores and assignments unchanged.</p>'+
  '<p>Choose <b>Rasters &amp; SDF</b> to inspect spikes around each event. Each row is one occurrence in time order, including rows with no spikes. A and B have independent trial numbers. Select an event to enlarge it, or select <b>SDF only</b> for curves alone.</p>'+
  '<p>Use ← and → for neighboring clusters and ↑ and ↓ for recordings. Click a date on the timeline to jump directly to a session.</p>'+
  '<p class="fine">In the <b>P(same) map</b>, the row is B and the column is A. Select a square to inspect any pair. Low scores can reflect drift or task changes. These flags never detach a recording.</p><p class="fine">The model ranks candidates using waveform correlation, autocorrelogram correlation and distance. For prepared 38-site data, matched PSTHs screen positive training examples only. Original files are always read-only.</p>');
function settings(){
  for(const [name,value] of Object.entries(lib.cfg))$('form').elements[name].value=value;
  // Changing studies must not silently reuse another study's signals or templates.
  const fields=$('form').elements;
  fields.units.oninput=()=>{
    const change=fields.units.value.trim()!==lib.cfg.units;
    if(change){
      for(const name of ['raw','saved','reference']){
        if(fields[name].value===lib.cfg[name]||fields[name].value===lib.defaults[name])fields[name].value='';
      }
    }
    $('useSaved').hidden=change||!lib.defaults.saved;
    $('useRef').hidden=change||!lib.defaults.reference;
  };
  $('useSaved').hidden=!lib.defaults.saved;
  $('useRef').hidden=!lib.defaults.reference;
  $('useSaved').onclick=()=>$('form').elements.saved.value=lib.defaults.saved;
  $('useRef').onclick=()=>$('form').elements.reference.value=lib.defaults.reference;
  $('clearExtra').onclick=()=>{$('form').elements.saved.value='';$('form').elements.reference.value=''};
  $('formError').textContent=lib.error||'';$('settings').showModal();
}
$('config').onclick=settings;
$('form').onsubmit=async e=>{
  e.preventDefault();const cfg=Object.fromEntries(new FormData(e.target));
  try{lib=await api('configure',cfg);$('settings').close();region='';$('find').value='';renderHome()}
  catch(err){$('formError').textContent=err.message}
};
async function home(){
  ++loadId;++waveId;job='';lib=await api('list');renderHome();
  if(!lib.groups.length)settings();
}
$('brand').onclick=$('back').onclick=()=>{history.replaceState(null,'',location.pathname);return home()};
function renderHome(){
  $('home').hidden=false;$('work').hidden=true;$('crumb').textContent='';document.title='DANT · Chain Audit';
  const cfg=lib.cfg;
  $('threeSessions').hidden=!lib.threeSessions;
  $('sourceName').textContent=cfg.source==='r'?'Raw r arrays':'Binary recordings';
  $('unitPath').textContent=cfg.units||'Choose Units.csv to start';
  $('sdfPath').textContent=(cfg.saved?'Saved SDFs · '+cfg.saved:'SDFs computed from spike times and events')+
    (cfg.reference?'  ·  Common templates enabled':lib.groups.some(g=>g.expanded)?'  ·  38-site models where available':'  ·  Peak-channel scoring');
  $('out').textContent='Review files and exports  ·  '+lib.out;
  const sum=k=>fmt(lib.groups.reduce((s,g)=>s+g[k],0));
  $('totals').innerHTML=[['Sets',lib.groups.length],['Units',sum('units')],['Clusters',sum('tracks')]].map(([k,v])=>'<span><b>'+v+'</b>'+k+'</span>').join('');
  const regions=['',...new Set(lib.groups.map(g=>g.title.split(' · ')[1]).filter(Boolean))];
  $('regions').innerHTML=regions.map(r=>'<button class="'+(r===region?'on':'')+'" data-region="'+esc(r)+'">'+esc(r||'All regions')+'</button>').join('');
  const shown=lib.groups.filter(g=>(!region||g.title.split(' · ')[1]===region)&&g.title.toLowerCase().includes($('find').value.trim().toLowerCase()));
  $('shown').textContent=qty(shown.length,'recording set');
  $('groups').innerHTML=shown.map(g=>{
    const [rat,...rest]=g.title.split(' · '),complete=g.raw===g.sessions;
    const unavailable=cfg.source==='r'&&!complete?'Missing arrays':cfg.reference&&!g.templates?'No templates':'';
    return '<tr><td><b>'+esc(rat)+'</b> '+(rest.length?tag(rest.join(' · '),'teal'):'')+(g.expanded?tag('38 sites','teal'):'')+(g.conflicts?tag(g.conflicts+' conflicts','amber'):'')+
      '</td><td>'+g.sessions+'</td><td>'+fmt(g.units)+'</td><td>'+fmt(g.tracks)+'</td><td>'+fmt(g.multi)+
      '</td><td>'+tag(g.raw+' / '+g.sessions,complete?'teal':'')+'</td><td><button data-open="'+esc(g.title)+'" '+(unavailable?'disabled title="Use Data sources to switch to binary or clear the template folder"':'')+'>'+
      (unavailable||'View chains →')+'</button></td></tr>';
  }).join('')||'<tr><td colspan="7">No recording sets match.</td></tr>';
}
$('find').oninput=renderHome;
$('regions').onclick=e=>{if(e.target.dataset.region!=null){region=e.target.dataset.region;renderHome()}};
$('groups').onclick=e=>{const r=e.target.closest('[data-open]');if(r)openSet(r.dataset.open)};
async function openSet(title,track='',unit='',compare=''){
  $('loadTitle').textContent=title;$('loadMsg').textContent='Checking input files…';$('loading').showModal();
  try{
    let info=await api('open',{title,inventory:lib.inventory});job=info.key;
    while(info.running){
      $('loadMsg').textContent=info.status;
      await new Promise(resolve=>setTimeout(resolve,400));
      info=await api('status');
    }
    if(info.error)throw Error(info.error);
    overview=await api('overview');
    $('home').hidden=true;$('work').hidden=false;
    $('rat').textContent=title;$('crumb').textContent='Review clusters   /   '+title;
    document.title=title+' · Chain Audit';
    ++searchToken;$('search').value='';searchSet=null;selected='';chain=null;$('hide').checked=false;$('filter').innerHTML='';
    refresh();
    const initial=visible.find(r=>r.track===track)||visible[0];
    await choose(initial.track,'members',initial.track===track&&unit?unit:null,compare);
  }catch(err){
    $('loading').close();modal('Could not open this recording set','<p>'+esc(err.message)+'</p><button id="retry">Check data sources</button>');
    $('retry').onclick=()=>{$('modal').close();settings()};
  }finally{$('loading').close()}
}
const filters={
  all:['All clusters',()=>true],weak:['Weak links',t=>t.weak],gaps:['With gaps',t=>t.gaps],
  outlier:['Possible outliers',t=>t.outliers],blocks:['Conflicting groups',t=>t.groups],isolated:['Weak across chain',t=>t.isolated],
  multi:['Multi-session',t=>t.n>1],single:['Singletons',t=>t.n===1],
  missing:['Unscored links',t=>t.unknown],edited:['Edited',t=>t.edited],reviewed:['Reviewed',t=>t.reviewed],
  conflict:['Date conflicts',t=>t.conflicts]
};
function refresh(){
  const f=$('filter').value||'all',a=overview;
  $('filter').innerHTML=Object.entries(filters).map(([key,[name,fn]])=>'<option value="'+key+'">'+name+' · '+fmt(a.tracks.filter(fn).length)+'</option>').join('');
  $('filter').value=f;
  $('done').textContent=fmt(a.tracks.filter(t=>t.reviewed).length)+' reviewed';
  $('undo').disabled=!a.actions.length;
  $('discover').disabled=!a.models;
  $('discover').title=a.models?'Rank possible additions across all clusters':'Insufficient data for the Bayes ranking';
  $('log').textContent='History · '+a.actions.length;
  $('method').innerHTML=tag(a.source==='r'?'Raw r':'Binary','teal')+'<span>'+esc(a.method)+' · '+esc(a.metric)+'</span><span>·</span><button class="plain" id="explain">'+
    (a.models?'Bayes model ↗':'Manual inspection · no model')+'</button>'+tag(a.unassigned+' unassigned')+
    (a.warning?'<span class="warn">'+esc(a.warning)+'</span>':'');
  $('explain').onclick=()=>modal('How the score works',
    '<p>The naïve Bayes model uses '+esc(a.method.toLowerCase())+' waveform similarity, ACG similarity and '+esc(a.metric.toLowerCase())+' distance. The search radius is strictly below 100 µm on the same shank.</p>'+
    (a.twoWindows?'<p>Each peak defines a 38-site neighborhood. We compare both recordings at the same coordinates in each neighborhood and maximize the mean r at one common lag (±2 samples). Each window needs ≥4 sites and ≥50% of its anchor signal.</p>'+
    '<p>Training retained '+fmt(a.psthTraining.kept)+' of '+fmt(a.psthTraining.before)+' positive pairs with matched PSTH r ≥ 0.5. '+fmt(a.psthTraining.low)+' were below threshold and '+fmt(a.psthTraining.missing)+' lacked comparable responses. Controls and the prior are unchanged. PSTH is excluded from prediction.</p>':
    '<p>Waveform r is the largest signed Pearson correlation across lags −2 through +2 samples. The earlier catalog row supplies a fixed central window. Each window is centered and normalized separately. All shared sites use the same shift. Positive shifts move the displayed B trace to the right.</p>')+
    '<p>Reference pairs for this recording set include <b>'+fmt(a.training[0])+'</b> original within-cluster pairs and <b>'+fmt(a.training[1])+'</b> same-session controls. Each prediction holds out the original clusters of both recordings.</p>'+
    '<p>'+a.models+' of 15 training splits have enough evidence. Pairs without sufficient measurements or training examples show a dash.</p>'+
    '<p>Scores below 20% flag a link for inspection. The model learns from the original assignments, which may contain errors. Treat its output as a ranking aid. A high score alone never changes a cluster.</p>');
  $('save').textContent=(a.version==='initial'?'Decisions will save here  ·  ':'Saved  ·  ')+a.log;
  renderList();
}
function renderList(){
  const f=filters[$('filter').value][1],q=$('search').value.trim().toLowerCase();
  const weight=t=>t.conflicts?0:t.weak?1:t.unknown?2:t.gaps?3:t.n>1?4:5;
  visible=overview.tracks.filter(t=>f(t)&&(!$('hide').checked||!t.reviewed)&&
    (!q||t.track.toLowerCase().includes(q)||(t.local&&t.local.toLowerCase().includes(q))||searchSet?.includes(t.track)))
    .sort((a,b)=>(q?Number(b.track===q)-Number(a.track===q):0)||weight(a)-weight(b)||b.weak-a.weak||b.n-a.n||a.track.localeCompare(b.track,undefined,{numeric:true}));
  $('listCount').textContent=qty(visible.length,'cluster');
  $('tracks').innerHTML=visible.map(t=>'<button data-track="'+esc(t.track)+'" class="track '+(selected===t.track?'selected':'')+'"><span class="line"><span>'+
    (t.reviewed?'✓ ':'')+'#'+esc(t.track)+(t.local?' <small>· DANT '+esc(t.local)+'</small>':'')+'</span>'+
    (t.conflicts?tag('Conflict','amber'):t.weak?tag(t.weak+' weak','amber'):t.unknown?tag(t.unknown+' unscored'):t.gaps?tag(t.gaps+' gaps','teal'):t.edited?tag('Edited','teal'):'')+
    '</span><span class="fine">'+qty(t.n,'unit')+(t.gaps?' · '+qty(t.gaps,'gap'):'')+(t.edited?' · Edited':'')+(t.groups?' · Check groups':t.outliers?' · Check outlier':t.isolated?' · Low support':'')+
    (t.reviewedOn?' · Reviewed '+esc(t.reviewedOn):t.approved?' · ✓ '+t.approved+'/'+(t.n-1)+' links':'')+'</span></button>').join('')||'<div class="blank">No clusters match these filters.</div>';
  $('next').disabled=!visible.some(t=>!t.reviewed&&t.track!==selected);
}
$('filter').onchange=$('hide').onchange=()=>{renderList();$('tracks').scrollTop=0};
$('search').oninput=async()=>{
  const q=$('search').value.trim(),token=++searchToken;
  const result=q?await api('locate',{text:q}):null;
  if(token===searchToken){searchSet=result;renderList();$('tracks').scrollTop=0}
};
$('search').onkeydown=e=>{if(e.key==='Enter'&&visible.length)choose(visible[0].track)};
$('tracks').onclick=e=>{const b=e.target.closest('[data-track]');if(b)choose(b.dataset.track)};
function step(dir,unreviewed=false){
  let n=visible.findIndex(t=>t.track===selected);
  for(let k=0;k<visible.length;k++){
    n=(n+dir+visible.length)%visible.length;
    if(!unreviewed||!visible[n].reviewed){choose(visible[n].track);break}
  }
}
$('next').onclick=()=>step(1,true);
$('window').onchange=()=>choose(selected,section);
async function choose(t,tab='members',focus=null,ref=null){
  const token=++loadId;++waveId;
  selected=t;chain=null;
  for(const b of $('tracks').querySelectorAll('[data-track]'))b.classList.toggle('selected',b.dataset.track===t);
  $('tracks').querySelector('.selected')?.scrollIntoView({block:'nearest'});
  $('next').disabled=!visible.some(x=>!x.reviewed&&x.track!==t);
  $('body').hidden=true;$('empty').hidden=false;$('empty').textContent='Checking the chain and surrounding sessions…';
  $('review').disabled=true;
  const data=await api('chain',{track:t,window:limit()});
  if(token!==loadId)return;
  chain=data;
  const s=activeTrack();
  $('title').innerHTML='Cluster #'+esc(t)+(s.local?' · DANT '+esc(s.local):'')+(s.reviewed?' '+tag('✓ Reviewed · '+s.reviewedOn,'teal'):'');
  $('sub').textContent=[qty(s.n,'recording'),qty(s.weak,'weak link'),qty(s.gaps,'empty session'),qty(s.unknown,'unscored link'),s.n>1?s.approved+' of '+(s.n-1)+' links approved':''].filter(Boolean).join('  ·  ');
  $('review').textContent=s.reviewed?'Review note':'Mark reviewed';
  $('review').disabled=!s.n||!!s.conflicts;
  if(!s.n){$('empty').textContent='No current members. See History to undo the last change.';return}
  $('empty').hidden=true;$('body').hidden=false;
  $('timelineNote').textContent=qty(overview.sessions.length,'session')+' · '+overview.scope;
  $('main').scrollTop=0;
  if(typeof ref==='string')ref=chain.members.find(u=>u.name===ref)?.id;
  return showTab(tab,focus,ref);
}
// Colors are tied to task names across recording sets. Keep the original protocols in the detail line.
const taskPalette=new Map([
  ['autoshaping',['Autoshaping','#8063c0']],['leverpress',['Press','#267ab9']],['press',['Press','#267ab9']],
  ['wait',['Wait','#e1a01f']],['srt',['SRT','#0c9a9a']],['selftimed',['Self-timed','#d75a79']],
  ['doubletone',['Double tone','#46559b']],['variedtone',['Varied tone','#975183']],
  ['flash',['Flash','#88a52f']],['passive',['Passive','#8b6a4e']],['',['Unknown','#ccd5dc']]
]);
function behavior(day){
  const m=overview.sessionInfo?.[day]||{};
  const raw=(m.TaskFamily||m.SessionType||m.Task||'').split(';');
  // Some schedules list passive listening only in the protocol field of a mixed session.
  if(m.TaskFamily && /(^|;)PassiveListening(_|;|$)/i.test(m.Task||''))raw.push('Passive');
  const tasks=new Map();
  for(const entry of raw){
    const key=entry.toLowerCase().replace(/[\s_-]/g,'');
    const known=taskPalette.get(key);
    if(known)tasks.set(...known);
    else{
      const hue=Array.from(key).reduce((h,c)=>(31*h+c.codePointAt(0))%360,0);
      tasks.set(entry,'hsl('+hue+',55%,45%)');
    }
  }
  const name=[...tasks.keys()].join(' + ');
  const detail=[name,m.SessionType,m.Task,m.CueTypes].filter(Boolean)
    .filter((part,i,all)=>all.findIndex(v=>v.toLowerCase()===part.toLowerCase())===i).join(' · ');
  const colors=[...tasks.values()];
  const stops=colors.map((v,k)=>v+' '+100*k/colors.length+'% '+100*(k+1)/colors.length+'%');
  const fill=colors.length===1?colors[0]:'linear-gradient(135deg,'+stops.join(',')+')';
  return {tasks,name,detail,fill};
}
const taskKey=fill=>'<i class="taskKey" style="background:'+fill+'" aria-hidden="true"></i>';
function taskText(day){
  const t=behavior(day);
  return '<span class="taskText" title="'+esc(t.detail)+'">'+taskKey(t.fill)+esc(t.name)+'</span>';
}
function timeline(day=options[selectedRow]?.date){
  const dates=overview.sessions,byDate=new Map(chain.members.map(u=>[u.date,u])),slots=new Map(chain.slots.map(s=>[s.day,s]));
  const legend=new Map(),bar=$('timeline'),focused=bar.contains(document.activeElement);
  bar.innerHTML=dates.map((s,i)=>{
    const u=byDate.get(i),slot=slots.get(i),status=u?(u.prev?.p!=null&&u.prev.p<overview.cut?'low':'member'):slot?.kind==='gap'?'missing':slot?'side':'';
    const task=behavior(i),approved=u?.prev?.approvedOn;
    task.tasks.forEach((color,name)=>legend.set(name,color));
    const hint=date(s)+' · '+esc(task.detail)+' · '+(u?esc(u.name):slot?qty(slot.options.length,'candidate'):'Outside search')+
      (approved?' · Link to previous approved '+esc(approved):'');
    return '<button data-day="'+i+'" title="'+hint+'" aria-label="'+hint+'" class="'+status+(i===day?' current':'')+'" '+
      (i===day?'aria-current="true" ':'')+(!status?'aria-disabled="true"':'')+'>'+
      '<span class="statusCell'+(approved?' checked':'')+'">'+(approved?'✓':'')+'</span>'+
      '<span class="behaviorCell" style="background:'+task.fill+'"></span></button>';
  }).join('');
  $('firstDay').innerHTML=date(dates[0]);
  $('lastDay').innerHTML=date(dates.at(-1));
  $('behaviorLegend').innerHTML=[...legend].map(([name,fill])=>'<span>'+taskKey(fill)+esc(name)+'</span>').join('')+
    (chain.members.some(m=>m.prev?.approvedOn)?'<span class="approval">✓ Approved with previous member</span>':'');
  const current=bar.querySelector('.current');
  if(current){
    const x=current.offsetLeft-bar.scrollLeft;
    if(x<3||x+current.offsetWidth>bar.clientWidth-3)bar.scrollLeft=current.offsetLeft-bar.clientWidth/2;
    if(focused)current.focus({preventScroll:true});
  }
  sessionDetail(current);
}
function sessionDetail(cell){
  const d=cell?.dataset.day;
  $('sessionDetail').innerHTML=d==null?'Hover over a session to see its task':date(overview.sessions[d])+' · '+esc(behavior(d).detail);
}
$('timeline').onpointerover=$('timeline').onfocusin=e=>sessionDetail(e.target.closest('[data-day]')||$('timeline').querySelector('.current'));
$('timeline').onpointerleave=$('timeline').onfocusout=()=>sessionDetail($('timeline').querySelector('.current'));
$('timeline').onclick=e=>{
  const b=e.target.closest('[data-day]');
  if(!b||b.hasAttribute('aria-disabled'))return;
  const d=Number(b.dataset.day),slot=chain.slots.find(s=>s.day===d);
  showTab(slot?slot.kind:'members',d);
};
const sections={members:'Members',gap:'Gaps',before:'Before',after:'After'};
function showTab(key,focus=null,ref=null){
  section=key;anchor=null;
  if(key!=='members')history.replaceState(null,'',location.pathname);
  const slots=chain.slots.filter(s=>s.kind===key);
  const counts=k=>k==='members'?chain.members.length:chain.slots.filter(s=>s.kind===k).length;
  $('tabs').innerHTML=Object.entries(sections).map(([k,name])=>'<button data-tab="'+k+'" class="'+(k===key?'on':'')+'">'+name+' <b>'+counts(k)+'</b></button>').join('');
  let text='',heading='';
  options=[];
  if(key==='members'){
    options=chain.members;
    selectedRow=focus==null?options.findIndex(r=>r.suspect):options.findIndex(r=>typeof focus==='string'?r.name===focus:r.date===focus);
    if(selectedRow<0)selectedRow=options.findIndex(r=>r.prev?.p!=null&&r.prev.p<overview.cut);
    if(selectedRow<0)selectedRow=Math.min(1,options.length-1);
    heading='Current members';
    text=options.map((u,i)=>rowHTML(u,i,u.prev?.p,u.suspect?'Check both sides':i?'vs previous':'First recording')).join('');
  }else{
    heading=key==='gap'?'Inside the chain':key==='before'?'Before the first unit':'After the last unit';
    if(key==='before')slots.reverse();
    for(const s of slots){
      text+='<div class="slot" data-slot="'+s.day+'">'+date(overview.sessions[s.day])+' · '+taskText(s.day)+' · '+qty(s.options.length,'candidate')+'</div>';
      for(const u of s.options){
        text+=rowHTML(u,options.length,u.support,trackText(u.track),true);options.push(u);
      }
    }
    if(!slots.length)text='<div class="blank">No sessions in this range.</div>';
    if(focus==null){
      selectedRow=options.length?options.reduce((best,r,k)=>(r.support??-1)>(options[best].support??-1)?k:best,0):-1;
    }else selectedRow=options.findIndex(r=>r.date===focus);
  }
  $('members').innerHTML='<div class="panelHead"><h3>'+heading+'</h3><div class="row wrap chainViews"><button class="tiny" id="fullChain">Whole chain</button><button class="tiny" id="allPairs" title="All pairs in this chain, including distant dates">P(same) map</button></div><p>'+
    (key==='members'?'Each score compares adjacent members.':key==='gap'?'Ranked within each date by the lower flank score.':'Ranked within each date by the nearest endpoint score.')+
    '</p></div><div class="list">'+text+'</div>';
  $('fullChain').onclick=()=>wholeChain();
  $('allPairs').onclick=()=>wholeChain(4);
  if(chain.check?.stats.total){
    const t=activeTrack();
    $('allPairs').textContent='P(same) map · '+fmt(chain.check.stats.total);
    if(t.groups||t.isolated)$('allPairs').classList.add('flagPairs');
  }
  if(selectedRow>=0)return selectRow(selectedRow,ref);
  else{
    ++waveId;timeline(focus);
    $('evidence').style.minHeight='';
    $('evidence').innerHTML='<div class="blank"><h3>No candidate in this search</h3><p>Check another session or expand the end window. A missing candidate does not establish that the cell was absent.</p></div>';
    $('evidence').insertAdjacentHTML('beforeend','<section class="positionBlock"></section>');
    drawPositions(null,null);
    if(focus!=null)$('members').querySelector('[data-slot="'+focus+'"]')?.scrollIntoView({block:'nearest'});
  }
}
function drawPositions(a,b){
  probeView.positions($('evidence').querySelector('.positionBlock'),a,b,u=>{
    if(section==='members')selectRow(chain.members.indexOf(u));
    else showTab('members',u.name);
  });
}
function rowHTML(u,i,p,desc,other=false){
  const mark=p==null?(u.prev||other?tag('—'):''):tag(percent(p),p<overview.cut?'amber':p>=.9?'teal':'');
  return '<button class="memberRow" data-row="'+i+'" title="'+esc(u.name)+'"><span class="line">'+(other?label(u):'<span>'+when(u)+' · '+taskText(u.date)+'</span>')+mark+'</span><span class="fine">'+
    (other?desc+' · '+qty(u.donorN,'unit')+(u.overlap?' · overlaps':''):label(u)+' · '+desc)+'</span>'+
    (!other&&chain.check?.rows[i]?.isolated?'<span class="fine warn">'+(chain.check.rows[i].outlier?'Possible outlier':'Low support')+' · '+chain.check.rows[i].weak+'/'+chain.check.rows[i].scored+' weak</span>':'')+
    (!other&&u.prev?.approvedOn?'<span class="approval">✓ Approved with previous · '+esc(u.prev.approvedOn)+'</span>':'')+'</button>';
}
$('tabs').onclick=e=>{const tab=e.target.closest('[data-tab]');if(tab)showTab(tab.dataset.tab)};
$('members').onclick=e=>{const b=e.target.closest('[data-row]');if(b)selectRow(+b.dataset.row)};
document.addEventListener('keydown',e=>{
  if($('work').hidden||!chain||!chain.members.length||document.querySelector('dialog[open]')||e.altKey||e.metaKey||e.ctrlKey||/INPUT|SELECT|TEXTAREA/.test(e.target.tagName))return;
  if(e.key.toLowerCase()==='a'&&!e.shiftKey&&!e.repeat&&!e.isComposing&&!e.target.isContentEditable){
    const approve=$('approveLink');
    if(approve?.dataset.action==='approve'&&!approve.disabled&&!$('body').hidden){e.preventDefault();approve.click()}
    return;
  }
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();step(e.key==='ArrowLeft'?-1:1)}
  if(options.length&&(e.key==='ArrowUp'||e.key==='ArrowDown')){e.preventDefault();selectRow(Math.max(0,Math.min(options.length-1,selectedRow+(e.key==='ArrowUp'?-1:1))))}
});


function unitTitle(u,t,k){
  const meta=[taskText(u.date),trackText(u.track),t.shank?'shank '+esc(+t.shank):'',t.rate?num(+t.rate,1)+' Hz':'',fmt(t.count)+' spikes'].filter(Boolean);
  return '<div class="unit '+(k?'orange':'blue')+'"><b><em>'+(k?'B':'A')+'</em>'+esc(t.name)+'</b><div class="fine">'+meta.join(' · ')+'</div></div>';
}
function metrics(p){
  return '<div class="metrics">'+[[percent(p.p),'Bayes score'],[num(p.w,3),'Waveform r'],[num(p.r,3),'ACG r'],[num(p.d,1)+' µm',overview.metric==='Depth only'?'Depth difference':'XY distance']].map(([v,k],i)=>
    '<div><div class="fine">'+k+'</div><strong class="'+(!i&&p.p!=null&&p.p<overview.cut?'warn':'')+'">'+v+'</strong></div>').join('')+'</div>'+
    (p.reason?'<div class="hint">'+esc(p.reason)+' · No Bayes score</div>':'');
}
function memberRefs(u){
  const i=chain.members.indexOf(u),m=chain.members;
  return [i?{anchor:m[i-1].id,...u.prev}:null,i+1<m.length?{anchor:m[i+1].id,...m[i+1].prev}:null].filter(Boolean);
}
async function selectRow(k,ref=null){
  const u=options[k];if(!u)return;
  selectedRow=k;
  for(const b of $('members').querySelectorAll('[data-row]'))b.classList.toggle('selected',+b.dataset.row===k);
  const focus=$('members').querySelector('.selected'),list=focus.parentElement;
  if(focus.offsetTop+focus.offsetHeight>list.offsetTop+list.scrollTop+list.clientHeight||focus.offsetTop<list.offsetTop+list.scrollTop)
    list.scrollTop=focus.offsetTop-list.offsetTop-list.clientHeight/2;
  timeline();
  const current=section==='members',refs=current?memberRefs(u):u.comp;
  const choices=chain.members.filter(m=>m.id!==u.id&&(current||m.date!==u.date));
  anchor=choices.some(m=>m.id===ref)||refs.some(p=>p.anchor===ref)?ref:refs[0]?.anchor??null;
  const neighbor=refs.some(p=>p.anchor===anchor);
  const other=byId(anchor);
  const token=++waveId;
  // Keep the page at the same height when using arrows from the plots.
  const panelHeight=$('evidence').offsetHeight;
  $('evidence').style.minHeight=panelHeight+'px';
  $('evidence').innerHTML='<div class="blank">Loading waveforms and task responses…</div>';
  const result=other?await api('compare',{i:other.id,j:u.id}):{right:await api('trace',{i:u.id})};
  if(token!==waveId)return;
  const traces=[result.left,result.right];
  let html='<div class="row">'+(other?unitTitle(other,result.left,0):'')+unitTitle(u,result.right,1)+'</div>';
  if(other){
    const picker=choices.length?'<label for="sessionA" class="fine blue">Session A</label>'+
      '<select id="sessionA" aria-label="Session A" title="Compare B with any other session in this chain">'+
      (!choices.includes(other)?'<option disabled selected>Choose another date</option>':'')+
      choices.map(m=>'<option value="'+m.id+'"'+(m.id===anchor?' selected':'')+'>'+when(m)+' · '+label(m)+' · '+esc(behavior(m.date).name)+(m.date===u.date?' · Same session':'')+'</option>').join('')+'</select>':'';
    html+='<div id="compareNav" class="row wrap"><span class="fine">Compare B with</span>'+picker+refs.map(p=>'<button class="'+(p.anchor===anchor?'chosen':'')+'" data-ref="'+p.anchor+'">'+
      (p.approvedOn?'✓ ':'')+when(byId(p.anchor))+' · '+percent(p.p)+'</button>').join('')+'</div>'+
      (!neighbor?'<p class="fine">Comparison only · '+(other.date===u.date?'Same session':qty(Math.abs(other.date-u.date)-1,'intervening session'))+' · Only consecutive chain members can be approved.</p>':'')+metrics(result.pair);
    if(current&&neighbor&&u.bridge)html+='<div class="'+(u.suspect?'hint':'fine')+'">'+(u.suspect?'Check B closely. Both adjacent links are weak. ':'')+
      'Neighbors compared without B · '+percent(u.bridge.p)+'</div>';
  }else html+='<p class="fine">One recording in this cluster. Check before and after for extensions.</p>';
  const canApprove=current&&neighbor&&other&&other.date!==u.date;
  const approved=result.pair?.approvedOn;
  const approval=approved?
    '<span class="approval" title="'+esc(result.pair.approvedAt)+'">✓ A–B approved · '+esc(approved)+'</span><button id="approveLink" class="tiny">Remove check</button>':
    '<button id="approveLink" class="primary" data-action="approve" aria-keyshortcuts="a" title="Approve this consecutive pair (A)">✓ Approve A–B <kbd>A</kbd></button>';
  html+='<div class="callout line wrap"><div class="grow">'+(current?'Selected member <b>B</b> · '+when(u):
    'Candidate <b>B</b> · '+trackText(u.track)+(u.donorN?' · '+qty(u.donorN,'unit'):'')+
    (u.overlap?'<br><span class="warn">Donor overlaps on '+qty(u.overlap,'other date')+'. Inspect its history.</span>':''))+'</div>'+
    (canApprove?approval:'')+'<button id="edit" class="'+(current?'danger':'primary')+'">'+(current?'Detach B…':'Move B here…')+'</button></div>';
  html+='<div class="probeNav row wrap"><button data-jump="positions" class="plain">Positions ↓</button><button data-jump="waves" class="plain">Waveforms ↓</button><button data-jump="responses" class="plain">Rasters &amp; SDF ↓</button>'+
    (result.pair?.shiftB!=null?'<span class="fine">Waveform r '+num(result.pair.zeroR,3)+' → <b>'+num(result.pair.w,3)+'</b> · B '+(result.pair.shiftB>0?'+':'')+result.pair.shiftB+' sample'+(Math.abs(result.pair.shiftB)===1?'':'s')+'</span>':'')+'</div>';
  if(result.donor?.length){
    html+='<details '+(u.overlap?'open':'')+'><summary>Donor history · '+qty(result.donor.length,'recording')+'</summary><div class="row wrap">'+result.donor.map(d=>{
      const conflict=chain.members.some(m=>m.date===d.date);
      return '<button class="tiny '+(d.id===u.id?'chosen':'')+'" data-donor="'+d.id+'" title="'+esc(d.name)+'">'+when(d)+(conflict?' · overlap':'')+'</button>';
    }).join('')+'</div><div id="donorInfo" class="fine">Select another date to compare B with its own cluster.</div></details>';
  }
  html+='<section class="positionBlock" id="positions"></section><section class="waveBlock" id="waves"></section>';
  html+='<section id="responses" aria-label="Event-aligned spike rasters and SDF"></section>';
  html+=traces.flatMap((t,k)=>t?t.warnings.map(w=>'<div class="fine warn">'+(k?'B':'A')+' · '+esc(w)+'</div>'):[]).join('');
  $('evidence').innerHTML=html;
  drawPositions(other,u);
  probeView.waveforms($('waves'),traces,[other,u],result.pair,
    overview.twoWindows&&other ? opts=>api('sites',{i:other.id,j:u.id,...opts}):null);
  renderResponses($('responses'),traces);
  $('evidence').style.minHeight='';
  if(current){
    const q=new URLSearchParams({set:overview.title,cluster:selected,unit:u.name});
    if(other&&anchor!==refs[0]?.anchor)q.set('compare',other.name);
    history.replaceState(null,'','?'+q);
  }
  for(const button of $('evidence').querySelectorAll('[data-jump]')){
    button.onclick=()=>{
      $(button.dataset.jump).scrollIntoView({block:'start'});
      if(current)history.replaceState(null,'','#'+button.dataset.jump);
    };
  }
  if($('sessionA'))$('sessionA').onchange=e=>selectRow(k,Number(e.target.value));
  if(canApprove)$('approveLink').onclick=()=>change({op:approved?'withdraw':'approve',unit:u.name,other:other.name});
  $('edit').onclick=()=>editUnit(u,current);
  for(const b of $('evidence').querySelectorAll('[data-ref]'))b.onclick=()=>selectRow(k,+b.dataset.ref);
  for(const b of $('evidence').querySelectorAll('[data-donor]'))b.onclick=async()=>{
    const id=+b.dataset.donor;if(id===u.id)return;
    const q=await api('compare',{i:id,j:u.id});
    if(token!==waveId)return;
    $('donorInfo').innerHTML='<p class="blue">'+esc(q.left.name)+' vs B</p>'+metrics(q.pair)+panel('Donor vs B','peak waveform',
      [q.left,q.right].map((x,i)=>({t:x.wave.map((_,k)=>k),v:x.wave,c:colors[i]})));
  };
}
function editUnit(u,current){
  const dst='cluster '+esc(selected),text=current?
    'Detach this recording from '+dst+' and leave it unassigned. It stays in the export.':
    'Move only this recording from '+trackText(u.track)+' to '+dst+'. The other members stay in place.';
  modal(current?'Detach member B?':'Transfer candidate B?',
    '<p><b class="orange">'+esc(u.name)+'</b></p><p>'+text+'</p>'+
    (!current&&u.overlap?'<div class="hint">The two clusters coexist on '+qty(u.overlap,'session')+'. Check the other recordings before moving B.</div>':'')+
    '<label>Reason (optional)<textarea id="note" maxlength="1500" placeholder="What supports this change?"></textarea></label>'+
    '<button id="confirm" class="primary">'+(current?'Detach recording':'Confirm transfer')+'</button>');
  $('confirm').onclick=()=>change({op:current?'detach':'move',unit:u.name,donor:u.track,confirmed:true},u.date);
}
async function change(req,focus=null){
  const button=$('modal').open?$('confirm'):$('approveLink');
  if(button)button.disabled=true;
  const track=selected,ref=anchor,scroll=$('main').scrollTop;
  const keep=section==='members'&&['approve','withdraw','review','undo'].includes(req.op);
  const member=keep?options[selectedRow]?.name:null;
  const note=$('modal').open?$('note')?.value||'':'';
  const result={approve:'Link approved',withdraw:'Approval removed',undo:'Last action undone'};
  try{
    const saved=await api('change',{...req,version:overview.version,track,note});
    if(saved.title!==overview.title)return;
    overview=saved;
    $('modal').close();refresh();
    const same=selected===track&&section==='members'&&member===options[selectedRow]?.name;
    await choose(selected,'members',same?member:req.op==='move'?focus:null,same?ref:null);
    if(same)$('main').scrollTop=scroll;
    notice(result[req.op]||'Saved to this recording set');
  }catch(err){$('modal').close();notice(err.message,true)}
  finally{if(button)button.disabled=false}
}
$('review').onclick=()=>{
  modal('Review cluster #'+selected,'<p>Record the date you checked the whole chain. This leaves individual link approvals and assignments unchanged.</p><label>Review note (optional)<textarea id="note" maxlength="1500">'+esc(chain.note)+'</textarea></label><button class="primary" id="confirm">Save review</button>');
  $('confirm').onclick=()=>change({op:'review'});
};
function describe(a){
  if(a.action==='review')return 'Reviewed #'+esc(a.to);
  if(a.action==='approve'||a.action==='withdraw')
    return (a.action==='approve'?'✓ Approved':'Removed check')+' · #'+esc(a.to)+' · '+esc(a.other)+' ↔ '+esc(a.unit);
  return esc(a.unit)+' · '+trackText(a.from)+' → '+trackText(a.to);
}
$('undo').onclick=()=>{
  const a=overview.actions.at(-1);if(!a)return;
  modal('Undo last action in '+overview.title+'?','<p>'+describe(a)+'</p><button id="confirm" class="primary">Undo last action</button>');
  $('confirm').onclick=()=>change({op:'undo'});
};
$('log').onclick=()=>{
  modal('Review history · '+overview.title,'<p class="file">'+esc(overview.log)+'</p>'+
    (overview.actions.length?overview.actions.slice().reverse().map(a=>'<p><b>'+describe(a)+'</b><br>'+esc(a.note)+' <span class="fine">'+(a.audit_date?esc(a.audit_date)+' · ':'')+esc(a.at)+'</span></p>').join(''):'<p>No saved edits or reviews.</p>'));
};
$('export').onclick=async()=>{
  $('export').disabled=true;
  try{
    const info=await api('export',{version:overview.version});
    modal('Export saved','<p>'+fmt(info.count)+' recordings · '+esc(overview.title)+'</p><p class="file">'+esc(info.folder)+'</p><p><b>Assignments.csv</b> contains original and audited cluster IDs. A blank AuditedClusterID means detached.</p><p><b>Links.csv</b> lists link approvals and dates. <b>Assignments.csv</b> includes whole-chain review dates. AllPairs.csv and MemberSupport.csv report the full comparison. Actions.csv and Audit.json document the review and model.</p><button id="copy">Copy folder path</button>');
    $('copy').onclick=async()=>{await navigator.clipboard.writeText(info.folder);$('copy').textContent='Copied'};
  }finally{$('export').disabled=false}
};
home().then(()=>{
  const q=new URLSearchParams(location.search);
  const title=q.get('set');
  if(title&&lib.groups.some(g=>g.title===title)){
    const target=location.hash.slice(1);
    return openSet(title,q.get('cluster'),q.get('unit'),q.get('compare')).then(()=>{
      if(chain?.members.length && ['pairs','overlay'].includes(target))wholeChain(target==='pairs'?4:1,target==='overlay');
      if(['positions','waves','responses'].includes(target))$(target)?.scrollIntoView({block:'start'});
    });
  }
});

let discoveries=null;
$('discover').onclick=async()=>{
  const windowSize=limit();
  const key=[job,overview.version,windowSize].join('/');
  if(discoveries?.key!==key){
    $('loadTitle').textContent='Finding possible misses';
    $('loadMsg').textContent='Checking all gaps and up to '+qty(windowSize,'session')+' at each end of every cluster.';
    $('loading').showModal();
    try{
      const rows=await api('discover',{window:windowSize,version:overview.version});
      discoveries={key,rows};
    }finally{$('loading').close()}
  }
  const rows=discoveries.rows;
  modal('Possible misses · '+overview.title,
    '<p>Best scored candidate per empty session. Gaps require scores on both sides and use the lower score. End searches use the nearest member, up to '+qty(windowSize,'session')+' out.</p>'+
    '<div class="line wrap"><select id="which"><option value="">Gaps and ends</option><option value="gap">Gaps</option><option value="before">Before</option><option value="after">After</option></select>'+
    '<select id="minimum"><option value=".90">Above 90%</option><option value=".75">Above 75%</option><option value="0">All scored</option></select>'+
    '<span id="found" class="fine"></span></div><div class="scroll" id="hits"></div><button class="tiny" id="more">Show more</button>');
  let top=70,found;
  const render=()=>{
    const kind=$('which').value;
    found=rows.filter(r=>(!kind||r.kind===kind)&&r.score>Number($('minimum').value));
    $('found').textContent=fmt(found.length)+(found.length===1?' vacancy':' vacancies');
    $('hits').innerHTML=found.slice(0,top).map((r,i)=>'<button class="memberRow" data-hit="'+i+'"><span class="line">'+(r.reviewed?'✓ ':'')+'#'+esc(r.track)+' · '+(r.kind==='gap'?'Gap':sections[r.kind])+' · '+date(overview.sessions[r.day])+tag(percent(r.score),'teal')+'</span><span class="fine">'+esc(r.name)+' · from '+trackText(r.donor)+'</span></button>').join('')||'<p class="fine">No scored candidates at this setting. You can still inspect individual clusters.</p>';
    $('more').hidden=found.length<=top;
  };
  $('which').onchange=$('minimum').onchange=render;
  $('more').onclick=()=>{top+=70;render()};
  $('hits').onclick=async e=>{
    const button=e.target.closest('[data-hit]');if(!button)return;
    const item=found[+button.dataset.hit];
    $('modal').close();$('search').value='';searchSet=null;$('filter').value='all';$('hide').checked=false;renderList();
    await choose(item.track,item.kind,item.day);
    const row=options.findIndex(q=>q.id===item.unit);
    if(row>=0&&row!==selectedRow)selectRow(row);
  };
  render();
};


function wholeChain(start=0,overlay=false){
  const rows=chain.members;
  function spark(y,color,extent){
    if(!y.length)return '—';
    const path=y.map((v,i)=>(120*i/Math.max(1,y.length-1)).toFixed(1)+','+(19-17*v/extent).toFixed(1)).join(' ');
    return '<svg viewBox="0 0 120 38"><path d="M0 19H120" stroke="#dae5e9"/><polyline fill="none" stroke="'+color+'" stroke-width="1.6" points="'+path+'"/></svg>';
  }
  const scale=Math.max(.01,...rows.map(r=>Math.max(0,...r.peak.map(Math.abs))));
  const hasXY=rows.some(u=>u.position);
  const rowClass='chainRow'+(hasXY?' withPosition':'');
  const point=p=>p.map(v=>num(v,1)).join(', ');
  const xy=u=>!hasXY?'':'<span class="coordinate">'+(u.position?
    point(u.position.raw)+'<br>→ '+point(u.position.corrected):'—')+'</span>';
  modal('Whole chain · #'+selected,'<section class="positionBlock"></section><p>Peak traces share one amplitude scale. Each ACG is scaled to its own peak. Select a recording to inspect it.</p><div class="'+rowClass+' fine"><b>Date &amp; unit</b>'+(hasXY?'<b>XY (µm)<br>Before → after</b>':'')+'<b>Peak</b><b>ACG</b><b>Link</b></div>'+
    rows.map((u,i)=>{
      const skipped=i?u.date-rows[i-1].date-1:0;
      const weak=u.prev?.p!=null&&u.prev.p<overview.cut;
      return (skipped>0?'<div class="slot">'+qty(skipped,'intervening session')+'</div>':'')+
        '<button data-view="'+i+'" class="'+rowClass+' memberRow"><span>'+when(u)+'<br>'+taskText(u.date)+'<br><small>'+label(u)+'</small></span>'+xy(u)+
        spark(u.peak,colors[0],scale)+spark(u.acg,'#097d71',1)+tag((u.prev?.approvedOn?'✓ ':'')+percent(u.prev?.p),weak?'amber':'')+'</button>';
    }).join(''));
  probeView.positions($('modalBody').querySelector('.positionBlock'),byId(anchor),options[selectedRow],u=>{
    $('modal').close();showTab('members',u.name);
  });
  addHistory(rows,start,overlay);
  for(const button of $('modalBody').querySelectorAll('[data-view]')){
    button.onclick=()=>{$('modal').close();showTab('members',rows[+button.dataset.view].name)};
  }
}


// Fetch traces only on demand. Switching tabs or closing the dialog cannot change a review.
function addHistory(rows,start,overlay){
  const body=$('modalBody'),dialog=$('modal'),summary=document.createElement('div');
  summary.append(...body.childNodes);
  body.append(summary);
  const tabs=['Overview','Waveforms','PSTH','Rasters','P(same) map'];
  summary.insertAdjacentHTML('beforebegin','<div class="historyTabs row wrap">'+tabs.map((t,i)=>
    '<button class="tiny'+(i?'':' on')+'" data-history="'+i+'">'+t+'</button>').join('')+
    '<select class="tiny" id="historyEvent" aria-label="Align chain to event" hidden></select></div>');
  summary.insertAdjacentHTML('afterend','<div id="historyPlots" hidden></div>');
  const host=$('historyPlots'),select=$('historyEvent'),buttons=body.querySelectorAll('[data-history]');
  let mode=start, series=[],loading=false;
  const waves={overlay,raw:false,hidden:new Set(),site:null};
  const active=()=>dialog.open&&host.isConnected;
  const dateLine=u=>'<b>'+when(u)+'</b> · '+label(u)+'<br>'+taskText(u.date);
  const focus=u=>{dialog.close();showTab('members',u.name)};
  const scale=v=>v.reduce((peak,x)=>Math.max(peak,Math.abs(x)),0);
  function draw(){
    dialog.scrollTop=0;
    buttons.forEach((b,i)=>{b.classList.toggle('on',i===mode);b.setAttribute('aria-pressed',String(i===mode))});
    summary.hidden=mode!==0;
    host.hidden=!mode;
    select.hidden=!(mode===2||mode===3)||!select.length;
    if(!mode){host.replaceChildren();return}
    if(mode===4){
      pairMap(host,()=>{waves.overlay=true;mode=1;draw()});
      return;
    }
    if(series.length!==rows.length){load();return}
    const card=(u,i,plot,detail)=>'<button class="historyItem" data-pick="'+i+'" title="'+esc(u.name)+'">'+
      '<div>'+dateLine(u)+'<div class="fine">'+detail+'</div></div>'+plot+'</button>';
    if(mode===1){
      probeView.historyWaves(host,rows,series,waves,anchor,options[selectedRow]?.id);
    }else{
      const name=select.value;
      if(!name){host.innerHTML='<p>No event times in this chain.</p>';return}
      const d=series.map(t=>t.sdf.curves[name]),[lo,hi]=series[0].sdf.window;
      const curves=d.map(z=>z?z.t.flatMap((x,i)=>x>=lo&&x<=hi?[[x-lo,z.v[i]]]:[]):[]);
      const max=Math.max(.01,...curves.map(c=>scale(c.map(p=>p[1]))));
      const sources=[...new Set(series.map(t=>t.sdf.label))];
      const key=mode===2?'Mean SDF · 0 to '+num(max,2)+' Hz':'Spikes · earliest row first';
      host.innerHTML='<div class="fine historyGuide">'+esc(name)+' · '+key+' · '+lo+' to +'+hi+' ms · dashed line at 0<br>'+sources.map(esc).join(' / ')+'</div>'+
        d.map((z,i)=>{
          const data=curves[i],raster=mode===3,h=raster?Math.max(64,Math.min(310,z?.n||0)):64;
          if(!z)return card(rows[i],i,'<span class="fine">No '+esc(name.toLowerCase())+' events</span>','');
          const color=rows[i].id===options[selectedRow]?.id?colors[1]:colors[0];
          const ticks=raster?z.raster.flatMap((spikes,j)=>spikes.map(t=>'M'+(t-lo).toFixed(2)+' '+(h*(j+.5)/z.n).toFixed(2)+'v'+Math.max(1.2,Math.min(4,h/z.n)).toFixed(2))):[];
          const path=raster?ticks.join(''):data.map(([x,v],j)=>(j?'L':'M')+x+' '+(h-2-(h-4)*v/max).toFixed(2)).join('');
          const graph=!raster&&!data.length?'No samples in window':'<svg viewBox="0 0 '+(hi-lo)+' '+h+'" style="height:'+h+'px" preserveAspectRatio="none" role="img" aria-label="'+name+' '+(raster?'spikes':'rate')+'">'+
            '<path d="M'+(-lo)+' 0V'+h+'" stroke="#8da5b2" stroke-dasharray="4 4" vector-effect="non-scaling-stroke"/>'+
            '<path d="'+path+'" fill="none" stroke="'+color+'" stroke-width="'+(raster?1.2:1.8)+'" vector-effect="non-scaling-stroke"/></svg>';
          return card(rows[i],i,graph,qty(z.n,'event')+(raster?' · '+qty(ticks.length,'spike'):'')+(sources.length>1?'<br>'+esc(series[i].sdf.label):''));
        }).join('');
    }
  }
  async function load(){
    if(loading)return;
    loading=true;
    try{
      while(series.length<rows.length&&active()){
        if(!mode||mode===4)break;
        host.textContent='Loading member '+(series.length+1)+' of '+rows.length+'…';
        series.push(await api('trace',{i:rows[series.length].id}));
      }
      if(!active()||series.length!==rows.length)return;
      const events=new Set(series.flatMap(t=>Object.keys(t.sdf.curves)));
      for(const e of ['Press','Trigger','Release','Reward','Poke'])if(events.has(e))select.add(new Option(e,e));
      const event=$('responses')?.querySelector('select')?.value;
      if(events.has(event))select.value=event;
      if(mode&&mode!==4)draw();
    }catch(e){if(active()&&mode&&mode!==4)host.textContent=e.message}
    finally{loading=false}
  }
  host.onclick=e=>{const b=e.target.closest('[data-pick]');if(b)focus(rows[+b.dataset.pick])};
  buttons.forEach((b,i)=>b.onclick=()=>{mode=i;draw()});
  select.onchange=draw;
  draw();
}

function pairMap(host,overlay){
  const units=chain.members,{stats,conflicts,matrix,rows}=chain.check,n=units.length;
  const hint=conflicts.length?'Check groups':rows.some(r=>r.outlier)?'Possible outlier':rows.some(r=>r.isolated)?'Low support':'All pairs';
  const unitName=i=>(i+1)+' · '+when(units[i])+' · '+label(units[i]);
  const refs=group=>group.map(i=>i+1).join(', ');
  const groupText=conflicts.map(c=>'<div>Rows <b>'+refs(c.a)+'</b> vs <b>'+refs(c.b)+'</b> · '+c.between.weak+'/'+c.between.scored+' weak across groups</div>').join('');
  const caption='<p><b>'+hint+'</b> · '+stats.scored+' of '+stats.total+' scored · '+stats.weak+' below 20% · '+stats.strong+' above 90% · median '+percent(stats.median)+'</p>';
  const cell=(v,i,j)=>{
    const title='B '+unitName(i)+' / A '+unitName(j)+' · '+(v==null?'Unscored':'P(same) '+esc(percent(v)));
    const mark=units[i].id===options[selectedRow]?.id&&units[j].id===anchor?' currentPair':'';
    const value=v==null?'—':esc(percent(v));
    return i===j?'<span class="pairSelf"></span>':'<button class="'+(v==null?'pairUnknown':v<.2?'pairLow':v>.9?'pairHigh':'pairMid')+mark+'" title="'+title+'" aria-label="'+title+'" data-i="'+i+'" data-j="'+j+'"><span>'+value+'</span></button>';
  };
  host.innerHTML='<div class="matrixPanel">'+
    '<div class="line wrap pairTools"><h3>P(same) · '+qty(n,'member')+'</h3><div class="row wrap">'+
    '<button class="tiny" id="showValues" aria-pressed="false">Show percentages</button>'+
    '<button class="tiny" id="toOverlay">Overlay waveforms</button></div></div>'+caption+
    '<div class="row wrap fine"><b>Row B × column A</b><span><i class="pairLow"></i> &lt;20%</span><span><i class="pairMid"></i> 20–90%</span><span><i class="pairHigh"></i> &gt;90%</span><span><i class="pairUnknown"></i> Unscored</span></div>'+
    '<p id="pairHint" class="fine" aria-live="polite">'+(n<2?'A second recording is needed for a pair.':'Hover for the Bayes score. Click a cell to compare A and B. The outline marks the current pair.')+'</p>'+
    (groupText?'<details><summary>Possible groups · '+qty(conflicts.length,'contrast')+'</summary>'+groupText+'</details>':'')+
    '<div class="matrixScroll"><div class="matrixGrid" style="--n:'+n+'"><b>Member B</b>'+
    units.map((_,i)=>'<b title="'+unitName(i)+'">'+(i+1)+'</b>').join('')+'<b>Weak / scored</b><b>Median</b><b>Others</b>'+
    rows.map((r,i)=>'<button class="pairName '+(r.isolated?'warn':'')+'" data-member="'+i+'" title="'+unitName(i)+'">'+(i+1)+' · '+when(units[i])+'</button>'+
      matrix[i].map((v,j)=>cell(v,i,j)).join('')+'<span class="'+(r.isolated?'warn':'')+'">'+r.weak+' / '+r.scored+'</span><span>'+percent(r.median)+'</span><span>'+percent(r.peerMedian)+'</span>').join('')+
    '</div></div><p class="fine">P(same) is a Bayes screening score. “Others” is the median after leaving out that row. Same-session and unavailable scores are omitted. Group contrasts and weak rows are prompts for inspection. A task change or a long gap can also lower a score.</p>'+
    '<details><summary>How flags are calculated</summary><p>Low support requires at least three comparisons, at least 80% coverage, at least 80% weak scores and none above 90%. An outlier also requires the other members to have a median above 90% with at least three scores and 80% coverage, with no conflicting groups.</p><p>Complete linkage groups recordings whose scores are all at least 50%, with one above 90%. Groups are flagged if at least 80% of comparisons between them are available and at least 80% of those are weak. These are exploratory cutoffs. No recording is removed automatically.</p></details></div>';
  const grid=host.querySelector('.matrixGrid');
  $('toOverlay').onclick=overlay;
  $('showValues').onclick=e=>{
    const on=grid.classList.toggle('values');
    e.currentTarget.setAttribute('aria-pressed',String(on));
    e.currentTarget.textContent=on?'Hide percentages':'Show percentages';
  };
  grid.onpointerover=grid.onfocusin=e=>{const b=e.target.closest('[data-i]');if(b)$('pairHint').textContent=b.title};
  grid.onclick=e=>{
    const b=e.target.closest('button');if(!b)return;
    $('modal').close();
    if(b.dataset.member!=null)showTab('members',units[+b.dataset.member].name);
    else showTab('members',units[+b.dataset.i].name,units[+b.dataset.j].id);
  };
}

