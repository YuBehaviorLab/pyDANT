"use strict";
// Reversible one-session and group edits. Never mutate U, sortedTracks,
// the review key, or the data passed to the original DANT screen.
const trackEdits=(()=>{
  $('review').querySelector('.reviewTitle').textContent='Pair vote';
  $('decision').title='Votes record a judgment. Use Edit track to change assignments.';
  $('decision').querySelector('[data-d="Same"]').title='Record Same for this pair only. No units move and no tracks merge.';
  const key='m2-track-edits-v1-'+C.rat, label=i=>'Ch'+U[i].ch+' U'+U[i].unit;
  const name=i=>i==null?'':U[i].name;
  const form=document.createElement('dialog');
  form.id='teDialog';form.setAttribute('aria-labelledby','teTitle');
  form.innerHTML=[
    '<div class="panelBar"><h2 id="teTitle">Edit track</h2><span id="teRat"></span><div class="spacer"></div><button id="teMerge">Merge tracks</button><button id="teClose" autofocus>Close</button></div>',
    '<section class="teScroll"><div class="toolsRow"><label>Target track<select id="teTrack"></select></label><label>Session<select id="teDay"></select></label>',
    '<label class="teGrow">Unit to use<select id="teChoice"></select></label></div>',
    '<div class="teBody"><div id="tePreview"></div><div id="teEvidence"></div>',
    '<div id="teWarning" hidden></div><label id="teReason">Reason (optional)<input maxlength="600" id="teNote" placeholder="What supports the change? What needs checking?"></label>',
    '<div class="teActions"><button class="primary" id="teApply" disabled>Save edit</button><span id="teStatus" role="status"></span></div>',
    '<p class="teHint">Edits stay in this browser. They change the edited histories and assignment export only. Original DANT, pair decisions and screen scores stay intact.</p>',
    '<div class="teActions"><h3 id="teCount">Saved edits</h3><div class="spacer"></div><button id="teExport">Export edits</button>',
    '<button id="teImport">Import edits</button><input type="file" id="teFile" accept=".json" hidden><button id="teMap">Assignments CSV</button></div>',
    '<div id="teList"></div></div></section>'
  ].join('');
  document.body.appendChild(form);
  $('historyBtn').insertAdjacentHTML('afterend','<button id="teOpen" title="Replace, add or remove one recording in a track">Edit track</button>');
  const target=$('teTrack'),day=$('teDay'),choice=$('teChoice'),apply=$('teApply');
  const status=(s,error=false)=>{$('teStatus').textContent=s;$('teStatus').classList.toggle('teError',error);};
  const member=(t,d)=>sortedTracks.get(t).filter(i=>U[i].date===d);
  const order=(i,j)=>U[i].date.localeCompare(U[j].date)||i-j;
  const slot=(t,d)=>t+'|'+d;
  let changes=[],revision,valid=false,sequence=0,pair=[];
  function checked(data){
    if(![1,2].includes(data?.version)||data.rat!==C.rat||!Array.isArray(data.edits)||data.edits.length>U.length)
      throw Error('Select an edits file for '+C.rat+'.');
    const used=new Set();
    return data.edits.map(row=>{
      const {track,date,before,after,source,note,time}=row;
      const from=sortedTracks.get(track),replacement=U[names.get(after)];
      if(!from||!days.includes(date)||typeof before!=='string'||typeof after!=='string'||before===after||
         typeof note!=='string'||note.length>600||typeof time!=='string'||!Number.isFinite(Date.parse(time)))
        throw Error('Invalid track edit. Check the file and catalog.');
      const existing=member(track,date);
      if(existing.length>1||name(existing[0])!==before ||
         (after?(!replacement||replacement.date!==date||replacement.track!==source||source===track||
           replacement.shank!==U[from[0]].shank||member(source,date).length!==1):source!==null))
        throw Error('Original assignment differs on '+date+'. Check the source data.');
      for(const t of source==null?[track]:[track,source]){
        if(used.has(slot(t,date)))throw Error('Track '+t+' already has an edit on '+stamp(date)+'. Undo it before changing this date.');
        used.add(slot(t,date));
      }
      return {track,date,before,after,source,note,time};
    });
  }
  $('origin').insertAdjacentHTML('afterend','<div id="editedPair" role="status" hidden></div>');
  function showEditedPair(){
    const strip=$('editedPair');
    strip.hidden=true;
    if(!app.v||!valid)return;
    const ids=[app.i,app.j].filter(i=>i!=null);
    const now=ids.map(assignment);
    const together=ids.length===2&&now[0]!=null&&now[0]===now[1];
    const lines=ids.map((i,k)=>{
      if(now[k]===U[i].track)return '';
      const side=k?'B':'A',other=k?'A':'B',event=lastGroup.get(i);
      if(event?.kind==='merge')return 'Track '+event.source+' merged into track '+event.target;
      if(event?.kind==='split')return side+' moved from '+event.source+' to new track '+event.target;
      if(now[k]==null)return side+' removed from track '+U[i].track+' and left unassigned';
      return side+' moved from track '+U[i].track+' to '+(together&&now[k]===U[ids[1-k]].track?other+'’s ':'')+'track '+now[k];
    }).filter(Boolean);
    if(!lines.length)return;
    strip.textContent=(together?'Edited · Both in track '+now[0]:'Unit edited')+'  ·  '+[...new Set(lines)].join(' · ');
    strip.hidden=false;
  }
  const drawOriginal=drawSelection;
  drawSelection=function(){drawOriginal();showEditedPair();};
  // A group records the full membership on both sides. Replay validates
  // every snapshot before exposing a new assignment or writing to storage.
  let groups=[],assigned=[],buckets=new Map(),lastGroup=new Map();
  const encode=(rows,ops=groups)=>ops.length?{version:2,rat:C.rat,edits:rows,groups:ops}:{version:1,rat:C.rat,edits:rows};
  function replay(data){
    if(data?.version===1&&data.groups!=null||data?.version===2&&!Array.isArray(data.groups))
      throw Error('Invalid group edit file.');
    const rows=checked(data),ops=data.groups||[],owners=U.map(u=>u.track),recent=new Map();
    if(ops.length>U.length)throw Error('Too many group edits.');
    for(const e of rows){
      if(e.before)owners[names.get(e.before)]=null;
      if(e.after)owners[names.get(e.after)]=e.track;
    }
    const tracks=new Map();
    owners.forEach((t,i)=>{
      if(t==null)return;
      if(!tracks.has(t))tracks.set(t,[]);
      tracks.get(t).push(i);
    });
    for(const ids of tracks.values())ids.sort(order);
    const sameMembers=(a,b)=>a.length===b.length&&a.every((n,k)=>n===b[k]);
    const clean=ops.map(op=>{
      const {kind,source,target,kept,moved,remaining,note,time}=op;
      const a=tracks.get(target)||[],b=tracks.get(source)||[];
      if(!['merge','split'].includes(kind)||target===source||!b.length||
          ![kept,moved,remaining].every(xs=>Array.isArray(xs)&&xs.length<=U.length&&xs.every(n=>names.has(n)))||
          !moved.length||typeof note!=='string'||note.length>600||typeof time!=='string'||!Number.isFinite(Date.parse(time)))
        throw Error('Invalid group edit or missing recording.');
      if(kind==='merge'&&(!a.length||remaining.length)||kind==='split'&&(!remaining.length||typeof target!=='string'||
          !/^\d+[A-Z]+$/.test(target)||tracks.has(target)||!target.startsWith(String(source))))
        throw Error('Check the source and destination tracks for this '+kind+'.');
      const moving=moved.map(n=>names.get(n)),left=remaining.map(n=>names.get(n));
      if(!sameMembers(a.map(name),kept)||!sameMembers([...moving,...left].sort(order),b))
        throw Error('Membership changed in track '+source+' or '+target+'. Undo dependent group edits first.');
      const joined=[...a,...moving].sort(order);
      if(new Set(joined.map(i=>U[i].shank)).size!==1)throw Error('Cannot combine different shanks.');
      for(const list of [joined,left])if(new Set(list.map(i=>U[i].date)).size!==list.length)
        throw Error('Resolve shared sessions before combining these tracks.');
      tracks.set(target,joined);tracks.set(source,left);
      const change={kind,source,target,kept,moved,remaining,note,time};
      for(const i of moving){owners[i]=target;recent.set(i,change);}
      return change;
    });
    return {rows,ops:clean,owners,tracks,recent};
  }
  function revisionRead(){
    try{
      revision=localStorage.getItem(key);
      const result=replay(revision===null?encode([],[]):JSON.parse(revision));
      changes=result.rows;groups=result.ops;assigned=result.owners;buckets=result.tracks;lastGroup=result.recent;valid=true;
    }catch{
      valid=false;changes=[];groups=[];assigned=U.map(u=>u.track);buckets=sortedTracks;lastGroup=new Map();
    }
    showEditedPair();
    const n=changes.length+groups.length;
    $('teOpen').textContent='Edit track'+(!valid?' · !':n?' · '+n:'');
    $('teOpen').classList.toggle('teSaved',n>0);
  }
  function commit(rows,ops=groups){
    if(!valid)throw Error('Storage unavailable or edits no longer match this catalog. Your stored data was left untouched.');
    const result=replay(encode(rows,ops));
    const value=JSON.stringify(encode(result.rows,result.ops));
    if(value.length>7800000||new Blob([value]).size>8000000)throw Error('The edits file exceeds the import size limit.');
    if(revision!==localStorage.getItem(key))throw Error('Another tab changed edits. Reopen the editor first.');
    localStorage.setItem(key,value);
    revisionRead();
    if(!valid||revision!==value)throw Error('Could not verify saving. Reopen the editor.');
  }
  function assignment(i){return assigned[i];}
  function edited(t){return buckets.get(t)||[];}
  function affected(t){return groups.some(g=>g.source===t||g.target===t);}
  function scopes(anchors){
    const ts=new Set(anchors.flatMap(i=>[U[i].track,assignment(i)]));
    for(const g of groups)if(ts.has(g.source)||ts.has(g.target)){ts.add(g.target);ts.add(g.source);}
    return Array.from(ts).filter(t=>t!=null&&(affected(t)||changes.some(e=>e.track===t||e.source===t)))
      .map(t=>({track:t,ids:edited(t)})).filter(s=>s.ids.length);
  }
  function list(){
    const n=changes.length+groups.length;
    $('teCount').textContent='Saved edits · '+n;
    $('teExport').disabled=!n;
    $('teImport').disabled=!valid;
    $('teMap').disabled=!valid||!n;
    $('teMerge').disabled=!valid||pair.length!==2;

    const sets=groups.map((g,k)=>'<div class="teEntry"><div><b>'+(g.kind==='merge'?'Merged':'Split')+' · Track '+g.source+' → '+g.target+
      '</b> · '+g.moved.length+' recordings moved'+(g.note?'<small>'+esc(g.note)+'</small>':'')+
      '</div><button data-group="'+k+'">Undo '+g.kind+'</button></div>').reverse().join('');
    $('teList').innerHTML=sets+changes.map((e,k)=>'<div class="teEntry"><div><b>'+stamp(e.date)+' · Track '+e.track+'</b> &nbsp; '+
      (e.before?label(names.get(e.before)):'Empty')+' → '+(e.after?label(names.get(e.after))+' from '+e.source:'Unassigned')+
      (e.note?'<small>'+esc(e.note)+'</small>':'')+'</div><button data-undo="'+k+'">Undo</button></div>').reverse().join('')||
      '<p class="teHint">No edits for this rat yet. Export edits to keep a restorable JSON copy. Assignments CSV lists all original and edited tracks.</p>';
  }

  function sides(){
    const tr=+target.value;
    const ids=edited(tr);
    const prev=ids.filter(i=>U[i].date<day.value).at(-1);
    const next=ids.find(i=>U[i].date>day.value);
    return [prev,next].filter(i=>i!=null);
  }
  function proposal(){
    const t=+target.value, old=member(t,day.value)[0], fresh=choice.value===''?null:+choice.value;
    return {track:t,date:day.value,before:name(old),after:name(fresh),source:U[fresh]?.track??null,
      note:$('teNote').value.trim(),time:new Date().toISOString()};
  }
  async function preview(){
    const ticket=++sequence, t=+target.value,d=day.value, old=member(t,d)[0], next=choice.value===''?null:+choice.value;
    apply.disabled=true;status('');choice.disabled=false;$('teNote').disabled=false;$('teWarning').hidden=true;$('teEvidence').replaceChildren();
    const occupied=changes.find(e=>e.date===d&&(e.track===t||e.source===t));
    const ref=pair.find(i=>U[i].track===t);
    const one=i=>'<strong>'+label(i)+'</strong> <small>Track '+U[i].track+' · '+fmt(U[i].hz,1)+' Hz</small>';
    const removed=old!=null?'The removed unit stays unassigned in the edited copy. ':'';
    const n=next==null?0:edited(U[next].track).length-1;
    const remainder=next==null?'':'Only '+label(next)+' on '+stamp(d)+' moves. Track '+U[next].track+(n===0?' will be empty. ':' will retain '+n+' other recording'+(n===1?'':'s')+'. ');
    apply.textContent=old==null?'Add to track '+t:next==null?'Remove from track '+t:'Replace in track '+t;
    $('tePreview').innerHTML='<div class="teLead">'+stamp(d)+' · Track '+t+' · '+esc(label(ref))+' on '+stamp(U[ref].date)+' selected</div>'+
      '<div class="teChange"><div>Current'+(old!=null?one(old):'<strong>Empty</strong>')+'</div><span>→</span><div>After edit'+
      (next!=null?one(next):'<strong>Empty</strong>')+'</div></div><div class="teHint">'+removed+remainder+'Other dates stay unchanged. No tracks merge.</div>';
    if(!valid)return status('Storage unavailable or stale. No edit will be saved.',true);
    if(affected(t)){
      const current=edited(t).find(i=>U[i].date===d);
      choice.innerHTML=option('',(current==null?'Empty':label(current))+' · Saved in track '+t);
      choice.disabled=true;$('teNote').disabled=true;
      $('tePreview').innerHTML='<div class="teLead">Track '+t+' · '+edited(t).length+' recordings after group edits</div>'+
        '<p>On '+stamp(d)+' this track contains '+(current==null?'no recording':label(current))+'.</p>';
      apply.textContent='Group edit saved';
      return status('For a single-date change, undo the affected group edit below first.');
    }
    if(occupied){
      const current=edited(t).find(i=>U[i].date===d);
      const retained=occupied.source!=null?' Track '+occupied.source+' retains '+edited(occupied.source).length+' other recordings.':'';
      const original=old==null?'Empty':label(old),saved=current==null?'Empty':label(current);
      choice.innerHTML=option('',saved+' · Saved in track '+t);
      choice.disabled=true;
      $('teNote').value=occupied.note;$('teNote').disabled=true;
      $('tePreview').innerHTML='<div class="teLead">'+stamp(d)+' · Track '+t+' · Saved locally</div>'+
        '<div class="teChange"><div>Original DANT<strong>'+original+'</strong></div><span>→</span><div>Edited track '+t+
        '<strong>'+saved+'</strong></div></div><div class="teHint">Only this session changed.'+retained+' Other dates stay unchanged.</div>';
      apply.textContent='Already saved';
      return status('No further action needed. Use Undo below only to reverse this edit.');
    }
    if(next!=null&&affected(U[next].track))return status('The source is in a group edit. Undo it before changing this single date.',true);
    if(old==null&&next==null)return status('Select a recording for the empty session.');
    try{checked(encode([...changes,proposal()]));}catch(e){return status(e.message,true);}
    const context=sides(), opts=[old,next].filter(i=>i!=null);
    if(context.length){
      $('teEvidence').textContent='Checking neighboring dates…';
      try{
        await Promise.all([loadDay(d),...context.flatMap(i=>[loadDay(U[i].date),loadPairIndex(d,U[i].date)])]);
        if(ticket!==sequence)return;
        const prefs=[],lines=[];
        for(const i of context){
          const vals=opts.map(j=>compare(i,j,0));
          if(vals.length===2){
            const [a,b]=vals;
            if([a.wave.r,a.psthR,b.wave.r,b.psthR].every(Number.isFinite)){
              const w=Math.sign(b.wave.r-a.wave.r),p=Math.sign(b.psthR-a.psthR);
              if(w&&w===p)prefs.push(w);
            }
          }
          vals.forEach((v,k)=>{
            lines.push('<tr class="'+(opts[k]===next?'teNew':'')+'"><td>'+stamp(U[i].date)+' · '+label(i)+'</td><td>'+
              label(opts[k])+(opts[k]===next?' · proposed':' · current')+'</td><td>'+fmt(v.distance,1)+'</td><td>'+fmt(v.wave.r)+'</td><td>'+fmt(v.psthR)+'</td></tr>');
          });
        }
        $('teEvidence').innerHTML='<table><thead><tr><th>Neighbor in '+t+'</th><th>'+stamp(d)+'</th><th>µm</th><th>Wave r</th><th>PSTH r</th></tr></thead><tbody>'+lines.join('')+'</tbody></table>'+
          '<div class="teHint">Drift corrected · aligned waveforms · matched trials. A dash means unavailable.</div>';
        if(new Set(prefs).size>1){
          $('teWarning').hidden=false;
          $('teWarning').textContent='The two sides favor different units. Check the next recording separately for a possible change of neuron.';
        }
      }catch{
        if(ticket!==sequence)return;
        $('teEvidence').textContent='Neighbor comparison unavailable. Inspect both histories before deciding.';
      }
    }
    if(ticket===sequence&&form.open)apply.disabled=false;
  }
  function pick(){
    const t=+target.value,ref=pair.find(i=>U[i].track===t);
    for(const opt of day.options){
      const d=opt.value,saved=affected(t)||changes.some(e=>e.date===d&&(e.track===t||e.source===t));
      const list=saved?edited(t).filter(i=>U[i].date===d):member(t,d);
      opt.textContent=stamp(d)+' · '+(list.map(label).join(', ')||'Empty')+(saved?' · Saved':'');
    }
    const candidates=C.sessions[day.value].ids.filter(i=>U[i].track!==t&&U[i].shank===U[ref].shank);
    const dist=i=>Math.hypot(...U[i].xy[0].map((v,k)=>v-U[ref].xy[0][k]));
    candidates.sort((a,b)=>dist(a)-dist(b)||a-b);
    const incoming=pair.find(i=>candidates.includes(i));
    choice.innerHTML=option('',member(t,day.value).length?'Remove only · leave empty':'Choose a unit')+
      candidates.map(i=>option(i,(i===incoming?'Selected · ':'')+label(i)+' · Track '+U[i].track+' · '+fmt(dist(i),1)+' µm')).join('');
    if(incoming!=null)choice.value=incoming;
    $('teNote').value='';
    preview();
  }
  function refresh(){
    const tr=+target.value;
    const anchor=pair.find(i=>U[i].track===tr),other=pair.find(i=>i!==anchor);
    day.innerHTML=days.map(d=>option(d,stamp(d)+' · '+(member(tr,d).map(label).join(', ')||'Empty'))).join('');
    day.value=U[other??anchor].date;pick();
  }
  function open(){
    if(!app.v)return;
    pair=app.j==null?[app.i]:[app.i,app.j];
    revisionRead();
    $('teRat').textContent=C.rat;auditNumbers.sync();
    target.innerHTML=[...new Set(pair.map(i=>U[i].track))].map((t,k)=>option(t,(k?'B':'A')+' · Track '+t)).join('');
    if(pair.length===2&&U[pair[0]].track!==U[pair[1]].track&&sortedTracks.get(U[pair[0]].track).length===1&&
        sortedTracks.get(U[pair[1]].track).length>1)target.value=U[pair[1]].track;
    form.showModal();form.querySelector('.teScroll').scrollTop=0;list();refresh();
  }
  function download(file,type,body){
    const a=document.createElement('a'),url=URL.createObjectURL(new Blob([body],{type}));
    a.href=url;a.download=C.rat+'_'+file;a.click();setTimeout(()=>URL.revokeObjectURL(url),4000);
  }
  // A separate dialog makes it impossible to turn a pair vote or a
  // one-session move into a whole-track action with the same click.
  const group=document.createElement('dialog');
  group.id='tgDialog';group.setAttribute('aria-labelledby','tgTitle');
  group.innerHTML=[
    '<div class="panelBar"><h2 id="tgTitle">Merge tracks</h2><div class="spacer"></div><button id="tgClose" autofocus>Back to edits</button></div>',
    '<section class="tgBody"><div id="tgIntro"></div><div id="tgOptions"></div>',
    '<div id="tgProblem" role="status" hidden></div><div id="tgScroll" tabindex="0"></div>',
    '<div id="tgSummary" role="status"></div><div id="tgConfirm"><label>Reason (optional)<input id="tgNote" maxlength="600"></label>',
    '<label class="tgAgree"><input type="checkbox" id="tgAgree"><span id="tgConsent"></span></label>',
    '<button id="tgSave" class="primary" disabled>Merge tracks</button></div></section>'
  ].join('');
  document.body.appendChild(group);
  let draft=null,job=0;
  function problem(message){
    $('tgProblem').textContent=message;$('tgProblem').hidden=!message;
  }
  function prepare(title){
    ++job;draft=null;problem('');
    $('tgTitle').textContent=title;
    for(const id of ['tgIntro','tgOptions','tgSummary','tgScroll'])$(id).replaceChildren();
    $('tgConfirm').hidden=true;$('tgNote').value='';$('tgAgree').checked=false;$('tgSave').disabled=true;
    if(!group.open)group.showModal();
    group.querySelector('.tgBody').scrollTop=0;
  }
  function confirmPlan(op,summary,consent,action){
    draft=null;$('tgAgree').checked=false;$('tgSave').disabled=true;
    $('tgSummary').textContent=summary;
    $('tgConfirm').hidden=!op;
    if(!op)return;
    draft={...op,note:'',time:new Date().toISOString()};
    $('tgConsent').textContent=consent;
    $('tgSave').textContent=action;
  }
  function holds(a,b){
    const votes=JSON.parse(localStorage.getItem(skey)||'{}');
    if(!votes||typeof votes!=='object'||Array.isArray(votes))throw Error('Check that saved reviews are available.');
    const found=[];
    for(const i of a)for(const j of b){
      const value=votes[reviewKey(i,j)]?.decision;
      if(['Different','Unsure'].includes(value))found.push(value+' on '+stamp(U[i].date)+' / '+stamp(U[j].date));
    }
    if(found.length)throw Error('Review the conflicting pair votes first. '+found.join(' · '));
  }
  const description=i=>stamp(U[i].date)+' · '+label(i);
  function openMerge(){
    prepare('Merge tracks');
    const [i,j]=pair,t=assignment(i),s=assignment(j);
    const a=edited(t),b=edited(s);
    if(t==null||s==null)return problem('An unassigned recording cannot represent a track. Select two assigned recordings.');
    $('tgIntro').innerHTML='<div class="teLead">Keep A’s track '+t+' · Move all of B’s track '+s+'</div>'+
      '<p>A · '+description(i)+' · '+a.length+' recordings<br>B · '+description(j)+' · '+b.length+' recordings</p>';
    if(t===s)return problem('A and B already share edited track '+t+'. No merge is needed. Other recordings stay where they are.');
    const ids=[...a,...b].sort(order),dates=new Set(),overlap=new Set();
    for(const id of ids){const d=U[id].date;if(dates.has(d))overlap.add(d);dates.add(d);}
    $('tgOptions').textContent='This uses the current edited assignments. To keep B’s ID instead, close the editor, swap A and B, then reopen Merge tracks.';
    $('tgScroll').innerHTML='<table><thead><tr><th>Session</th><th>Unit</th><th>Current track</th><th>After merge</th></tr></thead><tbody>'+
      ids.map(id=>{
        const u=U[id],conflict=overlap.has(u.date),move=assignment(id)===s;
        return '<tr class="'+(conflict?'tgConflict':move?'tgMove':'')+'"><td>'+stamp(u.date)+'</td><td>'+label(id)+
          '</td><td>'+(move?'B · '+s:'A · '+t)+'</td><td>'+(conflict?'Conflict':move?'Move to '+t:'Keep '+t)+'</td></tr>';
      }).join('')+'</tbody></table>';
    if(overlap.size)return problem('Shared session'+(overlap.size===1?'':'s')+' · '+[...overlap].map(stamp).join(', ')+'. Review each conflict in Edit track before merging. Nothing has moved.');
    if(new Set(ids.map(id=>U[id].shank)).size!==1)return problem('These tracks include different shanks.');
    try{holds(a,b);}catch(e){return problem(e.message);}
    confirmPlan({kind:'merge',source:s,target:t,kept:a.map(name),moved:b.map(name),remaining:[]},
      'Track '+t+' will have '+ids.length+' recordings. Track '+s+' will be empty in the edited copy.',
      'I reviewed all '+ids.length+' recordings and want to move all '+b.length+' from track '+s+'.',
      'Merge '+s+' into '+t);
  }
  $('teMerge').onclick=openMerge;
  $('tgAgree').onchange=()=>{$('tgSave').disabled=!draft||!$('tgAgree').checked;};
  $('tgClose').onclick=()=>group.close();
  group.addEventListener('close',()=>{++job;draft=null;});
  $('tgSave').onclick=()=>{
    if(!draft||!$('tgAgree').checked||$('tgSave').disabled)return;
    const op={...draft,note:$('tgNote').value.trim()};
    try{
      if(op.kind==='merge')holds(edited(op.target),edited(op.source));
      commit(changes,[...groups,op]);
      group.close();list();pick();
      status('Saved locally. Check Edited track '+op.target+' in a history. Use Undo '+op.kind+' below to reverse this action.');
      $('teList').scrollIntoView({block:'nearest'});
    }catch(e){problem(e.message);$('tgSave').disabled=true;$('tgAgree').checked=false;}
  };


  $('teOpen').onclick=open;
  $('teClose').onclick=()=>form.close();
  form.addEventListener('close',()=>++sequence);
  target.onchange=refresh;day.onchange=pick;choice.onchange=preview;
  apply.onclick=()=>{
    if(apply.disabled)return;
    try{
      const e=proposal();commit([...changes,e]);list();pick();
      status('Saved locally. '+(edited(e.track).length?'Choose Edited track '+e.track+' in a history to check it.':'Track '+e.track+' is now empty.'));
    }catch(e){status(e.message,true);}
  };
  $('teList').onclick=e=>{
    const b=e.target.closest('button[data-undo],button[data-group]');if(!b)return;
    try{
      if(b.hasAttribute('data-group'))commit(changes,groups.filter((_,k)=>k!==+b.dataset.group));
      else commit(changes.filter((_,k)=>k!==+b.dataset.undo));
      list();pick();status('Edit undone.');
    }
    catch(err){status(err.message,true);}
  };
  $('teExport').onclick=()=>download('track_edits.json','application/json',JSON.stringify(encode(changes),null,2));
  $('teMap').onclick=()=>{
    const rows=[['Rat','Session','UnitName','OriginalTrack','EditedTrack','Status']];
    U.forEach((u,i)=>{
      const t=assignment(i);
      rows.push([C.rat,u.date,u.name,u.track,t??'',t==null?'Unassigned':t===u.track?'Unchanged':'Moved']);
    });
    download('track_assignments.csv','text/csv',rows.map(r=>r.map(csvCell).join(',')).join('\r\n')+'\r\n');
  };
  $('teImport').onclick=()=>$('teFile').click();
  $('teFile').onchange=async e=>{
    const file=e.target.files[0];e.target.value='';if(!file)return;
    try{
      if(file.size>8000000)throw Error('This file is too large.');
      const snapshot=revision;
      const incoming=replay(JSON.parse(await file.text()));
      if(snapshot!==revision)throw Error('Edit history changed. Reopen the editor.');
      const fresh=(ops,known)=>ops.filter(r=>!known.some(x=>JSON.stringify(x)===JSON.stringify(r)));
      const extra=fresh(incoming.rows,changes),batches=fresh(incoming.ops,groups);
      commit([...changes,...extra],[...groups,...batches]);list();pick();
      status('Imported '+(extra.length+batches.length)+' edits.');
    }catch(err){status('Import skipped. '+err.message,true);}
  };
  window.addEventListener('pageshow',e=>{if(e.persisted)revisionRead();});
  window.addEventListener('storage',e=>{
    if(e.key!==key&&e.key!==null)return;
    revisionRead();
    if(group.open)group.close();
    if(form.open){++sequence;apply.disabled=true;list();status('Changes detected in another tab. Close and reopen to review.',true);}
  });
  revisionRead();
  return {scopes,open,together:(i,j)=>valid&&assignment(i)!=null&&assignment(i)===assignment(j)};
})();

// The full original histories supply evidence. Only the two recordings on the
// main page are under review. Switching plots leaves that pair unchanged.
function trackCount(i){
  const n=sortedTracks.get(U[i].track).length;
  return n===1?'only recording':n+' recordings';
}
function trackIdentity(i,k){
  const u=U[i];
  return '<b>'+(k?'◆ B':'● A')+'</b><span>'+stamp(u.date)+' · Ch'+u.ch+' U'+u.unit+
    '</span><small>DANT '+u.track+' · '+trackCount(i)+'</small>';
}
function plotSwitch(parent,active){
  const options=[['wave','Waveforms'],['psth','PSTHs'],['acg','ACG']];
  const bar=document.createElement('div');
  bar.className='plotSwitch';bar.setAttribute('role','group');bar.setAttribute('aria-label','Compare original tracks');
  for(const [id,text] of options){
    const button=document.createElement('button');button.textContent=text;button.type='button';
    button.dataset.plot=id;button.setAttribute('aria-pressed',String(active===id));
    button.title='Compare both original DANT histories · '+text;
    button.onclick=()=>{
      if(id===active)return;
      if(active==='wave')$('waveDialog').close();
      if(id==='wave'){$('ahDialog').close();historyFor(app.i);}
      else $(id==='psth'?'ahPsth':'ahAcg').click();
    };
    bar.append(button);
  }
  parent.append(bar);
}


(() => {
  // Original and manually edited memberships are separate. Dialog changes never
  // navigate the pair, modify the review or enter the model's tool results.
  function setupActivityHistory(){
    $('historyBtn').insertAdjacentHTML('afterend',
      '<button id="ahPsth" type="button">PSTH history</button>'+
      '<button id="ahAcg" type="button" title="Autocorrelogram history" aria-label="Autocorrelogram history"><span>ACG history</span></button>');
    document.body.insertAdjacentHTML('beforeend',`
      <dialog class="agentPanel" id="ahDialog" aria-labelledby="ahTitle">
        <div class="panelBar">
          <h2 id="ahTitle"></h2><span id="ahRat"></span><div class="spacer"></div>
          <button id="ahClose" autofocus>Close</button>
        </div>
        <div id="ahPair" role="group" aria-label="Recordings under review"></div>
        <div class="toolsRow">
          <label>Track view<select id="ahScope"></select></label>
          <label id="ahTrials">Trials<select id="ahCondition"></select></label>
          <label id="ahScales">Firing rate<select id="ahScale">
            <option value="shared">Shared Hz scale</option><option value="own">Scale each row</option>
          </select></label>
          <label>Gray overlay<select id="ahOverlay"></select></label>
          <div class="spacer"></div><button id="ahJump">Show selected dates</button>
        </div>
        <div id="ahStatus" role="status"></div>
        <div id="ahPlots" class="scroller" tabindex="0" aria-label="Track history plots"></div>
        <div id="ahFoot" class="explain"></div>
      </dialog>`);
    const dialog=$('ahDialog'),scope=$('ahScope'),trials=$('ahCondition'),scale=$('ahScale'),overlay=$('ahOverlay');
    let token=0,mode,anchors,records,edits,original,conditions,bins,loaded=false;
    const labels=key=>{
      const [task,family,cue,fp,extra,vol]=key;
      return [count(fp)+' ms',family,cue,extra==='none'?'':'extra '+extra+' ms',vol===-1?'':'vol '+vol].filter(Boolean);
    };
    const keyOfTrial=k=>JSON.stringify(k);
    function metadata(id){
      const u=U[id],i=anchors.indexOf(id);
      const side=i>=0?i:(u.track===U[anchors[0]].track?0:1);
      return {id,u,side,anchor:i>=0,rows:[]};
    }
    function forAnchors(ids){
      return [...new Set(ids.flatMap(i=>sortedTracks.get(U[i].track)))].sort((a,b)=>
        U[a].date.localeCompare(U[b].date)||a-b).map(metadata);
    }
    function choices(){
      const a=U[anchors[0]],b=U[anchors[1]];
      const label=(k,u)=>k+' · '+u.track+' ('+sortedTracks.get(u.track).length+')';
      const both=b&&a.track!==b.track;
      scope.innerHTML=both?option('both','A + B · '+a.track+' and '+b.track)+option('a',label('A',a))+option('b',label('B',b)):
        option('both',label(b?'A + B':'A',a));
      scope.innerHTML+=edits.map(s=>option('edit'+s.track,'Edited track '+s.track+' ('+s.ids.length+')')).join('');
      scope.disabled=!both&&!edits.length;
      overlay.innerHTML=option('none','None')+anchors.map((i,k)=>option(i,(k?'B':'A')+' · '+stamp(U[i].date)+' · '+shortName(U[i]))).join('');
      conditions=new Map();
      for(const {u} of records) for(const {key} of C.sessions[u.date].conditions){
        if(key)conditions.set(keyOfTrial(key),key);
      }
      trials.innerHTML=option('pool','All cued · pooled')+
        option('all','All conditions · separate')+
        [...conditions].map(([s,k])=>option(s,[...labels(k),k[0]].join(' · '))).join('');
      scale.value='shared';
      $('ahTrials').hidden=$('ahScales').hidden=mode!=='psth';
    }
    async function readPSTHs(now){
      // Reuse the same condition keys, bin centers, counts and stored curves as
      // the pair view. Limit concurrent local session loads on long tracks.
      const dates=[...new Set(records.map(r=>r.u.date))],jobs=records;
      const total=dates.length;
      let done=0;
      async function worker(){
        while(dates.length&&token===now){
          const day=dates.shift(),rows=jobs.filter(r=>r.u.date===day);
          try{
            await loadDay(day);
            if(token!==now)return;
            for(const r of rows)r.rows=unitData(r.id,0).activity;
          }catch{
            for(const r of rows)r.error='Session data unavailable';
          }
          if(now===token)$('ahStatus').textContent='Reading local PSTHs · '+(++done)+' of '+total+' sessions';
        }
      }
      await Promise.all([worker(),worker(),worker()]);
    }
    async function readACGs(now){
      const index=new Map(),heads=[...new Map(records.map(r=>[r.u.track,r.u.name])).values()];
      for(let k=0;k<heads.length;k+=2){
        const response=await fetch('acg-history',{method:'POST',
          headers:{'Content-Type':'application/json','X-Audit':'pair'},
          body:JSON.stringify({a:heads[k],b:heads[k+1]})});
        const batch=await response.json();
        if(!response.ok)throw Error(batch.error||'Could not load autocorrelograms.');
        if(token!==now)return;
        for(const row of batch.rows)index.set(row.unit,row);
        bins=batch;
      }
      const x=bins;
      for(const rec of records){
        const z=index.get(rec.u.name);
        if(!z||z.error){rec.error=z?.error||'Recording unavailable';continue;}
        if(z.smooth.length!==x.max_ms||z.short_hz.length!==x.short_ms)throw Error('Incomplete lag data.');
        rec.acg=z;
      }
    }
    async function open(kind){
      if(!app.v)return;
      const now=++token;
      loaded=false;
      mode=kind;
      anchors=app.j==null?[app.i]:[app.i,app.j];
      const bar=$('ahPair');
      bar.innerHTML=anchors.map((i,k)=>'<button type="button" class="wpUnit wp'+k+'" data-jump="'+i+'" title="Find this recording">'+trackIdentity(i,k)+'</button>').join('');
      plotSwitch(bar,kind);
      bar.onclick=e=>{
        const b=e.target.closest('[data-jump]');if(!b||!loaded)return;
        if(scope.value!=='both'){scope.value='both';draw();}
        const row=$('ahPlots').querySelector('tr[data-unit="'+b.dataset.jump+'"]');
        row?.scrollIntoView({block:'center'});
      };
      original=forAnchors(anchors);
      edits=trackEdits.scopes(anchors);
      const extra=[...new Set(edits.flatMap(s=>s.ids))].filter(i=>!original.some(r=>r.id===i));
      records=original.concat(extra.map(metadata));
      choices();
      $('ahRat').textContent=C.rat;auditNumbers.sync();
      $('ahTitle').textContent=mode==='psth'?'PSTH history':'Autocorrelogram history';
      $('ahStatus').textContent='Reading local measurements…';
      $('ahFoot').textContent='';
      $('ahJump').disabled=true;
      $('ahPlots').replaceChildren();
      if(!dialog.open)dialog.showModal();
      try{
        if(mode==='psth')await readPSTHs(now);else await readACGs(now);
        if(token!==now)return;
        loaded=true;
        $('ahJump').disabled=false;
        draw();
      }catch(error){
        if(token===now)$('ahStatus').textContent=error.message;
      }
    }
    const peak=values=>values?.length?Math.max(...values):0;
    function traces(entry){
      if(!entry)return [];
      return entry.rows.map((v,j)=>entry.separate?.[j]===0||!v.every(Number.isFinite)?null:v);
    }
    function rowsFor(r){
      if(r.error)return [{r,error:r.error}];
      if(mode==='acg')return [{r,data:[r.acg.smooth,r.acg.short_hz]}];
      const available=r.rows.filter(c=>c.key);
      const list=trials.value==='all'?(available.length?available:r.rows):
        r.rows.filter(c=>trials.value==='pool'?!c.key:keyOfTrial(c.key)===trials.value);
      return list.length?list.map(c=>({r,c,data:traces(c)})):[{r,error:trials.value==='pool'?'No pooled trials':'Condition unavailable'}];
    }
    function plotHeader(title,ticks,sub){
      return '<th class="ahSeries" scope="col">'+esc(title)+' <small>'+esc(sub)+'</small><div class="ahTicks">'+
        ticks.map((v,i)=>'<span style="left:'+((v-ticks[0])/(ticks.at(-1)-ticks[0])*100)+'%">'+(v<0?'−'+Math.abs(v):v)+'</span>').join('')+'</div></th>';
    }
    function plot(values,gray,top,range,color,raw){
      if(!values)return '<td class="ahMissing">No trials</td>';
      const width=360,height=50,dy=y=>53-height*y/top;
      const xp=x=>width*(x-range[0])/(range.at(-1)-range[0]);
      const x=i=>xp(mode==='psth'?C.mid[i]:i+.5);
      const linePath=(v,col,w)=>'<polyline fill="none" stroke="'+col+'" stroke-width="'+w+'" vector-effect="non-scaling-stroke" stroke-linejoin="round" points="'+points(v,x,dy)+'"/>';
      const bars=()=>Array.from(values,(v,k)=>'<rect x="'+(xp(k)+1).toFixed(1)+'" y="'+dy(v).toFixed(2)+'" width="'+
          (xp(1)-2).toFixed(2)+'" height="'+(53-dy(v)).toFixed(2)+'" fill="'+color+'" fill-opacity=".8"/>').join('');
      const upper=Number(top.toPrecision(3)),max=Number(peak(values).toPrecision(4));
      const axisTitle='Peak '+max+(mode==='psth'||raw?' Hz':' normalized');
      return '<td class="ahPlot" title="'+axisTitle+'"><div><span class="ahY"><span>'+upper+'</span><span>0</span></span>'+
        '<svg role="img" aria-label="'+axisTitle+'" viewBox="0 0 360 56" preserveAspectRatio="none">'+
        '<path d="M0 3H360M0 28H360" stroke="#e1e9ee" stroke-width="1" fill="none"/>'+
        '<path d="M0 3V53H360" stroke="#aebfca" stroke-width="1" fill="none"/>'+
        line(xp(range[1]),3,xp(range[1]),53,'stroke="#8598a6" stroke-dasharray="3 3"')+
        (gray?linePath(gray,'#9eabb4',1.7):'')+(raw?bars():linePath(values,color,1.8))+'</svg></div></td>';
    }
    function condCell(c,r){
      if(!c)return '<td class="ahCond">—</td>';
      const day=C.sessions[r.u.date];
      const label=c.key?labels(c.key):[c.separate?'Available events':'Pooled cued',day.stage];
      const n=c.separate?c.separate.join(' / '):count(c.n);
      return '<td class="ahCond" title="'+esc(c.key?.[0]||day.task)+'"><b>'+esc(label[0])+'</b> · '+n+' trials'+
        '<small>'+esc(label.slice(1).join(' · '))+'</small></td>';
    }
    function draw(){
      if(!loaded)return;
      const isP=mode==='psth';
      overlay.disabled=isP&&trials.value==='pool';
      if(overlay.disabled)overlay.value='none';
      const ref=records.find(r=>String(r.id)===overlay.value);
      const edited=edits.find(s=>'edit'+s.track===scope.value);
      const items=edited?edited.ids.map(i=>records.find(r=>r.id===i)):
          original.filter(r=>scope.value==='both'||r.side===(scope.value==='a'?0:1));
      const measured=items.flatMap(rowsFor);
      const ranges=isP?events.map(()=>[settings.psth_window_ms[0],0,settings.psth_window_ms[1]]):
        [[0,bins.max_ms/2,bins.max_ms],[0,bins.short_ms/2,bins.short_ms]];
      const titles=isP?events:['Smoothed autocorrelogram','Short lags · unsmoothed'];
      const headers=titles.map((t,j)=>plotHeader(t,ranges[j],isP?'· firing rate (Hz)':(j?'· rate (Hz)':'· peak = 1'))).join('');
      let globalPeak=1;
      for(const row of measured){
        if(!row.data)continue;
        if(ref&&row.r!==ref&&!ref.error){
          if(isP&&row.c.key)row.gray=traces(ref.rows.find(c=>keyOfTrial(c.key)===keyOfTrial(row.c.key)));
          else if(!isP)row.gray=[ref.acg.smooth,ref.acg.short_hz];
        }
        row.high=Math.max(1,...row.data.map(peak),...(row.gray||[]).map(peak));
        globalPeak=Math.max(globalPeak,row.high);
      }
      const ceiling=nice(globalPeak*1.02);
      const rows=measured.map(({r,c,data,gray,high,error},idx)=>{
        const {u,id,side,anchor}=r,sameDay=items.some(q=>q.id!==id&&q.u.date===u.date);
        const tip=(anchor?'Selected '+(side?'B':'A')+' · ':'')+u.name;
        const start='<tr data-unit="'+id+'" class="ahRow'+(anchor?' ahAnchor':'')+(measured[idx-1]?.r===r?' ahMore':'')+'">'+
          '<td class="ahName color'+side+'" title="'+esc(tip)+'"><b>'+dot(side)+' '+(edited?'Edited · '+edited.track:(side?'B':'A')+' · '+u.track)+'</b>'+
          (edited&&u.track!==edited.track?'<small class="teBadge">From track '+u.track+'</small>':'')+
          (anchor?'<span class="ahSelected">Selected</span>':'')+
          '<div>'+stamp(u.date)+' · '+esc(shortName(u))+'</div>'+(sameDay?'<small class="ahOverlap">Shared date</small>':'')+'</td>';
        const detail=isP?condCell(c,r):'<td class="ahCond">'+(r.acg?count(r.acg.used)+' spikes<small>'+count(r.acg.short_isi)+' / '+count(r.acg.intervals)+' ISIs &lt; 2 ms</small>':'—')+'</td>';
        if(error)return start+detail+'<td colspan="'+ranges.length+'" class="ahMissing">'+esc(error)+'</td></tr>';
        const top=isP&&scale.value==='own'?nice(high*1.02):ceiling;
        return start+detail+data.map((v,j)=>plot(v,gray?.[j],!isP&&j===0?1:top,ranges[j],colors[side],!isP&&j===1)).join('')+'</tr>';
      }).join('');
      $('ahPlots').innerHTML='<table class="'+(isP?'ahP':'ahA')+'"><thead><tr><th scope="col">Recording</th><th scope="col">'+
         (isP?'Condition & trials':'Spikes used')+'</th>'+headers+'</tr></thead><tbody>'+rows+'</tbody></table>';
      const missing=measured.filter(row=>row.error).length;
      $('ahStatus').textContent=items.length+' recording'+(items.length===1?'':'s')+' · '+
        (isP?measured.filter(row=>row.data).length+' trial sets · time from event (ms)':'positive lag (ms)')+
        (missing?' · '+missing+' unavailable':'')+(ref?(measured.some(row=>row.gray?.length)?' · gray reference '+stamp(ref.u.date):' · no comparable reference trace'):'');
      $('ahFoot').textContent=isP?
        'Press, trigger and release use '+settings.psth_bin_ms+' ms bins and Gaussian smoothing (σ '+settings.psth_sigma_ms+' ms). '+
        (trials.value==='pool'?'Pooled correct trials are for viewing only. ':'Each matched condition uses at least '+settings.min_condition_trials+' correct cued trials. ')+
        'Available events show separate trial counts in event order. Gray overlays require the same protocol, cue and foreperiod.':
        'Left · '+bins.bin_ms+' ms bins, Gaussian σ '+bins.sigma_ms+' ms, each curve divided by its own peak. Right · unsmoothed spike pairs per reference spike per second. '+
        'Both use the first '+count(bins.spike_limit)+' spikes at most. Short interspike intervals use the entire recording.';
    }
    $('ahPsth').onclick=()=>open('psth');
    $('ahAcg').onclick=()=>open('acg');
    $('ahJump').onclick=()=>{
      const section=$('ahPlots'),items=section.querySelectorAll('.ahAnchor');
      if(!items.length)return;
      const first=items[0],last=items[items.length-1];
      const height=last.offsetTop+last.offsetHeight-first.offsetTop;
      section.scrollTop=first.offsetTop-Math.max(48,(section.clientHeight-height)/2);
    };
    $('ahClose').onclick=()=>dialog.close();
    dialog.addEventListener('close',()=>{token++;loaded=false;records=[];bins=null;$('ahPlots').replaceChildren();});
    for(const field of [trials,scope,scale,overlay])field.onchange=()=>{
      draw();
      if(field===trials||field===scope)$('ahPlots').scrollTop=0;
    };
  }
  setupActivityHistory();
})();

// Add a filtered set to the shared waveform dialog. Request the original data
// for every contributing track, and keep only the reviewed members on screen.
(()=>{
  const selectOriginal=selectTracks,renderOriginal=renderMatrix;
  selectTracks=function(){
    const picker=$('trackSet');
    if(picker.dataset.compareOriginal==='yes'){
      delete picker.dataset.compareOriginal;
      const both=sets.findIndex(s=>s.tracks.length===2&&s.label.startsWith('A and B'));
      if(both!==-1)picker.value=String(both);
    }
    if(!sets.some(s=>s.editedIds)){
      const extras=trackEdits.scopes(app.j==null?[app.i]:[app.i,app.j]);
      for(const {track,ids} of extras){
        const label='Edited track '+track+' ('+ids.length+')';
        picker.add(new Option(label,sets.length));
        sets.push({label,track,editedIds:new Set(ids),tracks:[...new Set(ids.map(i=>U[i].track))],
          ref:ids.includes(app.i)?app.i:ids.includes(app.j)?app.j:ids[0]});
      }
    }
    const set=sets[+picker.value];
    if(!set?.editedIds)return selectOriginal();
    $('reference').innerHTML=[...set.editedIds].map(i=>option(i,stamp(U[i].date)+' · '+shortName(U[i]))).join('');
    $('reference').value=set.ref;fetchWaves(true);
  };
  renderMatrix=function(){
    const set=sets[+$('trackSet').value];
    if(!matrix||!set?.editedIds)return renderOriginal();
    matrix={...matrix,rows:matrix.rows.filter(r=>set.editedIds.has(r.id)).map(r=>({...r,conflict:false}))};
    renderOriginal();
    $('historyInfo').insertAdjacentHTML('afterbegin','<b class="teBadge">Edited track '+set.track+'</b> · ');
    for(const el of $('traces').querySelectorAll('tr[data-unit]')){
      const u=U[+el.dataset.unit];
      if(u.track===set.track)continue;
      const txt=el.querySelector('.dayClick small');
      txt.textContent=txt.textContent.replace('Track '+u.track,'Track '+set.track+' · from '+u.track);
      txt.classList.add('teBadge');
    }
  };
  $('trackSet').onchange=selectTracks;
  $('overlay').onchange=$('normalize').onchange=renderMatrix;
  for(const id of ['waveDialog','ahDialog']){
    const panel=$(id),button=document.createElement('button');
    button.textContent='Edit track';button.className='teFrom';
    panel.querySelector('.panelBar .spacer').after(button);
    button.onclick=()=>{panel.close();trackEdits.open();};
  }
})();

// Preserve the review pair while the waveform reference and visible tracks change.
(()=>{
  const bar=document.createElement('div');
  bar.id='wavePair';
  bar.setAttribute('aria-label','Recordings under review');
  bar.setAttribute('role','group');
  $('waveDialog').querySelector('.panelBar').after(bar);
  let pair=[],edge=null,focus=null;
  const originalHistory=historyFor,originalRender=renderMatrix;
  // View chain can start from a results row while another pair is on the main page.
  $('results').addEventListener('click',event=>{
    const button=event.target.closest('button[data-action="chain"]');
    if(!button)return;
    edge=visibleEdges[+button.closest('tr').dataset.n];
    queueMicrotask(()=>{edge=null;});
  },true);
  historyFor=function(i,proposal=null){
    const j=edge?.a===i?edge.b:i===app.i?app.j:null;
    pair=[i,...(j!=null&&i!==j?[j]:[])];
    focus=null;
    bar.innerHTML='<strong>'+(j==null?'Selected unit':'Review pair')+'</strong>'+pair.map((id,k)=>{
      const u=U[id];
      return '<button type="button" class="wpUnit wp'+k+'" data-jump="'+id+'" title="Find '+esc(u.name)+' in this history">'+
        trackIdentity(id,k)+'</button>';
    }).join('');
    if(!proposal&&i===app.i){
      plotSwitch(bar,'wave');
      if(j!=null)$('trackSet').dataset.compareOriginal='yes';
    }
    auditNumbers.sync();
    originalHistory(i,proposal);
  };
  function jump(id){
    const table=$('traces'),row=table.querySelector('tr[data-unit="'+id+'"]');
    if(!row)return false;
    const head=table.querySelector('thead').getBoundingClientRect().height;
    table.scrollTop+=row.getBoundingClientRect().top-table.getBoundingClientRect().top-
      Math.max(head,(table.clientHeight+head-row.offsetHeight)/2);
    return true;
  }
  bar.onclick=e=>{
    const btn=e.target.closest('[data-jump]');if(!btn)return;
    const id=+btn.dataset.jump;
    if(jump(id))return;
    const includes=s=>s.editedIds?s.editedIds.has(id):s.tracks.includes(U[id].track);
    let index=sets.findIndex(s=>pair.every(x=>s.tracks.includes(U[x].track))&&!s.editedIds);
    if(index<0)index=sets.findIndex(includes);
    if(index<0)return;
    focus=id;$('trackSet').value=String(index);selectTracks();
  };
  renderMatrix=function(){
    originalRender();
    if(!matrix)return;
    for(const [k,id] of pair.entries()){
      const row=$('traces').querySelector('tr[data-unit="'+id+'"]'),btn=bar.querySelector('[data-jump="'+id+'"]');
      btn.disabled=!row&&!sets.some(s=>s.tracks.includes(U[id].track));
      const msg=row?'Find this recording':btn.disabled?'Outside this history':'Show this recording in the original history';
      btn.title=msg+' · '+U[id].name;
      if(!row)continue;
      row.dataset.reviewSide=k?'B':'A';
      const badge=document.createElement('span');
      badge.className='wpRow wp'+k;
      badge.textContent=k?'◆ B':'● A';
      row.querySelector('.dayClick').prepend(badge);
    }
    if(focus!==null){
      const id=focus;focus=null;
      requestAnimationFrame(()=>{if($('waveDialog').open)jump(id);});
    }
  };
  $('overlay').onchange=$('normalize').onchange=renderMatrix;
})();


// A repeated vote key is idempotent. Deliberate clicks retain the original
// ability to clear a vote. Never intercept typing, menu shortcuts or dialogs.
(()=>{
  const bindings={s:'Same',d:'Different',u:'Unsure'};
  for(const [key,label] of Object.entries(bindings)){
    const button=$('decision').querySelector('[data-d="'+label+'"]');
    button.setAttribute('aria-keyshortcuts',key.toUpperCase());
    button.title=label+' ('+key.toUpperCase()+') · Tracks stay unchanged. Same also resolves two selected recordings in the audited copy.';
  }
  $('star').title='Flag pair (F)';
  $('star').setAttribute('aria-keyshortcuts','F');
  $('star').setAttribute('aria-label','Flag pair (F)');
  $('decision').insertAdjacentHTML('afterend','<span id="voteKeys" title="F stars this pair. N opens notes.">S / D / U</span>');
  document.addEventListener('keydown',e=>{
    if(e.ctrlKey||e.metaKey||e.altKey||e.shiftKey||e.isComposing||document.querySelector('dialog[open]')||
       e.target.closest?.('input,textarea,select,[contenteditable],[role="textbox"]'))return;
    const key=e.key.toLowerCase(),label=bindings[key];
    if(!label&&key!=='f')return;
    e.stopImmediatePropagation();e.preventDefault();
    if(e.repeat||!app.v||app.j==null||$('review').hidden)return;
    if(key==='f')$('star').click();
    else if(label==='Same'&&$('popApply')&&!$('popApply').hidden)$('popApply').click();
    else if(review().decision!==label)$('decision').querySelector('[data-d="'+label+'"]').click();
  },true);
  $('help').addEventListener('click',()=>{
    const guide=$('explanation');
    for(const p of guide.querySelectorAll('p'))if(p.textContent.includes('S to star'))
      p.innerHTML='<b>Keys</b> · S for Same, D for Different, U for Unsure, F for the star, N for notes and / to search. Same keeps one of two selected recordings in the audited population. Votes never merge tracks. Click the selected vote to clear it. Arrow keys move between pairs in an all-session run.';
  });
})();


// Exact membership is independent of an edited DANT history.
(()=>{
  const pop=populationAudit, panel=document.createElement('section');
  panel.id='popPair';panel.hidden=true;panel.setAttribute('aria-label','Pseudopopulation');
  panel.innerHTML='<strong>Pseudopopulation</strong><span id="popA"></span><span id="popB"></span>'+
    '<button id="compareOriginal" type="button">Compare tracks</button><select id="popKeep" aria-label="Recording to keep on Same" hidden></select>'+
    '<span id="popChoices" hidden><button type="button" id="keepA">Same · keep A, exclude B</button>'+
    '<button type="button" id="keepB">Same · keep B, exclude A</button></span>'+
    '<button id="popApply" hidden>Apply choice</button><span role="status" id="popMessage"></span>';
  $('statusline').after(panel);
  const bayes=document.createElement('section');
  bayes.id='bayesBar';bayes.hidden=true;
  bayes.innerHTML='<b id="bayesP"></b><label for="bayesMode">Rule</label><select id="bayesMode" aria-label="Automatic decision threshold"></select><strong id="bayesCall"></strong><span id="bayesNote"></span>';
  panel.after(bayes);
  const evidence=new Map();
  function estimate(a,b,s,r){
    if(!pop.data)return;
    const model=pop.models()?.[C.rat],k=pop.key(a,b),p=$('bayesP'),note=$('bayesNote'),call=$('bayesCall');
    pop.control($('bayesMode'),()=>{draw();if(['auto','rest'].includes(new URLSearchParams(location.search).get('scope')))location.reload();});
    if(model&&!evidence.has(k)){
      const row=model.edges.find(e=>pop.key(e.a,e.b)===k);
      evidence.set(k,row||{reason:'Computing…'});
      if(!row){
        fetch('bayes?i='+app.i+'&j='+app.j,{cache:'no-store'}).then(v=>v.json()).catch(()=>({reason:'Unavailable'})).then(x=>{
          evidence.set(k,x);
          if(app.j!=null&&pop.key(U[app.i].name,U[app.j].name)===k)draw();
        });
      }
    }
    const e=evidence.get(k);
    p.textContent=C.rat+(model?.training?' · 38 sites':'')+' · P(same) '+pop.pct(e?.p);
    p.title=model?'Naïve Bayes estimate from waveform r, ACG r and corrected distance. Training examples from '+C.rat+
      ' · '+model.model.chain.toLocaleString()+' within-track pairs and '+model.model.controls.toLocaleString()+
      ' same-session controls. Based on imperfect DANT labels.':'No compatible model.';
    const state=r.decision?'manual':pop.pairState(s,a,b);
    const status={
      manual:[s.pending.has(k)?'Same pending':'Your vote · '+r.decision,s.pending.has(k)?'Confirm the earlier vote separately':'Manual decision takes priority'],
      auto:['Auto Same',s.active.has(k)?'No pair vote needed · D or U to override':'Covered elsewhere · no extra removal'],
      excluded:['No decision needed','Already excluded through another pair'],
      protected:['Rule met · both kept','No pair vote needed · a manual decision or group constraint prevents removal'],
      outside:['Outside selection','No automatic exclusion'],
      needed:['Decision needed',s.rule==='off'?'Manual only':'Both recordings are still kept']
    }[state];
    call.textContent=status[0];
    call.className=state==='auto'||state==='protected'?'predicted':state==='needed'?'needsVote':'';
    note.textContent=[e?.reason||(!model?'Model unavailable':''),e?.overlap?'Tracks share a date':'',
      status[1],model?.training?'PSTH r ≥ 0.5 for training positives only':'',
      model?.validation?.held_controls<150?'Limited controls':''].filter(Boolean).join(' · ');
  }

  $('compareOriginal').onclick=()=>historyFor(app.i);
  const select=$('popKeep'),apply=$('popApply'),message=$('popMessage');
  const sameButton=$('decision').querySelector('[data-d="Same"]');
  let shown='',lastChoice='';
  function describe(side,name,state){
    const r=pop.member(name),el=$('pop'+side);
    el.textContent=side+' · '+(r?'✓ '+r.total+' correct'+(state?.removed?' · excluded':''):'Not selected');
    el.className=r?'selected':'';
    el.title=r?'Selected in Step 4 (#'+r.row+') · '+r.fp750+' at 750 ms + '+r.fp1500+' at 1500 ms'+
      (r.heat?' · Heatmap #'+r.heat:' · No heatmap row')+' · Step 7a '+r.tone:'This recording is outside the Step 4 list.';
  }
  function draw(){
    const {i,j}=app;
    bayes.hidden=panel.hidden=j==null||!app.v;
    if(panel.hidden)return;
    const a=U[i].name,b=U[j].name,r=review(),x=pop.member(a),y=pop.member(b);
    const compare=$('compareOriginal');
    compare.hidden=U[i].track===U[j].track||U[i].shank!==U[j].shank;
    compare.textContent='Compare tracks ('+sortedTracks.get(U[i].track).length+' + '+sortedTracks.get(U[j].track).length+')';
    compare.title='Original DANT · A '+trackCount(i)+' · B '+trackCount(j)+' · includes both current recordings';
    const s=pop.summarize(reviews,C.rat),id=pop.key(a,b),current=pop.valid(r),pending=s.pending.has(id);
    if(new URLSearchParams(location.search).get('scope')==='needed')auditNumbers.sync(s);
    const group=s.states.get(a)?.group,joined=group&&group===s.states.get(b)?.group;
    estimate(a,b,s,r);
    const storedChoice=current?r.population.keep:'';
    if(shown!==a+'|'+b||lastChoice!==storedChoice||!select.options.length){
      shown=a+'|'+b;lastChoice=storedChoice;
      select.replaceChildren(new Option('More correct trials',''),new Option('Keep A',a),new Option('Keep B',b));
      select.value=storedChoice;
    }
    describe('A',a,s.states.get(a));describe('B',b,s.states.get(b));
    apply.hidden=true;select.hidden=$('popChoices').hidden=!x||!y;
    for(const [side,unit] of [['A',a],['B',b]]){
      const button=$('keep'+side);
      const saved=current&&storedChoice===unit;
      button.setAttribute('aria-pressed',String(saved));
      button.disabled=saved;
      button.title='Save Same and keep '+unit+' in the audited population. DANT tracks stay unchanged.';
    }
    message.className='';
    if(!pop.data){
      $('popA').textContent=$('popB').textContent='';
      message.textContent=pop.error?'Votes only · '+pop.error:'Checking selection and trials…';
      return;
    }
    if(!x||!y){
      message.textContent='Vote only · '+(!x&&!y?'Neither selected':'Only '+(x?'A':'B')+' selected')+'. No population change.';
      return;
    }
    const dirty=current&&select.value!==storedChoice;
    apply.hidden=!pending&&!dirty;
    apply.textContent=pending?'Apply Same':'Update choice';
    const keep=select.value||(x.total===y.total?'':x.total>y.total?a:b);
    const prediction=keep?'keep '+(keep===a?'A':'B')+' · exclude '+(keep===a?'B':'A'):'tie · choose A or B';
    const explain=(g,preview=false)=>g.reason?'Check group · '+g.reason+' · all kept':
      (preview?'keep ':'Kept ')+(g.keep===a?'A':g.keep===b?'B':g.keep)+' · '+(g.names.length===2?(preview?'exclude ':'excluded ')+(g.keep===a?'B':'A'):(g.names.length-1)+' excluded from group of '+g.names.length);
    if(pending){
      message.textContent='Earlier Same pending · press S to apply · '+prediction;
      message.className='caution';
    }else if(dirty)message.textContent='Update choice to save · '+prediction;
    else if(s.auto.has(id)){
      const why=n=>{const u=s.states.get(n);return u?.removed?'excluded':'kept';};
      message.textContent='A '+why(a)+' · B '+why(b)+(s.active.has(id)?' · '+(x.total===y.total?'tie by UnitID':'more correct trials'):'');
      if(select.value){apply.hidden=false;apply.textContent='Save manual choice';}
    }else if(!r.decision&&!select.value&&(s.states.get(a)?.removed||s.states.get(b)?.removed)){
      const describeExclusion=(side,name)=>{
        const state=s.states.get(name);
        return state?.removed?side+' excluded · kept '+state.group.keep:'';
      };
      message.textContent=[describeExclusion('A',a),describeExclusion('B',b)].filter(Boolean).join(' / ');
    }else if(!r.decision&&!select.value&&s.qualified.has(id)){
      const reason=group?.reason||s.states.get(b)?.group?.reason;
      message.textContent=reason?'Check group · '+reason:'Both kept · automatic exclusion blocked by existing decisions';
      message.className='caution';
    }else if(joined){
      message.textContent=explain(group);
      if(group.reason)message.className='caution';
    }else if(s.states.has(a)||s.states.has(b)){
      if(r.decision==='Different'||r.decision==='Unsure'){
        message.textContent='Vote saved · any exclusions come from other pairs';
        return;
      }
      const proposed={a,b,decision:'Same',population:pop.choice(a,b,select.value)};
      const next=pop.summarize({...reviews,[id]:proposed},C.rat).states.get(a).group;
      message.textContent='If you vote Same, '+explain(next,true);
    }else message.textContent=(r.decision?'Both kept · ':'')+'Same will '+prediction;
    if(!stored)message.textContent+=' · Unsaved, export reviews before leaving';
    message.title='Only the audited population changes. DANT tracks are unchanged. Click the selected vote to undo.';
  }
  window.setPopulationVote=(r,i,j)=>{
    delete r.population;
    if(r.decision!=='Same')return;
    const a=U[i].name,b=U[j].name;
    const c=pop.choice(a,b,shown===a+'|'+b?select.value:'');
    if(c)r.population=c;
  };
  const prior=reviewControls;
  reviewControls=function(){prior();draw();};
  select.onchange=()=>{draw();select.blur();};
  apply.onclick=()=>mark('decision','Same');
  // The explicit buttons use the normal Same vote with a UnitID override.
  // Do not toggle off an existing vote when correcting its representative.
  function choose(side){
    if(!app.v||app.j==null||panel.hidden)return;
    const a=U[app.i].name,b=U[app.j].name,keep=side==='A'?a:b;
    if(!pop.member(a)||!pop.member(b)||shown!==a+'|'+b)return;
    const key=pop.key(a,b),proposed={a,b,decision:'Same',population:pop.choice(a,b,keep)};
    const before=pop.summarize(reviews,C.rat),after=pop.summarize({...reviews,[key]:proposed},C.rat);
    const group=after.states.get(keep)?.group;
    const others=pop.data.rows.filter(row=>row.rat===C.rat&&row.name!==a&&row.name!==b&&
      !!before.states.get(row.name)?.removed!==!!after.states.get(row.name)?.removed);
    if(group?.reason){
      message.textContent='Cannot apply this choice · '+group.reason+'. Resolve the group first.';
      message.className='caution';return;
    }
    if(others.length&&!confirm('Save Same and keep '+keep+'? Other recordings would also change.\n'+
        others.map(v=>(after.states.get(v.name)?.removed?'Exclude ':'Restore ')+v.name).join('\n')))return;
    select.value=keep;
    mark('decision','Same');
  }
  $('keepA').onclick=()=>choose('A');
  $('keepB').onclick=()=>choose('B');
  const confirmOld=e=>{
    if(panel.hidden||apply.hidden||apply.textContent!=='Apply Same')return;
    e.preventDefault();e.stopImmediatePropagation();apply.click();
  };
  sameButton.addEventListener('click',confirmOld,true);
  // Keep reviews from this origin in sync across the list and separate comparisons.
  const reload=()=>{
    if(!stored)return;
    try{
      const saved=JSON.parse(localStorage.getItem(skey)||'{}');
      if(saved&&typeof saved==='object'&&!Array.isArray(saved)){
        reviews=saved;storeStatus();reviewControls();refreshList(false);
      }
    }catch{}
  };
  window.addEventListener('storage',e=>{if(e.key===skey||e.key===pop.pref()||e.key===null)reload();});
  window.addEventListener('pageshow',e=>{if(e.persisted)reload();});
  pop.ready.then(draw);
})();
