function drawWaves(v) {
  const host=$('twoWindows');
  const marker=JSON.stringify([v.a.id,v.b?.id,v.variant]);
  if(host.dataset.selection===marker && host.childElementCount)return v.sites;
  host.dataset.selection=marker;
  host.replaceChildren();
  const both=v.b&&v.a.u.shank===v.b.u.shank&&v.a.id!==v.b.id;
  for(const id of ['waveStyle','alignLabel','waveCharts','waveInfo'])$(id).hidden=!!both;
  host.hidden=!both;
  if(both){
    const el=document.createElement('div');
    host.append(el);
    $('waveR').textContent='Two windows';
    drawWindowPlot(el,async opts=>{
      const q=new URLSearchParams({i:v.a.id,j:v.b.id,...opts});
      const data=await fetch('site-windows?'+q,{cache:'no-store'}).then(r=>r.json());
      return data;
    },!!v.variant);
    return v.sites;
  }
