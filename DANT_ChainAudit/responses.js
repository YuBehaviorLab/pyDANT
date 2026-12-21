'use strict';

// Display preferences last while browsing. They do not become part of a review.
const renderResponses = (() => {
  let rasters = true, focus = '';
  const order = ['Press', 'Trigger', 'Release', 'Reward', 'Poke'];
  const letter = k => k ? 'B' : 'A';
  const side = k => k ? 'orange' : 'blue';
  const info = (k, text) => '<span class="responseUnit '+side(k)+'"><b>'+letter(k)+'</b> '+text+'</span>';
  const count = d => d ? qty(d.n,'event') : 'No events';
  const number = v => String(+v.toPrecision(3));

  function render(el, traces) {
    const sides = [0,1].filter(k=>traces[k]);
    const data = (k,name) => traces[k].sdf.curves[name];
    const events = order.filter(name=>sides.some(k=>data(k,name)));
    const [start,stop] = traces[sides[0]].sdf.window;
    const span = stop-start;
    const key = sides.map(k=>info(k,esc(traces[k].name))).join('');
    const sources = sides.map(k=>traces[k].sdf.label);
    const source = new Set(sources).size===1 ? esc(sources[0]) :
      sides.map(k=>info(k,esc(traces[k].sdf.label))).join('');
    const controls = '<div class="row wrap responseTools">'+
      (events.length>1?'<select aria-label="Event to display" class="eventSelect"><option value="">All events</option>'+
        events.map(e=>'<option value="'+e+'">'+e+'</option>').join('')+'</select>':'')+
      '<div class="probeToggle" role="group" aria-label="Response display">'+
        '<button class="tiny" data-rasters="yes">Raster + SDF</button>'+
        '<button class="tiny" data-rasters="no">SDF only</button></div></div>';
    el.innerHTML = '<div class="line wrap"><h3>Event-aligned activity</h3>'+(events.length?controls:'')+'</div>'+
      '<div class="responseKey row wrap">'+key+'</div><div class="eventGrid"></div>'+
      '<div class="responseSource row wrap fine">'+source+'</div>';
    const grid = el.querySelector('.eventGrid');
    if(!events.length){
      grid.innerHTML='<p class="fine">No event times available for these recordings.</p>';
      return;
    }
    const selector = el.querySelector('.eventSelect');
    if(selector){
      selector.value = events.includes(focus) ? focus : '';
      selector.onchange = ()=>{focus=selector.value; draw()};
    }
    const buttons = el.querySelectorAll('[data-rasters]');
    for(const b of buttons)b.onclick=()=>{rasters=b.dataset.rasters==='yes';draw()};

    // Raster and rate axes share the same physical width and event-zero position.
    // Only the spike marks are clipped to the window. No trial is subsampled.
    function raster(k,d,height) {
      const ticks=[];
      const dy=height/d.n, tick=Math.max(1.9,Math.min(6,dy*.86));
      d.raster.forEach((row,i)=>{
        const y=((i+.5)*dy-tick/2).toFixed(2);
        for(const t of row)ticks.push('M'+(t-start).toFixed(3)+' '+y+'v'+tick.toFixed(2));
      });
      const summary=count(d)+' · '+qty(ticks.length,'spike');
      return '<div class="rasterBlock '+side(k)+'"><div class="rasterLabel">'+info(k,summary)+'</div>'+
        '<div class="responseAxis rasterAxis" data-side="'+k+'" style="height:'+height+'px">'+
        '<span class="axisTop">1</span>'+(d.n>1?'<span class="axisBottom">'+fmt(d.n)+'</span>':'')+
        '<svg role="img" aria-label="'+letter(k)+' raster, '+summary+', earliest event first" viewBox="0 0 '+span+' '+height+'" preserveAspectRatio="none">'+
        '<path class="spikeTicks" vector-effect="non-scaling-stroke" d="'+ticks.join('')+'"/></svg>'+
        '<span class="rowCursor" hidden></span></div></div>';
    }

    function rates(series,large){
      const lines=series.map(({k,d})=>{
        const points=[];
        d?.t.forEach((t,i)=>{if(t>=start&&t<=stop)points.push([t-start,d.v[i]])});
        return {k,points};
      });
      const values=lines.flatMap(l=>l.points.map(p=>p[1]));
      if(!values.length)return '<p class="fine">No SDF samples in this time window.</p>';
      const top=Math.max(...values)||1, bottom=Math.min(0,...values);
      const y=v=>(100*(top-v)/(top-bottom)).toFixed(3);
      const paths=lines.map(({k,points})=>{
        if(!points.length)return '';
        const coords=points.map(([x,v])=>x+' '+y(v));
        return '<path stroke="'+colors[k]+'" vector-effect="non-scaling-stroke" d="M'+coords.join(' L')+
          (points.length===1?'h0.01':'')+'"/>';
      }).join('');
      const labels=[start,0,stop].map(t=>'<span style="left:'+100*(t-start)/span+'%">'+(t>0?'+':'')+t+'</span>').join('');
      return '<div class="responseAxis rateAxis'+(large?' large':'')+'">'+
        '<span class="axisTop">'+number(top)+'</span><span class="axisCenter">Hz</span><span class="axisBottom">'+number(bottom)+'</span>'+
        '<svg role="img" aria-label="Mean spike density in Hz" viewBox="0 0 '+span+' 100" preserveAspectRatio="none">'+paths+'</svg>'+
        '<div class="timeTicks">'+labels+'</div></div>';
    }

    function draw(){
      const names=selector?.value?[selector.value]:events;
      for(const b of buttons)b.setAttribute('aria-pressed',String((b.dataset.rasters==='yes')===rasters));
      grid.dataset.columns=names.length===3?'3':names.length===1?'1':'2';
      grid.style.setProperty('--zero',100*(-start)/span+'%');
      const large=names.length===1;
      const heights=sides.map(k=>{
        const maxRows=Math.max(...names.map(name=>data(k,name)?.n||0));
        return large?Math.min(310,Math.max(115,maxRows*1.55)):Math.min(165,Math.max(84,maxRows));
      });
      grid.innerHTML=names.map(name=>{
        const series=sides.map(k=>({k,d:data(k,name)}));
        const summary=series.map(({k,d})=>info(k,count(d))).join('');
        return '<section class="eventPanel" data-event="'+name+'">'+
          '<div class="line wrap"><h4>'+name+'</h4>'+(rasters?'':'<div class="row wrap fine">'+summary+'</div>')+'</div>'+
          (rasters?series.map(({k,d},idx)=>d?raster(k,d,heights[idx]):
            '<div class="rasterMissing fine" style="--row-height:'+heights[idx]+'px">'+info(k,'No '+name.toLowerCase()+' events')+'</div>').join(''):'')+
          rates(series,large)+'<div class="axisCaption">Time from '+name.toLowerCase()+' (ms)</div></section>';
      }).join('');
      if(rasters&&!el.querySelector('.rasterHint')){
        grid.insertAdjacentHTML('afterend','<div class="rasterHint fine">One row per event, earliest first. Each tick is a spike. Hover to see the nearest spike in a row.</div>');
      }else if(!rasters)el.querySelector('.rasterHint')?.remove();
      for(const axis of grid.querySelectorAll('.rasterAxis')){
        const k=+axis.dataset.side,name=axis.closest('[data-event]').dataset.event;
        const rows=data(k,name).raster, label=axis.previousElementSibling;
        const original=label.innerHTML,cursor=axis.querySelector('.rowCursor');
        axis.onpointermove=e=>{
          const rect=axis.getBoundingClientRect();
          const i=Math.max(0,Math.min(rows.length-1,Math.floor(rows.length*(e.clientY-rect.top)/rect.height)));
          const time=start+span*(e.clientX-rect.left)/rect.width;
          const row=rows[i];
          const nearest=row.reduce((best,t)=>Math.abs(t-time)<Math.abs(best-time)?t:best,Infinity);
          const detail=Number.isFinite(nearest)?' · '+(nearest>0?'+':'')+num(nearest,1)+' ms':'';
          label.innerHTML=info(k,'Row '+(i+1)+' · '+qty(row.length,'spike')+detail);
          cursor.style.top=(i+.5)*100/rows.length+'%';
          cursor.hidden=false;
        };
        axis.onpointerleave=()=>{cursor.hidden=true;label.innerHTML=original};
      }
    }
    draw();
  }
  return render;
})();
