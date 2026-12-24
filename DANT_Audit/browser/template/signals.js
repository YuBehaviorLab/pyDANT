"use strict";
// Static script chunks work from file:// in Safari, Chrome, and Firefox.
const C = window.catalog;
if (!C) {
  document.getElementById('message').textContent = 'Missing data/catalog.js. Keep the data folder beside index.html.';
  throw Error('Missing catalog');
}
const U = C.units, settings = C.settings, names = new Map(U.map((u,i)=>[u.name,i]));
settings.psth_window_ms=[C.mid[0]-settings.psth_bin_ms/2,C.mid.at(-1)+settings.psth_bin_ms/2];
const days = Object.keys(C.sessions).sort(), byDate = new Map();
const candidateRanks = new Map(), indexKeys = new Set(), loading = new Map();
window.pairs = Object.create(null);
window.sessions = Object.create(null);
function keyOf(i,j) {return j==null ? String(i) : i<j ? i+'_'+j : j+'_'+i;}
C.candidates.forEach(([i,j],n)=>candidateRanks.set(keyOf(i,j),n+1));
for (const [s,t] of C.pairDays) {
  indexKeys.add(s+'_'+t);
  for (const [first,other] of [[s,t],[t,s]]) {
    if (!byDate.has(first)) byDate.set(first,[]);
    byDate.get(first).push(other);
  }
}
function dayKey(s,t) {return s<t ? s+'_'+t : t+'_'+s;}
function scriptChunk(file) {
  if (!loading.has(file)) {
    const promise = new Promise((resolve,reject)=>{
      const script = document.createElement('script');
      script.src='data/'+file+'.js';
      script.onload=()=>{script.remove();resolve();};
      script.onerror=()=>{loading.delete(file);script.remove();reject(Error('Cannot load '+script.src));};
      document.head.appendChild(script);
    });
    loading.set(file,promise);
  }
  return loading.get(file);
}
function unpack(str,Type) {
  const decoded=atob(str), raw=new Uint8Array(decoded.length);
  for(let i=0;i<raw.length;i++) raw[i]=decoded.charCodeAt(i);
  return new Type(raw.buffer);
}
async function loadDay(date) {
  await scriptChunk('session_'+date);
  const data=window.sessions[date];
  if (typeof data.waves==='string') {
    data.waves=unpack(data.waves,Float32Array);
    data.contacts=unpack(data.contacts,Uint16Array);
    data.rates=unpack(data.rates,Float32Array);
    const n=C.sessions[date].ids.length;
    if (data.waves.length!==n*2*C.nContacts*C.time.length ||
        data.contacts.length!==n*2*C.nContacts ||
        data.rates.length!==n*C.sessions[date].conditions.length*3*C.mid.length)
      throw Error('Incomplete session data for '+date);
  }
}
async function loadPairIndex(s,t) {
  const key=dayKey(s,t);
  if(!indexKeys.has(key)) return [];
  await scriptChunk('pairs_'+key);
  return window.pairs[key];
}
function neighbors(i,day) {
  const data=window.pairs[dayKey(U[i].date,day)] || [];
  return data.filter(r=>r[0]===i || r[1]===i).map(r=>{
    if (r[0]===i) return r;
    const [a,b,score,d,w,p,lag,wr,rawLag,ra,rb]=r;
    return [b,a,score,d,w,p,lag==null?null:-lag,wr,rawLag==null?null:-rawLag,rb,ra];
  });
}
const avg = values => {
  const vals=values.filter(Number.isFinite);
  return vals.length ? vals.reduce((a,b)=>a+b,0)/vals.length : null;
};
const clampR = n=>Math.max(-1,Math.min(1,n));
function pearson(x,y) {
  const n=x.length, mx=x.reduce((a,b)=>a+b,0)/n, my=y.reduce((a,b)=>a+b,0)/n;
  let xx=0,yy=0,xy=0;
  for(let k=0;k<n;k++){
    const a=x[k]-mx,b=y[k]-my;
    xx+=a*a;yy+=b*b;xy+=a*b;
  }
  return xx>1e-20 && yy>1e-20 ? clampR(xy/Math.sqrt(xx*yy)) : null;
}
function unitData(i,variant) {
  const u=U[i], d=window.sessions[u.date], offset=(u.row*2+variant)*C.nContacts;
  const traces=new Map(), power=new Map();
  for (let j=offset;j<offset+C.nContacts;j++) {
    const site=d.contacts[j], wave=d.waves.subarray(j*C.time.length,(j+1)*C.time.length);
    traces.set(site,wave);power.set(site,Math.max(...wave)-Math.min(...wave));
  }
  const conditions=C.sessions[u.date].conditions;
  const activity=conditions.map(({key,n},k)=>{
    const rows=[0,1,2].map(event=>{
      const a=((u.row*conditions.length+k)*3+event)*C.mid.length;
      return d.rates.subarray(a,a+C.mid.length);
    });
    return {key,n,rows,separate:conditions[k].separate};
  });
  return {id:i,u,xy:u.xy[variant],traces,power,activity,peak:[...power.keys()].sort((a,b)=>power.get(b)-power.get(a))[0]};
}
// Only manually selected pairs outside the adjacent-session table need a fresh waveform comparison.
function manualWave(a,b,shared) {
  const fraction=rec=>shared.reduce((s,j)=>s+rec.power.get(j)**2,0) /
    Math.max(1e-10,[...rec.power.values()].reduce((s,v)=>s+v*v,0));
  if(shared.length<settings.min_shared_contacts || [a,b].some(rec=>fraction(rec)<settings.min_shared_energy_fraction))
    return {r:null,lag:null};
  const m=settings.max_lag_samples, width=C.time.length;
  function flatten(rec,lag) {
    const x=[];
    for (const site of shared) x.push(...rec.traces.get(site).subarray(m+lag,width-m+lag));
    return x;
  }
  let r=null,lag=null;
  const x=flatten(a,0);
  for(let k=-m;k<=m;k++) {
    const score=pearson(x,flatten(b,k));
    if(score!=null && (r==null || score>r)){r=score;lag=k;}
  }
  return {r,lag};
}
function compare(i,j,variant) {
  const recs=[unitData(i,variant)];
  if(j!=null) recs.push(unitData(j,variant));
  const [a,b]=recs;
  const record=b ? neighbors(i,b.u.date).find(r=>r[1]===j) : null;
  const sites=[...new Set(recs.flatMap(r=>[...r.traces.keys()]))];
  const amplitude=id=>recs.reduce((sum,r)=>sum+(r.power.get(id)||0),0);
  sites.sort((x,y)=>amplitude(y)-amplitude(x));
  const shared=sites.filter(s=>recs.every(rec=>rec.traces.has(s)));
  let wave={r:null,lag:null};
  if(record) wave={r:record[variant?7:4],lag:record[variant?8:6]};
  else if(b) wave=manualWave(a,b,shared);
  const matched=[];
  for(const cond of a.activity) {
    if(cond.key==null) continue;
    const other=b?.activity.find(c=>JSON.stringify(c.key)===JSON.stringify(cond.key));
    if(b && !other) continue;
    const events=[0,1,2].map(k=>b ? pearson(cond.rows[k],other.rows[k]) : null);
    matched.push({key:cond.key,curves:b?[cond,other]:[cond],events});
  }
  const pool={key:null,curves:recs.map(r=>r.activity.find(c=>c.key==null)),events:[null,null,null]};
  const psthR=record?record[5]:avg(matched.flatMap(m=>m.events));
  const distance=b?Math.hypot(a.xy[0]-b.xy[0],a.xy[1]-b.xy[1]):null;
  return {recs,a,b,record,sites,shared,wave,matched,pool,psthR,distance,variant};
}
