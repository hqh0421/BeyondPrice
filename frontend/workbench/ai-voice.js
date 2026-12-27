'use strict';

window.MakeResearchVoice = function ({question, onInsert} = {}) {
  const t = window.BPDisplay.tr;
  const base = '/api/v1/ai-voice', outputRate = 16000, maxSeconds = 30;
  const node = document.createElement('div'), button = document.createElement('button'), status = document.createElement('p');
  const preview = document.createElement('p');
  preview.className = 'bp-voice-preview';preview.hidden=true;
  node.className = 'bp-voice';
  button.type = 'button'; button.className = 'bp-voice-button';
  status.className = 'bp-voice-status'; status.setAttribute('role','status');
  const icon = document.createElementNS('http://www.w3.org/2000/svg','svg');
  icon.setAttribute('viewBox','0 0 24 24'); icon.setAttribute('aria-hidden','true');
  const path = document.createElementNS(icon.namespaceURI,'path');
  icon.append(path); button.append(icon); node.append(button,status);

  const mic = 'M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0zM5 11v1a7 7 0 0 0 14 0v-1M12 19v3m-3 0h6';
  const square = 'M7 7h10v10H7z';
  let active = null, busy = false, notice = 0;
  function say(message, hold) {
    clearTimeout(notice);
    status.textContent = message;
    if (hold) notice = setTimeout(() => {status.textContent = '';}, hold);
  }
  function paint() {
    const state = active?.state ?? 'idle';
    node.dataset.state = state;
    const title = ({
      idle:t('语音输入','Voice input'),
      starting:t('取消启动录音','Cancel microphone setup'),
      recording:t('停止录音并转写','Stop recording and transcribe'),
      finishing:t('正在停止录音','Stopping recording'),
      ready:t('转写刚才的录音','Transcribe the recording'),
      submitting:t('正在本机转写','Transcribing locally')
    })[state];
    button.disabled = busy || ['finishing','submitting'].includes(state);
    button.setAttribute('aria-label',title); button.title = title;
    path.setAttribute('d',state === 'recording' ? square : mic);
  }
  function valid(session) { return active === session && node.isConnected && !document.hidden && !busy; }
  function closeAudio(session) {
    clearTimeout(session.limitTimer);clearTimeout(session.flushTimer);
    for (const track of session.stream?.getTracks() ?? []) track.stop();
    session.stream = null;
    if (session.capture) {session.capture.port.onmessage = null;session.capture.onprocessorerror = null;session.capture.disconnect();}
    session.source?.disconnect();session.silence?.disconnect();
    if (session.audio && session.audio.state !== 'closed') void session.audio.close().catch(() => {});
    session.capture = session.source = session.silence = session.audio = null;
  }
  function finish(session, message = '') {
    if (active !== session) return;
    active = null;session.abort.abort();closeAudio(session);
    cancelStream(session);preview.hidden=true;preview.replaceChildren();
    session.observe?.disconnect();session.frames.length = 0;
    window.removeEventListener('pagehide', stop);document.removeEventListener('visibilitychange', session.visibility);
    paint();say(message, message ? 5500 : 0);
  }
  function stop() {
    if (active) finish(active);
    else say('');
  }

  // Export only a short 16 kHz mono PCM16 WAV. Weighted averaging before
  // downsampling keeps exact time alignment for 44.1 and 48 kHz inputs.
  function encode(session, state, count, out, byteOffset=0) {
    const ratio=session.rate/outputRate;
    for(let i=0;i<count;i++){
      const start=state.out*ratio,end=(state.out+1)*ratio;
      let total=0;
      for(let cursor=start;cursor<end;){
        while(state.index<Math.floor(cursor)){
          if(++state.offset===session.frames[state.block]?.length){state.block++;state.offset=0;}
          state.index++;
        }
        const next=Math.min(end,Math.floor(cursor)+1);
        total+=(session.frames[state.block]?.[state.offset]??0)*(next-cursor);cursor=next;
      }
      const level=Math.max(-1,Math.min(1,total/ratio));
      out.setInt16(byteOffset+i*2,Math.round(level*(level<0?32768:32767)),true);
      state.out++;
    }
  }
  const cursor=()=>({block:0,offset:0,index:0,out:0});
  function wav(session) {
    const count = Math.min(outputRate * maxSeconds, Math.floor(session.sampleCount * outputRate / session.rate));
    const pcm = new Uint8Array(44 + 2 * count), header = new DataView(pcm.buffer);
    const label = (at, text) => {for(let i=0;i<text.length;i++) header.setUint8(at+i,text.charCodeAt(i));};
    label(0,'RIFF');header.setUint32(4,pcm.length-8,true);label(8,'WAVE');label(12,'fmt ');
    header.setUint32(16,16,true);header.setUint16(20,1,true);header.setUint16(22,1,true);
    header.setUint32(24,outputRate,true);header.setUint32(28,outputRate*2,true);
    header.setUint16(32,2,true);header.setUint16(34,16,true);label(36,'data');header.setUint32(40,count*2,true);
    encode(session,cursor(),count,header,44);
    return pcm;
  }

  function streamPost(session, path, body, contentType, timeout) {
    return fetch(base+'/stream/'+path,{
      method:'POST',mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',
      ...(body!==undefined?{body}:{}),...(contentType?{headers:{'Content-Type':contentType}}:{}),
      signal:AbortSignal.any([session.abort.signal,AbortSignal.timeout(timeout)])
    }).then(async r=>{if(!r.ok)throw Error('VOICE_STREAM_FAILED');return r.json();});
  }
  function cancelStream(session) {
    const id=session.streamId;session.streamId=null;
    if(!id)return;
    void fetch(base+'/stream/'+id+'/cancel',{method:'POST',mode:'same-origin',credentials:'same-origin',
      redirect:'error',cache:'no-store',keepalive:true,signal:AbortSignal.timeout(2500)}).catch(()=>{});
  }
  function showPartial(text){
    if(typeof text!=='string'||!text.trim())return;
    const draft=text.trim().slice(0,500);
    preview.textContent=t('实时预览：','Live preview: ')+draft;
    preview.hidden=false;
  }
  function streamFallback(session) {
    session.streamFailed=true;cancelStream(session);
    preview.hidden=true;preview.replaceChildren();
    if(active===session&&session.state==='recording')say(session.batch?
      t('实时预览暂不可用，停录后会完成转写。','Live preview unavailable. Transcription will finish after recording.'):
      t('实时转写已中断。','Live transcription was interrupted.'));
  }
  function pumpStream(session) {
    if(!valid(session)||session.streamFailed||session.streamJob||!session.streaming)return;
    if(!session.streamId&&session.streamFinal)return;
    session.streamJob=(async()=>{
      if(!session.streamId){
        const started=await streamPost(session,'start','{}','application/json',7000);
        if(typeof started?.id!=='string'||!/^[a-zA-Z0-9_-]{16,80}$/.test(started.id))throw Error('VOICE_STREAM_FAILED');
        session.streamId=started.id;
        if(!valid(session)||session.streamFailed){cancelStream(session);return;}
      }
      while(valid(session)&&session.streamId){
        const left=Math.floor(session.sampleCount*outputRate/session.rate)-session.pcm.out;
        if(left<(session.draining?1:4000))return;
        const count=Math.min(left,12000), chunk=new ArrayBuffer(count*2);
        encode(session,session.pcm,count,new DataView(chunk));
        const data=await streamPost(session,session.streamId+'/chunk',chunk,'application/octet-stream',4500);
        if(valid(session)){if(typeof data?.text==='string'&&data.text.trim())session.partial=data.text;showPartial(data?.text);}
      }
    })().catch(()=>{if(valid(session))streamFallback(session);}).finally(()=>{session.streamJob=null;});
  }
  async function streamFinish(session){
    if(!session.streaming||session.streamFailed)return '';
    if(!session.streamId){session.streamFailed=true;return '';}
    // Finish the trailing samples if possible, but don't delay the offline fallback on a stalled stream.
    let waitTimer;
    const timeout=new Promise(resolve=>{waitTimer=setTimeout(resolve,1800,'timeout');});
    session.draining=true;pumpStream(session);
    const drained=await Promise.race([session.streamJob,timeout]);clearTimeout(waitTimer);
    if(drained==='timeout'){const last=session.partial;streamFallback(session);return last??'';}
    if(!valid(session)||!session.streamId)return session.partial??'';
    const id=session.streamId;
    try{
      const data=await streamPost(session,id+'/finish',undefined,undefined,2400);
      session.streamId=null;session.streamFinal=true;
      return typeof data?.text==='string'&&data.text.trim()?data.text:session.partial??'';
    }catch{const last=session.partial;streamFallback(session);return last??'';}
  }

  function insert(text) {
    if (!question?.isConnected || question.readOnly || question.disabled) return false;
    const start = question.selectionStart ?? question.value.length, end = question.selectionEnd ?? start;
    const raw = String(text).replace(/\u0000/g,'').trim();
    const left = /[\p{Script=Latin}\p{N}]$/u.test(question.value.slice(0,start)) && /^[\p{Script=Latin}\p{N}]/u.test(raw) ? ' ' : '';
    const right = /[\p{Script=Latin}\p{N}]$/u.test(raw) && /^[\p{Script=Latin}\p{N}]/u.test(question.value.slice(end)) ? ' ' : '';
    const room = question.maxLength >= 0 ? question.maxLength - question.value.length + end - start : raw.length + 2;
    let value=(left+raw+right).slice(0,Math.max(0,room)).replace(/[\uD800-\uDBFF]$/u,'');
    if(!value.trim())return false;
    question.setRangeText(value,start,end,'end');question.focus({preventScroll:true});
    question.dispatchEvent(new Event('input',{bubbles:true}));
    onInsert?.(value);
    return true;
  }

  async function transcribe(session) {
    if (!valid(session)) {finish(session);return;}
    if (session.sampleCount < session.rate/6) {finish(session,t('录音太短，请重试。','Recording is too short. Try again.'));return;}
    session.state = 'submitting';paint();say(t('正在本机转写…','Transcribing locally…'));
    let liveText='';
    try {
      liveText=await streamFinish(session);
      if(!valid(session)){finish(session);return;}
      if(!session.batch)throw Error('VOICE_UNAVAILABLE');
      const audio = wav(session); session.frames.length = 0;
      const response = await fetch(base+'/transcribe',{
        method:'POST',mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',
        headers:{'Content-Type':'audio/wav'},body:audio,signal:AbortSignal.any([session.abort.signal,AbortSignal.timeout(75000)])
      });
      const data=await response.json();
      if(!response.ok)throw Error(data?.code??data?.error?.code??'VOICE_UNAVAILABLE');
      if(!valid(session)) {finish(session);return;}
      if(typeof data?.text!=='string'||!data.text.trim()){finish(session,t('没有识别到清楚的语音。','No clear speech was recognized.'));return;}
      const inserted = !document.querySelector('dialog:modal') && insert(data.text);
      finish(session,inserted?t('已放入问题草稿，未发送。','Added to the question draft. Nothing was sent.'):t('未写入草稿，请结束当前操作后重试。','Draft not updated. Finish the current action and try again.'));
    }catch(error){
      if(active!==session)return;
      const code=error?.name==='TimeoutError'?'VOICE_TIMEOUT':error?.message;
      if(['VOICE_TIMEOUT','VOICE_BUSY','VOICE_UNAVAILABLE','TypeError'].includes(error?.name==='TypeError'?'TypeError':code)
        &&liveText.trim()&&valid(session)&&!document.querySelector('dialog:modal')&&insert(liveText)){
        finish(session,t('已写入实时识别草稿。末段可能不完整，请核对后发送。','Live draft inserted. The ending may be incomplete; review before sending.'));return;
      }
      const message=({
        VOICE_TIMEOUT:t('本机转写超时，请重试。','Local transcription timed out. Try again.'),
        VOICE_BUSY:t('本机正在转写另一段录音，请稍后重试。','Another local transcription is in progress. Try again shortly.'),
        VOICE_NO_SPEECH:t('没有识别到清楚的语音，请靠近麦克风重试。','No clear speech was recognized. Move closer to the microphone and try again.'),
        VOICE_UNAVAILABLE:t('语音输入暂不可用，请检查语音设置。','Voice input is unavailable. Check voice settings.'),
        VOICE_AUDIO_TOO_LONG:t('录音太长，请缩短后重试。','The recording is too long. Try a shorter one.')
      })[code]||t('本机转写未成功，请重试。','Local transcription did not complete. Try again.');
      finish(session,message);
    }
  }

  function completeRecording(session, send) {
    if (active !== session || !['recording','finishing'].includes(session.state)) return;
    closeAudio(session);
    if(!valid(session)){finish(session);return;}
    if(send){void transcribe(session);return;}
    session.state = 'ready';paint();
    // The time limit ends capture, but it does not authorize transcription.
    say(t('已达到录音时限。再次点击麦克风转写。','Recording reached the time limit. Click the microphone again to transcribe.'));
  }
  function endRecording(session, send) {
    if (active !== session || session.state !== 'recording') return;
    session.state='finishing';session.send=send;paint();
    for(const track of session.stream?.getTracks()??[])track.stop();
    session.capture.port.postMessage('stop');
    session.flushTimer=setTimeout(()=>completeRecording(session,send),500);
  }

  async function start() {
    if (busy || active || !node.isConnected || document.hidden) return;
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext || !window.AudioWorkletNode) {
      say(t('当前浏览器或访问地址不支持本机麦克风。','This browser or address does not support local microphone access.'),5500);return;
    }
    const session = {state:'starting',abort:new AbortController(),frames:[],sampleCount:0,pcm:cursor()};
    active=session;paint();say(t('正在准备语音输入…','Preparing voice input…'));
    session.visibility=()=>{if(document.hidden)stop();};
    document.addEventListener('visibilitychange',session.visibility);
    window.addEventListener('pagehide',stop,{once:true});
    session.observe=new MutationObserver(()=>{if(!node.isConnected)finish(session);});
    session.observe.observe(document.body,{childList:true,subtree:true});
    try {
      const response=await fetch(base+'/status',{mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',
        signal:AbortSignal.any([session.abort.signal,AbortSignal.timeout(5000)])});
      const info=await response.json();
      if(!response.ok||!info||typeof info.available!=='boolean'||typeof info.stream_available!=='boolean'){
        finish(session,t('暂时无法检查语音输入，请稍后重试。麦克风未开启。','Could not check voice input. Try again later. The microphone was not opened.'));return;
      }
      if(!info.available&&!info.stream_available){
        finish(session,t('本机语音输入不可用，请检查语音配置。麦克风未开启。','Voice input is unavailable. Check the local setup. The microphone was not opened.'));return;
      }
      if(!valid(session)){finish(session);return;}
      session.streaming=info.stream_available===true;
      session.batch=info.available===true;
      const seconds=Math.min(maxSeconds,Math.max(1,Math.floor(Number(info.max_seconds)||maxSeconds)));
      say(t('等待麦克风授权…','Waiting for microphone permission…'));
      const input=await navigator.mediaDevices.getUserMedia({audio:{channelCount:{ideal:1}},video:false});
      if(!valid(session)){for(const track of input.getTracks())track.stop();finish(session);return;}
      session.stream=input;
      for(const track of input.getAudioTracks())track.addEventListener('ended',()=>{if(active===session&&session.state==='recording')finish(session,t('麦克风已断开。','The microphone was disconnected.'));},{once:true});
      const audio=new AudioContext();session.audio=audio; session.rate=audio.sampleRate;
      const cap=Math.floor(seconds*session.rate);
      await audio.audioWorklet.addModule('/workbench/ai-voice-worklet.js');
      if(!valid(session)){finish(session);return;}
      const capture=new AudioWorkletNode(audio,'bp-voice-capture',{numberOfInputs:1,numberOfOutputs:1,outputChannelCount:[1],processorOptions:{frames:cap}});
      session.capture=capture;session.source=audio.createMediaStreamSource(input);session.silence=audio.createGain();session.silence.gain.value=0;
      capture.port.onmessage=({data})=>{
        if(!valid(session))return;
        if(data?.kind==='samples'&&data.data instanceof Float32Array){
          const samples=data.data.subarray(0,Math.max(0,cap-session.sampleCount));
          if(samples.length){session.frames.push(samples);session.sampleCount+=samples.length;pumpStream(session);}
        }else if(data?.kind==='done')completeRecording(session,session.send===true||session.streaming);
      };
      capture.onprocessorerror=()=>finish(session,t('无法采集麦克风声音。','Microphone capture failed.'));
      session.state='recording';paint();say(session.streaming?t('正在实时转写','Transcribing live'):t('正在录音 · 最多 '+seconds+' 秒','Recording · up to '+seconds+' seconds'));
      session.source.connect(capture).connect(session.silence).connect(audio.destination);
      await audio.resume();
      if(valid(session) && session.state==='recording'){pumpStream(session);session.limitTimer=setTimeout(()=>endRecording(session,session.streaming),seconds*1000+100);}
    } catch(error) {
      if(active!==session)return;
      const failure=error?.name==='NotAllowedError'?t('麦克风未授权。你可以在浏览器权限中开启。','Microphone permission was not granted. You can enable it in browser permissions.'):
        error?.name==='NotFoundError'?t('未找到麦克风。','No microphone was found.'):
        t('暂时无法启动本机语音输入。','Could not start local voice input.');
      finish(session,failure);
    }
  }

  button.addEventListener('click',()=>{
    if(busy)return;
    if(!active){void start();return;}
    if(active.state==='starting'){stop();return;}
    if(active.state==='recording'){endRecording(active,true);return;}
    if(active.state==='ready')void transcribe(active);
  });
  paint();
  return {node,preview,stop,setBusy(value){busy=!!value;if(busy&&active)stop();paint();}};
};
