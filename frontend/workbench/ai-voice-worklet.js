'use strict';

class BPVoiceCapture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const asked = options?.processorOptions?.frames;
    this.limit = Math.min(Math.floor(sampleRate * 30), Number.isInteger(asked) && asked > 0 ? asked : Math.floor(sampleRate * 30));
    this.frameCount = 0;
    this.used = 0;
    this.chunk = new Float32Array(4096);
    this.done = false;
    this.port.onmessage = ({data}) => { if (data === 'stop') this.finish(false); };
  }

  flush() {
    if (!this.used) return;
    const data = this.used === this.chunk.length ? this.chunk : this.chunk.slice(0, this.used);
    this.port.postMessage({kind:'samples', data}, [data.buffer]);
    this.chunk = new Float32Array(4096);
    this.used = 0;
  }

  finish(capped) {
    if (this.done) return;
    this.done = true;
    this.flush();
    this.port.postMessage({kind:'done', capped});
  }

  process(inputs) {
    if (this.done) return false;
    const channels = inputs[0];
    if (!channels?.length) return true;
    const count = Math.min(channels[0].length, this.limit - this.frameCount);
    for (let i = 0; i < count; i++) {
      let mono = 0;
      for (const channel of channels) mono += channel[i];
      this.chunk[this.used++] = mono / channels.length;
      this.frameCount++;
      if (this.used === this.chunk.length) this.flush();
    }
    if (this.frameCount >= this.limit) this.finish(true);
    return !this.done;
  }
}

registerProcessor('bp-voice-capture', BPVoiceCapture);
