(() => {
 'use strict';
 const d=window.BPDisplay, t=d.tr;
 const positive=v=>typeof v==='string'&&/^\d{1,24}(?:\.\d{1,18})?$/.test(v)&&Number(v)>0;
 const amount=v=>typeof v==='string'&&/^\d{1,28}(?:\.\d{1,18})?$/.test(v)?Number(v):null;
 const num=new Intl.NumberFormat(d.prefs.language,{maximumSignificantDigits:7});
 const f=x=>num.format(x);
 const esc=value=>String(value).replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
 const exact=value=>amount(value)===null?'—':value;
 const dayText=value=>new Date(value).toISOString().slice(0,10);
 const axisTime=new Intl.DateTimeFormat(d.prefs.language,{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23',timeZone:d.prefs.zone==='local'?undefined:d.prefs.zone});
 function show(surface,index){
  const pts=surface.querySelectorAll('[data-chart-point]'), point=pts[index];
  if(!point)return;
  const figure=surface.closest('.bp-market-figure'), axes=surface.querySelector('[data-chart-crosshair]'), [vertical,horizontal,mark]=axes.children;
  const {cx,cy,bar,o,h,l,c,q,a}=point.dataset;
  vertical.setAttribute('x1',cx);vertical.setAttribute('x2',cx);
  horizontal.setAttribute('y1',cy);horizontal.setAttribute('y2',cy);
  mark.setAttribute('cx',cx);mark.setAttribute('cy',cy);axes.removeAttribute('visibility');
  for(const [key,value] of Object.entries({bar,o,h,l,c,q,a})){
   const field=figure.querySelector('[data-bar-value="'+key+'"]');
   if(field&&field.textContent!==value)field.textContent=value;
  }
  surface.dataset.chartIndex=String(index);
 }
 const surfaceOf=e=>e.target?.closest?.('[data-market-interaction]');
 document.addEventListener('pointermove',e=>{
  const surface=surfaceOf(e);if(!surface||e.pointerType==='touch')return;
  const svg=surface.querySelector('svg'), m=svg.getScreenCTM();
  if(!m)return;
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse());
  const end=Number(surface.dataset.plotEnd)||592;
  if(p.x<12||p.x>end||p.y<0||p.y>(svg.viewBox?.baseVal?.height??167)-2)return;
  const n=surface.querySelectorAll('[data-chart-point]').length;
  show(surface,Math.min(n-1,Math.floor((p.x-12)*n/(end-12))));
 },{passive:true});
 document.addEventListener('pointerup',e=>{
  const surface=surfaceOf(e);if(!surface||e.pointerType!=='touch')return;
  const svg=surface.querySelector('svg'), m=svg.getScreenCTM();if(!m)return;
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(m.inverse());
  const end=Number(surface.dataset.plotEnd)||592;
  if(p.x<12||p.x>end||p.y<0||p.y>(svg.viewBox?.baseVal?.height??167)-2)return;
  const n=surface.querySelectorAll('[data-chart-point]').length;
  show(surface,Math.min(n-1,Math.floor((p.x-12)*n/(end-12))));
 },{passive:true});
 document.addEventListener('pointerout',e=>{
  const surface=surfaceOf(e);
  if(surface&&e.pointerType!=='touch'&&!surface.contains(e.relatedTarget)&&!surface.contains(document.activeElement)){
   const n=surface.querySelectorAll('[data-chart-point]').length;show(surface,n-1);
   surface.querySelector('[data-chart-crosshair]').setAttribute('visibility','hidden');
  }
 },{passive:true});
 document.addEventListener('focusin',e=>{
  const surface=surfaceOf(e);
  if(surface)show(surface,Number(surface.dataset.chartIndex));
 });
 document.addEventListener('keydown',e=>{
  const surface=surfaceOf(e);
  if(!surface||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey)return;
  const last=surface.querySelectorAll('[data-chart-point]').length-1, index=Number(surface.dataset.chartIndex);
  if(e.key==='Escape'){surface.querySelector('[data-chart-crosshair]').setAttribute('visibility','hidden');return;}
  const next={ArrowLeft:Math.max(0,index-1),ArrowRight:Math.min(last,index+1),Home:0,End:last}[e.key];
  if(next!==undefined){e.preventDefault();show(surface,next);}
 });
 const interval=(a,b)=>Date.parse(b.t)-Date.parse(a.t);
 function breaks(a,b,btc,calendar,barMs){
  if(!a||Date.parse(b.t)<=Date.parse(a.t))return true;
  if(btc)return interval(a,b)!==barMs;
  if(calendar&&(calendar.unexpected.includes(a.t)||calendar.unexpected.includes(b.t)||calendar.missing.some(day=>a.t<day&&day<b.t)))return true;
  return !calendar?.complete&&interval(a,b)!==86400000;
 }
 function render(rows,{btc=false,calendar=null,volumeUnit=null,turnoverUnit=null,barMs=3600000,terminal=false}={}){
  const xrows=rows.filter(r=>r&&positive(r.c)&&Number.isFinite(Date.parse(r.t))).slice(btc&&barMs===60000?-120:-30);
  if(!xrows.length)return '';
  const compact=terminal&&window.matchMedia?.('(max-width: 700px)').matches;
  const p=d.prefs, candle=p.chart==='candles', W=terminal?(compact?460:900):686, X1=12, X2=W-(compact?83:94), top=10, bottom=terminal?(compact?192:168):144, height=bottom+23;
  const cols=xrows.length, dx=(X2-X1)/Math.max(1,cols);
  const point=i=>X1+dx*(i+.5);
  const full=r=>[r.o,r.h,r.l,r.c].every(positive)&&+r.l<=Math.min(+r.o,+r.c)&&+r.h>=Math.max(+r.o,+r.c);
  const prices=xrows.flatMap(r=>candle&&full(r)?[+r.l,+r.h]:[+r.c]);
  const lo=Math.min(...prices),hi=Math.max(...prices), delta=(hi-lo)||Math.max(hi*.01,1e-8), min=lo-delta*.04,max=hi+delta*.04;
  const y=n=>(bottom-(n-min)/(max-min)*(bottom-top)).toFixed(2);
  const x=i=>point(i).toFixed(2);
  const grid=(terminal?[0,.25,.5,.75,1]:[0,.5,1]).map(v=>{const yy=(top+v*(bottom-top)).toFixed(2);return '<line class="official-grid" x1="'+X1+'" x2="'+X2+'" y1="'+yy+'" y2="'+yy+'"/><text x="'+(X2+7)+'" y="'+(Number(yy)+4)+'">'+f(max-v*(max-min))+'</text>';}).join('');
  const segments=[];xrows.forEach((r,i)=>{if(breaks(xrows[i-1],r,btc,calendar,barMs))segments.push([]);segments.at(-1).push([r,i]);});
  const plot=(pts,cls)=>pts.length===1?'<circle class="'+cls+'" cx="'+pts[0][0]+'" cy="'+pts[0][1]+'" r="2.5"/>': '<polyline class="'+cls+'" fill="none" vector-effect="non-scaling-stroke" points="'+pts.map(v=>v.join(',')).join(' ')+'"/>';
  const polarity=r=>!full(r)||Number(r.o)===Number(r.c)?'flat':Number(r.c)>Number(r.o)?'up':'down';
  const primary=candle?xrows.map((r,i)=>{
   if(!full(r))return '';
   const w=Math.min(12,dx*.60), center=point(i), b1=Number(y(Math.max(+r.o,+r.c))), b2=Number(y(Math.min(+r.o,+r.c)));
   return '<g class="bp-candle '+polarity(r)+'"><line x1="'+x(i)+'" x2="'+x(i)+'" y1="'+y(+r.h)+'" y2="'+y(+r.l)+'"/><rect x="'+(center-w/2).toFixed(2)+'" y="'+b1+'" width="'+w.toFixed(2)+'" height="'+Math.max(1,b2-b1).toFixed(2)+'"/></g>';
  }).join(''):segments.map(seg=>plot(seg.map(([r,i])=>[x(i),y(+r.c)]),'bp-close-line')).join('');
  const windows=[5,20].filter(n=>p['ma'+n]), enabled=[], unavailable=[];
  const averages=windows.map(n=>{
   let count=0;
   const lines=segments.flatMap(block=>{
    const pts=block.slice(n-1).map(([,i],j)=>[x(i),y(block.slice(j,j+n).reduce((sum,[r])=>sum+Number(r.c),0)/n)]);
    count+=pts.length;return pts.length?[plot(pts,'bp-ma'+n)]:[];
   });
   (count?enabled:unavailable).push('MA'+n);
   return lines.join('');
  }).join('');
  const units={BTC:'BTC',USDT:'USDT',CNY:'CNY',share:t('股','shares')};
  const vol=(flag,key,title,unit)=>{
   if(!flag||!Object.hasOwn(units,unit))return '';
   const vs=xrows.map(r=>amount(r[key]));
   const known=vs.filter(v=>v!==null);
   if(!known.length)return '<p class="sub bp-chart-missing">'+title+t('：来源未提供。',': not reported.')+'</p>';
   const max=Math.max(...known), h=42, cap=h-8;
   const bars=vs.map((v,i)=>v===null?'':v===0?'<line class="bp-volume-zero" x1="'+(point(i)-2)+'" x2="'+(point(i)+2)+'" y1="'+cap+'" y2="'+cap+'"/>':'<rect class="bp-volume-bar '+polarity(xrows[i])+'" x="'+(point(i)-dx*.30).toFixed(2)+'" y="'+(cap-cap*v/max).toFixed(2)+'" width="'+(dx*.60).toFixed(2)+'" height="'+(cap*v/max).toFixed(2)+'"/>').join('');
   return '<section class="bp-quantity"><p class="sub">'+title+' · '+units[unit]+(known.length<vs.length?t(' · 部分缺失',' · Partial coverage'):'')+'</p><svg class="official-chart bp-volume-chart" viewBox="0 0 '+W+' '+h+'" role="img" aria-label="'+title+'"><line class="official-grid" x1="'+X1+'" x2="'+X2+'" y1="'+cap+'" y2="'+cap+'"/>'+bars+'<text x="'+(X2+7)+'" y="12">'+f(max)+'</text></svg></section>';
  };
  const title=candle?t('开高低收 K 线','OHLC candlesticks'):t('收盘价折线','Closing-price line');
  const fields={bar:btc?t('收盘时间','Close time'):t('交易日','Trading date'),o:t('开','Open'),h:t('高','High'),l:t('低','Low'),c:t('收','Close')};
  if(p.volume&&Object.hasOwn(units,volumeUnit))fields.q=t('量','Volume')+' ('+units[volumeUnit]+')';
  if(p.turnover&&Object.hasOwn(units,turnoverUnit))fields.a=t('额','Turnover')+' ('+units[turnoverUnit]+')';
  const barValues=r=>({bar:btc?d.time(r.t):dayText(r.t),...Object.fromEntries(['o','h','l','c','q','a'].map(key=>[key,exact(r[key])]))});
  const latest=barValues(xrows.at(-1));
  const readout='<dl class="bp-chart-readout" aria-live="polite">'+Object.entries(fields).map(([key,caption])=>'<div><dt>'+esc(caption)+'</dt><dd data-bar-value="'+key+'">'+esc(latest[key])+'</dd></div>').join('')+'</dl>';
  const markers=xrows.map((r,i)=>'<g data-chart-point data-cx="'+x(i)+'" data-cy="'+y(+r.c)+'" '+Object.entries(barValues(r)).map(([key,value])=>'data-'+key+'="'+esc(value)+'"').join(' ')+'/>').join('');
  const labels=[...new Set(cols>8?[0,Math.round((cols-1)/2),cols-1]:cols>1?[0,cols-1]:[0])].map((i,j,all)=>{
   const anchor=all.length===1?'middle':j===0?'start':j===all.length-1?'end':'middle';
   const position=anchor==='start'?X1:anchor==='end'?X2:x(i);
   const label=btc?axisTime.format(new Date(xrows[i].t)):dayText(xrows[i].t);
   return '<text x="'+position+'" y="'+(bottom+18)+'" text-anchor="'+anchor+'">'+esc(label)+'</text>';
  }).join('');
  const cursor='<g class="bp-chart-crosshair" data-chart-crosshair visibility="hidden" aria-hidden="true"><line y1="'+top+'" y2="'+bottom+'"/><line x1="'+X1+'" x2="'+X2+'"/><circle r="3"/></g>';
  const help=t('行情图。用方向键查看前后一根，Home 和 End 跳到首尾。','Market chart. Use arrow keys to inspect bars, Home and End to jump to the edges.');
  return '<figure class="bp-market-figure" data-chart-type="'+p.chart+'"><figcaption class="bp-chart-caption"><strong>'+title+'</strong>'+enabled.map(n=>'<span>'+n+'</span>').join('')+'</figcaption>'+readout+
   '<div class="bp-chart-interaction" data-market-interaction data-plot-end="'+X2+'" data-chart-index="'+(cols-1)+'" tabindex="0" role="group" aria-label="'+esc(help)+'"><svg class="official-chart bp-price-chart" viewBox="0 0 '+W+' '+height+'" role="img" aria-label="'+title+'">'+grid+primary+averages+labels+markers+cursor+'</svg></div>'+
   (candle&&!primary?'<p class="sub">'+t('当前来源未返回完整开高低收，本图没有生成蜡烛。','The source did not return complete OHLC data. No candles drawn.')+'</p>':'')+
   (unavailable.length?'<p class="sub bp-ma-unavailable">'+unavailable.join(', ')+t('：连续历史不足。',': insufficient contiguous history.')+'</p>':'')+
   vol(p.volume,'q',t('成交量','Volume'),volumeUnit)+vol(p.turnover,'a',t('成交额','Turnover'),turnoverUnit)+'</figure>';
 }
 window.BPMarketChart=Object.freeze({render});
})();
