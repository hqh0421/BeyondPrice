(() => {
  'use strict';
  const $root=document.getElementById('body');
  if(!$root)return;
  const zh=()=>document.documentElement.lang.toLowerCase().startsWith('zh');
  const t=(a,b)=>zh()?a:b;
  const esc=x=>String(x??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
  const nb=n=>Number.isSafeInteger(n)&&n>=0?new Intl.NumberFormat(zh()?'zh-CN':'en-US').format(n):'—';
  const names={openai_compatible:'OpenAI-compatible',ollama:'Ollama'};
  const endpoint='/api/v1/models/';
  async function req(path, data){
    const r=await fetch(endpoint+path,{method:data?'POST':'GET',mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',
      ...(data?{headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})});
    if(!r.ok){await r.body?.cancel().catch(()=>{});throw Error(String(r.status));}
    return r.json();
  }
  const select=(name, choices)=>'<select name="'+name+'">'+choices.map(([k,v])=>'<option value="'+k+'">'+esc(v)+'</option>').join('')+'</select>';
  function mount(root){
    root.dataset.modelMounted='true';root.classList.add('bp-live-pref','bp-model-prefs');
    root.innerHTML=
      '<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>'+t('模型配置','Model configuration')+'</h2><p>'+t('为后续投研配置模型。保存不会连接提供商，目前未用于投研。','Prepare a model for future research. Saving does not contact your provider or connect the research workspace.')+'</p></div></div>'+
      '<form data-model-form autocomplete="off" class="bp-model-form"><div class="bp-pref-fields">'+
      '<label>'+t('接口类型','API type')+select('provider',Object.entries(names))+'</label>'+
      '<label>'+t('模型 ID','Model ID')+'<input name="model" required maxlength="160" autocomplete="off" spellcheck="false"></label>'+
      '<label class="bp-model-url">'+t('API 基础地址','API base URL')+'<input name="endpoint" required type="url" maxlength="500" autocomplete="off" spellcheck="false" placeholder="https://api.example.com/v1"></label>'+
      '<label>'+t('凭据来源','Credential source')+select('credential',[['none',t('不使用密钥','No key')],['session',t('仅本次服务','Until service restart')],['environment',t('部署侧环境变量','Deployment environment')]])+'</label>'+
      '<label data-model-key-row hidden>API Key<input name="api_key" type="password" maxlength="1024" autocomplete="new-password" spellcheck="false"></label>'+
      '</div><p data-model-key-state></p><div class="bp-pref-actions"><button type="submit">'+t('保存模型配置','Save model settings')+'</button><button type="button" data-model-clear>'+t('清除配置','Clear profile')+'</button></div>'+
      '<p role="status" data-model-status></p></form></section>';
    const q=s=>root.querySelector(s), form=q('[data-model-form]'), fields=form.elements, status=q('[data-model-status]');
    const setStatus=s=>{if(root.isConnected)status.textContent=s;};
    let ready=false,busy=false,profile=null,keyConfigured=false;
    function keyState(){
      const session=fields.credential.value==='session';
      q('[data-model-key-row]').hidden=!session;
      fields.api_key.disabled=!session||busy||!ready;
      if(!session)fields.api_key.value='';
      q('[data-model-key-state]').textContent=fields.credential.value==='environment'?
        t('从部署环境读取 BP_MODEL_API_KEY。密钥不会展示。','Reads BP_MODEL_API_KEY from the deployment environment. The key is never displayed.') :
        session?t('密钥不写入磁盘或浏览器。更换接口地址、类型或模型后，请重新录入。','The key is never written to disk or browser storage. Re-enter it if you change the endpoint, API type, or model.') :
        t('适用于无需密钥的本机模型。','Use for a local model that does not require a key.');
      if(profile?.credential===fields.credential.value&&fields.credential.value!=='none')
        q('[data-model-key-state]').append(' '+(keyConfigured?t('当前已配置。','Currently configured.'):t('当前没有密钥。','No key is currently available.')));
    }
    function controls(){
      for(const f of form.querySelectorAll('input,select,button'))f.disabled=!ready||busy;
      q('[data-model-clear]').disabled=!profile||!ready||busy;
      keyState();
    }
    function paint(d){
      profile=d.profile;keyConfigured=d.key_configured===true;
      fields.provider.value=profile?.provider??'openai_compatible';
      fields.endpoint.value=profile?.endpoint??'';
      fields.model.value=profile?.model??'';
      fields.credential.value=profile?.credential??'none';
      fields.api_key.value='';ready=true;
    }
    async function settings(payload){
      if(busy)return;
      busy=true;controls();
      try{const out=await req('settings',payload);if(!root.isConnected)return;
        paint(out);
        setStatus(!payload?'':payload.action==='clear'?t('配置已清除。历史用量已保留。','Profile cleared. Usage history was kept.'):t('配置已保存，尚未连接模型。','Settings saved. No model connection was made.'));
      }catch(e){
        setStatus(e.message==='422'?t('配置无效。远程地址需使用 HTTPS；本机地址可以使用 HTTP。','Invalid settings. Use HTTPS for remote endpoints or HTTP for loopback only.'):t('未能确认操作，请刷新页面后重试。','Could not confirm the operation. Reload and retry.'));
      }finally{busy=false;controls();}
    }
    fields.credential.addEventListener('change',keyState);
    form.addEventListener('submit',ev=>{
      ev.preventDefault();
      if(!ready||busy)return;
      const api_key=fields.credential.value==='session'?fields.api_key.value:'';
      fields.api_key.value='';
      void settings({action:'save',provider:fields.provider.value,endpoint:fields.endpoint.value.trim(),
        model:fields.model.value.trim(),credential:fields.credential.value,api_key});
    });
    q('[data-model-clear]').addEventListener('click',()=>{if(profile&&ready&&!busy&&window.confirm(t('清除本机模型配置？用量记录会保留。','Clear the local model profile? Usage history is kept.')))void settings({action:'clear'});});
    controls();void settings();
  }
  function mountUsage(root){
    root.dataset.usageMounted='true';root.classList.add('bp-live-pref','bp-model-prefs');
    root.innerHTML=
      '<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>'+t('Token 用量','Token usage')+'</h2><p>'+t('最近 30 个 UTC 自然日，仅统计提供商实际回传的数据。','Last 30 UTC calendar days. Only provider-reported counts are included.')+'</p></div><button type="button" data-model-refresh>'+t('刷新','Refresh')+'</button></div>'+
      '<div data-model-usage class="bp-model-usage" aria-live="polite"></div></section>';
    const q=s=>root.querySelector(s);
    let refreshing=false;
    function metric(k,label,data){
      return '<div><small>'+label+'</small><b>'+nb(data[k])+'</b></div>';
    }
    function table(items,labels,first){
      return '<div class="bp-model-table"><table><thead><tr>'+labels.map(x=>'<th scope="col">'+x+'</th>').join('')+'</tr></thead><tbody>'+
        items.map(item=>'<tr><th scope="row">'+esc(first(item))+'</th><td>'+nb(item.calls)+'</td><td>'+nb(item.input_tokens)+'</td><td>'+nb(item.output_tokens)+'</td><td>'+nb(item.total_tokens)+'</td></tr>').join('')+'</tbody></table></div>';
    }
    async function usage(){
      if(refreshing)return;
      refreshing=true;const control=q('[data-model-refresh]'), pane=q('[data-model-usage]');control.disabled=true;pane.setAttribute('aria-busy','true');
      try{
        const view=await req('usage');if(!root.isConnected)return;
        if(view?.source!=='provider_reported'||!view.totals||!Array.isArray(view.daily)||!Array.isArray(view.models))throw Error();
        const {totals,daily,models}=view;
        const calls=t('有用量回执的调用','Calls with usage'), input=t('输入 Token','Input tokens'), output=t('输出 Token','Output tokens'), total=t('总 Token','Total tokens');
        if(totals.calls===0){pane.innerHTML='<p class="bp-model-empty">'+t('暂无用量记录。投研目前未接入模型。','No usage recorded. Research is not connected to a model yet.')+'</p>';return;}
        pane.innerHTML='<div class="bp-model-metrics">'+metric('calls',calls,totals)+metric('input_tokens',input,totals)+metric('output_tokens',output,totals)+metric('total_tokens',total,totals)+'</div>'+
          '<p>'+t('字段回传次数（输入 / 输出 / 总量）：','Calls reporting each field (input / output / total): ')+' '+[totals.input_reported,totals.output_reported,totals.total_reported].map(nb).join(' / ')+'. '+t('缺失字段不记为零，也不推算总量。','Missing values are not counted as zero or used to estimate a total.')+'</p>'+
          '<h3>'+t('按日','By day')+'</h3>'+table(daily,[t('日期（UTC）','Date (UTC)'),calls,input,output,total],d=>d.day_utc)+
          '<h3>'+t('按模型（最多 12 项）','By model (up to 12)')+'</h3>'+table(models,[t('模型','Model'),calls,input,output,total],d=>(names[d.provider]??d.provider)+' · '+d.model);
      }catch{pane.textContent=t('Token 用量暂不可读。','Token usage is temporarily unavailable.');}
      finally{refreshing=false;control.disabled=false;pane.removeAttribute('aria-busy');}
    }
    q('[data-model-refresh]').addEventListener('click',usage);
    void usage();
  }
  const find=()=>{
    $root.querySelectorAll('[data-model-settings]:not([data-model-mounted])').forEach(mount);
    $root.querySelectorAll('[data-model-usage-panel]:not([data-usage-mounted])').forEach(mountUsage);
  };
  new MutationObserver(find).observe($root,{subtree:true,childList:true});find();
})();
