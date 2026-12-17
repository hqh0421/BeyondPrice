
export const TERMINAL = new Set(['succeeded','partial','failed','cancelled']);
export const STATUS = {
 queued:'等待服务处理',running:'研究进行中',cancel_requested:'已申请停止',succeeded:'研究已完成',
 partial:'仅完成部分研究',failed:'研究失败',cancelled:'已停止'
};
export const titleFor = status => STATUS[status]||'等待任务';
export const MARKETS = {stock:'A 股',crypto:'加密货币'};
export const sampleCutoff = '2026-12-17T07:00:00Z';
export const marketOf = item => {
 const m=String(item?.market??'').toLowerCase(), key=String(item?.id??'');
 if(m.includes('crypto')||m.includes('btc')||m.includes('数字')||key==='BTC-USDT')return 'crypto';
 if(m==='a股'||/share|cn|equity|stock/.test(m)||key==='DEMO-CN-EQUITY-A')return 'stock';
 return null;
};
export const normalizeInstruments = items => items.filter(item=>item&&item.synthetic===true&&typeof item.id==='string'&&item.id&&marketOf(item));
export const onlyObjects = list => Array.isArray(list)?list.filter(v=>v&&typeof v==='object'&&!Array.isArray(v)):[];
export const qualityLabel={verified:'有可核对依据',limited:'证据有限',abstained:'资料不足'};
export const scopeLabel = record => {
 if(typeof record==='string')return record;
 if(record&&typeof record==='object') {
  return [record.market,record.instrument_id,record.instrument_type,record.venue,record.quote_currency,record.as_of].filter(Boolean).join(' · ');
 }
 return '';
};
export function asUTC(value) {
 if(value===''||value==null)return undefined;
 if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/.test(value))throw new Error('截止时间不能为空格或非日期字符。');
 const raw=value.length===16?value+':00Z':value+'Z';
 const d=new Date(raw);
 if(!Number.isFinite(d.getTime())||d.toISOString().slice(0,19)!==raw.slice(0,19))throw new Error('请选一个有效的 UTC 截止时间。');
 return raw;
}
export const visibleDraft = (state,id) => state.drafts.get(id)||{question:'',asOf:''};
export const visibleRun = state => state.runs.get(state.openRuns.get(state.selectedId));
export const instrument = state => state.items.find(x=>x.id===state.selectedId);
export const instrumentBusy = (state,id) => state.submits.has(id)||
 Array.from(state.runs.values()).some(r=>r.instrumentId===id&&!TERMINAL.has(r.status));
export const canSubmit = (state,id) => state.recovery.phase==='ready'&&!instrumentBusy(state,id);
export const state = {
 mode:'learn',market:'stock',selectedId:null, items:[], loading:true, initialized:false, instrumentsError:null,
 drafts:new Map(), runs:new Map(), openRuns:new Map(), submits:new Map(), pendingKeys:new Map(),
 draftErrors:new Map(), mobileMarketOpen:false,
 history:{view:'recent',query:'',draft:'',loading:false,records:[],next:null,error:null,
  editor:null,mutation:null,announcement:'',mutationError:null,epoch:0},
 recovery:{phase:'pending',error:null}, selectionTouched:false
};
export function questionIdeas(item) {
 return marketOf(item)==='crypto' ? ['这个截止时点 BTC 现货有哪些可核对的价格资料？','这份快照缺哪些市场结构信息？']:
 ['公司利润和经营现金流能对照吗？','这份财报用的是什么口径和披露时间？'];
}
