// Phones and tablets: a page wide enough for the window, and presses that leave room for a two-finger gesture.

// The minimum size of the main window (xyplane/ui/mainwindow.py).
const MIN_W = 1024;
const MIN_H = 640;
const HOLD_MS = 90;
const HOLD_PX = 8;

// The viewport setting for a page of w by h on a screen of `screenW`, all in CSS pixels. The browser shows a page
// that is wider than the screen reduced to fit. The shape of the page does not depend on the width it has now.
export function viewportContent(w, h, screenW) {
  const need = Math.ceil(Math.max(MIN_W, (MIN_H * w) / Math.max(1, h)));
  return screenW >= need ? "width=device-width, initial-scale=1" : `width=${need}`;
}

// Desktop browsers ignore the viewport setting.
export function fitPage(doc, win) {
  const meta = doc.querySelector('meta[name="viewport"]');
  const fit = () => {
    // The screen keyboard can make the page lower; that must not make the window smaller.
    const ae = doc.activeElement;
    if (ae && ae._wid !== undefined) return;
    const html = doc.documentElement;
    const content = viewportContent(html.clientWidth, html.clientHeight, win.screen.width);
    if (meta.content !== content) meta.content = content;
  };
  fit();
  win.addEventListener("resize", fit);
}

// The first finger of a two-finger gesture lands alone. Its press waits a moment, so that a zoom or a scroll of the
// page does not also press what is under that finger.
export class TouchHold {
  constructor(emit) {
    this.emit = emit;
    this.events = null;
    this.timer = 0;
  }
  down(ev) {
    this.flush();
    this.events = [ev];
    this.timer = setTimeout(() => this.flush(), HOLD_MS);
  }
  // True while the event waits with the press.
  move(ev) {
    if (!this.events) return false;
    this.events[1] = ev;
    const first = this.events[0];
    if (Math.hypot(ev.x - first.x, ev.y - first.y) > HOLD_PX) this.flush();
    return true;
  }
  flush() {
    const events = this.events;
    this.drop();
    if (events) for (const ev of events) this.emit(ev);
  }
  // True when a press was waiting and is now forgotten.
  drop() {
    clearTimeout(this.timer);
    const had = this.events !== null;
    this.events = null;
    return had;
  }
}
