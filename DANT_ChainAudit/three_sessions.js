'use strict';
// This view only knows Step 12a keys. It cannot call any membership or whole-chain action.
let library, rat, current, chain, overview, visible=[], request=0, saving=false, view=0;
const when=u=>date(overview.sessions[u.date]);
const taskText=i=>'S'+esc(library.schedule[rat][i].session)+' · SRT';
const sessions=()=>library.schedule[rat];
const dayColors=['hsl(267 58% 43%)','hsl(217 58% 38.5%)','hsl(167 58% 34%)'];
const minScore=r=>r.scores.includes(null)?null:Math.min(...r.scores);
const uncertain=r=>minScore(r)==null||minScore(r)<.2;
const ordered=rs=>rs.sort((a,b)=>(minScore(a)??-1)-(minScore(b)??-1)||Number(a.cluster)-Number(b.cluster));
const key=r=>({rat:r.rat,cluster:r.cluster,version:library.version});
const nPending=rs=>rs.filter(r=>r.decision==='Pending').length;
const decisions=Array.from(document.querySelectorAll('[data-vote]'));

async function api(action,data={}){
  const res=await fetch('/api/three-'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Chain':'1'},body:JSON.stringify(data)});
  const out=await res.json();
  if(!res.ok) throw Error(out.error||'Could not load Step 12a');
  return out;
}
function fail(e){
  $('error').hidden=false;
  $('error').textContent=e.message+' Reload this page to resume.';
}
function renderList(){
  const rows=library.rows.filter(r=>r.rat===rat), state=$('filter').value;
  const search=$('query').value.trim().toLowerCase().replace(/^#/,'');
  visible=ordered(rows.filter(r=>(state==='All'||r.decision===state||(state==='Check'&&uncertain(r)))&&
     (!search||[r.cluster,r.local,...r.units].some(t=>t.toLowerCase().includes(search)))));
  $('animals').innerHTML=Object.keys(library.schedule).map(name=>{
    const matches=library.rows.filter(r=>r.rat===name);
    return '<button class="'+(name===rat?'on':'')+'" data-rat="'+esc(name)+'">'+esc(name)+
      '<span>'+nPending(matches)+' / '+matches.length+' pending</span></button>';
  }).join('');
  $('total').textContent=qty(library.rows.filter(r=>r.decision==='Keep').length,'track')+' kept · '+
     nPending(library.rows)+' pending across all rats';
  $('shown').textContent=visible.length+' / '+rows.length;
  const list=$('candidates'),scroll=list.scrollTop;
  list.innerHTML=visible.map((r,i)=>{
    const selected=current?.cluster===r.cluster&&current.rat===r.rat;
    return '<button data-row="'+i+'" aria-current="'+selected+'"><span class="line"><span>#'+esc(r.cluster)+'</span>'+
        '<span class="score '+(uncertain(r)?'weak':'')+'">'+(minScore(r)==null?'Unscored':percent(minScore(r)))+'</span></span>'+
        '<span class="line fine">DANT '+esc(r.local)+'<span class="'+(r.decision==='Keep'?'kept':'')+'">'+
        (r.blocked?'Changed':r.decision)+'</span></span></button>';
  }).join('')||'<p class="fine" style="padding:0 15px">No matching tracks.</p>';
  list.scrollTop=scroll;
  const here=list.querySelector('[aria-current=true]');
  if(here){
    const b=here.getBoundingClientRect(), v=list.getBoundingClientRect();
    if(b.top<v.top||b.bottom>v.bottom)list.scrollTop+=b.top-v.top-(v.height-b.height)/2;
  }
  $('next').disabled=!visible.some(r=>r.decision==='Pending'&&r!==current);
}
function resetView(){
  $('error').hidden=true;
  $('content').hidden=true;
  $('blank').hidden=false;
  $('blank').textContent='Loading the three selected recordings…';
  chain=null;
}
async function openTrack(row,initial=0){
  if(saving)return;
  const token=++request;
  resetView();
  current=row;
  renderList();
  if(!row){
    $('blank').textContent='No tracks match this filter. Choose another filter or rat.';
    return;
  }
  try{
    const out=await api('detail',key(row));
    if(token!==request)return;
    if(out.members.length!==3||out.members.some((u,i)=>u.name!==row.units[i]||u.session!==sessions()[i].session))
      throw Error('Unexpected recordings returned.');
    chain=out;
    overview={sessions:sessions().map(r=>r.day),method:chain.twoWindows?'Two windows · 38 sites':'Shared corrected sites',source:'binary'};
    // For the three-date overlay, medians only use the two available links of that member.
    chain.check={rows:chain.members.map((u,i)=>{
      const p=chain.pairs.filter(r=>(r.i===i||r.j===i)&&r.p!=null).map(r=>r.p);
      return {median:p.length?p.reduce((a,b)=>a+b,0)/p.length:null};
    })};
    $('name').textContent=rat+' · Cluster '+current.cluster;
    $('state').textContent='DANT '+current.local+' · '+current.decision+
      (current.time?' · '+new Date(current.time).toLocaleDateString():'')+
      (current.blocked?' · Changed assignment, refresh Step 12a':'');
    for(const btn of decisions){
      btn.setAttribute('aria-pressed',btn.dataset.vote===current.decision);
      btn.disabled=(btn.dataset.vote===current.decision)||(btn.dataset.vote==='Keep'&&current.blocked);
    }
    $('sessionCards').innerHTML=chain.members.map((u,i)=>{
      const s=sessions()[i];
      return '<div title="'+esc(u.name)+'"><b><i style="background:'+dayColors[i]+'"></i>S'+esc(s.session)+
       '</b><small>Day '+s.offset+'</small><span>'+when(u)+' · '+label(u)+'</span></div>';
    }).join('');
    $('content').hidden=false;
    $('blank').hidden=true;
    $('reviewPane').scrollTop=0;
    show(initial);
  }catch(e){
    if(token!==request)return;
    resetView();
    $('blank').textContent='The evidence could not be verified.';
    fail(e);
  }
}
function firstMatch(){
  if(saving)return;
  current=null;
  renderList();
  openTrack(visible.find(r=>r.decision==='Pending')||visible[0]);
}
function plotAll(){
  const area=$('chart');
  area.innerHTML='<div id="overlay"></div><div class="plots tripletPlots" id="rawPlots"></div>';
  const overlay=$('overlay');
  probeView.historyWaves(overlay,chain.members,chain.traces,{overlay:true,raw:false,hidden:new Set(),site:null,pickLabel:"Compare pair"},-1,-1);
  const curves=k=>chain.traces.map((t,i)=>({v:t[k],t:t[k].map((_,j)=>j),c:dayColors[i]}));
  $('rawPlots').innerHTML=panel('Peak waveforms','µV · samples',curves('wave'))+
                         panel('Autocorrelograms','scaled · ms',curves('acg'));
  overlay.onclick=e=>{
    const button=e.target.closest('[data-pick]');
    if(button)show([1,1,2][Number(button.dataset.pick)]);
  };
}
function show(k){
  if(!chain||saving)return;
  view=k;
  const url=new URL(location.href);
  url.search=new URLSearchParams({rat,cluster:current.cluster,view:String(view)});
  history.replaceState(null,'',url);
  const names=['All three',...chain.pairs.map(p=>'S'+esc(sessions()[p.i].session)+' – S'+esc(sessions()[p.j].session)+
      '<b class="'+(p.p==null||p.p<.2?'weak':'')+'">'+percent(p.p)+'</b>'),'Positions'];
  $('views').innerHTML=names.map((s,i)=>'<button data-view="'+i+'" class="'+(i===view?'on':'')+'">'+s+'</button>').join('');
  const area=$('chart');
  $('reviewPane').scrollTop=0;
  if(k===0){plotAll();return}
  if(k===4){
    probeView.positions(area,null,null,u=>show([1,1,2][u.id]));
    return;
  }
  const p=chain.pairs[k-1];
  const metrics=[['P(same)',percent(p.p)],['Waveform r',num(p.w,3)],['ACG r',num(p.r,3)],['Corrected XY',num(p.d,1)+' µm']];
  area.innerHTML='<div class="metrics">'+metrics.map(([name,v])=>'<div><div class="fine">'+name+
       '</div><strong>'+v+'</strong></div>').join('')+'</div>'+
       (p.reason?'<div class="hint">'+esc(p.reason)+' · No Bayes score</div>':'')+'<div id="wavePair"></div>';
  probeView.waveforms($('wavePair'),[chain.traces[p.i],chain.traces[p.j]],[chain.members[p.i],chain.members[p.j]],p,
    chain.twoWindows ? opts=>api('sites',{...key(current),pair:k-1,...opts}):null);
}
function step(direction,pendingOnly=false){
  if(saving||!visible.length)return;
  const at=visible.indexOf(current);
  for(let n=1;n<visible.length;n++){
    const row=visible[(at+n*direction+visible.length)%visible.length];
    if(!pendingOnly||row.decision==='Pending'){openTrack(row);return}
  }
}
async function vote(choice){
  if(saving||!chain||!current||choice===current.decision||(current.blocked&&choice==='Keep'))return;
  const old=current,idx=visible.indexOf(old);
  const following=visible.slice(idx+1).concat(visible.slice(0,idx)).find(r=>r.decision==='Pending');
  saving=true;
  $('error').hidden=true;
  $('saveMessage').textContent='Saving…';
  document.querySelectorAll('#workspace input,#workspace select,#workspace button').forEach(b=>b.disabled=true);
  try{
    library=await api('vote',{...key(old),decision:choice});
    const updated=library.rows.find(r=>r.rat===old.rat&&r.cluster===old.cluster);
    if(updated.decision!==choice)throw Error('Could not verify this decision.');
    $('saveMessage').textContent='Saved '+old.rat+' #'+old.cluster+' · '+choice+' · '+new Date().toLocaleTimeString();
    current=updated;
    saving=false;
    document.querySelectorAll('#workspace input,#workspace select').forEach(b=>b.disabled=false);
    renderList();
    if(choice!=='Pending'&&$('advance').checked&&following){
      const next=visible.find(r=>r.cluster===following.cluster);
      if(next){openTrack(next);return}
    }
    if(!visible.includes(updated)){firstMatch();return}
    openTrack(updated);
  }catch(e){
    $('saveMessage').textContent='Save could not be confirmed. Reload before continuing.';
    fail(e);
  }
}

$('animals').onclick=e=>{
  const b=e.target.closest('[data-rat]');if(!b||saving)return;
  rat=b.dataset.rat;$('query').value='';$('filter').value='All';$('candidates').scrollTop=0;firstMatch();
};
$('filter').onchange=firstMatch;
$('query').oninput=firstMatch;
$('candidates').onclick=e=>{const b=e.target.closest('[data-row]');if(b)openTrack(visible[+b.dataset.row])};
$('views').onclick=e=>{const b=e.target.closest('[data-view]');if(b)show(+b.dataset.view)};
$('next').onclick=()=>step(1,true);
$('help').onclick=()=>$('guide').showModal();
$('close').onclick=()=>$('guide').close();
decisions.forEach(b=>b.onclick=()=>vote(b.dataset.vote));
window.addEventListener('keydown',e=>{
  if(saving||!chain||e.repeat||e.altKey||e.metaKey||e.ctrlKey||e.isComposing||$('guide').open||
     /INPUT|SELECT|TEXTAREA/.test(e.target.tagName))return;
  const k=e.key.toLowerCase();
  const action={k:'Keep',r:'Reject',h:'Hold'}[k];
  if(action)vote(action);
  else if(k==='arrowright'||k==='arrowleft')step(k==='arrowright'?1:-1);
  else if(['0','1','2','3','p'].includes(k))show(k==='p'?4:+k);
  else return;
  e.preventDefault();
});
async function start(){
  library=await api('list');
  $('path').textContent=library.path;
  $('saveMessage').textContent=library.saved?'Decisions loaded · each choice saves to CSV':'Your first decision creates the CSV below';
  rat=Object.keys(library.schedule).find(n=>library.rows.some(r=>r.rat===n&&r.decision==='Pending'))||Object.keys(library.schedule)[0];
  $('layout').hidden=false;
  const params=new URLSearchParams(location.search);
  const requested=library.rows.find(r=>r.rat===params.get('rat')&&r.cluster===params.get('cluster'));
  if(requested){
    rat=requested.rat;
    const v=Number(params.get('view'));
    await openTrack(requested,[0,1,2,3,4].includes(v)?v:0);
  }else if(params.has('cluster')){
    fail(Error('The requested track is outside the Step 12a list. Choose one of the listed rats.'));
    $('blank').textContent='Choose a track from the selected dates.';
    renderList();
  }else firstMatch();
}
start().catch(e=>{$('saveMessage').textContent='No decisions changed.';fail(e)});
