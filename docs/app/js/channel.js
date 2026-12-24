// Main-to-worker event channel over a SharedArrayBuffer (PROTOCOL.md section 3).

export const HEADER_BYTES = 16;

export class EventChannel {
  constructor(sab) {
    this.header = new Int32Array(sab, 0, 4);
    this.data = new Uint8Array(sab, HEADER_BYTES);
    this.room = this.data.length;
    this.queue = [];
    this.encoder = new TextEncoder();
    // The event being sent in chunks: its bytes and the offset of the next chunk.
    this.cur = null;
    this.off = 0;
    // Events are numbered from 1 in the order the worker gets them. `settled` is the number Python has finished.
    this.started = 0;
    this.settled = 0;
    this.ord = new WeakMap();
  }

  settle(n) {
    if (typeof n === "number" && n > this.settled) this.settled = n;
  }

  // True when Python has finished with the pushed event `ev`, the display batch it caused included.
  done(ev) {
    const n = this.ord.get(ev);
    return n !== undefined && n <= this.settled;
  }

  push(ev) {
    this.enqueue(ev);
    this.pump();
  }

  ack() {
    this.pump();
  }

  enqueue(ev) {
    const q = this.queue;
    const last = q[q.length - 1];
    if (ev.e === "mouse" && ev.type === "move" && last && last.e === "mouse" && last.type === "move") {
      q[q.length - 1] = ev;
      return;
    }
    if (ev.e === "wheel" && last && last.e === "wheel" && last.m === ev.m) {
      // The summed deltas keep the newest position.
      q[q.length - 1] = { ...ev, dx: last.dx + ev.dx, dy: last.dy + ev.dy };
      return;
    }
    if (ev.e === "viewport") {
      const i = q.findIndex((x) => x.e === "viewport");
      if (i >= 0) q.splice(i, 1);
    }
    q.push(ev);
  }

  // Writes the next event, or the next chunk of the current one, when the slot is empty.
  pump() {
    const h = this.header;
    if (Atomics.load(h, 0) !== 0) return;
    if (!this.cur) {
      const next = this.queue.shift();
      if (!next) return;
      this.ord.set(next, ++this.started);
      // TextEncoder cannot target a shared view in every browser, so encode apart and copy.
      this.cur = this.encoder.encode(JSON.stringify(next));
      this.off = 0;
    }
    const n = Math.min(this.room, this.cur.length - this.off);
    this.data.set(this.cur.subarray(this.off, this.off + n), 0);
    this.off += n;
    const more = this.off < this.cur.length ? 1 : 0;
    if (!more) this.cur = null;
    h[1] = n;
    h[2] = more;
    Atomics.store(h, 0, 1);
    Atomics.notify(h, 0);
  }
}
