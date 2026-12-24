"use strict";
const $=id=>document.getElementById(id);
const fmt=(x,n=3)=>Number.isFinite(x)?x.toFixed(n):'—';
const signed=(x,n=1)=>(x>0?'+':'')+fmt(x,n);
const count=n=>n.toLocaleString('en-US');
const esc=x=>String(x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const colors=['#126399','#c05218'];
const events=['Press','Trigger','Release'], eventColors=['#546979','#ab710d','#c52742'];
const dot=k=>`<span class="dot d${k}"></span>`;
const option=(value,label)=>`<option value="${esc(value)}">${esc(label)}</option>`;
const shortName=u=>`Ch${u.ch} · U${u.unit}`;
const dm=d=>['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][+d.slice(4,6)-1]+' '+d.slice(6);
function tip(event,html) {
  const el=$('tooltip');el.innerHTML=html;el.hidden=false;
  el.style.left=Math.min(event.clientX+14,innerWidth-el.offsetWidth-9)+'px';
  el.style.top=Math.max(4,Math.min(event.clientY+12,innerHeight-el.offsetHeight-9))+'px';
}
function hideTip(){$('tooltip').hidden=true;}
function nice(v) {
  const base=10**Math.floor(Math.log10(Math.max(v,1e-5)));
  return [1,1.2,1.5,2,2.5,3,4,5,6,8,10].find(n=>n*base>=v)*base;
}
const line=(x1,y1,x2,y2,extra='')=>`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" ${extra}/>`;
const txt=(x,y,t,anchor='middle',extra='')=>`<text x="${x}" y="${y}" text-anchor="${anchor}" ${extra}>${esc(t)}</text>`;
const points=(arr,xf,yf)=>Array.from(arr,(v,i)=>xf(i).toFixed(2)+','+yf(v).toFixed(2)).join(' ');
function chart(grid,title,curves,range,kind,offset,ev) {
  const box=document.createElement('div');box.className='chart';grid.appendChild(box);
  const W=Math.max(97,box.clientWidth), wave=kind==='wave';
  const H=grid.classList.contains('ten') ? Math.round(Math.max(77,Math.min(115,W*.56))) : Math.round(Math.max(99,Math.min(174,W*(wave ? .45 : .47),innerHeight*(wave ? .154 : .165))));
  const top=9,bottom=H-22,left=range[0]<=-1000?38:32,right=W-13;
  const time=wave?C.time:C.mid;
  const x0=wave?time[0]-Math.abs(offset):settings.psth_window_ms[0];
  const x1=wave?time.at(-1)+Math.abs(offset):settings.psth_window_ms[1];
  const X=t=>left+(t-x0)/(x1-x0)*(right-left);
  const Y=y=>bottom-(y-range[0])/(range[1]-range[0])*(bottom-top);
  const ticks=wave?[-1,0,1]:[-300,0,500], yt=[range[0],wave?0:(range[0]+range[1])/2,range[1]];
  let s='';
  for(const y of yt) s+=line(left,Y(y),right,Y(y),'class="tick"')+txt(left-5,Y(y)+3.5,Number(y.toPrecision(4)),'end');
  s+=line(left,bottom,right,bottom,'class="axis"')+line(left,top,left,bottom,'class="axis"');
  for(const x of ticks)s+=line(X(x),bottom,X(x),bottom+3,'class="axis"')+txt(X(x),bottom+15,x);
  s+=line(X(0),top,X(0),bottom,wave?'class="zero"':`stroke="${eventColors[ev]}" stroke-dasharray="3 3" opacity=".75"`);
  if(!wave)s+=`<path d="M${X(0)-4} 1h8l-4 7z" fill="${eventColors[ev]}"/>`;
  curves.forEach((values,k)=>{
    if(!values)return;
    s+=`<polyline class="curve" stroke="${colors[k]}" opacity=".94" points="${points(values,j=>X(time[j]-(k?offset:0)),Y)}"/>`;
  });
  box.innerHTML=`<div class="title">${title}</div><svg role="img" aria-label="${esc(title.replace(/<[^>]+>/g,''))}" viewBox="0 0 ${W} ${H}" height="${H}">${s}<line class="cross" visibility="hidden" y1="${top}" y2="${bottom}"/></svg>`;
  const svg=box.querySelector('svg'), cross=svg.querySelector('.cross');
  svg.onpointermove=e=>{
    const rect=svg.getBoundingClientRect(), px=(e.clientX-rect.left)*W/rect.width;
    const t=x0+Math.min(1,Math.max(0,(px-left)/(right-left)))*(x1-x0);
    cross.setAttribute('x1',X(t));cross.setAttribute('x2',X(t));cross.setAttribute('visibility','visible');
    let html=fmt(t,wave?2:0)+' ms';
    curves.forEach((values,k)=>{
      if(!values)return;
      const idx=Math.round((t+(k?offset:0)-time[0])/(time[1]-time[0]));
      const tag=k?'em':'b';
      if(idx>=0 && idx<values.length)html+=`<br><${tag}>${k?'B':'A'} &nbsp; ${fmt(values[idx],1)} ${wave?'µV':'Hz'}</${tag}>`;
    });
    tip(e,html);
  };
  svg.onpointerleave=()=>{hideTip();cross.setAttribute('visibility','hidden');};
}
function gridIn(container){
  const el=document.createElement('div');el.className='grid';container.appendChild(el);return el;
}
function drawWaves(v) {
  const {a,b,recs,wave,shared,sites}=v, control=$('waveStyle');
  const before=control.value;
  const opts=[];
  opts.push(option('top','Top 10 sites'));
  if(shared.length)opts.push(option('compact',b?'Top 3 shared':'Top 3 sites'));
  const ys=sites.map(i=>C.sites[i][1]);
  if (Math.max(...ys)-Math.min(...ys)<=420)opts.push(option('layout','Probe layout'));
  if(b)opts.push(option('peaks','Peak overlay'));
  opts.push(option('all','All sites ('+sites.length+')'));
  for(const i of sites)opts.push(option(i,`x ${C.sites[i][0]}, y ${C.sites[i][1]} µm`));
  control.innerHTML=opts.join('');
  if([...control.options].some(o=>o.value===before))control.value=before;
  const peaks=control.value==='peaks';
  let show=control.value==='all'?sites.slice().sort((i,j)=>C.sites[j][1]-C.sites[i][1] || C.sites[i][0]-C.sites[j][0]):
    control.value==='top'?[...shared,...sites.filter(i=>!shared.includes(i))].slice(0,10):
    control.value==='compact'?shared.slice(0,3):peaks?[a.peak]:[+control.value];
  const focus=peaks?recs.map(r=>r.peak):show;
  $('alignLabel').hidden=!b || wave.lag==null;
  const align=$('align').checked && wave.lag!=null, offset=align?wave.lag*1000/settings.sample_rate:0;
  $('waveR').textContent=b ? 'r '+fmt(wave.r) : '';
  const el=$('waveCharts');el.innerHTML='';
  const layout=control.value==='layout';
  if(layout)footprint(el,v,offset);
  if(!layout) {
  const grid=gridIn(el);
  if(control.value==='top')grid.classList.add('ten');
  if(show.length===1) grid.style.gridTemplateColumns='minmax(0,1fr)';
  const series=show.map(i=>recs.map(r=>r.traces.get(peaks?r.peak:i)));
  const min=Math.min(0,...series.flat().filter(Boolean).map(arr=>Math.min(...arr)));
  const max=Math.max(0,...series.flat().filter(Boolean).map(arr=>Math.max(...arr)));
  const lim=[-nice(Math.max(1,-min*1.05,max*.32)),nice(Math.max(1,max*1.05,-min*.32))];
  series.forEach((values,index)=>{
    const [x,y]=C.sites[show[index]];
    let title=`x ${x} · y ${y} µm`;
    if(peaks)title=recs.map((r,k)=>`<span class="color${k}">${dot(k)} x ${C.sites[r.peak][0]}, y ${C.sites[r.peak][1]} µm</span>`).join(' &nbsp; ');
    else if(b && values.some(arr=>!arr))title+=' · '+(values[0]?'A':'B');
    chart(grid,title,values,lim,'wave',offset);
  });
  el.insertAdjacentHTML('beforeend','<div class="axisLabel">Time (ms) &nbsp;·&nbsp; Amplitude (µV)</div>');
  }
  const pp=recs.map((r,k)=>`<span class="color${k}">${fmt(r.power.get(r.peak),1)}</span>`).join(' / ');
  let info=`Peak-to-peak ${pp} µV`;
  if (b) info+=` &nbsp;·&nbsp; ${shared.length} shared sites`;
  if(b && control.value==='top' && shared.length<10)info+=` · ${10-shared.length} single-unit sites marked A or B`;
  if (b && wave.lag!=null)info+=align && offset?` &nbsp;·&nbsp; B shifted ${signed(-offset,3)} ms`:' &nbsp;·&nbsp; Native timing';
  if(b && wave.r==null)info+=' &nbsp;·&nbsp; Insufficient shared signal for r';
  if(peaks && a.peak!==b.peak)info+=' &nbsp;·&nbsp; Different peak sites';
  $('waveInfo').innerHTML=info;
  return layout?sites:focus;
}
function condLabel(key) {
  if(!key)return 'All correct cued trials';
  const [task,family,cue,fp,extra,volume]=key;
  let label=cue;
  if(extra!=='none')label+=` · extra ${Number(extra)} ms`;
  if(volume!==-1)label+=` · vol ${volume}`;
  return `<b title="${esc(task)}">FP ${fp} ms</b> <span class="muted">${esc(family)} · ${esc(label)}</span>`;
}
function drawRates(v) {
  const {a,b,matched,pool,psthR}=v, control=$('psthStyle');
  const canPool=pool.curves.every(Boolean), separate=pool.curves.some(c=>c?.separate);
  control.innerHTML=(matched.length ? option('matched',b?'Matched conditions':'By condition'):'')+
    (canPool?option('pool',separate?'Available events':'All cued · pooled'):'');
  if(canPool && control.dataset.user==='pool')control.value='pool';
  control.hidden=control.options.length<2;
  const pooled=control.value==='pool', rows=pooled?[pool]:matched;
  $('psthR').textContent=b && !pooled?'r '+fmt(psthR):'';
  const el=$('psthCharts');el.innerHTML='';
  if(!rows.length){el.innerHTML='<div class="empty">No eligible cued trials.</div>';$('rateInfo').textContent='';return;}
  if(pooled)el.innerHTML=`<div class="warning">${matched.length?'Pooled across conditions.':b?'No shared condition met the trial cutoff.':'No single condition met the trial cutoff.'} For viewing only. No pooled score.</div>`;
  const top=nice(Math.max(1,...rows.flatMap(row=>row.curves.flatMap(c=>c.rows.map(vals=>Math.max(...vals)))))*1.02);
  rows.forEach(({key,curves,events:rs})=>{
    const ns=curves.map((r,k)=>`<span class="color${k}">${dot(k)} ${r.separate?r.separate.join(' / '):r.n}</span>`).join(' &nbsp; ');
    el.insertAdjacentHTML('beforeend',`<div class="condition">${!key&&separate?'Correct trials · available events':condLabel(key)} <span class="trials">${ns} ${separate?'press / trigger / release':'trials'}</span></div>`);
    const grid=gridIn(el);
    events.forEach((event,j)=>{
      const label=event+(b && !pooled?` <span>r ${fmt(rs[j],2)}</span>`:'');
      const data=curves.map(c=>c.separate?.[j]===0?null:c.rows[j]);
      chart(grid,label+(data.every(x=>!x)?' · no data':''),data,[0,top],'rate',0,j);
    });
  });
  el.insertAdjacentHTML('beforeend','<div class="axisLabel">Time from event (ms) &nbsp;·&nbsp; Firing rate (Hz)</div>');
  $('rateInfo').textContent=`${separate?'Correct trials · missing events omitted':'Correct cued trials'} · ${settings.psth_bin_ms} ms bins · Gaussian σ ${settings.psth_sigma_ms} ms${pooled?'':' · ≥'+settings.min_condition_trials+' trials per condition'}`;
}

function marker(k,x,y,r,attrs='') {
  return k?`<path d="M${x} ${y-r}l${r} ${r}l-${r} ${r}l-${r} -${r}Z" ${attrs}/>`:
    `<circle cx="${x}" cy="${y}" r="${r}" ${attrs}/>`;
}
function drawMap(v,focus) {
  const {a,b,recs,variant,distance,sites}=v;
  $('distance').textContent=b?fmt(distance,1)+' µm':'Shank '+a.u.shank;
  const map=$('map'), W=Math.max(map.clientWidth,203), H=Math.round(Math.min(430,Math.max(268,innerHeight*.378)));
  const left=85,right=W-10,top=40,bottom=H-39;
  const yy=recs.map(r=>r.xy[1]), xx=recs.map(r=>r.xy[0]);
  const siteX=C.sites.map(p=>p[0]),siteY=C.sites.map(p=>p[1]);
  const yLo=Math.min(...yy,...sites.map(i=>siteY[i])),yHi=Math.max(...yy,...sites.map(i=>siteY[i]));
  const jump=yHi-yLo>1400?500:yHi-yLo>800?250:yHi-yLo>350?100:50;
  const lower=Math.floor((yLo-18)/jump)*jump, upper=Math.ceil((yHi+18)/jump)*jump;
  const shanks=new Set(recs.map(r=>r.u.shank));
  const selected=siteX.filter((_,i)=>shanks.has(C.shanks[i]));
  const xlo=Math.floor((Math.min(...xx,...selected)-11)/20)*20,xhi=Math.ceil((Math.max(...xx,...selected)+11)/20)*20;
  const start=Math.min(...siteY,...yy,lower,0), end=Math.max(...siteY,...yy,upper);
  const X=x=>left+(right-left)*(x-xlo)/(xhi-xlo),Y=y=>bottom-(bottom-top)*(y-lower)/(upper-lower);
  const full=y=>bottom-(bottom-top)*(y-start)/(end-start);
  let svg=txt(20,14,'Sh '+[...shanks].join('/'))+txt((left+right)/2,14,'Probe Y (µm)');
  svg+=`<rect x="12" y="${full(Math.max(...siteY))}" width="17" height="${full(Math.min(...siteY))-full(Math.max(...siteY))}" rx="3" fill="#e2e9ed" stroke="#b8c7d0"/>`;
  C.sites.forEach(([x,y],i)=>{if(!shanks.has(C.shanks[i]))return;svg+=`<circle cx="${13+15*(x-xlo)/(xhi-xlo)}" cy="${full(y)}" r=".57" fill="#748d9c"/>`;});
  svg+=`<path d="M36 ${full(upper)} L${left} ${top} V${bottom} L36 ${full(lower)}Z" fill="#f4f8fa"/>`;
  svg+=`<rect x="6" y="${full(upper)}" width="29" height="${Math.max(2,full(lower)-full(upper))}" fill="#9ed4ca" fill-opacity=".33" stroke="#29766f"/>`;
  recs.forEach(({xy:[x,y]},k)=>{svg+=line(k?20:2,full(y),k?38:20,full(y),`stroke="${colors[k]}" stroke-width="2.4"`);});
  svg+=`<rect x="${X(xlo)}" y="${top}" width="${right-left}" height="${bottom-top}" fill="#f7fafb" stroke="#dce5e9"/>`;
  for(let y=lower;y<=upper;y+=jump) {
    svg+=line(left,Y(y),right,Y(y),'stroke="#dfe8ed"')+txt(left-6,Y(y)+3.5,y,'end');
  }
  for(const x of [xlo,(xlo+xhi)/2,xhi]) svg+=txt(X(x),bottom+15,x);
  svg+=txt((left+right)/2,H-3,'Probe X (µm)');
  const size=Math.min(9,Math.max(2.3,12*(bottom-top)/(upper-lower)));
  C.sites.forEach(([x,y],site)=>{
    if(!shanks.has(C.shanks[site]) || y<lower || y>upper)return;
    const active=sites.includes(site), common=v.shared.includes(site), chosen=focus.includes(site);
    const fill=chosen?'#bce8df':common?'#6a8797':active?colors[a.traces.has(site)?0:1]:'#dfe7ec';
    const stroke=chosen?'#086d69':active?'white':'#c6d3db';
    const attr=active?`class="site" data-site="${site}"`:'';
    svg+=`<rect ${attr} x="${X(x)-size/2}" y="${Y(y)-size/2}" width="${size}" height="${size}" rx="1" fill="${fill}" stroke="${stroke}" stroke-width="${chosen?1.5:.75}"/>`;
  });
  // Show neighbors from the comparison session, with a precise symbol for each selected unit.
  const otherDay=b?.u.date||a.u.date;
  for(const i of C.sessions[otherDay].ids) {
    const [x,y]=U[i].xy[variant];
    if(!shanks.has(U[i].shank) || recs.some(r=>r.id===i) || x<xlo || x>xhi || y<lower || y>upper)continue;
    svg+=marker(0,X(x),Y(y),3,`class="neighbor" data-other="${i}" fill="#8d9faa" stroke="white" stroke-width=".75" opacity=".68"`);
  }
  recs.forEach((r,k)=>{
    const x=X(r.xy[0]),y=Y(r.xy[1]);
    const overlap=b && Math.abs(Y(a.xy[1])-Y(b.xy[1]))<22;
    const dir=x>(left+right)/2?-1:1;
    const side=overlap ? (k===Number(a.xy[1]>=b.xy[1])?1:-1) : (k?-1:1);
    const labelX=x+dir*22, labelY=y+side*(overlap?17:11);
    svg+=line(x,y,labelX-dir*4,labelY,`stroke="${colors[k]}" stroke-width="1.25" pointer-events="none"`);
    svg+=txt(labelX,labelY+4,k?'B':'A','middle',`style="fill:${colors[k]};font-weight:700;font-size:13px;paint-order:stroke;stroke:white;stroke-width:3" pointer-events="none"`);
    const tight=b && Math.hypot(X(a.xy[0])-X(b.xy[0]),Y(a.xy[1])-Y(b.xy[1]))<7;
    svg+=marker(k,x,y,tight?(k?4.5:7.5):(k?7:6),`fill="${colors[k]}" stroke="white" stroke-width="1.5" pointer-events="none"`);
  });
  map.innerHTML=`<svg role="img" aria-label="Full shank and local contact coordinates in micrometers" viewBox="0 0 ${W} ${H}">${svg}</svg>`;
  map.querySelectorAll('[data-site]').forEach(el=>{
    const i=+el.dataset.site,[x,y]=C.sites[i];
    el.onpointermove=e=>tip(e,`x ${x}, y ${y} µm<br>${recs.map((r,k)=>r.power.has(i)?(k?'B':'A')+' '+fmt(r.power.get(i),1)+' µV':'').filter(Boolean).join(' · ')}<br>Click to view waveform`);
    el.onpointerleave=hideTip;
    el.onclick=()=>{hideTip();$('waveStyle').value=String(i);redraw();};
  });
  map.querySelectorAll('[data-other]').forEach(el=>{
    const i=+el.dataset.other;
    el.onpointermove=e=>tip(e,esc(U[i].name)+'<br>Click to compare with A');
    el.onpointerleave=hideTip;el.onclick=()=>selectPair(a.id,i);
  });
  $('positions').innerHTML='<table><tr><th>µm</th><th>X</th><th>Y</th><th title="Raw Y minus corrected Y">Drift</th></tr>'+
    recs.map((r,k)=>`<tr><td>${dot(k)} ${k?'B':'A'}</td><td>${fmt(r.xy[0],1)}</td><td>${fmt(r.xy[1],1)}</td><td>${signed(r.u.drift)}</td></tr>`).join('')+'</table>';
  $('siteKey').innerHTML=`<div class="row"><span class="square focus"></span> Plotted <span class="square"></span> ${b?'Shared':'Recorded'} sites</div>Click a site for traces or a gray dot for another ${dm(otherDay)} unit.`;
}
function drawAlternatives(v) {
  const {a,b}=v, el=$('alternatives');
  const opposite=byDate.get(a.u.date)||[];
  const day=b && opposite.includes(b.u.date)?b.u.date:opposite.at(-1);
  if(!day){el.innerHTML='';return;}
  const rows=neighbors(a.id,day).sort(compareRows('score'));
  const linked=rows.find(([,j])=>U[j].track===a.u.track);
  if(linked)rows.unshift(...rows.splice(rows.indexOf(linked),1));
  el.innerHTML=`<div class="row"><h3>Compare A · ${dm(day)}</h3><button class="plain" id="seeAll">All ${rows.length} →</button></div>`+
    rows.slice(0,3).map(([,j,score,d])=>`<button class="alt" data-other="${j}" aria-current="${j===b?.id}" title="${esc(U[j].name)} · corrected score and distance"><strong>${shortName(U[j])}</strong><span>${fmt(d,1)} µm &nbsp; ${fmt(score)}</span>${relationTag(a.id,j)}</button>`).join('')+
    '<div class="caption">Corrected distance and pilot score</div>';
  el.querySelectorAll('[data-other]').forEach(button=>button.onclick=()=>selectPair(a.id,+button.dataset.other));
  $('seeAll').onclick=()=>changeView('nearby',day);
}


// Overlay traces at the physical site coordinates. Horizontal separation is for legibility.
function footprint(el,v,offset) {
  const W=el.clientWidth;
  const xs=[...new Set(v.sites.map(i=>C.sites[i][0]))].sort((a,b)=>a-b);
  const ys=[...new Set(v.sites.map(i=>C.sites[i][1]))].sort((a,b)=>b-a);
  const gap=Math.min(...Array.from(new Set(C.sites.map(p=>p[1]))).sort((a,b)=>a-b).map((p,i,all)=>i?p-all[i-1]:Infinity));
  const length=ys[0]-ys.at(-1);
  const ystep=Math.max(24,Math.min(41,430/(length/gap+1)));
  const H=62+ystep*(1+length/gap), left=51, step=(W-left-8)/xs.length;
  const X=x=>left+step*(.5+xs.indexOf(x));
  const Y=y=>31+ystep*(.3+(ys[0]-y)/gap);
  const peak=Math.max(1,...v.recs.flatMap(r=>[...r.traces.values()].map(a=>Math.max(...a.map(Math.abs)))));
  const volts=.74*ystep/peak, duration=C.time.at(-1)-C.time[0]+2*Math.abs(offset), unit=.93*step/duration;
  const height=nice(.38*ystep/volts);
  let svg=xs.map(x=>txt(X(x),13,'x '+x+' µm')).join('');
  for(const y of ys)svg+=txt(left-8,Y(y)+4,y,'end')+line(left,Y(y),W-5,Y(y),'stroke="#eef2f5"');
  for(const i of v.sites){
    const [x,y]=C.sites[i],cx=X(x),cy=Y(y);
    svg+=`<g data-contact="${i}" style="cursor:pointer"><rect x="${cx-.5*step}" y="${cy-.5*ystep}" width="${step}" height="${ystep}" fill="transparent"/>`;
    v.recs.forEach((r,k)=>{
      const values=r.traces.get(i);
      if(values)svg+=`<polyline points="${points(values,j=>cx+(C.time[j]-(k?offset:0))*unit,m=>cy-m*volts)}" fill="none" stroke="${colors[k]}" stroke-width="1.6" opacity=".9" stroke-linejoin="round"/>`;
    });
    svg+='</g>';
  }
  svg+=line(left,H-11,left+unit,H-11,'stroke="#354c59" stroke-width="1.5"')+line(left,H-11,left,H-11-height*volts,'stroke="#354c59" stroke-width="1.5"');
  svg+=txt(left+unit+5,H-8,'1 ms','start')+txt(left-5,H-10,height+' µV','end');
  svg+=txt(W-7,H-8,'Probe Y (µm) at left','end');
  el.innerHTML=`<svg width="100%" height="${H}" role="img" aria-label="Waveforms on the physical contact grid">${svg}</svg>`;
  el.querySelectorAll('[data-contact]').forEach(g=>{
    const i=+g.dataset.contact;
    g.onpointermove=e=>tip(e,`x ${C.sites[i][0]}, y ${C.sites[i][1]} µm<br>Click to enlarge this contact`);
    g.onpointerleave=hideTip;
    g.onclick=()=>{$('waveStyle').value=String(i);redraw();};
  });
}
