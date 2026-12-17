
import { TERMINAL } from './model.js';

const ROOT = '/api/v1';
export class ApiError extends Error {
 constructor(code, message, { retryable = false, status = 0, requestId = '' } = {}) {
  super(message);
  this.name = 'ApiError'; this.code = code; this.status = status;
  this.retryable = retryable; this.requestId = requestId;
 }
}
const clean = (x, max = 220) => typeof x === 'string' ? x.trim().slice(0,max) : '';
export const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);
export const protocol = msg => new ApiError('client.invalid_response', msg, { retryable: true });
async function request(path, { method='GET', json, key, signal } = {}) {
 const controller = new AbortController();
 const stop = () => controller.abort(signal.reason);
 if (signal) { if (signal.aborted) stop(); else signal.addEventListener('abort',stop,{once:true}); }
 let timedOut = false;
 const timer = setTimeout(() => { timedOut=true; controller.abort(); }, 12_000);
 const headers = {'Accept':'application/json'};
 if (json !== undefined) headers['Content-Type']='application/json';
 if (key) headers['Idempotency-Key']=key;
 try {
  const response=await fetch(ROOT+path, {
   method, headers, body:json===undefined?undefined:JSON.stringify(json),
   credentials:'same-origin', mode:'same-origin', cache:'no-store', redirect:'error', signal:controller.signal
  });
  let body=null;
  if (response.status !== 204) {
   try {body=await response.json();}
   catch(error) {
    if(signal?.aborted || timedOut) throw error;
    if(response.ok) throw protocol('服务响应不是预期的 JSON。请检查是否从价格之外服务入口打开。');
   }
  }
  if (!response.ok) {
   const err=isObject(body)?body:{};
   throw new ApiError(clean(err.code,120)||'http.'+response.status,clean(err.message)||'服务暂时无法完成请求。',{
    retryable:typeof err.retryable==='boolean'?err.retryable:response.status>=500||response.status===429,
    status:response.status,requestId:clean(err.request_id,120)
   });
  }
  return body;
 } catch (error) {
  if (error instanceof ApiError) throw error;
  if (signal?.aborted) throw error;
  if (timedOut) throw new ApiError('client.timeout','本次请求超时。可继续查询状态；若提交没有回执，将用同一请求编号重试。',{retryable:true});
  throw new ApiError('client.connection','没有连到价格之外的同源服务。请检查本机服务后重试。',{retryable:true});
 } finally {
  clearTimeout(timer); signal?.removeEventListener('abort',stop);
 }
}
const id = value => encodeURIComponent(String(value));
const synthetic = value => {
 if(!isObject(value)||value.synthetic!==true)throw protocol('服务未返回合成样本标记。为避免把其他数据当样本，已停止展示。');
 return value;
};
const collection = (value, field) => {
 synthetic(value);
 if(!Array.isArray(value[field]))throw protocol('服务返回的样本集合格式不正确。');
 return value;
};
const statuses = new Set(['queued','running','cancel_requested','succeeded','partial','failed','cancelled']);
const runSchema = v => {
 synthetic(v);
 if (typeof v.run_id!=='string'||!v.run_id||typeof v.job_id!=='string'||!v.job_id||!statuses.has(v.status))throw protocol('研究记录缺少可用编号或状态。');
 return v;
};
function summaries(runs, isValidStatus, seen=new Set(), jobs=new Set(), limit=30) {
 if(!Array.isArray(runs)||runs.length>limit)throw protocol('服务返回的研究数量不正确。');
 const key=/^[a-f0-9]{32}$/, symbol=/^[A-Za-z0-9._:-]{1,360}$/;
 return runs.map(x=>{
  if(!isObject(x)||typeof x.run_id!=='string'||!key.test(x.run_id)||seen.has(x.run_id)||
     typeof x.job_id!=='string'||!key.test(x.job_id)||jobs.has(x.job_id)||!isValidStatus(x.status)||
     typeof x.instrument_id!=='string'||!symbol.test(x.instrument_id)||
     typeof x.question!=='string'||!x.question.trim()||Array.from(x.question).length>500||
     typeof x.as_of!=='string'||!Number.isFinite(Date.parse(x.as_of))||
     typeof x.created_at!=='string'||!Number.isFinite(Date.parse(x.created_at))){
   throw protocol('研究记录的编号、标的或时间格式不正确。');
  }
  seen.add(x.run_id);jobs.add(x.job_id);
  return {runId:x.run_id,jobId:x.job_id,instrumentId:x.instrument_id,status:x.status,
   question:x.question,asOf:x.as_of,createdAt:Date.parse(x.created_at)};
 });
}
function managedSummaries(runs) {
 return summaries(runs,s=>TERMINAL.has(s),new Set(),new Set(),20).map((row,i)=>{
  const m=runs[i];
  if((m.title!==null&&(typeof m.title!=='string'||Array.from(m.title).length>80))||
     typeof m.archived!=='boolean'||!Number.isSafeInteger(m.version)||m.version<0){
   throw protocol('历史展示信息不完整，未展示返回内容。');
  }
  return {...row,title:m.title,archived:m.archived,version:m.version};
 });
}
export const api = {
 async instruments(signal) {return collection(await request('/instruments',{signal}),'instruments');},
 async start(body,key,signal) {return runSchema(await request('/research-runs',{method:'POST',json:body,key,signal}));},
 async run(runId,signal) {return runSchema(await request('/research-runs/'+id(runId),{signal}));},
 async history(view,query,after,signal) {
  const params=new URLSearchParams({view,q:query});
  if(after!=null)params.set('after',after);
  const result=synthetic(await request('/research-history?'+params,{signal}));
  if(result.next_cursor!==null&&(typeof result.next_cursor!=='string'||!/^[A-Za-z0-9_-]{80,160}$/.test(result.next_cursor))){
   throw protocol('历史分页游标不正确。');
  }
  const runs=managedSummaries(result.runs);
  if(runs.some(row=>row.archived!==(view==='archived')))throw protocol('历史筛选返回了不匹配的记录。');
  return {runs,next:result.next_cursor};
 },
 async editHistory(runId,patch,signal) {
  const result=synthetic(await request('/research-history/'+id(runId),{method:'POST',json:patch,signal}));
  const [row]=managedSummaries([result.run]);
  if(row.runId!==runId||row.version<patch.version||row.version>patch.version+1||
    (Object.hasOwn(patch,'archived')&&row.archived!==patch.archived)||
    (Object.hasOwn(patch,'title')&&row.title!==patch.title)){
   throw protocol('历史更改回执与所选记录不匹配。');
  }
  return row;
 },
 async workspace(signal) {
  const w=synthetic(await request('/research-workspace',{signal}));
  if(typeof w.overflow!=='boolean')throw protocol('任务恢复状态不完整。');
  const ids=new Set(), jobs=new Set();
  const active=summaries(w.active,s=>statuses.has(s)&&!TERMINAL.has(s),ids,jobs);
  const latest=summaries(w.latest,s=>TERMINAL.has(s),ids,jobs);
  if(new Set(latest.map(row=>row.instrumentId)).size!==latest.length)throw protocol('同一标的返回了重复的最近记录。');
  return {active,latest,overflow:w.overflow};
 },
 async job(jobId,signal) {
  const value=synthetic(await request('/jobs/'+id(jobId),{signal}));
  if(value.job_id!==jobId||!statuses.has(value.status))throw protocol('任务编号或状态不一致。');
  return value;
 },
 async evidence(runId,signal) {return collection(await request('/research-runs/'+id(runId)+'/evidence',{signal}),'evidence');},
 async events(jobId,cursor,signal) {
  const value=await request('/jobs/'+id(jobId)+'/events'+(cursor==null?'':'?after='+id(cursor)),{signal});
  if(!isObject(value)||!Array.isArray(value.events))throw protocol('状态事件不可用。');
  return value;
 },
 cancel(jobId,signal) {return request('/jobs/'+id(jobId)+'/cancel',{method:'POST',signal});}
};
export const newKey = () => 'bp-web-'+(globalThis.crypto?.randomUUID?.() ?? (Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)+'-'+Math.random().toString(36).slice(2)));
