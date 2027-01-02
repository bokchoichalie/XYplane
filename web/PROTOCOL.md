# XYplane web runtime protocol

The browser build runs the desktop Python code unchanged. Python runs in a Web Worker (Pyodide) on a pure-Python
stand-in for PySide6 (`web/py/PySide6`). The stand-in is a small widget toolkit: it keeps the widget tree, runs
the Qt layouts, hit-tests the mouse, and paints every widget into a display list. The page (main thread) is a
display server only: it places boxes at the rectangles Python gives, replays display lists on canvases, hosts
the few native text controls, and forwards raw input.

```
main thread (js/main.js)                      worker (js/worker.js + Pyodide)
  boxes, canvases, text inputs     <-- postMessage (JSON) --   Python event loop (xyweb.loop)
  raw input events                 --- shared buffer ------>   wait_event() blocks on Atomics.wait
```

Python never returns to the worker's JavaScript event loop after start. It blocks in `wait_event`, so
`QDialog.exec()` and `QMenu.exec()` work as in Qt: a nested loop keeps reading events. This needs
`SharedArrayBuffer`, so the page must be cross-origin isolated (COOP `same-origin`, COEP `require-corp`).
`web/serve.py` sends the headers; `js/coi.js` is a service worker that adds them on static hosts.

All lengths are CSS px. Page coordinates start at the top left of the viewport.

## 1. Start

1. `main.js` shows the loading screen. When `crossOriginIsolated` is false it registers `coi.js` and reloads once.
   It creates the worker (`js/worker.js`, a classic worker) and sends
   `{t:"init", sab, settings, kept, w, h, dpr, base}`: `sab` is the shared buffer (section 3), `settings` the
   object stored in `localStorage["xyplane.settings"]` (or `{}`), `kept` the kept files this tab takes over
   (`[{name, at, bytes}]`, section 2 `keep`), `w`/`h` the viewport size, `base` the URL of the `web/` folder.
2. `worker.js` loads Pyodide and the packages, unpacks `dist/app.zip`, writes the kept files into `/kept`,
   and runs Python, which moves them into the application's recovery folder. While loading it posts
   `{t:"boot", text, pct}` (show `text` and a progress bar on the loading screen), on failure
   `{t:"fatal", text, details}` (show both; `details` in a `<pre>`).
3. Python posts the first `ui` message and `{t:"ready"}` (hide the loading screen).

## 2. Worker to main

### `{t:"ui", w, rm, paint, cmds}`
One batch after each processed event. Apply in this order: `rm`, `w`, `paint`, `cmds`. Every field is optional.

#### `w`: widget records, new or changed (always the complete record)
```
{id, p, g:[x, y, w, h], vis, kind, ch:[ids], cur, op, win, ...kind fields}
```
- `id`: positive integer, never reused. `p`: parent id, 0 for a top-level window.
- `g`: rectangle relative to the parent's top left (page coordinates for a top-level window). The element is
  `position:absolute; overflow:hidden; box-sizing:border-box` with exactly this rectangle.
- `vis`: false -> `display:none`.
- `ch`: ids of the child widgets in stacking order, bottom first. Reorder the DOM children to match (a child
  whose record has not arrived yet arrives later in the same batch). Children sit above the widget's canvas.
- `cur`: CSS cursor for the pointer over this widget, "" to inherit.
- `op`: opacity (absent = 1).
- `kind`:
  - `box` (default): nothing but the optional canvas and the children.
  - `input`: a single-line `<input>`. Fields: `text`, `ph` (placeholder), `ro` (read only), `en` (false ->
    disabled), `pw` (password), `align` ("left" | "right" | "center"), `font` (CSS font shorthand), `color`,
    `phcolor`, `selbg`, `selfg`, `pad:[l, t, r, b]`, `maxlen` (0 none), `mode` ("" | "decimal" | "numeric").
    The `<input>` fills the box inside `pad`, has no border and a transparent background (Python paints the
    frame on the widget's canvas).
  - `area`: a `<textarea>`, same fields plus `wrap` (bool). Scrolls by itself.
  - `html`: a block of rich text that scrolls by itself. Fields: `html`, `font`, `color`, `pad`, `sel`
    (text can be selected). Sanitize: allow only `b i u em strong br p div span font a table thead tbody tr td
    th ul ol li sub sup h1 h2 h3 h4 hr pre code` and the attributes `style color href colspan rowspan align
    cellspacing cellpadding width`; drop `script`, event attributes and `javascript:` URLs. A click on a link
    sends `link`.
  Only these three kinds take pointer events themselves; every other element has `pointer-events:none`
  (Python hit-tests).
- `win` (only when `p` is 0): `{type, title, modal, shadow}`.
  - `type:"main"`: the application window. Python sizes it to the viewport (section 4, `viewport`).
  - `type:"dialog"`: draw a frame around the box: a 32 px title bar above it (title text, a close button at the
    right) and a 1 px border, with a shadow. `g` is the content rectangle; the title bar is outside it. Dragging
    the title bar moves the window on the page side at once and sends `win-move` at the end of the drag. The
    close button sends `close`. `modal:true`: show a dim layer (`rgba(11,34,66,.18)`) under the dialog and
    above everything older.
  - `type:"popup"`: no frame. `shadow:true` adds a soft shadow.
  - `type:"tip"`: no frame, above everything.
  Top-level windows are children of one root element, in the order given by the `roots` command.

#### `rm`: ids of widgets that no longer exist (their element and canvas go; descendants are listed too).

#### `paint`: `[{id, w, h, ops}]`
The display list of a widget (format: `js/paint.js`), for a canvas of `w` by `h` CSS px. Size the canvas
backing store to `w*dpr` by `h*dpr`, then `replay(ctx, ops, {scale: dpr})`. `ops:null` removes the canvas.
Image ops name images by key; the bytes or SVG text arrive in an `image` command before first use.

#### `cmds`: executed in order
- `{c:"roots", ids:[...]}` stacking order of the top-level windows, bottom first.
- `{c:"focus", id}` give the DOM focus to the native control of widget `id`; `id:0` moves it to the key sink
  (an invisible, focusable element that receives all other keys). `{c:"select", id, s, e}` sets the selection
  of an input (`s:0, e:-1` selects all).
- `{c:"cursor", css}` override the cursor everywhere ("" removes the override).
- `{c:"title", text}` document title.
- `{c:"image", key, mime, text}` or `{c:"image", key, mime, bytes}` register an image (`image/svg+xml` comes as
  text). Canvases that already used the key are replayed when it finishes loading.
- `{c:"download", name, mime, bytes}` save a file (`bytes`: Uint8Array).
- `{c:"download-ops", name, fmt, w, h, scale, ops, bg, quality}` rasterize the display list on an offscreen
  canvas of `w*scale` by `h*scale` px and save it; `fmt` is `png`, `jpg` (fill `bg` first; `quality` 0..1) or
  `svg` (`toSVG(ops, w, h, name)`).
- `{c:"copy-text", text}`; `{c:"copy-ops", w, h, scale, ops, bg}` rasterize and put the PNG on the clipboard.
- `{c:"open-url", url}` open in a new tab. `{c:"new-window"}` open this page again in a new tab.
- `{c:"settings", values}` store the object in `localStorage["xyplane.settings"]`.
- `{c:"busy", on}` wait cursor.
- `{c:"dirty", on}` when on, `beforeunload` asks before leaving the page.

### `{t:"req", rid, kind, ...}`
Python waits for the answer; reply with the event `{e:"reply", rid, result}`.
- `open-file` `{title, accept:[".csv", ...], multiple}` -> `[{name, size, url, handle}]` (`url` from
  `URL.createObjectURL`; the worker reads it synchronously), `[]` when cancelled. With the File System Access
  API keep the file handle under a new integer `handle` id; else `handle` is 0.
- `save-file` `{title, name, accept:[".xyp"], mime}` -> `{name, handle}` or null. With the File System Access
  API: `showSaveFilePicker`; keep the handle and return its id. Without it: ask for the file name in a small
  page dialog and return `{name, handle:0}`.
- `write-handle` `{handle, bytes}` -> `true`, or an error text. Writes the bytes to a kept file handle.
- `encode-ops` `{ops, w, h, scale, fmt, bg, quality, title, pw, ph}` -> a display list as data Python writes to a file
  itself: `fmt` `png` or `jpg` gives `{w, h, b64}` (the encoded image; `jpg` is filled with `bg` first), `raw`
  gives `{w, h, b64}` with the RGBA bytes, `svg` gives `{text}`, `pdf` gives `{b64}`: a
  vector page of `pw` by `ph` points (`js/pdf.js`). null when it fails, or when a drawing has no vector form.
- `clipboard-text` -> the clipboard text ("" when it cannot be read).
- `pick-color` -> the color the user clicked with the browser's eyedropper (`"#RRGGBB"`), "" when cancelled.
  `{probe:true}` -> whether the browser has an eyedropper (Chromium has).
- `fonts` `{candidates:[...]}` -> the font families of the list that the page can show
  (`document.fonts.check("12px <name>")`).

### `{t:"keep", name, at, bytes}` and `{t:"keep", name}`
A file of the application's recovery folder changed (`bytes`: Uint8Array, `at`: its time in seconds) or went
(no `bytes`). Main keeps the files in IndexedDB (database `xyplane`, store `kept`, key `name`) and applies the
messages in order. The worker cannot do this itself: an IndexedDB request never finishes while Python runs.
The files of one session of the application share the part of the name before the first dot. Main holds the
Web Lock `xyplane.kept.<that part>` for each session whose files it stored or took over, until the tab goes.
At start it takes over (and passes in `init`) only the files of sessions whose lock it gets: those of tabs
that are gone.

### `{t:"api", id, result}`
The answer to the event `api` (section 4): `result` is JSON data. It comes after the `ui` batch that shows
what the call changed.

### Other
`{t:"boot", text, pct}`, `{t:"ready"}`, `{t:"fatal", text, details}`, `{t:"ack", n}` and `{t:"idle", n}` (section 3),
`{t:"log", level, text}` (print to the console).

## 3. Main to worker: the event channel

`sab` is one `SharedArrayBuffer` of `16 + 4 MiB`. `Int32Array(sab, 0, 4)` is the header:
`[0]` state (0 empty, 1 full), `[1]` byte length, `[2]` more (1: further chunks of the same event follow),
`[3]` unused. The bytes from offset 16 are the UTF-8 JSON of one event, or one chunk of it.

- Main keeps a FIFO queue of events. When the slot is empty and the queue is not, it writes the next event
  (chunked when larger than the payload room), stores the length, sets state to 1 with `Atomics.store` and
  calls `Atomics.notify(header, 0)`.
- The worker reads it inside `wait_event`, sets state back to 0 and posts `{t:"ack", n}`. On `ack` main writes the
  next queued event or chunk. Main never busy-waits.
- `n` is the number of events Python has finished with: it asks for the next event only after it handled the
  one before and sent the display batch that followed. When Python asks and no event waits, the worker posts
  `{t:"idle", n}` once per new value of `n`.
- Coalescing in the queue: a new `mouse` move replaces a queued move that is the last queued event; a
  `wheel` adds its deltas to a queued wheel that is the last queued event; a new `viewport` replaces a queued one.

## 4. Events (main to worker)

Modifiers `m`: bit 1 Shift, 2 Ctrl, 4 Alt, 8 Meta. Buttons: 1 left, 2 right, 4 middle (`b` the button of this
event, `bs` all buttons down after it). `x, y` are page coordinates.

- `{e:"viewport", w, h, dpr}` at start and on every resize or zoom change.
- `{e:"mouse", type:"down"|"up"|"move", x, y, b, bs, m}` every pointer event on the page (listen on the
  document in the capture phase, use pointer capture so moves and the release arrive while a button is down
  even outside the page). Do not call `preventDefault` on presses inside native controls; elsewhere do
  (it keeps the page from selecting text and from taking the focus off the key sink), and after such a press
  give the DOM focus to the key sink unless Python sends a `focus` command.
  Python detects double clicks itself.
- `{e:"leave"}` the pointer left the page.
- `{e:"wheel", x, y, dx, dy, m}` deltas in px (convert line and page modes: 1 line = 33.3 px). Always
  `preventDefault` (also stops Ctrl+wheel page zoom), except over an `area` or `html` control that can scroll.
- `{e:"context", x, y, m}` the context menu event; always `preventDefault`, except inside a native control with
  a text selection.
- `{e:"key", type:"down"|"up", key, code, text, m, rep, id}`: `key`/`code` as in the DOM event; `text` is the
  typed character for printable keys, else ""; `id` is the widget id of the native control that has the DOM
  focus, 0 for the key sink.
  - Focus in the key sink: send every key. `preventDefault` everything except: F5, F11, F12, Ctrl+R,
    Ctrl+Shift+I/J/C, Ctrl+V (so the `paste` event fires), Ctrl+C / Ctrl+X are sent AND prevented.
  - Focus in a native control: the control keeps typing keys, caret movement and its own clipboard and undo
    keys. Send (and `preventDefault`) only: Enter (not in an `area` unless Ctrl is down), Escape, Tab,
    ArrowUp, ArrowDown, PageUp, PageDown in an `input`; F1..F12 except F5/F11/F12; and Ctrl/Meta combinations
    other than A, C, V, X, Z, Y, arrows, Backspace, Delete, Home, End.
  - A key that Python gets may move the focus (Enter in a cell editor closes it). While such a key is not
    among the finished events (`n` of section 3), main keeps later key presses back, and prevents their default.
    When the key is finished main handles them in order with the focus of that moment: a key for Python is sent
    with its release, a typing key goes into the native control (`insertText`, `delete`, `forwardDelete`).
  - An input method can report the keydown of the Enter that ends a composition as `Process`, and the browser
    still acts on that Enter. Main then gets a `keypress` of Enter that no sent keydown came before. It sends
    that Enter as a key with its release, when the rules above send Enter for the focus.
- `{e:"ime"}` a composition of an input method (Korean, Japanese, Chinese typing) started in the key sink.
  Python opens the editor that a typed key would open (the cell editor of an item view) and sends its `focus`
  command. Main must not move the DOM focus then: that ends the composition. The key sink takes the place,
  font and color of that control and acts for it: its text goes out as `text` events with the id of the
  control, and its keys follow the rules of that control. This ends when the control is removed, when another
  `focus` command comes, or when the sink loses the DOM focus (main then sends `focus` with `on` false for the
  control). Without a `focus` command for an editable control in the answer, the sink drops the composed text.
  Later key presses wait for the answer, as after a key that Python gets. Text that arrives in the key sink
  without a key press (an emoji panel, dictation) starts an editor the same way.
- `{e:"text", id, text, s, e}` the user changed the text of a native control (`s`, `e` selection after it).
  While an input method composes, main sends no `text`; it sends one when the composition ends. A pointer
  press outside the control comes first with a `text` of the open composition, because that press can close
  the control.
- `{e:"focus", id, on}` a native control got or lost the DOM focus by the user's action (not by a `focus`
  command).
- `{e:"paste", text}` the `paste` event while the key sink has the focus.
- `{e:"link", id, href}`.
- `{e:"close", id}` the close button of a dialog frame. `{e:"win-move", id, x, y}` after a title bar drag
  (new content position).
- `{e:"drop-files", x, y, files:[{name, size, url, handle}]}` files dropped on the page (`preventDefault` on
  dragover and drop).
- `{e:"blur"}` the page lost the focus (Python closes popups); `{e:"visible", on}` page visibility.
- `{e:"reply", rid, result}`.
- `{e:"api", id, name, args}` a call of the script interface: `window.xyplane.call(name, args)` returns a
  Promise of the `result` of the `api` message with the same `id`; `xyplane.help()` is `call("help")`.
  Python runs the tool `name` of `xyweb.automation` with the arguments `args` (an object, or null). A call
  that arrives while Python waits for a `reply` is answered after it. After `fatal` main answers every call
  with `{error}`.

## 5. `xyweb_host` (JS module registered in Pyodide by worker.js)

- `post(json)` -> `postMessage(JSON.parse(json))`. `post_bytes(json, bytes)` attaches the Uint8Array as the
  field `bytes` of the last entry of `cmds` (or of the message itself: `write-handle`, `keep`) and transfers it.
- `wait_event(timeout_ms)` -> the next event as a JSON string, or `""` after the timeout (`timeout_ms < 0`
  waits without limit). Uses `Atomics.wait`.
- `measure_text(css_font, text)` -> `[advance, ascent, descent, overhang, ink]` with an `OffscreenCanvas` 2D
  context (`fontBoundingBoxAscent`/`Descent`; the overhang is how far the ink goes past the advance on the right,
  0 when it does not; the ink is `actualBoundingBoxAscent`, how far the text itself rises above the base line).
  A host that can read the space a font puts between two lines adds it as a sixth value (`leading`); without
  it Python works the leading out from the font measured at a big size.
- `read_url(url)` -> Uint8Array, by synchronous `XMLHttpRequest` (`responseType = "arraybuffer"`).
- `now()` -> `performance.now()`.
