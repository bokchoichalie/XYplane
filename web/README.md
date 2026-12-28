# XYplane in the browser

The desktop program, unchanged, running in a browser tab. Nothing is installed and no server computes
anything: the page downloads Python (Pyodide), NumPy, SciPy and the application, and runs them on the
visitor's computer. Files stay on that computer.

## Run it on this computer

```
python web/build.py     # packs the application into web/dist/app.zip
python web/serve.py     # serves web/ at http://localhost:8765/
```

Run `build.py` again after a change in `xyplane/` or `web/py/`. Use the project's Python (`.venv`): the build
takes `openpyxl` from it. The first visit downloads about 40 MB from the Pyodide CDN; the browser keeps it.

`serve.py` sends the two headers that make the page cross-origin isolated. The page needs that for
`SharedArrayBuffer`. A static host that cannot send headers still works: `coi-sw.js` adds them with a service
worker and the page reloads once.

## Publish it

```
python web/publish.py   # builds, then copies the page to docs/app/
```

GitHub Pages serves the `docs/` folder of `main`, so the page is public at
`https://bokchoichalie.github.io/XYplane/app/` after `docs/app/` is committed and pushed. `docs/app/` is output:
change `web/` and publish again. The archive holds the `xyplane/` folder as it is on disk, uncommitted changes
included.

## How it works

```
xyplane/  (desktop code, not changed)
   |  imports PySide6
web/py/PySide6/   a stand-in toolkit in plain Python: geometry, layouts, style sheets, events,
   |              widgets and QPainter. A painter records a display list instead of drawing pixels.
web/py/xyweb/     start-up in the browser and the bridges for what a browser lacks
   |  JSON messages (PROTOCOL.md)
web/js/           the page: canvases for the display lists, native text fields, file pickers, clipboard
```

Python runs in a worker and never returns to the worker's event loop. It blocks in `wait_event` on a shared
buffer, so the application's own loops (`app.exec()`, `dialog.exec()`) work as on the desktop.

| Folder | Content |
|---|---|
| `py/PySide6/` | The stand-in toolkit. `_widget.py` is the core, `_layout.py` the layout engine, `_qss.py` the style sheets, `_paint.py` the painter. Widget classes are in `_controls.py`, `_inputs.py`, `_containers.py`, `_menus.py`, `_views.py`, `_itemwidgets.py`, `_dialogs.py`. |
| `py/xyweb/` | `boot.py` (start), `host.py` (the page as Python sees it), `patches.py` (threads, local servers, folders, new window), `keep.py` (the recovery backups the page keeps), `automation.py` (the script interface). |
| `js/` | `main.js` (input, the script interface), `display.js` (widget boxes), `paint.js` (display lists on canvas and as SVG), `services.js` (files, clipboard, downloads), `keep.js` (kept files in IndexedDB), `worker.js` (Pyodide). |
| `tools/` | `harness.py` and `fakehost.py` run the toolkit under CPython against a fake page; `qtserver.py` is the real Qt behind that page (text sizes, pixels) and `svg_of.mjs` its SVG writer. `qtcompare.py` compares one widget tree in the real Qt and in the stand-in. `appcheck.py` starts the whole application. `check_names.py` finds private names that clash with the application's. `standin_plugin.py` and `desktop_suite.py` run the desktop test suite on the stand-in. |
| `tests/` | `python -m pytest web/tests`, `node web/tests/display_test.mjs`, `node web/tests/paint_replay_test.mjs`, `node web/tests/touch_test.mjs`, `node web/tests/outline_test.mjs`. |

## The desktop tests on the stand-in

```
python web/tools/desktop_suite.py --out <folder>             # every file of tests/, one process each
python web/tools/desktop_suite.py --out <folder> test_sheet  # some files
```

The suite in `tests/` is not changed. `standin_plugin.py` puts the stand-in first on `sys.path`, gives it the
fake page and adds the `QTest` functions the suite uses. A failure is a difference between the stand-in and Qt,
except for what the rig cannot do:

- A test that needs a second thread at work while it acts (a job in flight, an answer given during a wait).
  The browser has one thread, and here the test is the caller of the job.
- A test that checks which thread ran something.

## Rules for the stand-in
- The application's files are never changed for the browser. A difference belongs in `py/PySide6/` (the toolkit
  behaves like Qt) or in `py/xyweb/patches.py` (the browser has no such thing).
- A private name of a stand-in class must not be a name the application uses in a subclass of it.
  `tools/check_names.py` lists the clashes; new private names of widget classes start with `_q_`.
- Geometry and size hints are checked against the real Qt with `tools/qtcompare.py`, with the application's
  theme applied.

## Driving the page from a script

The window is drawn on canvases, so a tool that controls the browser tab (an AI assistant with a browser tool,
a test script) finds little text and few elements in the page. Mouse and keyboard input work as for a person.
For data and graphs there is a script interface, which such a tool calls with its "run JavaScript" action:

```js
await xyplane.help()                      // the tools, their arguments and what they do
const { book } = await xyplane.call("add_data", {
  name: "Tensile", columns: { Strain: [0, 0.1, 0.2], Stress: [0, 210, 320] }, units: { Stress: "MPa" } });
const { graph } = await xyplane.call("make_graph", { book, x: "Strain", y: "Stress", kind: "scatter" });
await xyplane.call("set_axis", { graph, axis: "y", minimum: 0, maximum: 400, title: "Stress (MPa)" });
await xyplane.call("set_title", { graph, text: "Tensile test" });
```

| Tool | Work |
|---|---|
| `project_summary`, `plot_kinds`, `list_analyses`, `get_format` | Read the books, columns (name, unit, role, length), graphs and what is current; the graph kinds and analyses with what each needs; the look of a graph. No tool returns cell values. |
| `add_data`, `make_graph`, `set_axis`, `set_title`, `set_format`, `run_analysis`, `open_item` | Change the open project. Each call is one Undo step. The checks and error texts are those of the background mode (`xyplane/headless.py`). |
| `list_commands`, `run_commands`, `approval_status` | The commands an outside MCP client has on the desktop. A command that writes or deletes (save, export, delete, open, new) waits for the approval card in the window. |

A call answers `{error}` when it is wrong and `{status: "busy"}` while a dialog or a menu is open. The page
says that the interface exists in its text and in its accessibility tree (`#scripts` in `index.html`).

## Backups between visits

The application writes a recovery backup ten seconds after a change, as on the desktop. The page keeps these
files in the browser's IndexedDB (`js/keep.js`), and the application deletes them when the project is saved. A
tab that is closed or reloaded with unsaved work leaves its backup: the next visit asks "Recover, Discard or
Later". After Recover the recovered work gets a backup of its own at once, because the copy in the Recovered
folder goes with the tab. A tab that is still open keeps its own backup (a Web Lock marks it), so a second tab
does not ask about it. The store belongs to the browser profile and the site address: another browser, a private window or
cleared site data has no backup.

## What differs from the desktop program

See the list at the end of the last report in the development wiki. The short form:

- Files are opened with the browser's file picker and saved with its save picker (Chromium) or as a download.
- A folder of the application (logs, recovered projects) is offered as a zip download. The copies in the
  Recovered folder last until the tab closes.
- "New project" opens another tab.
- On a phone or tablet the page is laid out at least 1024 x 640 and shown reduced to fit (`js/touch.js`). One
  finger works as the mouse; two fingers zoom and move the page.
- PDF export is vector. A browser does not give a page the font files, so the letters are traced from large
  drawings and embedded as a font (`js/outline.js`). The text can be selected and searched. A page with a picture
  or a gradient in it is written as one image of 300 dpi.
- The server for outside tools (MCP) and the folder picker need the desktop program. A tool that controls
  the tab uses the script interface instead.
