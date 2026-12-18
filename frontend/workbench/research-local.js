(() => {
'use strict';
const ROOT='/api/v1', I=/^[a-f0-9]{32}$/, SHA=/^[a-f0-9]{64}$/;
const states=new Set(['queued','running','cancel_requested','succeeded','partial','failed','cancelled']);
const terminal=x=>['succeeded','partial','failed','cancelled'].includes(x);
const scopes=Object.freeze({
 BP01:Object.freeze({instrument_id:'DEMO-CN-EQUITY-A',market:'CN_A',venue:'SYNTHETIC-XSHG',instrument_type:'equity',quote_currency:'CNY',as_of:'2026-12-17T07:00:00Z',title:'砚川精工 · CNY',slug:'a'}),
 BTC:Object.freeze({instrument_id:'BTC-USDT',market:'BTC',venue:'SYNTHETIC-VENUE',instrument_type:'spot',quote_currency:'USDT',as_of:'2026-12-17T07:05:00Z',title:'BTC/USDT · 合成现货',slug:'b'}),
});
const E=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const retryable=(code)=>code===0||code===408||code===429||code>=500;
const failed=(code,text)=>Object.assign(new Error(text),{status:code});
const matchError=(x)=>{if(!x)throw failed(0,'本机返回的任务或资料范围不一致。');};
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function rpc(path, options={}){
 const c=new AbortController(),timer=setTimeout(()=>c.abort(),5000);
 try{
  const r=await fetch(ROOT+path,{...options,signal:c.signal,mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error'});
  if(!r.ok)throw failed(r.status,r.status===409?'此标的已有任务，或回执冲突。原问题未被替换。':'本机服务暂无法读取这份记录。');
  const payload=await r.json();
  matchError(payload?.synthetic===true);
  return payload;
 }catch(e){if(Number.isInteger(e.status))throw e;throw failed(0,'与本机服务的连接暂不可用。');}
 finally{clearTimeout(timer);}
}
function available(){return location.protocol==='http:'&&/^(127\.0\.0\.1|localhost)$/.test(location.hostname);}
function supports(a){return available()&&((a?.id==='BP01'&&a.code==='BP01'&&a.market==='A 股'&&a.unit==='CNY')||
 (a?.id==='BTC'&&a.code==='BTC / USD'&&a.market==='加密货币'&&a.unit==='USD'));}
const recommendation=a=>scopes[a?.id]?.title??'';
const cutoff=a=>scopes[a?.id]?.as_of??'';
const valid=(m)=>Object.hasOwn(scopes,m?.assetId)&&typeof m?.requestKey==='string'&&/^bp-wb-[a-f0-9-]{36}$/.test(m.requestKey)&&
 typeof m.question==='string'&&m.question.trim()===m.question&&Array.from(m.question).length>=1&&Array.from(m.question).length<=500&&
 ((!m.runId&&!m.jobId)||(I.test(m.runId??'')&&I.test(m.jobId??'')));
const newIntent=(question,id,a)=>({by:'agent',topic:'local-pending',id,assetId:a.id,question,requestKey:'bp-wb-'+crypto.randomUUID()});
function accept(r,m){
 matchError(I.test(r.run_id??'')&&I.test(r.job_id??'')&&states.has(r.status));
 if(m.runId)matchError(m.runId===r.run_id&&m.jobId===r.job_id);
 return r;
}
const labels={queued:'等待本机工作线程',running:'本机正在核对合成资料',cancel_requested:'本机已收到停止请求',succeeded:'已完成',partial:'资料不完整',failed:'本机任务未完成',cancelled:'已确认停止'};
function status(m){return labels[m.state]||'等待本机回执';}
async function observe(m, update){
 matchError(valid(m)&&available());
 const scope=scopes[m.assetId];
 if(!m.runId){
  const r=accept(await rpc('/research-runs',{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':m.requestKey},body:JSON.stringify({instrument_id:scope.instrument_id,question:m.question,as_of:scope.as_of,venue:scope.venue})}),m);
  m.runId=r.run_id;m.jobId=r.job_id;m.state=r.status;update(m);
 }
 for(let i=0;i<36;i++){
  if(m.cancelWanted&&!m.cancelSent){
   const r=await rpc('/jobs/'+m.jobId+'/cancel',{method:'POST'});
   matchError(r.job_id===m.jobId&&states.has(r.status));m.cancelSent=true;update(m);
  }
  const r=accept(await rpc('/research-runs/'+m.runId),m);
  m.state=r.status;update(m);
  if(terminal(r.status))return r;
  await wait(550);
 }
 throw failed(0,'已保留原任务。可以重新接回。');
}
async function reportFor(m){
 matchError(valid(m)&&I.test(m.runId??'')&&available());
 const scope=scopes[m.assetId];
 const r=accept(await rpc('/research-runs/'+m.runId),m);
 if(!terminal(r.status))throw failed(0,'此任务仍在运行。');
 const p=r.report;
 if(!p&&['failed','cancelled'].includes(r.status))return {status:r.status,report:null,evidence:[]};
 matchError(p?.synthetic===true&&p.question===m.question&&p.as_of===scope.as_of&&p.scope_key===`${scope.market}:${scope.venue}:${scope.instrument_type}:${scope.instrument_id}:${scope.quote_currency}`&&
  SHA.test(p.snapshot_hash??'')&&new RegExp('^bp-demo-[0-9]+-'+scope.slug+'-[0-9]{20}-[a-f0-9]{32}$').test(p.snapshot_id??''));
 const [response,snapshot]=await Promise.all([rpc('/research-runs/'+m.runId+'/evidence'),rpc('/snapshots/'+p.snapshot_id)]);
 matchError(snapshot.snapshot_id===p.snapshot_id&&snapshot.snapshot_hash===p.snapshot_hash&&snapshot.as_of===p.as_of&&
  snapshot.market===scope.market&&snapshot.instrument?.id===scope.instrument_id&&Array.isArray(snapshot.evidence));
 matchError(response.run_id===m.runId&&Array.isArray(response.evidence)&&Array.isArray(p.evidence)&&
  JSON.stringify(response.evidence)===JSON.stringify(p.evidence)&&response.evidence.every(e=>e?.synthetic===true&&
  ['instrument_id','market','venue','instrument_type','quote_currency'].every(k=>e[k]===scope[k])&&snapshot.evidence.some(x=>x.id===e.id&&Object.entries(e).every(([k,v])=>x[k]===v))));
 return {status:r.status,report:p,evidence:response.evidence,title:scope.title};
}
function markup(data,id){
 if(!data)return '<p class="sub">本机报告尚未读取。</p>';
 if(!data.report)return '<p>本地任务没有产出报告：'+E(labels[data.status])+'。</p>';
 const report=data.report;
 const group=(heading,list,format)=>Array.isArray(list)&&list.length?'<h3>'+heading+'</h3><ul>'+list.map(format).join('')+'</ul>':'';
 const link=Array.isArray(data.evidence)&&data.evidence.length?'<p><button type="button" class="plain" data-action="local-evidence" data-v="'+E(id)+'">核对本机报告原文</button></p>':'';
 return '<h2>本机规则报告（合成资料）</h2><p class="sub">'+E(data.title)+' · '+E(report.as_of)+'；不同于原型研报的模拟时点，不依赖聊天上下文。</p>'+
 group('怎么读',report.interpretations,x=>'<li>'+E(x?.text)+'</li>')+
 group('有据可查',report.facts,x=>'<li>'+E(x?.label)+'：'+E(x?.value)+' '+E(x?.unit)+'</li>')+
 group('未核实或资料缺少',report.limitations,x=>'<li>'+E(x?.text||x?.code)+'</li>')+
 group('接下来可核对',report.next_checks,x=>'<li>'+E(x?.text)+'</li>')+link;
}
function evidenceMarkup(data){
 const p=data?.report;if(!p)return '<p>这次没有可展示的原文。</p>';
 return '<p class="sub">当时冻结的资料 · '+E(p.as_of)+'</p>'+data.evidence.map(e=>
  '<article class="review-row"><strong>'+E(e.source)+'</strong><p>'+E(e.locator)+'</p><p>'+E(e.original_text)+'</p>'+
  '<small>披露 '+E(e.published_at)+' · 可用 '+E(e.effective_available_at)+'</small></article>').join('')+
  '<details><summary>快照校验</summary><p>'+E(p.snapshot_id)+'</p><code>'+E(p.snapshot_hash)+'</code></details>';
}
window.BP_LOCAL_RESEARCH=Object.freeze({available,supports,recommendation,cutoff,newIntent,observe,reportFor,markup,evidenceMarkup,status,retryable});
})();