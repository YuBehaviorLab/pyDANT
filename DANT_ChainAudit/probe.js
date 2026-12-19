'use strict';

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
    const [first,last]=ext(all.map(u=>u.date)), span=Math.max(1,last-first);
    const dateColor=u=>'hsl('+(267-100*(u.date-first)/span)+' 58% '+(43-9*(u.date-first)/span)+'%)';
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
    const dayX=d=>first===last?(L+R)/2:L+13+(R-L-26)*(d-first)/span;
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
      if(!result.has(key))result.set(key,{x,y,lines:[null,null]});
      result.get(key).lines[k]=v;
    }));
    return [...result.values()];
  }
  function footprint(data,domain,amplitude,lag,interactive){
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
          const line=waveLine(v,colors[k],k?lag:0);
          const pts=line.v.map((value,j)=>(w*(line.t[j]/(v.length-1)-.5)).toFixed(2)+','+(-value*20/amplitude).toFixed(2)).join(' ');
          s+='<polyline points="'+pts+'" stroke="'+line.c+'" fill="none" stroke-width="1.65" stroke-linejoin="round"/>';
        });
        return s+'</g>';
      }).join('')+'</svg>';
    return '<div class="footprint">'+body+'</div>';
  }
  function waveforms(el,traces,units,pair){
    const shared=overview.method.startsWith('Shared'), native=overview.source==='r'&&!shared;
    const hasFrames=traces.filter(Boolean).every(t=>t.rawSites);
    const sites=traces.map(t=>t?(hasFrames&&rawFrame?t.rawSites:t.sites):[]);
    const both=sites.every(rows=>rows.length>0);
    const sameShank=both&&units[0].shank!=null&&units[0].shank===units[1].shank;
    const compatible=sameShank&&(hasFrames||shared||native||units[0].original===units[1].original);
    const all=contacts(sites),common=all.filter(s=>s.lines.every(Boolean));
    const split=both&&(!compatible||!common.length||separated);
    const amplitude=Math.max(.01,...all.flatMap(r=>r.lines.filter(Boolean).map(v=>Math.max(...v.map(Math.abs)))));
    const lag=align?pair?.shiftB||0:0, ampLabel=native?'source units':'µV';
    const title=shared?'Shared corrected sites':'Peak channel';
    const legend=units.map((u,k)=>u?'<b class="'+(k?'orange':'blue')+'">'+(k?'B':'A')+' · '+when(u)+'</b>':'').join(' ');
    let html='<div class="line wrap"><div><h3>Spike waveforms</h3><div class="fine waveDates">'+legend+'</div></div>'+
      (pair?.shiftB!=null?toggle('align','Unshifted','Aligned',align):'')+'</div>';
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
  return {positions,waveforms};
})();
