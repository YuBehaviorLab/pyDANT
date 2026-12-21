'use strict';
// Shared by the full chain, three-session, and duplicate audit views.
window.drawWindowPlot = function(host,load,raw=false){
  host.classList.add('windowPlot');
  host.innerHTML='<div class="wpBar"><strong>Waveforms by site</strong>'+
    '<select aria-label="Sites per window" class="wpCount"><option value="38">38 sites · model</option><option value="40">40 nearest</option><option value="14">14 nearest</option><option value="strong14">14 strongest of 38</option></select>'+
    '<select aria-label="Display sites" class="wpArea"><option value="both">Both windows</option><option value="a">A window</option><option value="b">B window</option><option value="full">Full shank</option></select>'+
    '<select aria-label="Coordinate frame" class="wpFrame"><option value="corrected">Drift corrected</option><option value="raw">Raw</option></select>'+
    '<select aria-label="Waveform layout" class="wpLayout"><option>Overlay</option><option>Separate</option></select>'+
    '<label><input class="wpAlign" type="checkbox" checked> Align</label></div>'+
    '<div aria-live="polite" class="wpStats"></div><div class="wpInfo"></div><div class="wpScroll"></div><div class="wpFocus"></div>';
  const get=s=>host.querySelector('.wp'+s), colors=['#096ba7','#c84c12'];
  const fmt=x=>x==null?'—':x.toFixed(5);
  const pos=(x,y)=>x+','+y;
  let serial=0,last=null,storage;
  if(raw)get('Frame').value='raw';
  function draw(d,opts){
    const n=opts.mode==='strong14'?14:Number(opts.mode);
    const maps=d.sites.map(s=>new Map(s.map(([x,y,v])=>[pos(x,y),v])));
    const box=d.windows.map(v=>new Set(v.map(([x,y])=>pos(x,y))));
    const split=get('Layout').value==='Separate', area=get('Area').value;
    const align=get('Align').checked;
    const lag=align?(d.shiftB||0):0;
    const list=[...new Set([...maps[0].keys(),...maps[1].keys()])].filter(k=>
      area==='a'?box[0].has(k):area==='b'?box[1].has(k):true);
    const score=(name,r,k)=>'<div>'+name+'<b>'+fmt(r)+'</b><small>'+d.counts[k]+'/'+n+' paired sites · '+(100*d.energy[k]).toFixed(1)+'% signal</small></div>';
    get('Stats').innerHTML=score('A window · r',d.a,0)+score('B window · r',d.b,1)+
      '<div>Mean r<b>'+fmt(d.w)+'</b><small>'+(d.shiftB==null?'Insufficient coverage':'B shift '+(d.shiftB>0?'+':'')+d.shiftB+' samples · zero lag '+fmt(d.zeroR))+'</small></div>';
    get('Info').textContent=list.length+' plotted sites · Shared amplitude scale · X and Y in µm. Bayes uses the corrected 38-site mean at the best common lag.'+
       (opts.raw||opts.mode!=='38'?' These settings only change this plot.':'')+(d.w==null?' Each window needs ≥4 paired sites and ≥50% of its signal.':'');
    if(!list.length){get('Scroll').textContent='No sites in this frame.';get('Focus').replaceChildren();return}
    const coord=list.map(s=>s.split(',').map(Number));
    const xs=[...new Set(coord.map(v=>v[0]))].sort((a,b)=>a-b), ys=[...new Set(coord.map(v=>v[1]))].sort((a,b)=>b-a);
    get('Info').textContent+=' X = '+xs.join(', ')+' µm.';
    const pitch=ys.length>1?Math.min(...ys.slice(1).map((v,i)=>ys[i]-v)):1;
    const xpitch=xs.length>1?Math.min(...xs.slice(1).map((v,i)=>v-xs[i])):1;
    const traces=list.map(k=>maps.map(m=>m.get(k)));
    const amp=v=>v?Math.max(...v.map(Math.abs)):0;
    const max=Math.max(.001,...traces.flat().map(amp));
    const strength=traces.map(v=>amp(v[0])+amp(v[1]));
    const best=strength.indexOf(Math.max(...strength));
    const cols=(xs.at(-1)-xs[0])/xpitch+1, step=Math.min(160,470/cols), width=52+step*cols;
    const height=30+46*((ys[0]-ys.at(-1))/pitch+1);
    function line(v,k,w,h,scale){
      if(!v)return '';
      const pts=v.map((a,j)=>[(j+(k?lag:0)+2)*w/(v.length+3),-h*a/scale].map(x=>x.toFixed(2)).join(',')).join(' ');
      return '<polyline points="'+pts+'" fill="none" stroke="'+colors[k]+'" stroke-width="1.8" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>';
    }
    function plot(which){
      const xx=x=>51+step*(.5+(x-xs[0])/xpitch),yy=y=>51+46*(ys[0]-y)/pitch;
      const label=(v,x,y)=>'<text x="'+x+'" y="'+y+'" fill="#455f72" text-anchor="middle" font-size="13">'+v+'</text>';
      return '<svg viewBox="0 0 '+width+' '+height+'" width="'+width+'" height="'+height+'" aria-label="Probe sites in micrometers">'+label('Y / X',22,18)+
        xs.map(x=>label(x,xx(x),18)).join('')+ys.map(y=>label(y,22,yy(y)+4)).join('')+
        coord.map(([x,y],i)=>{
          const w=step*.91;
          return '<g transform="translate('+(xx(x)-w/2)+' '+yy(y)+')" data-site="'+i+'" tabindex="0" role="button" aria-label="x '+x+', y '+y+'">'+
            '<rect x="0" y="-22" width="'+w+'" height="44" rx="4" fill="transparent"/>'+
            '<path d="M0 0H'+w+' M'+w/2+' -14v28" stroke="#cadce2" fill="none"/>'+
            traces[i].map((v,k)=>which===null||k===which?line(v,k,w,20,max):'').join('')+'</g>';
        }).join('')+'</svg>';
    }
    const sc=get('Scroll');
    sc.innerHTML=split?plot(0)+plot(1):plot(null);
    function highlight(index){
      sc.querySelectorAll('.wpActive').forEach(el=>el.classList.remove('wpActive'));
      sc.querySelectorAll('[data-site="'+index+'"]').forEach(el=>el.classList.add('wpActive'));
      const [x,y]=coord[index], v=traces[index];
      const ref=Math.max(.01,...v.map(amp));
      const stat=k=>'<b style="color:'+colors[k]+'">'+(k?'B':'A')+' '+(v[k]?(Math.max(...v[k])-Math.min(...v[k])).toFixed(1)+' µV':'absent')+'</b>';
      get('Focus').innerHTML='<div><b>x '+x+' · y '+y+' µm</b><br>Peak to peak · '+stat(0)+' / '+stat(1)+'<br>'+box.map((m,k)=>m.has(list[index])?'Window '+'AB'[k]:'').filter(Boolean).join(' and ')+
        (box.some(m=>m.has(list[index]))?'':'Outside both windows')+'</div><svg viewBox="0 -43 260 86" width="260" height="86"><path d="M0 0H260 M130 -38v76" stroke="#cadce2"/>'+
        v.map((a,k)=>line(a,k,260,39,ref)).join('')+'</svg>';
    }
    const focus=e=>{const g=e.target.closest('[data-site]');if(g)highlight(Number(g.dataset.site))};
    sc.onpointerover=sc.onfocusin=sc.onclick=focus;
    highlight(best);
    const site=sc.querySelector('[data-site="'+best+'"]');
    sc.scrollTop+=site.getBoundingClientRect().top-sc.getBoundingClientRect().top-sc.clientHeight/2+22;
  }
  async function update(){
    const opts={mode:get('Count').value,full:get('Area').value==='full',raw:get('Frame').value==='raw'};
    const id=++serial, key=JSON.stringify(opts);
    if(last===key){draw(storage,opts);return}
    get('Stats').textContent='Loading site traces…';
    get('Info').textContent='';get('Scroll').replaceChildren();get('Focus').replaceChildren();
    try{
      const d=await load(opts);
      if(id!==serial||!host.isConnected)return;
      if(!d.sites)throw Error(d.error||'Site data unavailable');
      storage=d;last=key;draw(d,opts);
    }catch(e){if(id===serial)get('Stats').textContent='Waveforms unavailable. '+e.message}
  }
  host.onchange=update;
  update();
};
