// Convert the browser's mono stream into fixed 250 ms frames at 16 kHz.
class RoomMic extends AudioWorkletProcessor {
  constructor() {
    super();
    this.phase = this.sum = this.count = this.used = 0;
    this.frame = new Int16Array(4000);
  }
  process(inputs) {
    for (const x of inputs[0]?.[0] ?? []) {
      this.sum += x;
      this.count++;
      this.phase += 16000;
      if (this.phase >= sampleRate) {
        this.phase -= sampleRate;
        this.frame[this.used++] = Math.round(Math.max(-1, Math.min(1, this.sum / this.count)) * 32767);
        this.sum = this.count = 0;
        if (this.used === this.frame.length) {
          this.port.postMessage(this.frame.buffer, [this.frame.buffer]);
          this.frame = new Int16Array(4000);
          this.used = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("room-mic", RoomMic);
