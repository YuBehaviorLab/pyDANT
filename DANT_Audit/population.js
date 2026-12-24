// Only exact Step 4 UnitIDs participate. Pair votes are the reversible source of
// truth for the manual layer. Model labels never enter the human review store.
const populationAudit=(()=>{
  let table=null, error='', index=new Map();
  const ready=fetch('/population',{cache:'no-store'}).then(r=>r.json()).then(data=>{
    if(data.error || !data.rows?.length || !data.token)throw Error(data.error||'Check the selection table.');
    table=data;
    index=new Map(data.rows.map(r=>[r.name,r]));
  }).catch(e=>{error=e.message;});
  const key=(a,b)=>[a,b].sort().join('|');
  const member=name=>index.get(name);
  function importChoice(raw,a,b,d){
    if(!raw||d!=='Same')return;
    try{
      const x=JSON.parse(raw);
      if(typeof x?.token==='string' && ['',a,b].includes(x.keep) && x.pair===key(a,b))
        return {token:x.token,keep:x.keep,pair:x.pair};
    }catch{}
  }
  function choice(a,b,keep=''){
    if(table&&member(a)&&member(b)&&a!==b&&['',a,b].includes(keep))
      return {token:table.token,pair:key(a,b),keep};
  }
  function valid(v){
    const c=v?.population;
    return !!(table&&c&&v.decision==='Same'&&c.token===table.token&&c.pair===key(v.a,v.b)&&['',v.a,v.b].includes(c.keep));
  }
  // Rebuild connected components from confirmed Same edges. Changing a vote
  // can split a component. A conflict never silently eliminates a recording.
  const modes={'95':'Bayes > 95%','90':'Bayes > 90%','98':'Bayes > 98%','99':'Bayes > 99%','80':'Bayes > 80%',hard:'Both r > 0.90, < 25 µm',off:'Manual only'};
  const pref=()=> 'dant-auto-'+table?.automatic?.sha256;
  const models=()=>table?.automatic?.rats;
  function mode(){
    if(!models())return 'off';
    try{
      const p=localStorage.getItem(pref());
      return !p?'95':Object.hasOwn(modes,p)?p:'off';
    }catch{return 'off';}
  }
  function control(el,changed){
    if(!models()){el.disabled=true;el.replaceChildren(new Option('Manual only','off'));return;}
    if(!el.options.length){
      for(const id of ['95','90','98','99','80','hard','off'])el.add(new Option(modes[id],id));
      el.title='All seven rats. Recalculate the audited copy from the original selection and your saved votes.';
      el.onchange=()=>{
        try{localStorage.setItem(pref(),el.value);}
        catch{el.value=mode();alert('Unable to save automatic settings.');return;}
        el.blur();changed();
      };
    }
    el.value=mode();
  }
  const pct=p=>p==null?'—':p>=.9995?'>99.9%':p<.0005?'<0.1%':(p*100).toFixed(1)+'%';
  // Manual votes, unresolved groups and prior unconfirmed votes have priority.
  // No automatic member may remove another member after it has been excluded.
  function automatic(s,source,rat){
    const rule=mode(),auto=new Map(),active=new Map(),blocked=new Map(),adj=new Map();
    // Keep threshold evidence separate from actual exclusions. A protected
    // manual group can prevent an otherwise qualifying link from being used.
    Object.assign(s,{auto,active,rule,qualified:new Set(),autoRemoved:0});
    if(rule==='off')return s;
    for(const v of Object.values(source)){
      if(!v||!['Different','Unsure'].includes(v.decision))continue;
      for(const [a,b] of [[v.a,v.b],[v.b,v.a]]){
        if(!blocked.has(a))blocked.set(a,new Set());
        blocked.get(a).add(b);
      }
    }
    for(const [animal,m] of Object.entries(models())){
      if(rat&&rat!==animal)continue;
      for(const e of m.edges){
        if(!(rule==='hard'?e.hard:e.p>Number(rule)/100))continue;
        const {a,b}=e,k=key(a,b);
        if(member(a)?.rat!==animal||member(b)?.rat!==animal||member(a).session===member(b).session)continue;
        s.qualified.add(k);
        if(source[k]?.decision||s.pendingNames.has(a)||s.pendingNames.has(b)||s.states.has(a)||s.states.has(b))continue;
        auto.set(k,e);
        for(const [v,w] of [[a,b],[b,a]]){
          if(!adj.has(v))adj.set(v,[]);
          adj.get(v).push(w);
        }
      }
    }
    const rank=(a,b)=>member(b).total-member(a).total||(a<b?-1:a>b?1:0);
    for(const keep of [...adj.keys()].sort(rank)){
      if(s.states.has(keep))continue;
      const group={names:[keep],explicit:new Set(),links:[],keep,reason:'',automatic:true};
      for(const id of adj.get(keep).sort(rank)){
        if(s.states.has(id)||rank(keep,id)>=0)continue;
        if(group.names.some(n=>blocked.get(id)?.has(n)))continue;
        const link=key(keep,id);
        group.links.push(link);group.names.push(id);
        active.set(link,auto.get(link));
        s.states.set(id,{group,removed:true});
        s.autoRemoved++;s.excluded++;
      }
      if(group.links.length)s.states.set(keep,{group,removed:false});
    }
    for(const [k,e] of auto){
      if(!s.states.get(e.a)?.removed&&!s.states.get(e.b)?.removed)auto.delete(k);
    }
    return s;
  }
  // Keep original run numbers. Additional model hits are appended for the Auto Same view only.
  function extend(rows,membership,rat,run){
    const m=models()?.[rat];
    if(!m||m.run!==run||!membership?.picks)return;
    for(const e of m.edges){
      let v=e.number?rows[e.number-1]:null;
      if(!v){
        v={UnitA:e.a,UnitB:e.b,TrackA:e.trackA,TrackB:e.trackB,SessionSteps:e.gap,Intervening:e.gap-1,
          CalendarDays:e.days,Corrected_um:e.um,Waveform_r:e.wf,ACG_r:e.acg,PSTH_r:e.psth??'',PSTH_source:e.source,
          LDA:'',q_plus:e.q??'',Coexist:e.overlap?'True':'False',Rule:'False',extra:true};
        rows.push(v);
      }
      if(v.UnitA!==e.a||v.UnitB!==e.b)throw Error('Saved run and model disagree.');
      v.bayes=e.p;v.hard=e.hard;
    }
    return true;
  }
  // A visit, bookmark or track edit is independent of the Step 4 decision.
  // This classification never writes a vote or changes the removal ledger.
  function pairState(s,a,b){
    const x=member(a),y=member(b),k=key(a,b);
    if(!x||!y||x.rat!==y.rat||x.session===y.session)return 'outside';
    if(s.voted.has(k))return 'manual';
    if(s.auto.has(k))return 'auto';
    if(s.states.get(a)?.removed||s.states.get(b)?.removed)return 'excluded';
    return s.qualified.has(k)?'protected':'needed';
  }
  function lists(rows,picks,s){
    const auto=[],rest=[],needed=[],protectedPairs=[];
    rows.forEach((v,k)=>{
      if(s.auto.has(key(v.UnitA,v.UnitB)))auto.push(k+1);
    });
    for(const n of picks.population){
      const v=rows[n-1];
      if(s.states.get(v.UnitA)?.removed||s.states.get(v.UnitB)?.removed)continue;
      rest.push(n);
      const state=pairState(s,v.UnitA,v.UnitB);
      if(state==='needed')needed.push(n);
      if(state==='protected')protectedPairs.push(n);
    }
    return {auto,rest,needed,protectedPairs};
  }
  function details(s){
    return {version:table?.automatic?.version,sha256:table?.automatic?.sha256,mode:s.rule,
      criterion:modes[s.rule],removed:s.autoRemoved,labels:[...s.auto].map(([k,e])=>({...e,used:s.active.has(k)}))};
  }


  function summarize(source,rat){
    const voted=new Set();
    const parents=new Map(), pending=new Set(), confirmed=[], vetoes=[], states=new Map(), pendingNames=new Set();
    const root=id=>{
      let p=id;
      while(parents.get(p)!==p)p=parents.get(p);
      return p;
    };
    for(const [id,v] of Object.entries(source)){
      if(!v||id!==key(v.a,v.b)||!member(v.a)||!member(v.b)||v.a===v.b||member(v.a).rat!==member(v.b).rat)continue;
      if(['Same','Different','Unsure'].includes(v.decision))voted.add(id);
      if(v.decision==='Different'||v.decision==='Unsure'){vetoes.push(v);continue;}
      if(v.decision!=='Same')continue;
      if(!valid(v)){pending.add(id);pendingNames.add(v.a);pendingNames.add(v.b);continue;}
      for(const n of [v.a,v.b])if(!parents.has(n))parents.set(n,n);
      parents.set(root(v.a),root(v.b));confirmed.push(v);
    }
    const groups=new Map();
    for(const id of parents.keys()){
      const k=root(id);
      if(!groups.has(k))groups.set(k,{names:[],explicit:new Set(),reason:'',links:[]});
      groups.get(k).names.push(id);
    }
    for(const v of confirmed){
      const g=groups.get(root(v.a));
      if(v.population.keep)g.explicit.add(v.population.keep);
      g.links.push(key(v.a,v.b));
    }
    for(const v of vetoes){
      if(parents.has(v.a)&&parents.has(v.b)&&root(v.a)===root(v.b))
        groups.get(root(v.a)).reason=v.decision+' within group · '+v.a+' / '+v.b;
    }
    let excluded=0,held=0;
    for(const g of groups.values()){
      const ids=g.names.sort((a,b)=>member(b).total-member(a).total||a.localeCompare(b));
      if(!g.reason&&g.explicit.size>1)g.reason='Conflicting keep choices';
      if(!g.reason&&!g.explicit.size&&member(ids[0]).total===member(ids[1]).total)g.reason='Equal trial counts · choose which to keep';
      if(g.reason)held++;
      g.keep=g.reason?'':g.explicit.size?[...g.explicit][0]:ids[0];
      for(const id of ids){
        const removed=!!g.keep&&id!==g.keep;
        if(removed)excluded++;
        states.set(id,{removed,group:g});
      }
    }
    return automatic({states,excluded,held,pending,pendingNames,voted},source,rat);
  }
  function allRats(){
    if(!table)throw Error(error||'Reading selected recordings…');
    const records={};
    for(const rat of new Set(table.rows.map(r=>r.rat))){
      const values=JSON.parse(localStorage.getItem('m2-pair-review-v1-'+rat)||'{}');
      if(!values||typeof values!=='object'||Array.isArray(values))throw Error('Check saved reviews for '+rat);
      for(const [k,v] of Object.entries(values))if(member(v?.a)?.rat===rat)records[k]=v;
    }
    return summarize(records);
  }
  function csvText(keptOnly,s=allRats()){
    const rows=[], header=Object.keys(table.rows[0].original);
    rows.push(keptOnly?header:['UnitID','ClusterID','Rat','Session','Correct750','Correct1500','CorrectTotal','Action',
      'KeptUnitID','Reason','SamePending','GroupMembers','ConfirmedPairs','Step4Row','HeatmapRank','Step7a','Catalog','SelectionHash','AutoMode','AutoProbability','AutoLink']);
    for(const r of table.rows){
      const state=s.states.get(r.name),g=state?.group;
      if(keptOnly){
        if(!state?.removed)rows.push(header.map(k=>r.original[k]));
      }else{
        rows.push([r.name,r.cluster,r.rat,r.session,r.fp750,r.fp1500,r.total,state?.removed?'Exclude':g?.reason?'Hold':'Keep',
          g?.keep||r.name,g?.reason||(g?(g.automatic?'Auto Same · '+modes[s.rule]:g.explicit.size?'Manual choice':'Most correct trials'):''),
          s.pendingNames.has(r.name)?'Yes':'',g?.names.join(' | '),g?.links.join(' ; '),r.row,r.heat,r.tone,
          table.catalogs.includes(r.rat)?'Available':'Not covered',table.token,modes[s.rule],g?.automatic&&state.removed?s.active.get(key(r.name,g.keep))?.p:'',g?.automatic?'Yes':'']);
      }
    }
    const cell=v=>'"'+String(v??'').replaceAll('"','""')+'"';
    const csv=rows.map(row=>row.map(cell).join(',')).join('\r\n')+'\r\n';
    return csv;
  }
  function download(keptOnly){
    const csv=csvText(keptOnly);
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
    a.download=keptOnly?'Units_M2_SRT_audited_kept.csv':'M2_SRT_population_audit.csv';
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),4000);
  }
  return {mode,modes,models,control,pref,pct,extend,lists,pairState,details,ready,member,key,choice,valid,summarize,allRats,csvText,download,importChoice,get data(){return table;},get error(){return error;}};
})();
