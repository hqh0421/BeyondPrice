(() => {
  'use strict';
  const $root=document.getElementById('body');
  if(!$root)return;
  const zh=()=>document.documentElement.lang.toLowerCase().startsWith('zh');
  const t=(a,b)=>zh()?a:b;
  const esc=x=>String(x??'').replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
  const nb=n=>Number.isSafeInteger(n)&&n>=0?new Intl.NumberFormat(zh()?'zh-CN':'en-US').format(n):'—';
  const names={openai_compatible:t('兼容 OpenAI 接口','OpenAI-compatible'),ollama:'Ollama',codex_cli:t('Codex CLI（本机）','Codex CLI (local)'),agy_cli:t('Antigravity CLI（本机 agy）','Antigravity CLI (local agy)'),codebuddy_cli:t('CodeBuddy CLI（本机）','CodeBuddy CLI (local)')};
  const cliEndpoints={codex_cli:'cli://codex',agy_cli:'cli://agy',codebuddy_cli:'cli://codebuddy'};
  const isCli=p=>Object.hasOwn(cliEndpoints,p);
  const endpoint='/api/v1/models/';
  async function req(path, data){
    const r=await fetch(endpoint+path,{method:data?'POST':'GET',mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',
      signal:AbortSignal.timeout(data?25000:10000),
      ...(data?{headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})});
    if(!r.ok){await r.body?.cancel().catch(()=>{});throw Error(String(r.status));}
    return r.json();
  }
  const select=(name, choices)=>'<select name="'+name+'">'+choices.map(([k,v])=>'<option value="'+k+'">'+esc(v)+'</option>').join('')+'</select>';
  function mount(root){
    root.dataset.modelMounted='true';root.classList.add('bp-live-pref','bp-model-prefs');
    const text=(a,b)=>esc(t(a,b));
    const issue={
      unchecked:t('未主动验证（可直接调用）','Not tested (can still be used)'),available:t('已收到模型回复','Model reply received'),
      model_not_found:t('服务找不到这个模型 ID','The service did not recognize this model ID'),
      auth_failed:t('认证失败，检查密钥或授权','Authentication failed; check key or permissions'),
      unsupported:t('回复格式不兼容，检查接口类型','Incompatible reply; check the API type'),
      unreachable:t('无法连接服务，检查网络或 HTTPS','Could not reach the service; check network or HTTPS'),
      endpoint_error:t('模型暂不可用，请检查连接设置','Model unavailable. Check connection settings.'),
      timeout:t('生成验证超时，模型未返回可用回复','Generation check timed out without a usable reply'),
      empty_response:t('服务未返回可用的正文','The service returned no usable assistant text'),
      blocked:t('此地址或凭据来源不允许自动检测','Endpoint or credential cannot be probed'),
      dns_fake_ip:t('DNS 返回虚拟地址；未发送测试请求','DNS returned a virtual address; no test request was sent'),
      dns_unavailable:t('模型域名解析失败；未发送测试请求','Model DNS resolution failed; no test request was sent'),
      missing_key:t('当前没有可用密钥','No usable key configured'),
      rate_limited:t('服务限流，稍后重试','Rate limited; retry later'),
      cli_disabled:t('本机 CLI 模型未启用（仅原生 Python 模式设 BP_ENABLE_LOCAL_CLI_MODELS=1 可用）','Local CLI models are disabled (native host requires BP_ENABLE_LOCAL_CLI_MODELS=1)'),
      cli_not_found:t('未在允许路径或 PATH 中找到对应本机 CLI 可执行文件','Local CLI executable was not found in the allowed paths or PATH'),
    };
    const label=(name,title,input,cls='')=>'<label'+(cls?' class="'+cls+'"':'')+(name==='api_key'?' data-model-key-row hidden':'')+'>'+title+input+'<small id="model-error-'+name+'" class="bp-field-error" hidden></small></label>';
    const required=n=>' aria-required="true" aria-describedby="model-error-'+n+'"';
    root.innerHTML=
      '<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>'+text('模型配置','Model configuration')+'</h2><p>'+text('新增模型、更换连接或密钥、主动验证时，可能会发送简短测试消息并产生费用。智枢只核对模型目录。仅修改名称、DNS 或容量上限不会触发测试。测试不会发送研究问题、附件或账户资料。','Adding a model, changing its connection or key, or running a check may send a short test and incur charges. Zhishu only checks its catalog. Name, DNS or limit changes alone do not trigger tests. Tests exclude research questions, attachments and account data.')+'</p></div><div class="bp-pref-actions"><button type="button" data-model-zhishu>'+text('接入智枢','Connect Zhishu')+'</button><button type="button" data-model-add>'+text('＋ 添加模型','+ Add model')+'</button></div></div>'+
      '<div data-model-list class="bp-model-list" aria-label="'+text('已保存模型','Saved models')+'"></div>'+
      '<form data-model-form autocomplete="off" class="bp-model-form" novalidate><h3 data-model-editor-title></h3><div class="bp-pref-fields">'+
      label('label',text('显示名称（选填）','Display name (optional)'),'<input name="label" maxlength="80" autocomplete="off">')+
      label('provider',text('接口类型','API type'),select('provider',Object.entries(names)))+
      label('model',text('模型 ID','Model ID'),'<input name="model" required maxlength="160" autocomplete="off" spellcheck="false"'+required('model')+'>')+
      label('endpoint',text('接口基础地址','API base URL'),'<input name="endpoint" required type="url" maxlength="500" autocomplete="off" spellcheck="false" placeholder="https://api.example.com/v1"'+required('endpoint')+'>','bp-model-url')+
      label('credential',text('凭据来源','Credential source'),select('credential',[['none',t('不使用密钥','No key')],['session',t('仅本次服务','Until service restart')],['vault',t('加密保存到本机','Save encrypted on this device')],['environment',t('部署侧环境变量','Deployment environment')]]))+
      label('context_window',text('模型最大上下文（词元）','Model context window (tokens)'),'<input name="context_window" type="number" min="1024" max="16777216" step="1" placeholder="'+text('未知 / 自动','Unknown / Auto')+'">')+
      label('max_output_tokens',text('模型最大输出（词元）','Model max output (tokens)'),'<input name="max_output_tokens" type="number" min="64" max="262144" step="1" placeholder="'+text('未知','Unknown')+'">')+
      '<small class="bp-model-url sub">'+text('请按服务商确认的上限填写。留空表示未知；连接测试不验证容量上限。','Enter the limits confirmed by your provider. Leave blank if unknown; connection tests do not verify capacity.')+'</small>'+
      label('api_key','API Key','<input name="api_key" type="password" maxlength="1024" autocomplete="new-password" spellcheck="false" aria-describedby="model-error-api_key">')+
      '<label class="bp-model-url bp-model-dns"><span><input type="checkbox" name="public_dns"> '+text('使用公网 DNS 直连（仅公网 HTTPS 模型域名）','Use public DNS direct connection (public HTTPS model hostname only)')+'</span><small>'+text('将当前域名发送至 Google Public DNS；不发送密钥或问题，仍校验公网地址和原域名 TLS 证书。仅在确认服务为公网且系统 DNS 返回虚拟地址时启用。','Sends only this hostname to Google Public DNS; no key or question. Public addresses and original-host TLS remain checked. Enable only for a confirmed public service when system DNS returns a proxy address.')+'</small><small data-model-dns-environment hidden>'+text('部署侧凭据可能在产品之外轮换，仅部署侧精确域名允许清单可启用公网 DNS；此配置选项不可用。','Deployment credentials may rotate outside the product. Only the deployment exact-host allowlist can enable public DNS; this option is unavailable.')+'</small><small data-model-dns-deployment hidden>'+text('部署已允许此域名公网 DNS；取消勾选不关闭部署侧策略。','Deployment policy already enables public DNS for this hostname; clearing the checkbox does not change that policy.')+'</small></label>'+
      '</div><p class="sub" data-model-cli-state hidden></p><p class="sub">'+text('智枢连接测试仅查询可用模型，不发起推理。','Zhishu connection tests list available models without inference.')+'</p><p data-model-key-state></p><div class="bp-pref-actions"><button type="submit">'+text('保存配置','Save settings')+'</button><button type="button" data-model-test>'+text('验证已保存模型','Test saved model')+'</button><button type="button" data-model-default>'+text('设为默认','Set default')+'</button><button type="button" data-model-clear>'+text('移除模型','Remove model')+'</button></div>'+
      '</form><p role="status" class="bp-model-status" data-model-status></p></section>';
    const q=s=>root.querySelector(s), form=q('[data-model-form]'), fields=form.elements, status=q('[data-model-status]'), list=q('[data-model-list]');
    let ready=false,busy=false,profiles=[],defaultId=null,selected=null,vaultState='disabled',localCli={enabled:false,container:false,providers:{}};
    const active=()=>profiles.find(p=>p.id===selected);
    const validId=id=>typeof id==='string'&&/^[A-Za-z0-9_-]{1,80}$/.test(id);
    const setStatus=s=>{if(root.isConnected)status.textContent=s;};
    function error(name,message=''){
      const field=fields.namedItem(name), out=q('#model-error-'+name);
      if(!field||!out)return;
      out.textContent=message;out.hidden=!message;
      if(message)field.setAttribute('aria-invalid','true');else field.removeAttribute('aria-invalid');
    }
    function keyState(){
      const cli=isCli(fields.provider.value);
      if(cli){
        fields.endpoint.value=cliEndpoints[fields.provider.value];
        fields.endpoint.readOnly=true;
        fields.credential.value='none';
        fields.credential.disabled=true;
        fields.public_dns.checked=false;
        fields.public_dns.disabled=true;
        if(!fields.model.value.trim())fields.model.value='default';
      }else{
        fields.endpoint.readOnly=false;
        if(Object.values(cliEndpoints).includes(fields.endpoint.value))fields.endpoint.value='';
      }
      const cliBox=q('[data-model-cli-state]');
      cliBox.hidden=!cli;
      if(cli){
        const info=localCli?.providers?.[fields.provider.value];
        cliBox.textContent=localCli?.container
          ? t('当前为容器运行环境，已按安全边界禁用本机 CLI 模型；仅原生 Python 本机运行并显式设置 BP_ENABLE_LOCAL_CLI_MODELS=1 时可用。','Local CLI models are blocked inside containers. Run natively on the host with BP_ENABLE_LOCAL_CLI_MODELS=1.')
          : !localCli?.enabled
          ? t('本机 CLI 模型默认关闭。原生运行请设置环境变量 BP_ENABLE_LOCAL_CLI_MODELS=1（可选配 BP_CODEX_CLI_PATH / BP_AGY_CLI_PATH / BP_CODEBUDDY_CLI_PATH 白名单路径）。模型 ID 填 default 使用该 CLI 默认模型。','Local CLI models are off by default. Set BP_ENABLE_LOCAL_CLI_MODELS=1 natively (and optional BP_*_CLI_PATH). Use "default" as Model ID for the CLI default model.')
          : info?.available
          ? t('已检测到本机 CLI（免填 HTTP API Key，仅本机只读非交互调用，不向子进程透传 BeyondPrice 密钥）。模型 ID 填 default 使用 CLI 默认模型。','Local CLI detected (no HTTP API key needed; runs read-only non-interactively without BeyondPrice secrets). Use "default" for the CLI default model.')
          : t('本机 CLI 模式已开启，但未在允许目录或 PATH 中找到该 CLI 可执行文件。','Local CLI mode is enabled, but this CLI executable was not found in allowed paths or PATH.');
      }
      const encrypted=fields.credential.value==='vault', session=fields.credential.value==='session', deployment=fields.credential.value==='environment';
      fields.public_dns.disabled=!ready||busy||deployment||cli;
      if(deployment||cli)fields.public_dns.checked=false;
      q('[data-model-dns-environment]').hidden=!deployment;
      fields.credential.querySelector('[value=vault]').disabled=vaultState!=='ready';
      q('[data-model-key-row]').hidden=cli||!(session||encrypted);
      fields.api_key.disabled=cli||!(session||encrypted)||busy||!ready||encrypted&&vaultState!=='ready';
      if(cli||(!session&&!encrypted)){fields.api_key.value='';error('api_key');}
      q('[data-model-key-state]').textContent=cli?
        t('本机 CLI 复用你已完成的本机命令行登录态，BeyondPrice 不读取或保存其凭据。','Local CLI reuses your existing local CLI sign-in; BeyondPrice does not read or store its credentials.') :
        fields.credential.value==='environment'?
        t('部署侧密钥只用于已指定的可信地址，不会显示。','Deployment key is used only for its pinned trusted endpoint and is never shown.') :
        encrypted?(vaultState==='ready'?t('保存时在本机加密，重启可恢复。已存密钥不回填。更换接口、类型或模型时须重新录入。','Saved keys survive restarts and are never shown. Re-enter it if the endpoint, API type, or model changes.'):t('本机加密库未启用或无法解锁；已保存的密钥不会被显示。','The local vault is unavailable or locked. Saved keys are never displayed.')):
        session?t('密钥不写入磁盘或浏览器。更换地址或模型后需重新录入。','The key is not stored on disk or in the browser. Re-enter it when changing the endpoint or model.') :
        t('适用于无需密钥的服务。','Use with a service that does not require a key.');
      if(!cli&&active()?.credential===fields.credential.value&&fields.credential.value!=='none')
        q('[data-model-key-state]').append(' '+(active().key_configured?t('当前已配置。','Currently configured.'):t('当前没有密钥。','No key is currently available.')));
    }
    function controls(){
      const a=active();
      for(const f of form.querySelectorAll('input,select,button'))f.disabled=!ready||busy;
      q('[data-model-add]').disabled=!ready||busy;
      q('[data-model-test]').disabled=!ready||busy||!a;
      q('[data-model-clear]').disabled=!ready||busy||!a;
      q('[data-model-default]').disabled=!ready||busy||!a||a.id===defaultId;
      list.querySelectorAll('button').forEach(x=>x.disabled=busy);
      keyState();
    }
    const checkedLabel=p=>p?.gateway_catalog_verified===true?t('智枢目录已验证','Zhishu catalog verified'):(issue[p?.check?.status]||issue.unchecked);
    function cards(){
      list.replaceChildren();
      if(!profiles.length){
        const p=document.createElement('p');p.className='sub';p.textContent=ready?t('还没有已保存的模型。','No saved models yet.'):t('正在检查本机配置…','Loading local profiles…');list.append(p);return;
      }
      for(const p of profiles){
        const b=document.createElement('button');b.type='button';b.className='bp-model-choice';b.dataset.modelId=p.id;b.setAttribute('aria-pressed',String(p.id===selected));
        const name=document.createElement('strong');name.textContent=p.label||p.model;
        const detail=document.createElement('small');detail.textContent=(p.id===defaultId?t('默认 · ','Default · '):'')+checkedLabel(p)+(p.gateway_catalog_verified===true?' · '+(p.gateway_stream?t('流式','Streaming'):t('非流式','Non-streaming'))+' · '+String(p.gateway_max_output_tokens)+' tokens':'')+(p.check?.checked_at?' · '+window.BPDisplay.time(p.check.checked_at):'');
        b.append(name,detail);list.append(b);
      }
    }
    function open(id){
      selected=id;const p=active();
      q('[data-model-editor-title]').textContent=p?t('编辑模型','Edit model'):t('添加模型','Add model');
      fields.label.value=p?.label??'';fields.provider.value=p?.provider??'openai_compatible';fields.endpoint.value=p?.endpoint??'';fields.model.value=p?.model??'';
      fields.context_window.value=p?.context_window??'';fields.max_output_tokens.value=p?.max_output_tokens??'';
      fields.public_dns.checked=p?.public_dns===true;
      q('[data-model-dns-deployment]').hidden=p?.public_dns_deployment!==true;
      fields.credential.value=p?.credential??(vaultState==='ready'?'vault':'none');fields.api_key.value='';
      for(const k of ['label','model','endpoint','api_key','context_window','max_output_tokens'])error(k);
      cards();controls();
    }
    function load(r,payload){
      if(!Array.isArray(r.profiles)||!r.profiles.every(p=>validId(p?.id)&&typeof p.model==='string'))throw Error();
      vaultState=['ready','locked'].includes(r.vault_state)?r.vault_state:'disabled';
      localCli=r.local_cli&&typeof r.local_cli==='object'?r.local_cli:{enabled:false,container:false,providers:{}};
      profiles=r.profiles;defaultId=r.default_id;ready=true;
      const choice=payload?.action==='save'?(r.last_saved_id||payload.id||selected||defaultId):payload?.action==='delete'?(profiles.find(p=>p.id===defaultId)?.id||profiles[0]?.id||null):payload?selected:defaultId||profiles[0]?.id||null;
      open(choice);
    }
    async function settings(payload){
      if(busy)return;
      busy=true;controls();
      if(payload?.action==='save'||payload?.action==='test')setStatus(t('正在保存或验证模型配置…','Saving or testing model settings…'));
      try{
        const out=await req('settings',payload);if(!root.isConnected)return;
        load(out,payload);
        if(payload&&payload.action!=='test')document.dispatchEvent(new Event('bp:model-profiles-changed'));
        setStatus(!payload?'':payload.action==='save'?t('配置已保存。','Settings saved. ')+checkedLabel(active()):
          payload.action==='test'?checkedLabel(active()):
          payload.action==='select'?t('已设为默认。','Default model updated.'):t('已移除。历史用量保留。','Model removed. Usage history was kept.'));
      }catch(e){
        setStatus(e.message==='422'?t('配置未保存。请检查地址、模型 ID，或确认没有超过模型配置数量限制。','Not saved. Check endpoint, model ID, or your profile limit.'):t('未能确认操作，请稍后再试。','Could not confirm the operation. Try again.'));
      }finally{busy=false;controls();}
    }
    function validate(){
      const provider=fields.provider.value, cli=isCli(provider);
      const model=fields.model.value.trim(), endpoint=cli?cliEndpoints[provider]:fields.endpoint.value.trim(), problems={};
      if(!model)problems.model=cli?t('请输入模型 ID，或填 default 使用该 CLI 默认模型。','Enter a model ID, or "default" for the CLI default model.'):t('请输入服务商提供的模型 ID。','Enter the exact model ID from your provider.');
      if(!cli){
        try{
          const u=new URL(endpoint);
          const local=['localhost','127.0.0.1','[::1]'].includes(u.hostname);
          if(u.username||u.password||u.search||u.hash||!(u.protocol==='https:'||local&&u.protocol==='http:'))throw Error();
        }catch{problems.endpoint=endpoint?t('请输入 HTTPS 地址；本机接口可用 HTTP。不要带密钥、参数或锚点。','Use HTTPS, or HTTP for a loopback endpoint. Omit credentials, query and fragment.') : t('请输入接口基础地址。','Enter the API base URL.');}
      }
      const cap=(name,min,max)=>{const raw=fields.namedItem(name).value;if(!raw)return null;const n=Number(raw);if(!Number.isSafeInteger(n)||n<min||n>max)problems[name]=t('请输入有效的整数上限。','Enter a valid integer limit.');return n;};
      const context_window=cap('context_window',1024,16777216),max_output_tokens=cap('max_output_tokens',64,262144);
      if(context_window!==null&&max_output_tokens!==null&&max_output_tokens>=context_window)problems.max_output_tokens=t('最大输出必须小于上下文窗口。','Maximum output must be smaller than the context window.');
      for(const k of ['model','endpoint','context_window','max_output_tokens'])error(k,problems[k]);
      const first=Object.keys(problems)[0];
      if(first){fields.namedItem(first).focus();return null;}
      return {model,endpoint,context_window,max_output_tokens};
    }
    ['model','endpoint','api_key','context_window','max_output_tokens'].forEach(k=>fields.namedItem(k).addEventListener('input',()=>error(k)));
    for(const k of ['provider','endpoint','model','api_key'])fields.namedItem(k).addEventListener(k==='provider'?'change':'input',()=>{fields.public_dns.checked=false;if(k==='endpoint')q('[data-model-dns-deployment]').hidden=true;if(k==='provider')keyState();});
    for(const k of ['provider','endpoint','model'])fields.namedItem(k).addEventListener(k==='provider'?'change':'input',()=>{fields.context_window.value='';fields.max_output_tokens.value='';});
    fields.credential.addEventListener('change',()=>{fields.public_dns.checked=false;keyState();});
    list.addEventListener('click',e=>{const b=e.target.closest('[data-model-id]');if(!busy&&b){open(b.dataset.modelId);list.querySelector('[aria-pressed=true]')?.focus();setStatus('');}});
    q('[data-model-zhishu]').addEventListener('click',()=>{if(!busy&&ready){open(null);fields.label.value=t('智枢本机网关','Zhishu local gateway');fields.provider.value='openai_compatible';fields.endpoint.value='http://127.0.0.1:18887/v1';fields.credential.value=vaultState==='ready'?'vault':'session';fields.context_window.value='';fields.max_output_tokens.value='';keyState();setStatus(t('请输入智枢中启用的模型 ID 和 API 密钥。保存时只核对模型，不发起推理。','Enter an enabled model ID and API key from Zhishu. Saving checks the model without inference.'));fields.model.focus();}});
    q('[data-model-add]').addEventListener('click',()=>{if(!busy){open(null);setStatus('');fields.label.focus();}});
    form.addEventListener('submit',ev=>{
      ev.preventDefault();if(!ready||busy)return;
      const v=validate();if(!v)return;
      const cli=isCli(fields.provider.value);
      const mode=cli?'none':fields.credential.value;
      if(mode==='vault'&&vaultState!=='ready'){setStatus(t('本机加密库不可用，未保存。','The vault is unavailable; nothing was saved.'));return;}
      const api_key=['session','vault'].includes(mode)?fields.api_key.value:'';
      fields.api_key.value='';
      void settings({action:'save',id:selected,label:fields.label.value.trim(),provider:fields.provider.value,...v,credential:mode,api_key,public_dns:cli?false:fields.public_dns.checked});
    });
    q('[data-model-test]').addEventListener('click',()=>{if(active()&&!busy)void settings({action:'test',id:selected});});
    q('[data-model-default]').addEventListener('click',()=>{if(active()&&!busy)void settings({action:'select',id:selected});});
    q('[data-model-clear]').addEventListener('click',()=>{if(active()&&!busy&&window.confirm(t('移除此模型？用量记录会保留。','Remove this model? Usage history is kept.')))void settings({action:'delete',id:selected});});
    open(null);void settings();
  }
  function mountUsage(root){
    root.dataset.usageMounted='true';root.classList.add('bp-live-pref','bp-model-prefs');
    root.innerHTML=
      '<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>'+t('词元用量','Token usage')+'</h2><p>'+t('最近 30 个 UTC 自然日，仅统计提供商实际回传的数据。','Last 30 UTC calendar days. Only provider-reported counts are included.')+'</p></div><button type="button" data-model-refresh>'+t('刷新','Refresh')+'</button></div>'+
      '<p class="sub" role="status" data-usage-status></p><div data-model-usage class="bp-model-usage" aria-live="polite"></div></section>';
    const q=s=>root.querySelector(s);
    let refreshing=false,confirmed=false,fingerprint="";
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
        q('[data-usage-status]').textContent='';
        const key=JSON.stringify(view);if(confirmed&&key===fingerprint)return;
        confirmed=true;fingerprint=key;
        const {totals,daily,models}=view;
        const calls=t('有用量回执的调用','Calls with usage'), input=t('输入词元','Input tokens'), output=t('输出词元','Output tokens'), total=t('总词元','Total tokens');
        if(totals.calls===0){pane.innerHTML='<p class="bp-model-empty">'+t('暂无用量记录。','No usage recorded yet.')+'</p>';return;}
        const selected=pane.querySelector('[data-section-tab][aria-selected="true"]')?.dataset.sectionTab;
        pane.innerHTML='<div class="bp-model-metrics">'+metric('calls',calls,totals)+metric('input_tokens',input,totals)+metric('output_tokens',output,totals)+metric('total_tokens',total,totals)+'</div>'+
          '<p>'+t('字段回传次数（输入 / 输出 / 总量）：','Calls reporting each field (input / output / total): ')+' '+[totals.input_reported,totals.output_reported,totals.total_reported].map(nb).join(' / ')+'. '+t('缺失字段不记为零，也不推算总量。','Missing values are not counted as zero or used to estimate a total.')+'</p>'+
          window.BPPageSections.render('usage',t('用量明细分类','Usage breakdown'),[
           ['daily',t('按日','By day'),table(daily,[t('日期（UTC）','Date (UTC)'),calls,input,output,total],d=>d.day_utc)],
           ['models',t('按模型','By model'),'<p class="sub">'+t('最多显示 12 项。','Shows up to 12 models.')+'</p>'+table(models,[t('模型','Model'),calls,input,output,total],d=>(Object.hasOwn(names,d.provider)?names[d.provider]:t('未知','Unknown'))+' · '+d.model)],
          ],selected);
       }catch{if(root.isConnected)q('[data-usage-status]').textContent=confirmed?t('暂时无法刷新，保留上次用量。','Refresh unavailable; showing last confirmed usage.'):t('暂时无法读取用量。','Token usage is temporarily unavailable.');}
      finally{refreshing=false;control.disabled=false;pane.removeAttribute('aria-busy');}
    }
    q('[data-model-refresh]').addEventListener('click',usage);
    window.BPLocalRead(root,usage);
  }
  const find=()=>{
    $root.querySelectorAll('[data-model-settings]:not([data-model-mounted])').forEach(mount);
    $root.querySelectorAll('[data-model-usage-panel]:not([data-usage-mounted])').forEach(mountUsage);
  };
  new MutationObserver(find).observe($root,{subtree:true,childList:true});find();
})();
