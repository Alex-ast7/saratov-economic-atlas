const escape = value => String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
export function donutChart(items,{value='',label='',ariaLabel='Структура выборки',id='donut'}={}) {
  const total=items.reduce((sum,item)=>sum+item.value,0),radius=73,circumference=2*Math.PI*radius;
  let offset=0;
  const segments=items.filter(item=>item.value>0).map(item=>{
    const length=total?item.value/total*circumference:0;
    const segment=`<circle cx="100" cy="100" r="${radius}" fill="none" stroke="${escape(item.color)}" stroke-width="19" stroke-dasharray="${length} ${circumference-length}" stroke-dashoffset="${-offset}" transform="rotate(-90 100 100)"/>`;
    offset+=length;return segment;
  }).join('');
  return `<div class="donut-chart"><svg viewBox="0 0 200 200" role="img" aria-labelledby="${escape(id)}-title"><title id="${escape(id)}-title">${escape(ariaLabel)}. ${escape(items.map(item=>`${item.label}: ${item.displayValue??item.value}`).join('; '))}</title><circle cx="100" cy="100" r="${radius}" fill="none" stroke="#edf0fa" stroke-width="19"/>${segments}</svg><div class="donut-centre" aria-hidden="true"><strong>${escape(value)}</strong><span>${escape(label)}</span></div></div>`;
}

export function regionIllustration(facilities) {
  // An actual projected point cloud; this illustration is not an administrative boundary.
  const valid=facilities.filter(row=>Number.isFinite(row.lon)&&Number.isFinite(row.lat));
  if(!valid.length)return '';
  const project=row=>[row.lon,Math.log(Math.tan(Math.PI/4+row.lat*Math.PI/360))*180/Math.PI];
  const projected=valid.map(project), xs=projected.map(p=>p[0]),ys=projected.map(p=>p[1]);
  const west=Math.min(...xs),east=Math.max(...xs),south=Math.min(...ys),north=Math.max(...ys);
  const scale=Math.min(300/Math.max(east-west,.01),255/Math.max(north-south,.01));
  const points=projected.map(([x,y])=>[85+(x-west)*scale,32+(north-y)*scale]);
  const cells=new Map();for(const [x,y] of points){const key=`${Math.round(x/2)}:${Math.round(y/2)}`;if(!cells.has(key))cells.set(key,[x,y,0]);cells.get(key)[2]++;}
  const dots=[...cells.values()].map(([x,y,n])=>`<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${Math.min(1.7,1+n*.03).toFixed(1)}" opacity="${Math.min(.95,.28+n*.035).toFixed(2)}"/>`).join('');
  return `<svg class="region-art" viewBox="0 0 450 330" aria-hidden="true"><defs><linearGradient id="region-dots" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#fff"/><stop offset="1" stop-color="#71bcff"/></linearGradient><radialGradient id="region-glow"><stop stop-color="#5ca1ff" stop-opacity=".4"/><stop offset="1" stop-color="#4d75e8" stop-opacity="0"/></radialGradient></defs><circle cx="240" cy="164" r="160" fill="url(#region-glow)"/><g fill="none" stroke="#a7caff" stroke-opacity=".12"><ellipse cx="236" cy="169" rx="175" ry="126" transform="rotate(-24 236 169)"/><ellipse cx="236" cy="169" rx="199" ry="143" transform="rotate(-24 236 169)"/><path d="M45 95h365M45 165h365M45 235h365M125 35v255M235 35v255M345 35v255"/></g><g fill="url(#region-dots)">${dots}</g></svg><div class="hero-art-caption"><span class="hero-art-line"></span>Расположение объектов OpenStreetMap</div>`;
}
