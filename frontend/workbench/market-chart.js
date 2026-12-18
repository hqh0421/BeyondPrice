(() => {
 'use strict';
 const d=window.BPDisplay, t=d.tr;
 const positive=v=>typeof v==='string'&&/^\d{1,24}(?:\.\d{1,18})?$/.test(v)&&Number(v)>0;
 const amount=v=>typeof v==='string'&&/^\d{1,28}(?:\.\d{1,18})?$/.test(v)?Number(v):null;
 const num=new Intl.NumberFormat(d.prefs.language,{maximumSignificantDigits:7});
 const f=x=>num.format(x);
 const interval=(a,b)=>Date.parse(b.t)-Date.parse(a.t);
 function breaks(a,b,btc,calendar){
  if(!a||Date.parse(b.t)<=Date.parse(a.t))return true;
  if(btc)return interval(a,b)!==3600000;
  if(calendar&&(calendar.unexpected.includes(a.t)||calendar.unexpected.includes(b.t)||calendar.missing.some(day=>a.t<day&&day<b.t)))return true;
  return !calendar?.complete&&interval(a,b)!==86400000;
 }
 function render(rows,{btc=false,calendar=null,volumeUnit=null,turnoverUnit=null}={}){
  const xrows=rows.filter(r=>r&&positive(r.c)&&Number.isFinite(Date.parse(r.t))).slice(-30);
  if(!xrows.length)return '';
  const p=d.prefs, candle=p.chart==='candles', W=686, X1=12, X2=592, top=10, bottom=144;
  const cols=xrows.length, dx=(X2-X1)/Math.max(1,cols);
  const point=i=>X1+dx*(i+.5);
  const full=r=>[r.o,r.h,r.l,r.c].every(positive)&&+r.l<=Math.min(+r.o,+r.c)&&+r.h>=Math.max(+r.o,+r.c);
  const prices=xrows.flatMap(r=>candle&&full(r)?[+r.l,+r.h]:[+r.c]);
  const lo=Math.min(...prices),hi=Math.max(...prices), delta=(hi-lo)||Math.max(hi*.01,1e-8), min=lo-delta*.04,max=hi+delta*.04;
  const y=n=>(bottom-(n-min)/(max-min)*(bottom-top)).toFixed(2);
  const x=i=>point(i).toFixed(2);
  const grid=[0,.5,1].map(v=>{const yy=(top+v*(bottom-top)).toFixed(2);return '<line class="official-grid" x1="'+X1+'" x2="'+X2+'" y1="'+yy+'" y2="'+yy+'"/><text x="'+(X2+7)+'" y="'+(Number(yy)+4)+'">'+f(max-v*(max-min))+'</text>';}).join('');
  const segments=[];xrows.forEach((r,i)=>{if(breaks(xrows[i-1],r,btc,calendar))segments.push([]);segments.at(-1).push([r,i]);});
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
  return '<figure class="bp-market-figure" data-chart-type="'+p.chart+'"><figcaption class="bp-chart-caption"><strong>'+title+'</strong>'+enabled.map(n=>'<span>'+n+'</span>').join('')+'</figcaption><svg class="official-chart bp-price-chart" viewBox="0 0 '+W+' 155" role="img" aria-label="'+title+'">'+grid+primary+averages+'</svg>'+
   (candle&&!primary?'<p class="sub">'+t('当前来源未返回完整开高低收，本图没有生成蜡烛。','The source did not return complete OHLC data. No candles drawn.')+'</p>':'')+
   (unavailable.length?'<p class="sub bp-ma-unavailable">'+unavailable.join(', ')+t('：连续历史不足。',': insufficient contiguous history.')+'</p>':'')+
   vol(p.volume,'q',t('成交量','Volume'),volumeUnit)+vol(p.turnover,'a',t('成交额','Turnover'),turnoverUnit)+'</figure>';
 }
 window.BPMarketChart=Object.freeze({render});
})();
