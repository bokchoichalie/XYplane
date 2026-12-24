// Which keys go to Python, and which keep their browser default (PROTOCOL.md section 4, `key`).

const MODIFIER_KEYS = new Set(["Shift", "Control", "Alt", "Meta", "AltGraph", "CapsLock", "NumLock", "ScrollLock", "OS"]);
const NATIVE_COMBO_KEYS = new Set([
  "a", "c", "v", "x", "z", "y",
  "arrowleft", "arrowright", "arrowup", "arrowdown", "backspace", "delete", "home", "end",
]);

export function modifierBits(e) {
  return (e.shiftKey ? 1 : 0) | (e.ctrlKey ? 2 : 0) | (e.altKey ? 4 : 0) | (e.metaKey ? 8 : 0);
}

export function isFunctionKey(key) {
  return /^F([1-9]|1[0-2])$/.test(key);
}

// `k`: {key, ctrl, shift, alt, meta, composing}. `focus`: "sink", "input" or "area".
// Returns {send, prevent}.
export function keyPolicy(k, focus) {
  const none = { send: false, prevent: false };
  const key = k.key;
  const cmd = k.ctrl || k.meta;
  const lower = key.toLowerCase();
  if (k.composing || key === "Process" || key === "Dead") return none;

  if (focus === "sink") {
    if (key === "F5" || key === "F11" || key === "F12") return { send: true, prevent: false };
    if (cmd && !k.alt && lower === "r") return { send: true, prevent: false };
    if (cmd && k.shift && (lower === "i" || lower === "j" || lower === "c")) return { send: true, prevent: false };
    if (cmd && !k.shift && !k.alt && lower === "v") return { send: true, prevent: false };
    return { send: true, prevent: true };
  }

  if (MODIFIER_KEYS.has(key)) return none;
  const yes = { send: true, prevent: true };
  if (key === "Enter") return focus === "area" && !cmd ? none : yes;
  if (key === "Escape" || key === "Tab") return yes;
  if (focus === "input" && (key === "ArrowUp" || key === "ArrowDown" || key === "PageUp" || key === "PageDown")) {
    return cmd ? none : yes;
  }
  if (isFunctionKey(key)) return key === "F5" || key === "F11" || key === "F12" ? none : yes;
  if (cmd && !NATIVE_COMBO_KEYS.has(lower)) return yes;
  return none;
}

// The typed character of a printable key, else "".
export function keyText(k) {
  if (k.ctrl || k.meta) return "";
  return [...k.key].length === 1 ? k.key : "";
}

export function wheelPixels(e, viewW, viewH) {
  const f = e.deltaMode === 1 ? 100 / 3 : 1;
  return {
    dx: e.deltaMode === 2 ? e.deltaX * viewW : e.deltaX * f,
    dy: e.deltaMode === 2 ? e.deltaY * viewH : e.deltaY * f,
  };
}

// DOM `button` (0 left, 1 middle, 2 right) to the protocol bit. DOM `buttons` already uses the protocol bits.
export function buttonBit(button) {
  return button === 0 ? 1 : button === 2 ? 2 : button === 1 ? 4 : 0;
}
