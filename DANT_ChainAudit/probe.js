'use strict';

// Shared by the full chain and focused session views.
const $=s=>document.getElementById(s);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=n=>Number(n).toLocaleString('en-US');
const num=(x,p=2)=>x==null?'—':Number(x).toFixed(p);
const percent=x=>x==null?'—':x>.999?'>99.9%':x<.001?'<0.1%':num(100*x,1)+'%';
const tag=(x,kind='')=>'<span class="tag '+kind+'">'+esc(x)+'</span>';
const date=x=>esc(String(x).replace(/^(\d{4})(\d{2})(\d{2})(.*)$/,'$1-$2-$3 $4').trim());
const colors=['#156ba5','#c65218'];
const qty=(n,w)=>fmt(n)+' '+w+(n===1?'':'s');
const byId=id=>chain.members.find(x=>x.id===id);
const label=u=>u.ch?'Ch'+esc(u.ch)+(u.seq?' · U'+esc(u.seq):''):esc(u.name);

function plot(lines,small=false){
  lines=lines.filter(l=>l&&l.v.length);
  if(!lines.length)return '<div class="fine">No curve available</div>';
  const W=small?210:310,H=small?119:139,L=38,R=W-10,B=H-24,T=10;
  const x0=Math.min(...lines.map(l=>l.t[0])),x1=Math.max(...lines.map(l=>l.t.at(-1)));
  const values=lines.flatMap(l=>l.v),hi=Math.max(.01,...values),lo=Math.min(0,...values);
  const x=t=>L+(R-L)*(t-x0)/Math.max(.01,x1-x0),y=v=>B-(B-T)*(v-lo)/(hi-lo);
  let s='<svg class="plot" viewBox="0 0 '+W+' '+H+'">';
  for(const v of [hi,...(lo<0?[0]:[]),lo]){
    const txt=Math.abs(v)>=10?Math.round(v):+v.toFixed(2);
    s+='<path d="M'+L+' '+y(v)+'H'+R+'" stroke="#dbe5ea"/><text x="'+(L-6)+'" y="'+(y(v)+4)+'" text-anchor="end">'+txt+'</text>';
  }
  if(x0<0&&x1>0)s+='<path d="M'+x(0)+' '+T+'V'+B+'" stroke="#99adb7" stroke-dasharray="3 3"/>';
  for(const v of [x0,...(x0<0&&x1>0?[0]:[]),x1])s+='<text x="'+x(v)+'" y="'+(B+16)+'" text-anchor="middle">'+(+v.toFixed(2))+'</text>';
  for(const l of lines)s+='<polyline points="'+l.v.map((v,i)=>x(l.t[i]).toFixed(2)+','+y(v).toFixed(2)).join(' ')+'" stroke="'+l.c+'" fill="none" stroke-width="1.9" stroke-linejoin="round"/>';
  return s+'</svg>';
}
function panel(title,note,curves,small=false){
  return '<div><div class="line wrap"><h3>'+title+'</h3><span class="fine">'+note+'</span></div>'+plot(curves,small)+'</div>';
}


// The two views share the same units, limits, session colors and selection.
const probeView = (() => {
  let bySession=false, separated=false, rawFrame=false, align=true;
  const ext=a=>[Math.min(...a),Math.max(...a)];
  const unique=a=>[...new Set(a)].sort((a,b)=>a-b);
  const clamp=(x,lo,hi)=>Math.max(lo,Math.min(hi,x));
  const signed=x=>(x>0?'+':'')+x;
  const xy=p=>p.map(x=>num(x,1)).join(', ');
  const depth=u=>u.depth!=null&&String(u.depth).trim()!==''&&Number.isFinite(+u.depth)?+u.depth:null;
  const text=(x,y,label,anchor='middle',cls='')=>'<text class="'+cls+'" x="'+x+'" y="'+y+'" text-anchor="'+anchor+'">'+label+'</text>';
  const path=(d,stroke='#dce6eb',w=1)=>'<path d="'+d+'" fill="none" stroke="'+stroke+'" stroke-width="'+w+'"/>';
  const toggle=(key,first,second,state)=>
    '<div class="probeToggle">'+[first,second].map((name,i)=>'<button class="tiny" data-'+key+'="'+i+
      '" aria-pressed="'+(i===+state)+'">'+name+'</button>').join('')+'</div>';
  function ticks(lo,hi,count){
    const rough=(hi-lo)/count, power=10**Math.floor(Math.log10(rough));
    const step=power*([1,2,2.5,5,10].find(n=>n*power>=rough)||10);
    const out=[];
    for(let n=Math.ceil(lo/step);n<=Math.floor(hi/step);n++)out.push(+(n*step).toFixed(3));
    return out;
  }

  function sessionPalette(units){
    const [first,last]=ext(units.map(u=>u.date));
    return u=>'hsl('+(267-100*(u.date-first)/Math.max(1,last-first))+' 58% '+(43-9*(u.date-first)/Math.max(1,last-first))+'%)';
  }
  function positions(el,a,b,openMember){
    const rows=chain.members, meta=chain.probe, candidate=b&&!byId(b.id);
    const all=candidate?[...rows,b]:rows, paired=all.filter(u=>u.position);
    const n=rows.filter(u=>u.position).length;
    const haveXY=n>0, valid=haveXY?paired:all.filter(u=>depth(u)!=null);
    const note=meta.note?'<p class="fine warn">'+esc(meta.note)+'</p>':'';
    const fallback='<p class="fine">Paired positions unavailable. Supply raw and corrected XY in Units.csv or positions.csv to compare drift.</p>';
    if(!valid.length){
      el.innerHTML='<h3>Position across sessions</h3>'+note+fallback;
      return;
    }
    const timeView=bySession||!haveXY;
    const [first,last]=ext(all.map(u=>u.date));
    const dateColor=sessionPalette(all);
    const days=Array.from({length:last-first+1},(_,i)=>i+first);
    const dayMap=new Map(days.map(d=>[d,all.filter(u=>u.date===d)]));
    const shanks=unique(valid.map(u=>u.shank).filter(x=>x!=null));
    const grid=meta.grid.filter(p=>shanks.includes(p[2]));
    const coords=paired.flatMap(u=>[u.position.raw,u.position.corrected]);
    const columns=unique(grid.map(p=>p[0]));
    const [left,right]=ext([...coords.map(p=>p[0]),...columns]);
    const [bottom,top]=ext(haveXY?coords.map(p=>p[1]):valid.map(depth));
    const W=haveXY?330:580,H=haveXY?268:215,L=53,R=W-16,T=18,D=H-44;
    const midX=(left+right)/2,midY=(bottom+top)/2;
    // Equal µm per pixel on both spatial axes. Include nearby contacts even on short chains.
    const scale=Math.max(Math.max(42,(top-bottom)*1.26)/(D-T),timeView?0:Math.max(70,(right-left)*1.35)/(R-L));
    const x=p=>(R+L)/2+(p-midX)/scale;
    const y=p=>(T+D)/2+(p-midY)/scale*(haveXY?-1:1);
    const dayX=d=>first===last?(L+R)/2:L+13+(R-L-26)*(d-first)/(last-first);
    const dateName=d=>date(overview.sessions[d]);
    const pointLabel=u=>u.id===b?.id?'B':u.id===a?.id?'A':'';
    const labelDate=u=>[pointLabel(u),when(u),label(u),shanks.length>1?'Shank '+esc(u.shank):''].filter(Boolean).join(' · ');
    function readout(u){
      const label=labelDate(u);
      if(!haveXY)return '<b>'+label+'</b> · Depth '+num(depth(u),1)+' µm';
      if(!u.position)return '<b>'+label+'</b> · Position unavailable';
      const {raw,corrected}=u.position;
      return '<b>'+label+'</b><span>XY (µm) &nbsp;('+xy(raw)+') &nbsp;→&nbsp; ('+xy(corrected)+')</span>'+
        '<span>ΔY '+signed(+(corrected[1]-raw[1]).toFixed(1))+' µm</span>';
    }
    function map(frame,title){
      const xt=ticks(midX-scale*(R-L)/2,midX+scale*(R-L)/2,5);
      const yt=ticks(midY-scale*(D-T)/2,midY+scale*(D-T)/2,5);
      let svg='<svg class="positionMap" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="'+title+'">'+
        '<rect x="'+L+'" y="'+T+'" width="'+(R-L)+'" height="'+(D-T)+'" fill="#f8fbfc" stroke="#e0e9ed"/>';
      for(const tick of yt)svg+=path('M'+L+' '+y(tick)+'H'+R)+text(L-6,y(tick)+3.5,tick,'end');
      svg+=text(L-6,10,haveXY?'Y (µm)':'µm','end');
      if(timeView){
        const at=days.length<=3?days:[first,Math.floor((first+last)/2),last];
        for(const d of at)svg+=path('M'+dayX(d)+' '+D+'v4','#98aeb8')+
          text(dayX(d),D+17,dateName(d).replace(/^\d{4}-/,''),d===first&&first!==last?'start':d===last&&first!==last?'end':'middle');
        svg+=text((R+L)/2,D+35,'Recording session');
      }else{
        for(const tick of xt)svg+=path('M'+x(tick)+' '+T+'V'+D)+text(x(tick),D+17,tick);
        svg+=text((R+L)/2,D+35,'Probe X (µm)');
        for(const [cx,cy] of grid){
          const px=x(cx),py=y(cy);
          if(px<L||px>R||py<T||py>D)continue;
          svg+='<rect class="contact" x="'+(px-3)+'" y="'+(py-3)+'" width="6" height="6" rx="1" fill="#d4dfe4" stroke="#aebfc7"/>';
        }
      }
      const point=u=>[timeView?dayX(u.date):x(u.position[frame][0]),y(haveXY?u.position[frame][1]:depth(u))];
      if(timeView){
        for(let i=1;i<rows.length;i++){
          const prev=rows[i-1],cur=rows[i];
          if(cur.date!==prev.date+1||[prev,cur].some(u=>!valid.includes(u)||dayMap.get(u.date).length!==1)||cur.shank!==prev.shank)continue;
          svg+=path('M'+point(prev).join(' ')+'L'+point(cur).join(' '),'#a8bdc9',1.4);
        }
      }
      // Preserve exact positions, including when A and B are coincident.
      const marks=[...valid].sort((u,v)=>Number(!!pointLabel(u))-Number(!!pointLabel(v)));
      for(const u of marks){
        const [px,py]=point(u),letter=pointLabel(u),isB=letter==='B',selected=!!letter;
        const c=colors[+isB],outside=isB&&candidate;
        svg+='<g class="mapDot" data-point="'+u.id+'" transform="translate('+px+' '+py+')"><title>'+labelDate(u)+'</title>'+
          '<circle r="6" fill="transparent"/>';
        if(selected)svg+=isB?'<path d="M0 -8.8L8.8 0 0 8.8 -8.8 0Z" fill="white" stroke="'+c+'" stroke-width="2"/>':
          '<circle r="7.2" fill="white" stroke="'+c+'" stroke-width="2"/>';
        if(!outside)svg+='<circle r="4.3" fill="'+dateColor(u)+'" stroke="white" stroke-width="1"/>';
        if(selected){
          const dx=px<L+23?20:px>R-23?-20:isB?20:-20,dy=py<T+20?16:py>D-20?-16:isB?-16:16;
          svg+=path('M'+(.36*dx)+' '+(.36*dy)+'L'+(.76*dx)+' '+(.76*dy),c,1.4)+
            text(dx,dy+4,letter,'middle','mapLetter '+(isB?'second':'first'));
        }
        svg+='</g>';
      }
      return '<div class="mapPanel"><h4>'+title+'</h4>'+svg+'<circle class="halo" r="10.5" visibility="hidden"/></svg></div>';
    }
    const band=days.map(d=>{
      const members=dayMap.get(d);
      if(!members.length)return '<span class="noDay" title="'+dateName(d)+' · No chain member"></span>';
      return '<span>'+members.map(u=>'<button data-point="'+u.id+'" aria-label="'+labelDate(u)+'" title="'+labelDate(u)+'" class="'+
        (pointLabel(u)||'')+'" style="--dot:'+(valid.includes(u)?dateColor(u):'#b8bfc2')+'"></button>').join('')+'</span>';
    }).join('');
    const keys=[timeView?'Session order':grid.length?'□ Probe sites':'',days.some(d=>!dayMap.get(d).length)?'Gray gaps':''].filter(Boolean).join(' · ');
    const summary=haveXY?[n+' of '+rows.length+' located',shanks.length?'Shank '+shanks.join(', '):'',meta.source].filter(Boolean).join(' · '):
      'Catalog depth only · '+qty(rows.length,'recording');
    el.innerHTML='<div class="line wrap"><div><h3>Position across sessions</h3><div class="fine">'+esc(summary)+'</div></div>'+
      (haveXY?toggle('layout','Probe XY','By session',bySession):'')+'</div>'+note+
      (haveXY?'':fallback)+'<div class="mapPair">'+(haveXY?map('raw','Before drift correction')+map('corrected','After drift correction'):map(null,'Depth by session (µm)'))+'</div>'+
      (days.length>1?'<div class="dateBand">'+band+'</div><div class="line fine"><span>'+dateName(first)+'</span>'+
      '<span class="bandKey">'+keys+'</span><span>'+dateName(last)+'</span></div>':'')+
      '<div class="positionReadout"></div><div class="fine mapHint">'+(all.length>1?'Hover to compare dates. Select a dot or date bar to inspect a member.':'')+
      (candidate?' <b class="orange">B is a candidate outside the chain.</b>':'')+'</div>';
    const info=el.querySelector('.positionReadout');
    const nodes=el.querySelectorAll('[data-point]');
    const show=u=>{
      info.innerHTML=readout(u);
      for(const node of nodes)node.classList.toggle('spot',+node.dataset.point===u.id);
      for(const svg of el.querySelectorAll('.positionMap')){
        const dot=svg.querySelector('.spot'), halo=svg.querySelector('.halo');
        halo.setAttribute('visibility',dot?'visible':'hidden');
        if(dot)halo.setAttribute('transform',dot.getAttribute('transform'));
      }
    };
    const primary=b||a||valid.at(-1);
    show(primary);
    for(const button of el.querySelectorAll('[data-layout]')){
      button.onclick=()=>{bySession=!!+button.dataset.layout;positions(el,a,b,openMember)};
    }
    for(const node of nodes){
      const u=all.find(v=>v.id===+node.dataset.point);
      node.onpointerenter=node.onfocus=()=>show(u);
      node.onpointerleave=node.onblur=()=>show(primary);
      node.onclick=()=>{if(byId(u.id)&&u.id!==b?.id)openMember(u)};
    }
  }


  // A waveform is centered on its contact. Only time is shifted, never the XY position.
  function waveLine(v,c,shift){
    const shifted=v.map((y,i)=>[i+shift,y]).filter(([x])=>x>=0&&x<v.length);
    return {t:shifted.map(r=>r[0]),v:shifted.map(r=>r[1]),c};
  }
  const contactKey=(x,y)=>x+','+y;
  function contacts(sites){
    const result=new Map();
    sites.forEach((rows,k)=>rows.forEach(([x,y,v])=>{
      const key=contactKey(x,y);
      if(!result.has(key))result.set(key,{x,y,lines:Array(sites.length).fill(null)});
      result.get(key).lines[k]=v;
    }));
    return [...result.values()];
  }
  function footprint(data,domain,amplitude,lag,interactive,palette=colors){
    const xs=unique(domain.map(r=>r.x)),ys=unique(domain.map(r=>r.y));
    const pitch=values=>Math.min(...values.slice(1).map((v,i)=>v-values[i]).filter(v=>v>0));
    const dx=pitch(xs),dy=pitch(ys);
    const fullWidth=Math.min(...ys.map(v=>pitch(unique(domain.filter(r=>r.y===v).map(r=>r.x)))));
    const step=Number.isFinite(dy)?dy:Number.isFinite(dx)?dx:1;
    // Keep the physical aspect ratio, including laterally staggered rows.
    const width=Number.isFinite(fullWidth)?fullWidth*.88:Math.min(dx*.88,step*2.2);
    const scale=46/step,w=width*scale;
    const xx=x=>52+w/2+(x-xs[0])*scale, yy=y=>41+(ys.at(-1)-y)*scale;
    const W=xx(xs.at(-1))+w/2+9,H=yy(ys[0])+38;
    const body='<svg class="contactMap" viewBox="0 0 '+W+' '+H+'" style="max-height:'+Math.max(150,H*1.25)+'px" aria-label="Waveforms at contact coordinates in micrometers">'+
      text(43,14,'Y (µm)','end')+xs.map(v=>text(xx(v),14,+v.toFixed(1))).join('')+
      ys.map(v=>text(43,yy(v)+4,+v.toFixed(1),'end')).join('')+text((52+W)/2,H-4,'Probe X (µm)')+
      data.map(({x,y,lines},i)=>{
        const attr=interactive?' tabindex="0" role="button" aria-label="Inspect X '+x+' Y '+y+'"':'';
        let s='<g class="siteTrace" data-site="'+i+'" transform="translate('+xx(x)+' '+yy(y)+')"'+attr+'>'+
          '<title>X '+x+' · Y '+y+' µm</title><rect x="'+(-w/2-2)+'" y="-22" width="'+(w+4)+'" height="44" rx="4"/>'+
          path('M'+(-w/2)+' 0H'+w/2,'#cbd9df')+path('M0 -5V5','#cbd9df');
        lines.forEach((v,k)=>{
          if(!v)return;
          const line=waveLine(v,palette[k],k?lag:0);
          const pts=line.v.map((value,j)=>(w*(line.t[j]/Math.max(1,v.length-1)-.5)).toFixed(2)+','+(-value*20/amplitude).toFixed(2)).join(' ');
          s+='<polyline data-trace="'+k+'" points="'+pts+'" stroke="'+line.c+'" fill="none" stroke-width="1.65" stroke-linejoin="round"/>';
        });
        return s+'</g>';
      }).join('')+'</svg>';
    return '<div class="footprint">'+body+'</div>';
  }
  function waveforms(el,traces,units,pair,loader=null){
    const shared=!!loader||overview.method.startsWith('Shared'), native=overview.source==='r'&&!shared;
    const hasFrames=traces.filter(Boolean).every(t=>t.rawSites);
    const sites=traces.map(t=>t?(hasFrames&&rawFrame?t.rawSites:t.sites):[]);
    const both=sites.every(rows=>rows.length>0);
    const sameShank=both&&units[0].shank!=null&&units[0].shank===units[1].shank;
    const compatible=sameShank&&(hasFrames||shared||native||units[0].original===units[1].original);
    const all=contacts(sites),common=all.filter(s=>s.lines.every(Boolean));
    const split=both&&(!compatible||!common.length||separated);
    const amplitude=Math.max(.01,...all.flatMap(r=>r.lines.filter(Boolean).map(v=>Math.max(...v.map(Math.abs)))));
    const lag=align?pair?.shiftB||0:0, ampLabel=native?'source units':'µV';
    const title=loader?'Mean over both 38-site windows':shared?'Shared corrected sites':'Peak channel';
    const legend=units.map((u,k)=>u?'<b class="'+(k?'orange':'blue')+'">'+(k?'B':'A')+' · '+when(u)+'</b>':'').join(' ');
    let html='<div class="line wrap"><div><h3>Spike waveforms</h3><div class="fine waveDates">'+legend+'</div></div>'+
      (pair?.shiftB!=null?toggle('align',loader?'Peak unshifted':'Unshifted',loader?'Peak aligned':'Aligned',align):'')+'</div>';
    if(pair?.shiftB!=null){
      const n=pair.shiftB;
      html+='<div class="alignInfo"><span>'+title+' · r at zero lag <b>'+num(pair.zeroR,3)+'</b></span>'+
        '<span>Best r <b>'+num(pair.w,3)+'</b></span><span>Best B shift <b>'+signed(n)+' '+(Math.abs(n)===1?'sample':'samples')+'</b></span>'+
        '<span class="fine">Best of −2 to +2 samples'+(pair.p==null?'':' · Used for Bayes')+'</span></div>';
    }
    const curves=fn=>traces.map((t,k)=>t&&fn(t,k));
    const peak=panel('Peak waveform',(overview.source==='r'?'source units':'µV')+' · samples',
      curves((t,k)=>waveLine(t.wave,colors[k],k?lag:0)));
    const acg=panel('Autocorrelogram','scaled · ms',curves((t,k)=>waveLine(t.acg,colors[k],0)));
    html+='<div class="plots peakPlots">'+peak+acg+'</div>';
    if(loader&&sameShank){
      el.innerHTML=html+'<div class="dualPanel"></div>';
      drawWindowPlot(el.querySelector('.dualPanel'),loader);
      for(const btn of el.querySelectorAll('[data-align]'))btn.onclick=()=>{
        align=!!+btn.dataset.align;
        waveforms(el,traces,units,pair,loader);
      };
      return;
    }
    if(all.length){
      const counts=sites.map((a,k)=>traces[k]?'<b class="'+(k?'orange':'blue')+'">'+(k?'B':'A')+' · '+qty(a.length,'site')+'</b>':'').filter(Boolean);
      if(compatible)counts.push(common.length+' shared');
      const desc=hasFrames?'Common probe frame':shared?'Corrected probe frame':native?'Native recording sites':'Exported corrected sites';
      html+='<div class="line wrap waveTools"><h3>Waveforms by site</h3><div class="row wrap">'+
        (hasFrames?toggle('frame','Drift corrected','Raw',rawFrame):'')+
        (compatible&&common.length?toggle('split','Overlay','Separate',separated):'')+'</div></div>'+
        '<div class="siteNote fine">'+counts.join(' &nbsp; · &nbsp; ')+' &nbsp; · &nbsp; '+desc+' · One amplitude scale</div>';
      if(split){
        html+='<div class="sitePair">'+sites.map((rows,k)=>{
          const data=contacts(k?[[],rows]:[rows,[]]);
          return '<div><h4 class="'+(k?'orange':'blue')+'">'+(k?'B':'A')+' · '+when(units[k])+'</h4>'+
            footprint(data,compatible&&common.length?all:data,amplitude,lag,false)+'</div>';
        }).join('')+'</div>';
        if(!compatible)html+='<p class="fine">The two site maps may have different reference offsets. Compare the labeled coordinates separately.</p>';
      }else{
        html+='<div class="sitePair siteFocus">'+footprint(all,all,amplitude,lag,true)+
          '<div class="siteDetail"><div class="siteZoom"></div><div class="fine">Hover or select a site to enlarge its traces.</div></div></div>';
      }
    }else html+='<p class="fine">Only the peak trace is available. Site waveforms and locations are required for the channel map.</p>';
    el.innerHTML=html;
    const update=()=>waveforms(el,traces,units,pair);
    for(const btn of el.querySelectorAll('[data-align]'))btn.onclick=()=>{align=!!+btn.dataset.align;update()};
    for(const btn of el.querySelectorAll('[data-split]'))btn.onclick=()=>{separated=!!+btn.dataset.split;update()};
    for(const btn of el.querySelectorAll('[data-frame]'))btn.onclick=()=>{rawFrame=!!+btn.dataset.frame;update()};
    const zoom=el.querySelector('.siteZoom');
    if(!zoom)return;
    const nodes=el.querySelectorAll('.siteTrace');
    function enlarge(i){
      const {x,y,lines}=all[i];
      const curves=lines.map((v,k)=>v&&waveLine(v,colors[k],k?lag:0));
      zoom.innerHTML=panel('X '+(+x.toFixed(1))+' · Y '+(+y.toFixed(1))+' µm',ampLabel+' · samples',curves)+
        '<div class="fine">Peak to peak &nbsp; '+lines.map((v,k)=>v?'<b class="'+(k?'orange':'blue')+'">'+(k?'B':'A')+' '+num(Math.max(...v)-Math.min(...v),1)+'</b>':'').filter(Boolean).join(' / ')+' '+ampLabel+'</div>';
      nodes.forEach((node,k)=>node.classList.toggle('enlarged',k===i));
    }
    for(const node of nodes){
      node.onpointerenter=node.onclick=node.onfocus=()=>enlarge(+node.dataset.site);
      node.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();enlarge(+node.dataset.site)}};
    }
    const energy=r=>r.lines.reduce((s,v)=>s+(v?Math.max(...v)-Math.min(...v):0),0);
    enlarge(all.reduce((best,r,i)=>energy(r)>energy(all[best])?i:best,0));
  }
  function historyMap(sites,amplitude,color){
    const rows=contacts([sites]);
    return footprint(rows,rows,amplitude,0,false,[color]);
  }
  // A visual comparison only. Keep one trace per recording and one scale per view.
  function historyWaves(host,rows,series,state,a,b){
    const n=rows.length, palette=rows.map(sessionPalette(rows)), hidden=state.hidden;
    const frames=series.every(t=>t.rawSites?.length);
    const native=overview.source==='r'&&!overview.method.startsWith('Shared');
    const sites=series.map(t=>frames&&state.raw?t.rawSites:t.sites);
    const units=native?'source units':'µV';
    const commonFrame=frames||native||overview.method.startsWith('Shared')||
      (rows[0].original&&rows.every(u=>u.original===rows[0].original));
    const sameShank=rows[0].shank!=null&&rows.every(u=>u.shank===rows[0].shank);
    const havePair=rows.some(u=>u.id===a)&&rows.some(u=>u.id===b);
    const size=v=>v.reduce((m,y)=>Math.max(m,Math.abs(y)),0);
    const scale=Math.max(.01,...sites.map((s,i)=>s.length?Math.max(...s.map(r=>size(r[2]))):size(series[i].wave)));
    const frame=frames?(state.raw?'Raw sites':'Drift-corrected sites'):native?'Native sites':'Corrected sites';
    const member=(u,i)=>'<i style="background:'+palette[i]+'"></i> '+(i+1)+' · '+when(u)+
      (u.id===a?' <b class="blue">A</b>':u.id===b?' <b class="orange">B</b>':'');
    const visibleCount=()=>n-hidden.size+' of '+n+' shown';
    const again=()=>historyWaves(host,rows,series,state,a,b);
    host.innerHTML='<div class="historyWaves"><div class="row wrap waveBar">'+
      toggle('layoutwave','Separate','Overlay',state.overlay)+
      (frames?toggle('rawhistory','Drift corrected','Raw',state.raw):'')+
      '<span id="shownWaves" class="fine grow">'+visibleCount()+'</span>'+
      (havePair?'<button class="tiny" id="pairOnly">A + B only</button>':'')+
      '<button class="tiny" id="allDates">All dates</button></div><div class="waveContent"></div></div>';
    for(const btn of host.querySelectorAll('[data-layoutwave]'))btn.onclick=()=>{
      state.overlay=!!+btn.dataset.layoutwave;again();
    };
    for(const btn of host.querySelectorAll('[data-rawhistory]'))btn.onclick=()=>{
      state.raw=!!+btn.dataset.rawhistory;state.site=null;again();
    };
    $('allDates').onclick=()=>{hidden.clear();again()};
    if(havePair)$('pairOnly').onclick=()=>{
      hidden.clear();rows.forEach((u,i)=>{if(u.id!==a&&u.id!==b)hidden.add(i)});again();
    };
    const body=host.querySelector('.waveContent');
    if(!state.overlay){
      body.innerHTML='<p class="fine">'+(sites.some(s=>s.length)?frame:'Peak channels')+
        ' · Shared scale ±'+num(scale,1)+' '+units+' · Choose a recording to inspect it.</p><div class="historyMaps">'+
        rows.map((u,i)=>{
          if(hidden.has(i))return '';
          const w=series[i].wave;
          const peak=w.map((v,j)=>210*j/Math.max(1,w.length-1)+','+(60-v*58/scale)).join(' ');
          const image=sites[i].length?historyMap(sites[i],scale,palette[i]):w.length?
            '<svg viewBox="0 0 210 120"><polyline points="'+peak+'" fill="none" stroke="'+palette[i]+'"/></svg>':'No waveform';
          return '<button class="historyItem" data-pick="'+i+'" title="'+esc(u.name)+'"><b>'+member(u,i)+'</b><br>'+
            label(u)+' · '+taskText(u.date)+'<div class="fine">'+(sites[i].length?qty(sites[i].length,'site'):'Peak only')+
            '</div>'+image+'</button>';
        }).join('')+'</div>';
      return;
    }

    // Only combine traces in a compatible frame at exactly matching X and Y.
    const siteLengths=new Set(sites.flatMap(s=>s.map(r=>r[2].length)));
    const validFrame=commonFrame&&sameShank&&siteLengths.size===1;
    const map=validFrame?contacts(sites):[];
    const hasMap=map.some(r=>r.lines.filter(Boolean).length>1);
    const tall=unique(map.map(r=>r.y)).length>15;
    const fallback=!siteLengths.size?'Only peak traces are available.':
      !validFrame?'Site coordinates or sample grids are incompatible.':'No sites overlap across dates.';
    const peakWaves=series.map(t=>t.wave);
    const sameSamples=new Set(peakWaves.filter(w=>w.length).map(w=>w.length)).size<=1;
    if(!hasMap)state.site=null;
    else if(!sameSamples&&state.site==null)state.site=0;
    body.innerHTML='<p class="fine">Hover over a date or enlarged trace to highlight it. Click to pin it in orange. Uncheck a date to hide it. '+
      'Traces use original sample times. No averaging or changes to the chain.</p>'+
      '<div class="waveOverlay'+(hasMap?'':' peakOnly')+'">'+
      '<div class="waveDatesList"><div class="line"><b>Recordings</b><span class="fine">Median P</span></div>'+
      '<div class="waveKeys">'+rows.map((u,i)=>
        '<div class="waveDate" data-date-index="'+i+'"><input type="checkbox" aria-label="Show '+esc(u.name)+'"'+
        (hidden.has(i)?'':' checked')+'><button title="'+esc(u.name)+'" aria-pressed="false">'+
        '<span>'+member(u,i)+'</span><span class="fine">'+esc(percent(chain.check.rows[i].median))+'</span></button></div>').join('')+
      '</div></div>'+
      (hasMap?'<div class="waveSites"><h3>'+frame+'</h3><div class="waveGrid'+(tall?' tall':'')+'">'+
        footprint(map,map,scale,0,true,palette)+'</div><div class="fine">±'+num(scale,1)+' '+units+' · Select a site to enlarge.</div></div>':'')+
      '<div class="waveZoom">'+(hasMap?'':'<p class="fine">'+fallback+'</p>')+
      '<div class="line wrap"><h3 id="zoomTitle"></h3>'+(hasMap&&sameSamples?'<button id="peakReset" class="tiny">Peak channels</button>':'')+
      '</div><div id="zoomPlot"></div><div id="zoomCount" class="fine"></div><div class="waveReadout"></div></div></div>';
    const list=body.querySelector('.waveKeys'),dates=[...list.children],points=body.querySelectorAll('[data-site]');
    const readout=body.querySelector('.waveReadout');
    if(state.pin==null)state.pin=rows.findIndex(u=>u.id===b);
    if(!rows[state.pin]||hidden.has(state.pin))state.pin=rows.findIndex((_,i)=>!hidden.has(i));
    let traces,lines;
    function highlight(i){
      if(hidden.has(i)||!rows[i])i=rows.findIndex((_,k)=>!hidden.has(k));
      for(const line of lines){
        const k=+line.dataset.trace;
        line.classList.toggle('hotTrace',i===k);
        line.style.display=hidden.has(k)?'none':'';
        if(i===k&&line.nextElementSibling)line.parentNode.append(line);
      }
      dates.forEach((el,k)=>{
        el.classList.toggle('hotDate',i===k);
        el.querySelector('button').setAttribute('aria-pressed',String(k===state.pin));
        el.querySelector('button').disabled=hidden.has(k);
        el.querySelector('input').disabled=!hidden.has(k)&&n-hidden.size===1;
      });
      const u=rows[i],v=traces[i];
      const amplitude=v?.length?'Peak-to-peak '+num(Math.max(...v)-Math.min(...v),1)+' '+units:'No trace at this site';
      readout.innerHTML='<b>'+member(u,i)+'</b><br>'+label(u)+' · '+taskText(u.date)+'<p>'+amplitude+'</p>'+
        '<button class="tiny" data-pick="'+i+'">'+(state.pickLabel||'Inspect as B')+'</button>';
      $('shownWaves').textContent=visibleCount();
      const count=traces.filter((w,k)=>w?.length&&!hidden.has(k)).length;
      $('zoomCount').textContent=qty(count,'trace')+' · '+units+' · sample index';
    }
    function zoom(site){
      state.site=site;
      const contact=map[site];
      traces=contact?contact.lines:peakWaves;
      $('zoomTitle').textContent=contact?'X '+contact.x+' · Y '+contact.y+' µm':'Peak channels';
      if($('peakReset'))$('peakReset').hidden=!contact;
      points.forEach((node,i)=>node.classList.toggle('enlarged',site===i));
      const indices=traces.flatMap((w,i)=>w?.length?[i]:[]);
      const area=$('zoomPlot');
      area.innerHTML=!contact&&!sameSamples?'<p>Different sample counts. Choose Separate to inspect each waveform.</p>':
        plot(indices.map(i=>waveLine(traces[i],palette[i],0)));
      area.querySelectorAll('polyline').forEach((el,k)=>el.dataset.trace=indices[k]);
      lines=body.querySelectorAll('polyline[data-trace]');
      highlight(state.pin);
    }
    dates.forEach((el,i)=>{
      const button=el.querySelector('button');
      el.onpointerenter=button.onfocus=()=>{if(!hidden.has(i))highlight(i)};
      button.onclick=()=>{state.pin=i;highlight(i)};
      el.querySelector('input').onchange=e=>{
        if(e.target.checked)hidden.delete(i);else hidden.add(i);
        if(hidden.has(state.pin))state.pin=rows.findIndex((_,k)=>!hidden.has(k));
        highlight(state.pin);
      };
    });
    list.onpointerleave=()=>highlight(state.pin);
    list.onfocusout=e=>{if(!list.contains(e.relatedTarget))highlight(state.pin)};
    points.forEach((node,i)=>{
      node.onclick=()=>zoom(i);
      node.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();zoom(i)}};
    });
    if($('peakReset'))$('peakReset').onclick=()=>zoom(null);
    // In the enlarged plot, the stroke under the pointer identifies its own date.
    const graph=$('zoomPlot');
    function reveal(i){
      const row=dates[i], box=list.getBoundingClientRect(), r=row.getBoundingClientRect();
      if(r.top<box.top||r.bottom>box.bottom)list.scrollTop+=r.top-box.top-box.height/2+r.height/2;
    }
    graph.onpointerover=graph.onclick=e=>{
      const line=e.target.closest('polyline[data-trace]');
      if(!line)return;
      const i=+line.dataset.trace;
      if(e.type==='click')state.pin=i;
      highlight(i);
      reveal(i);
    };
    graph.onpointerleave=()=>{highlight(state.pin);reveal(state.pin)};
    zoom(state.site);
    reveal(state.pin);
    if(hasMap&&state.site==null){
      const grid=body.querySelector('.waveGrid');
      const energy=r=>size(r.lines[state.pin]||[]);
      const best=map.reduce((best,r,i)=>energy(r)>energy(map[best])?i:best,0);
      const node=points[best].getBoundingClientRect(), box=grid.getBoundingClientRect();
      if(node.top<box.top||node.bottom>box.bottom)grid.scrollTop+=node.top-box.top-box.height/2+node.height/2;
    }
  }
  return {positions,waveforms,historyWaves};
})();
