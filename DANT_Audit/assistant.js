"use strict";
(() => {
  // Use the live 01 selection and graph controls. No assistant action calls mark() or saveReviews().
  const by = id => document.getElementById('ap' + id);
  const put = (id, html) => { by(id).innerHTML = html; };
  const value = (id, text) => { by(id).textContent = text; };
  const labels = {pair:'Analyze this pair', alternatives:'Find alternatives', drift:'Explain drift',
                  task:'Compare responses', history:'Inspect full history', challenge:'Challenge match'};
  const sections = {summary:'Recordings',dant_assignment:'DANT assignment',support:'Evidence for',
    against:'Evidence against',alternatives:'Competitors',functional_dependence:'Role of task activity',
    uncertainty:'Uncertainty',next_comparison:'Next comparison'};
  let info, record, active='', generation=0, prior=[], selection, pending, asking=false, currentTopic='pair';
  let answers=[];
  const toolsBar=$('tools');
  toolsBar.insertAdjacentHTML('beforeend',
    '<button id="apDataBtn">Open data</button><button id="apToggle" aria-controls="auditPanel">Pair assistant</button>');
  $('import').title='Import reviews from the original browser';
  $('import').textContent='Import reviews';
  const scan=new URLSearchParams(location.search).get('scan');
  const headerTitle=document.querySelector('header h1');
  headerTitle.innerHTML='<a href="/?view=saved" class="apNav" title="All rats and saved screens">← All rats</a>';
  const basePath='/?rat='+encodeURIComponent(C.rat);
  const surface=scan?'All sessions':'Pilot & short screen';
  const saved=new Map();
  function markFull(){
    const {i,j}=app;
    if(!scan||j==null||!app.v)return;
    const screen=saved.get(keyOf(i,j)),tag=$('origin').querySelector('.source');
    const gap=Math.abs(days.indexOf(U[i].date)-days.indexOf(U[j].date));
    if(!gap)return;
    if(tag&&!activeLink(i,j)&&U[i].track!==U[j].track){
      const flag=screen?.matched_rule||screen?.passes;
      tag.textContent=screen?.coexist?.length?'Shared date':flag?'All-session candidate':screen?'All sessions · comparison':'All sessions';
      tag.className='source '+(flag?'audit':'quiet');
    }
    if(gap>1){
      const label=$('match').querySelector('strong');
      if(label&&label.textContent==='Manual comparison')label.textContent='All sessions · '+gap+' steps';
      const note=$('match').querySelector('.soft')?.nextSibling;
      if(note?.textContent==='Outside the adjacent-session screen')note.textContent=(gap-1)+' intervening sessions';
      const heading=$('alternatives').querySelector('h3');
      if(heading)heading.textContent='Adjacent to A · '+dm((byDate.get(U[i].date)||[]).at(-1));
    }
  }
  if(scan){
    const back=document.createElement('a');
    back.textContent='Pair list';
    back.className='apNav';
    back.href=basePath+'&run='+encodeURIComponent(scan);
    try{
      const old=new URL(sessionStorage.getItem('dant-return-'+scan));
      if(old.origin===location.origin&&old.pathname==='/'&&old.searchParams.get('run')===scan)back.href=old.href;
    }catch{}
    headerTitle.after(back);
    $('gap').append(new Option('All sessions',String(days.length-1),true,true));
    $('gap').value=String(days.length-1);
    $('chainScope').value='all';
    $('analyze').textContent='All-session chains';
    $('chainTitle').textContent='All-session chains';
    new MutationObserver(markIfChanged).observe($('origin'),{childList:true});
    function markIfChanged(){markFull();}
    const previousDraw=drawAlternatives;
    drawAlternatives=function(v){previousDraw(v);markFull();};
    $('views').querySelector('[data-view="candidates"]').textContent='Adjacent pilot';
    $('sourceLabel').title='Full screen · each session pair · corrected distance';
    $('sourceLabel').textContent='All sessions · '+inferred;
  }
  $('ratSelect').title='Switch to a rat’s original pilot. Use All rats for full screens.';
  document.title=C.rat+' · DANT audit';
  function toggle(open) {
    document.body.classList.toggle('apVisible',open);
    press(by('Toggle'),open);
    $('auditPanel').setAttribute('aria-hidden',String(!open));
    if(open && innerWidth<=1700) $('workspace').classList.add('folded');
    if(!open && innerWidth>830) $('workspace').classList.remove('folded');
    if(open){sync(); if(!record && selected() && info && !asking && !by('State').textContent.startsWith('Reading'))measure('pair');}
  }
  by('Toggle').onclick=()=>toggle(!document.body.classList.contains('apVisible'));
  by('Close').onclick=()=>toggle(false);
  by('Model').onclick=()=>by('Connect').showModal();
  by('DataBtn').onclick=()=>by('Data').showModal();
  document.querySelectorAll('[data-ap-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
  $('main').addEventListener('pointerdown',()=>{
    if(innerWidth<=1700 && document.body.classList.contains('apVisible')) $('workspace').classList.add('folded');
  });
  function selected() {
    if(!app.v || app.j==null) return null;
    const {reviews:holds,seed,...settings}=settingsForGraph();
    const view={raw:!!app.variant,aligned:$('align').checked,wave:$('waveStyle').value||'default',
                psth:$('psthStyle').value||'default'};
    return {a:U[app.i].name,b:U[app.j].name,view,settings,scan,reviews:holds.filter(x=>x.decision!=='Same')};
  }
  function state(s,error=false){value('State',s);by('State').classList.toggle('apError',error);}
  function exporting(ok){ by('Json').disabled=by('Md').disabled=!ok; }
  function busy(b){
    by('Send').disabled=asking || b || (!!info?.ready && !selected());
    by('Quick').querySelectorAll('button').forEach(x=>x.disabled=asking || b || !selected());
  }
  function jump(a,b){
    if(!a || !b || a===b) return;
    const rat=a.split('_')[0];
    if(rat!==C.rat) {location.href='/r/'+encodeURIComponent(rat)+'/#'+a+'~'+b;return;}
    if(names.has(a)&&names.has(b)) selectPair(names.get(a),names.get(b));
  }
  function inspect(a,b,label){
    if(!names.has(a)||!names.has(b)||a===b) return '';
    return '<button class="apLink" data-a="'+esc(a)+'" data-b="'+esc(b)+'">'+esc(label)+'</button>';
  }
  function unitLabel(name) {
    const u=U[names.get(name)];
    return u ? dm(u.date)+' Ch'+u.ch+' U'+u.unit : name;
  }
  by('Body').addEventListener('click',e=>{
    const mu=e.target.closest('[data-mu]');
    if(mu){showMU(mu);return;}
    const anchor=e.target.closest('[data-a]');
    if(anchor) jump(anchor.dataset.a,anchor.dataset.b);
    if(e.target.closest('[data-hist]') && record) {
      const list=record.calls[4].result.joined?.tracks;
      if(list) historyFor(app.i,list); else $('historyBtn').click();
    }
    if(e.target.dataset.ref) {
      const el=by('Ref'+e.target.dataset.ref);
      if(el){el.open=true;el.scrollIntoView({block:'nearest'});}
    }
  });

  const block=(title,content)=>'<div class="apBlock"><h3>'+esc(title)+'</h3>'+content+'</div>';
  const warn=text=>'<div class="apWarn">'+esc(text)+'</div>';
  const small=text=>'<small>'+esc(text)+'</small>';
  const stats=items=>'<div class="apStats">'+items.map(([name,v])=>'<span>'+esc(name)+'<strong>'+esc(v)+'</strong></span>').join('')+'</div>';
  const table=(cols,rows)=>'<table><thead><tr>'+cols.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr></thead><tbody>'+
      rows.map(row=>'<tr>'+row.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
  const measurement=v=>Number.isFinite(v)?fmt(v,3):'—';
  function summary(p,activity){
    if(!p.screen)return '';
    const s=p.screen, w=p.corrected||{};
    let main=stats([['Waveform r',measurement(w.r)],['ACG r',measurement(activity.acg_r)],['PSTH r',measurement(s.psth_r)]]);
    main+='<p>'+small('Corrected · '+(w.shared??'—')+' shared sites · '+(s.source||'no screen PSTH')+' · '+fmt(s.dist,1)+' µm')+'</p>';
    if(w.window_r)main+='<p>'+small('38-site windows · '+w.window_r.map(measurement).join(' / ')+' · original screen below')+'</p>';
    main+='<div class="apRow"><b>LDA '+fmt(s.score)+'</b><span>q+ '+fmt(s.q_plus_one,5)+'</span></div>';
    main+=small(s.reason);
    if(s.gap>0){
      const span=Math.abs(C.sessions[p.units[0].unit.split('_')[1]].day-C.sessions[p.units[1].unit.split('_')[1]].day);
      main+='<p>'+small((s.gap-1)+' intervening sessions · '+span+' calendar days · '+(scan?'all-session fit, gap '+(s.band||'—'):'original 1–3 step fit'))+'</p>';
      if(info.hasScreens && s.gap>1) main+='<button type="button" data-mu>Check intervening MUA</button><div class="apMU"></div>';
    }
    if(s.coincident) main+='<p>'+esc(s.exact)+' shared times · '+esc(s.coincident['1'])+' spike pairs within ±1 ms</p>';
    if(s.coexist.length && !s.same) main+=warn('Original tracks share '+s.coexist.map(stamp).join(', ')+'.');
    if(w.shared!=null && w.shared<10)main+=warn('Fewer than ten shared sites in the pair score. Inspect fixed-site history.');
    return block('Selected pair · Python measurements',main);
  }
  function ranks(a,b,groupA,groupB){
    function display(label,x,y,v){
      if(!v.top?.length) return small(v.reason||'No eligible alternatives in this direction.');
      const rows=v.top.slice(0,3).map((z,k)=>[
        (k+1)+'. '+inspect(x,z.unit,shortName(U[names.get(z.unit)]))+(z.unit===y?' ✓':''),
        measurement(z.wf_r),measurement(z.psth_r),fmt(z.dist_um,1)]);
      return '<h3>'+label+' · selected '+(v.selected_rank??'—')+' of '+v.ranked+'</h3>'+
        table(['Recording','Wave r','PSTH r','µm'],rows)+small(v.nearby+' nearby · '+v.criterion);
    }
    return block('Alternatives in both directions',display('From A',a,b,groupA)+display('From B',b,a,groupB)+
      '<p>'+small('✓ marks the selected comparison. Rankings include original DANT links. Nonadjacent ranks are descriptive.')+'</p>');
  }
  function task(v) {
    if(!v.conditions?.length)return block('Task responses',small(v.note||v.unavailable||'Unavailable'));
    const rows=v.conditions.map(x=>[esc(x.fp_ms),esc(x.n.join('/')),...['press','trigger','release','poke'].map(k=>measurement(x.r[k]))]);
    return block('Matched response correlations',table(['FP ms','Trials','Press','Trigger','Release','Poke'],rows)+
      v.conditions.map(x=>'<p>'+small(x.fp_ms+' ms · median RT '+x.rt_quartiles_ms.map(z=>z[1]).join(' / ')+' ms')+'</p>').join('')+
      small('Port entry · '+[...new Set(v.conditions.flatMap(x=>x.port_source))].join(' / '))+
      '<p>'+small('RT and poke are descriptive. Inspect E2 below for split halves, spike intervals and changes from baseline.')+'</p>');
  }
  function drift(v){
    if(!v.corrected)return block('Waveforms',small('Common-shank waveforms unavailable.'));
    let out=table(['Frame','Sites','Native r','Best r','Lag'],['raw','corrected'].map(k=>[k,v[k].shared,measurement(v[k].unaligned_r),
      measurement(v[k].r),v[k].lag_samples??'—']));
    out+='<p>'+small('Raw peak-to-peak '+v.raw.peak_to_peak_uV.map(x=>fmt(x,1)).join(' / ')+' µV. Lags are in samples.')+'</p>';
    if(v.motion)out+='<p>'+small('Raw Δy '+fmt(v.motion.raw_dy_um,1)+' µm · saved shift difference '+fmt(v.motion.drift_delta_um,1)+' µm')+'</p>'+
       small(v.motion.nearby_tracks_100um+' nearby DANT continuations · median Δy '+fmt(v.motion.nearby_raw_dy_quartiles_um?.[1],1)+' µm');
    return block('Raw and corrected waveforms',out);
  }
  function links(v){
    if(!v.original_tracks)return '';
    const edge=v.representative,g=v.joined;
    let html=g?'<b>'+g.tracks.length+' original tracks · '+g.days+' sessions</b>':'No common proposed chain under these settings.';
    if(edge)html+='<p>'+esc(edge.state)+' · '+inspect(edge.a,edge.b,unitLabel(edge.a)+' / '+unitLabel(edge.b))+
       '<br>'+small('Representative comparison · q+ '+fmt(edge.q_plus_one,5)+' · '+edge.source)+'</p>';
    if(v.conflicts?.length)html+='<h3>Dates to check</h3>'+v.conflicts.map(z=>'<div>'+inspect(...z.conflict,z.conflict.map(unitLabel).join(' / '))+'</div>').join('');
    return block('Track history',html+'<p><button data-hist>View '+(g?'proposed chain':'waveform history')+'</button></p>'+
        small('The q+ threshold applies to pairs. Each join needs review.'));
  }
  function render(data,topic){
    record=data; exporting(true);
    const [a,b]=data.pair, [p,x,u,v,g]=data.calls.map(row=>row.result);
    if(scan&&p.screen){saved.set(keyOf(app.i,app.j),p.screen);markFull();}
    const errors=data.calls.filter(row=>row.result.unavailable).map(row=>row.result.unavailable);
    let top=errors.map(warn).join('');
    for(const [side,y,list] of [['A',b,u],['B',a,v]]){
      const best=list.top?.[0];
      if(best&&best.unit!==y&&list.selected_rank!==1){
        top+=warn('From '+side+', '+unitLabel(best.unit)+' ranks ahead of the selected unit'+
          (best.overlap.length?'. This rival shares a session with '+side+'’s track on '+dm(best.overlap[0])+'.':'.'));
      }
    }
    if(data.fig_2e_rows?.some(Boolean))top+='<p>'+small('Fig. 2E · A and B rows '+data.fig_2e_rows.map(k=>k??'—').join(' / ')+' · local annotation')+'</p>';
    const cards={pair:summary(p,x),task:task(x),alternatives:ranks(a,b,u,v),drift:drift(p),history:links(g)};
    const order=[...new Set([topic==='challenge'?'alternatives':topic,'pair','alternatives','task','drift','history'])];
    const extra=data.calls.slice(5).map(c=>{
      const d=c.result;
      if(d.rows && c.tool==='inspect_waveform_history'){
        const body=table(['Recording','Raw r','Corr. r','Δ µm'],d.rows.map(z=>[
          inspect(d.reference,z.unit,unitLabel(z.unit))||'Reference',measurement(z.raw_r),
          measurement(z.corrected_r),fmt(z.shift_um,1)]));
        return block(c.id+' · Ten fixed sites',small('No lag. Compare against '+unitLabel(d.reference)+'.')+
          (d.rows.length>12?'<details><summary>View '+d.rows.length+' recordings</summary>'+body+'</details>':body));
      }
      if(d.screen){
        const {first,second}=c.arguments;
        return block(c.id+' · Additional comparison',inspect(first,second,unitLabel(first)+' / '+unitLabel(second))+
          stats([['Waveform r',measurement(d.corrected?.r)],['PSTH r',measurement(d.screen.psth_r)],['µm',fmt(d.screen.dist,1)]])+
          '<p>'+small(d.screen.reason)+'</p>');
      }
      return '';
    }).join('');
    put('Evidence',top+(topic==='history'?extra:'')+order.map(k=>cards[k]||'').join('')+
        (topic==='history'?'':extra)+small(data.meaning));
    put('Log','<h3>Activity & evidence · '+data.calls.length+'</h3>'+data.calls.map(row=>
      '<details id="apRef'+esc(row.id)+'"><summary>'+esc(row.id+' · '+row.tool.replaceAll('_',' '))+
      '</summary><pre>'+esc(JSON.stringify(row,null,2))+'</pre></details>').join(''));
    if(data.assessment){
      const z=data.assessment;
      const reply='<div class="apBlock">'+small('GPT-6.3 Astra Max · interpretation')+
        '<div class="verdict">'+esc(z.recommendation)+'</div>'+Object.entries(sections).map(([key,label])=>
          '<h3>'+label+'</h3>'+esc(z[key].text)+' '+z[key].evidence.map(id=>'<button class="apLink" data-ref="'+esc(id)+'">'+esc(id)+'</button>').join(' ')).join('')+
          '<p>'+small('Your decision remains separate.')+'</p></div>';
      const earlier=answers.map(t=>'<details><summary>'+esc(t.question)+'</summary>'+t.answer+'</details>').join('');
      answers.push({question:data.question,answer:reply.replace(/<button[^>]*data-ref[^>]*>[^<]*<\/button>/g,'')});
      prior=[...prior,data.question,z.recommendation+' '+Object.keys(sections).map(k=>z[k].text).join(' ').slice(0,2300)].slice(-4);
      by('Input').value='';
      value('Question',data.question);
      put('Answer',reply+earlier);
    }
    if(data.api_rounds) {
      const usage=data.api_rounds.map(x=>x.usage).filter(Boolean);
      const tokens=k=>usage.reduce((n,x)=>n+(x[k]||0),0);
      if(usage.length)by('Log').insertAdjacentHTML('afterbegin','<p>'+small(tokens('input_tokens')+' input · '+tokens('output_tokens')+' billed output tokens')+'</p>');
    }
    if(data.error || data.save_warning)state([data.error,data.save_warning].filter(Boolean).join(' '),true);
    else if(data.saved)state('Saved locally · assessments/'+data.saved);
    else state('Local analysis · '+data.calls.length+' tool results · no model call');
    by('Body').scrollTop=0;
  }

  const request=(route,obj)=>fetch(route,{method:'POST',headers:{'Content-Type':'application/json','X-Audit':'pair'},body:JSON.stringify(obj)});
  async function local(route,obj){
    const res=await request(route,obj), data=await res.json();
    if(!res.ok)throw Error(data.error||'Could not load data.');
    return data;
  }
  async function showMU(b){
    const el=b.nextElementSibling;
    if(el.textContent){el.hidden=!el.hidden; b.textContent=el.hidden?'Show MUA context':'Hide MUA context';return;}
    b.disabled=true;b.textContent='Reading SpikeNotes…';
    const [a,z]=record.pair;
    try{
      const data=await local('intervening',{a,b:z});
      if(!b.isConnected)return;
      const entries=data.rows.map(x=>[stamp(x.day),x.tracks.join(', ')||'—',
         x.mu==null?'Unavailable':x.mu.map(([ch,u])=>'Ch'+ch+' U'+u).join(', ')||'None']);
      el.innerHTML='<p>'+small('SpikeNotes · MU labels on raw channel(s) '+data.channels.join(', ')+'. Same channel alone cannot identify a neuron. The middle column shows the original tracks present that day.')+'</p>'+
        table(['Date','A/B tracks','MU labels'],entries)+small('Local context only. These rows never enter the score or model request.');
      b.textContent='Hide MUA context';
    }catch(e){b.textContent='Try again';state(e.message,true);}
    finally{b.disabled=false;}
  }
  function resetReport() {
    exporting(false); record=null;
    for(const id of ['Answer','Question','Evidence','Log']) put(id,'');
  }
  async function measure(topic,fill=false){
    const req=selected();
    if(!req||!info||asking)return;
    const seq=++generation;
    currentTopic=topic;
    if(fill)by('Input').value=info.questions[topic];
    by('Quick').querySelectorAll('button').forEach(b=>press(b,topic===b.dataset.topic));
    resetReport();busy(true);
    state('Reading local recordings and comparing both directions…');
    try {
      const result=await local('inspect-local',{...req,topic});
      if(seq!==generation||JSON.stringify(selected())!==active)return;
      render(result,topic);
    }catch(err){if(seq===generation)state(err.message,true);}
    finally{if(seq===generation)busy(false);}
  }
  function sync(){
    if(!info)return;
    const req=selected(), tag=JSON.stringify(req);
    if(active===tag)return;
    ++generation;active=tag;pending=null;prior=[];answers=[];
    if(by('Confirm').open)by('Confirm').close();
    resetReport();by('Input').value='';busy(false);
    if(!req){value('Title','Select A and B');state('Choose two different recordings in All units, or open a review case.');by('Cases').value='';return;}
    const x=U[app.i],y=U[app.j];
    put('Title','<span class="color0">'+esc(dm(x.date)+' · '+shortName(x))+'</span> &nbsp; / &nbsp; <span class="color1">'+esc(dm(y.date)+' · '+shortName(y))+
        '</span><small>'+esc(C.rat+' · DANT '+x.track+' / '+y.track+' · '+(app.variant?'raw':'corrected')+' display · '+surface)+'</small>');
    by('Cases').value=Object.keys(info.examples).find(k=>info.examples[k].join('~')===[req.a,req.b].join('~'))||'';
    if(document.body.classList.contains('apVisible') && !asking)measure('pair');
    else state('Choose a question to measure this pair.');
  }
  by('Quick').onclick=e=>{if(e.target.dataset.topic)measure(e.target.dataset.topic,true);};
  by('Cases').onchange=()=>{if(info.examples[by('Cases').value])jump(...info.examples[by('Cases').value]);};
  by('Send').onclick=()=>{
    if(!info?.ready){by('Connect').showModal();return;}
    const args=selected(), question=by('Input').value.trim()||info.questions[currentTopic];
    if(!args||asking||JSON.stringify(args)!==active)return;
    if(/sk-[a-zA-Z0-9_-]{14,}|\/Users\/|\/Volumes\//.test(question)){state('Remove secrets and local paths from your question.',true);return;}
    pending={...args,question,prior};
    value('Preview',args.a+' / '+args.b+' — '+question);
    by('Confirm').showModal();
  };
  by('Approve').onclick=async()=>{
    by('Confirm').close();
    if(!pending || asking || JSON.stringify(selected())!==active)return;
    const args=pending, seq=++generation;
    pending=null;asking=true;busy(true);
    resetReport();value('Question',args.question);state('Starting investigation…');
    try{
      const res=await request('ask-astra',{...args,consent:true});
      if(!res.ok) throw Error((await res.json()).error);
      const reader=res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer='',steps=[],complete=false;
      while(true){
        const chunk=await reader.read(); if(chunk.done)break;
        buffer+=chunk.value;
        const lines=buffer.split('\n'); buffer=lines.pop();
        for(const line of lines){
          if(!line||seq!==generation)continue;
          const event=JSON.parse(line);
          if(event.step){steps.push(event.step);state(steps.join(' · '));}
          if(event.record){render(event.record,'pair');complete=true;}
        }
      }
      if(seq===generation&&!complete)throw Error('The request ended without a report. Check the server before retrying.');
    }catch(err){if(seq===generation)state(err.message,true);}
    finally{asking=false;busy(false);if(seq!==generation){active='';sync();}}
  };

  // File contents are sent only to the loopback server. The response contains validated identifiers.
  by('Browse').onclick=()=>by('File').click();
  by('File').onchange=async()=>{
    const f=by('File').files[0];if(!f)return;
    by('File').value='';
    if(f.size>24*1024*1024){value('DataStatus','CSV exceeds 24 MB.');return;}
    try{await loadData({csv:await f.text()},f.name);}catch(e){value('DataStatus','File could not be read.');}
  };
  by('LoadPath').onclick=()=>loadData({path:by('Path').value},'Local path');
  by('Path').onkeydown=e=>{if(e.key==='Enter')by('LoadPath').click();};
  async function loadData(params,label){
    by('Choose').hidden=true;value('Filename',label);
    by('Browse').disabled=by('LoadPath').disabled=true;
    value('DataStatus','Checking names against prepared rats…');
    try{
      selection=await local('select-data',params);
      const keys=Object.keys(selection.groups).sort();
      put('Rat',keys.map(k=>option(k,k+' · '+count(selection.groups[k].length)+(selection.pairs?' pair':' unit')+(selection.groups[k].length===1?'':'s'))).join(''));
      if(keys.includes(C.rat))by('Rat').value=C.rat;
      selectRat();by('Choose').hidden=false;
      value('DataStatus',keys.length+(keys.length===1?' compatible rat · ':' compatible rats · ')+count(selection.skipped)+' unknown or unsupported rows · '+count(selection.mismatch)+' ClusterID mismatches');
    }catch(e){value('DataStatus',e.message);}
    finally{by('Browse').disabled=by('LoadPath').disabled=false;}
  }
  function selectRat(){
    const rows=selection.groups[by('Rat').value];
    const opts=rows.map((row,k)=>option(k,row.join(' ↔ '))).join('');
    put('First',opts);by('SecondWrap').hidden=selection.pairs;
    value('FirstLabel',selection.pairs?'Comparison':'Recording A');
    if(!selection.pairs) {put('Second',opts);by('Second').selectedIndex=1;}
  }
  by('Rat').onchange=selectRat;
  by('Open').onclick=()=>{
    const rows=selection.groups[by('Rat').value];
    const [a,b]=selection.pairs?rows[+by('First').value]:[rows[+by('First').value][0],rows[+by('Second').value][0]];
    if(a===b){value('DataStatus','Select two different recordings.');return;}
    by('Data').close();toggle(true);jump(a,b);
  };

  function markdown(z){
    const [a,b]=z.pair, p=z.calls[0].result, s=p.screen;
    const parts=['# DANT pair review',a+' ↔ '+b,z.created,'**'+(z.assessment?z.model+' · '+z.effort:'Local measurements')+'**',
                 z.question || '',z.error||'',z.meaning];
    if(s)parts.push('## Selected pair', 'DANT '+p.units.map(v=>v.track).join(' / ')+' · corrected distance '+fmt(s.dist,2)+' µm',
      'Corrected waveform r '+fmt(p.corrected?.r)+' · ACG r '+fmt(z.calls[1].result.acg_r)+' · screen PSTH r '+fmt(s.psth_r),
      'LDA '+fmt(s.score)+' · q+ '+fmt(s.q_plus_one,5),s.reason);
    if(z.assessment){
      parts.push('## '+z.assessment.recommendation);
      for(const [key,label] of Object.entries(sections)){
        const v=z.assessment[key];parts.push('### '+label,v.text+' ('+v.evidence.join(', ')+')');
      }
    }
    parts.push('## Audit record','~~~json',JSON.stringify(z,null,2),'~~~');
    return parts.join('\n\n')+'\n';
  }
  function download(ext){
    if(!record)return;
    const text=ext==='json'?JSON.stringify(record,null,2):markdown(record);
    const el=document.createElement('a');el.href=URL.createObjectURL(new Blob([text],{type:ext==='json'?'application/json':'text/markdown'}));
    el.download=record.pair.join('__')+'_audit.'+ext;el.click();setTimeout(()=>URL.revokeObjectURL(el.href),5000);
  }
  by('Json').onclick=()=>download('json');by('Md').onclick=()=>download('md');
  async function init(){
    info=await (await fetch('assistant-info')).json();
    if(!scan && !info.hasScreens) headerTitle.textContent='DANT audit';
    put('Cases',option('','Custom selection')+Object.keys(info.examples).map(k=>option(k,k)).join(''));
    put('Quick',Object.entries(labels).map(([id,label])=>'<button data-topic="'+id+'" title="'+esc(info.questions[id])+'">'+label+'</button>').join(''));
    value('ModeText',info.ready?'Astra Max is enabled for this session. Each transfer requires confirmation.':'This server is running in local-only mode.');
    if(info.ready){
      value('Send','Ask Astra Max'); value('Model','Astra Max'); by('Model').classList.add('enabled');
      value('Hint','Quick questions run locally. Ask Astra Max opens a transfer confirmation.');
    }else{
      by('Input').placeholder='Choose a question above to inspect local measurements.';
      by('Input').readOnly=true;
      value('Hint','Local tools are ready. Connect Astra Max for free-text questions and interpretation.');
    }
    by('Path').title=info.default_csv;
    new MutationObserver(sync).observe($('unitHeader'),{childList:true,subtree:true});
    for(const id of ['runFilter','align','waveStyle','psthStyle','file']) $(id).addEventListener('change',()=>setTimeout(sync,10));
    $('decision').addEventListener('click',sync);
    toggle(true);sync();
  }
  init().catch(e=>state('Could not load the assistant. '+e.message,true));
})();

// Use both recording names for identity and the saved CSV order for navigation.
const auditNumbers=(()=>{
  const scan=new URLSearchParams(location.search).get('scan');
  if(!scan)return {sync(){}};
  const lookup=new Map(),list='/?rat='+encodeURIComponent(C.rat)+'&run='+encodeURIComponent(scan)+'&scope=all';
  const scope=new URLSearchParams(location.search).get('scope')||'all';
  const decisionsOnly=scope==='needed';
  const titles={needed:'Decision needed',extra:'Extra pairs',auto:'Auto Same',rest:'Check rest',population:'Population',quick:'Quick scan',figure:'Fig. 2E',indirect:'Other dates',all:'Full screen'};
  const baseList=list.replace('&scope=all','&scope='+encodeURIComponent(scope));
  let pool=[],members={},fullCount=0;
  const seenKey='dant-seen-'+C.rat+'-'+scan,lastKey='dant-pair-number-'+scan;
  const trackCounts=new Map(),seen=new Set();
  let rows=[],queue=[],ordered=[],ready=false,busy=false,tracking=true,previous=null,revisit=false,last=0;
  const num=(i,j)=>i==null||j==null?null:lookup.get(reviewKey(i,j));
  const caption=n=>n>fullCount?'Extra #'+n:'Pair #'+n+' of '+fullCount.toLocaleString('en-US');
  const ids=n=>[names.get(rows[n-1].UnitA),names.get(rows[n-1].UnitB)];
  const tracks=row=>[row.TrackA,row.TrackB].sort().join('|');
  const back=document.querySelector('header h1 + a.apNav');
  function readSeen(){
    try{
      const z=JSON.parse(localStorage.getItem(seenKey)||'[]');
      if(!Array.isArray(z))throw Error();
      z.forEach(v=>seen.add(v));
    }catch{tracking=false;}
  }
  try{
    last=Number(sessionStorage.getItem(lastKey))||0;
    queue=JSON.parse(sessionStorage.getItem('dant-order-'+scan)||'[]');
    const entry=sessionStorage.getItem('dant-return-'+scan);
    const params=entry&&new URL(entry).searchParams;
    if(!Array.isArray(queue)||!params||((params.get('scope')||'all')!==scope&&!(decisionsOnly&&params.get('decision')==='Needed')))queue=[];
  }catch{}
  function remember(n){
    if(n!==previous){
      readSeen();revisit=seen.has(n)||!!review().decision;
      if(!seen.has(n)&&tracking){
        seen.add(n);
        try{localStorage.setItem(seenKey,JSON.stringify([...seen]));}catch{tracking=false;}
      }
      previous=n;
    }
    last=n;
    try{sessionStorage.setItem(lastKey,n);}catch{}
    if(back){
      const link=new URL(back.href);
      if(decisionsOnly&&!queue.includes(n))back.href=baseList+'#pair'+n;
      else if(!queue.includes(n)&&link.hash!=='#pair'+n)back.href=(pool.includes(n)?baseList:list)+'#pair'+n;
      else back.hash='pair'+n;
    }
  }
  const nav=document.createElement('nav');
  nav.id='runNav';nav.setAttribute('aria-label','All-session pair navigation');
  nav.innerHTML='<button id="runPrev" title="Previous pair (← or K)">← Previous</button>'+
    '<a id="auditNumber" title="Locate this pair in the full list"></a>'+
    '<button id="runNext" title="Next pair (→ or J)">Next →</button>'+
    '<button id="runUnseen" title="Skip previously opened, voted or joined pairs">Next unseen</button>'+
    '<span id="runInfo" role="status"></span>';
  $('origin').before(nav);
  if(decisionsOnly){
    $('runUnseen').textContent='Next decision';
    $('runUnseen').title='Find the next outstanding vote, including previously opened pairs';
  }
  for(const id of ['runPrev','runNext','runUnseen'])$(id).disabled=true;
  function sync(summary){
    const n=num(app.i,app.j);
    if(app.v){
      if(n)remember(n);
      else previous=null;
      const active=queue.length>0&&queue.includes(n);
      ordered=active?queue:pool;
      let left;
      if(decisionsOnly&&ready){
        const s=summary||populationAudit.summarize(reviews,C.rat);
        const needed=k=>populationAudit.pairState(s,rows[k-1].UnitA,rows[k-1].UnitB)==='needed';
        // Keep a just-decided pair visible for undo. Never escape to the full
        // run when a vote or threshold change removes it from the queue.
        ordered=ordered.filter(k=>k===n||needed(k));
        left=ordered.filter(needed).length;
      }else if(!decisionsOnly&&n&&!pool.includes(n))ordered=n>fullCount?rows.slice(fullCount).map((_,i)=>i+1+fullCount):rows.slice(0,fullCount).map((_,i)=>i+1);
      const pos=ordered.indexOf(n);
      $('runPrev').disabled=busy||pos<=0;
      $('runNext').disabled=busy||pos<0||pos===ordered.length-1;
      $('runUnseen').disabled=busy||!ready||(decisionsOnly?!ordered.some(k=>k!==n):!tracking);
      $('auditNumber').textContent=n?caption(n):!ready?'Pair list':app.j==null?'Single unit':'Outside pair list';
      $('auditNumber').href=(n>fullCount?list.replace('&scope=all','&scope=extra'):list)+(n?'#pair'+n:'');
      const repeats=n?trackCounts.get(tracks(rows[n-1])):0;
      $('runInfo').textContent=[!tracking?'Visit history unavailable':n&&revisit?'Seen before':'',
        decisionsOnly&&ready?'Decision needed · '+left+' left':
        pos>=0&&scope!=='all'&&pool.includes(n)?titles[scope]+' '+(pos+1)+' of '+ordered.length:
          active?'Filtered · '+(pos+1)+' of '+queue.length:'',
        n&&members[U[app.i].track]?.name===U[app.i].name&&members[U[app.j].track]?.name===U[app.j].name?'Both selected in Step 4':
          n&&scope==='indirect'?'Evidence from other dates':'',
        repeats>1?repeats+' pairs for these tracks':''].filter(Boolean).join(' · ');
      if(!n&&last&&rows[last-1]){
        const resume=document.createElement('button');
        resume.textContent='Return to pair #'+last;resume.onclick=()=>go(last);
        $('runInfo').append(resume);
      }
    }
    const heading=$('wavePair')?.querySelector('strong');
    if(heading){
      const pair=[...$('wavePair').querySelectorAll('[data-jump]')].map(el=>+el.dataset.jump),k=num(...pair);
      heading.textContent=k?caption(k):pair.length===2?'Review pair':'Selected unit';
      heading.classList.toggle('hasIndex',!!k);
    }
    for(const id of ['ahRat','teRat'])if($(id))$(id).textContent=C.rat+(n?' · '+caption(n):'');
  }
  async function go(n){
    if(!n||busy||!rows[n-1])return;
    const [i,j]=ids(n);
    if(i==null||j==null||i===j){$('runInfo').textContent='Pair unavailable in this catalog.';return;}
    busy=true;sync();
    try{
      selected=null;
      await selectPair(i,j);
    }finally{busy=false;sync();}
  }
  function move(step){
    const k=ordered.indexOf(num(app.i,app.j));
    if(k>=0)go(ordered[k+step]);
    else if(last)go(last);
  }
  $('runPrev').onclick=()=>move(-1);
  $('runNext').onclick=()=>move(1);
  $('runUnseen').onclick=()=>{
    if(decisionsOnly){
      const i=ordered.indexOf(num(app.i,app.j));
      const next=ordered[i+1]??ordered[0];
      if(next&&next!==ordered[i])go(next);
      return;
    }
    readSeen();
    const k=ordered.indexOf(num(app.i,app.j));
    const all=ordered.slice(k+1).concat(ordered.slice(0,Math.max(0,k)));
    let saved;
    try{saved=JSON.parse(localStorage.getItem(skey)||'{}');}catch{}
    if(!saved||!tracking){$('runInfo').textContent='Visit history or reviews unavailable.';return;}
    const automated=scope==='auto'?new Set():populationAudit.summarize(saved,C.rat).auto;
    const next=all.find(n=>{
      if(seen.has(n))return false;
      const [i,j]=ids(n);
      return i!=null&&j!=null&&!saved[reviewKey(i,j)]?.decision&&!trackEdits.together(i,j)&&!automated.has(reviewKey(i,j));
    });
    if(next)go(next);
    else $('runInfo').textContent=ordered.length<rows.length?'No unseen pairs in this filter.':'No unseen pairs left in this run.';
  };
  // The shared sidebar uses "solo" when a direct link opens. Keep the run
  // controls independent of its nearby, DANT, pilot and single-unit lists.
  document.addEventListener('keydown',e=>{
    if(e.ctrlKey||e.altKey||e.metaKey||e.shiftKey||e.isComposing||document.querySelector('dialog[open]')||
        e.target.closest?.('input,textarea,select,[contenteditable]'))return;
    const key=e.key.toLowerCase();
    if(!['arrowleft','arrowright','j','k'].includes(key))return;
    e.preventDefault();e.stopImmediatePropagation();
    if(!e.repeat&&ready&&app.v)move(key==='arrowleft'||key==='k'?-1:1);
  },true);
  for(const id of ['prev','next'])$(id).title='Browse the sidebar list only';
  $('help').addEventListener('click',()=>{
    $('explanation').insertAdjacentHTML('afterbegin','<p><b>All-session pairs</b> · ← or K goes back one pair. → or J goes forward one. Next unseen skips opened pairs, saved votes and pairs joined by edits. The number follows the saved run. The sidebar has its own lists.</p>');
  });
  const renderMatch=showMatch;
  showMatch=function(v){
    renderMatch(v);
    const tag=$('match').querySelector('strong');
    if(tag&&tag.textContent.startsWith('Suggestion '))tag.textContent=tag.textContent.replace('Suggestion ','Adjacent pilot rank ');
  };
  const original=drawSelection;
  drawSelection=function(){original();sync();};
  fetch('/saved/'+encodeURIComponent(C.rat)+'/'+encodeURIComponent(scan)+'/pairs?view=population')
    .then(r=>{if(!r.ok)throw Error();return r.json();})
    .then(async data=>{
      await populationAudit.ready;
      rows=Array.isArray(data)?data:data.rows;
      fullCount=rows.length;
      if(populationAudit.extend(rows,data.membership,C.rat,scan)){
        const s=populationAudit.summarize(reviews,C.rat);
        Object.assign(data.membership.picks,populationAudit.lists(rows,data.membership.picks,s));
        data.membership.picks.extra=rows.slice(fullCount).map((v,i)=>fullCount+i+1);
      }
      members=data.membership?.reps||{};
      const sourceScope=decisionsOnly?'population':scope;
      pool=data.membership?.picks?.[sourceScope]||rows.slice(0,fullCount).map((_,i)=>i+1);
      if(scope!=='all'&&!Array.isArray(data.membership?.picks?.[sourceScope]))pool=[];
      rows.forEach((row,k)=>{
        lookup.set([row.UnitA,row.UnitB].sort().join('|'),k+1);
        trackCounts.set(tracks(row),(trackCounts.get(tracks(row))||0)+1);
      });
      queue=queue.filter((n,i)=>Number.isInteger(n)&&n>=1&&n<=rows.length&&(!i||n>queue[i-1]));
      if(back&&new URL(back.href).searchParams.get('scope')!==scope&&scope!=='all')back.href=baseList;
      if(!last&&back&&/^#pair\d+$/.test(back.hash))last=+back.hash.slice(5);
      if(!last&&back&&/^#row\d+$/.test(back.hash)&&!/[?&](gap|search|decision|rule)=/.test(back.search))last=+back.hash.slice(4)+1;
      if(scope!=='all'&&!pool.length){$('runInfo').textContent='This population view is unavailable. Return to Pair list.';return;}
      if(queue.length&&!queue.every(n=>pool.includes(n)))queue=[];
      ready=true;sync();
    }).catch(()=>{$('runInfo').textContent='Pair order unavailable. Return to the saved list.';});
  return {sync};
})();
