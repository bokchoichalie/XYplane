# Changelog

All notable changes to XYplane are documented in this file.

## [Unreleased]

### Added
- macOS app for Apple Silicon (macOS 15 or later) as a disk image. It opens `.xyp` files from Finder and has `xyplane-cli` inside for `--background` and `--mcp`. The Assistant keeps an API key for the current session only.

## [0.5.4] - 2027-01-02

### Added
- The color panel has a honeycomb of 127 colors and a hex field. An eyedropper picks a color anywhere on the screen, also in other programs.
- Statistical graphs: a color for each element, and color sets for all of them (`Plot frame ▸ Colors`).
- Graphs that color by height, such as contour, heatmap and surface: seven color scales, each of which can be reversed (`Plot frame ▸ Color scale`).
- Axis titles, legend text, legend frame and background, error bars, column borders and symbols take any color.
- Browser version at https://bokchoichalie.github.io/XYplane/app/, which needs no installation.
- Claude skill (`docs/skill/xyplane-skill.zip`): Claude draws XYplane graphs in an online chat and returns an image and a `.xyp` project.
- The background mode (`xy`), the stdio MCP server and the Claude skill reach the rest of the program: every graph kind with its options, the whole look of a graph, annotations, all analyses, multi-graph boards, sheets, columns and formulas, design tables, notes, folders, `.opju` import and data export.
- The script interface of the browser version draws every graph kind, changes the look of a graph and runs analyses.

### Changed
- `plot_kinds` returns `category`, `needs` and `options` in place of `y_columns`.
- A symbol color that you set stays when you change the color of its series.
- The selection mark of a series lies behind its curve, so the curve shows its own color while it is selected.

### Fixed
- The installed and portable program lacked 16 graph kinds: box plot, grouped box plot, violin, histogram, strip plot, interval plot, Q-Q plot, control chart, 2D density, parallel coordinates, polar, polar contour, ternary, ternary contour, Smith chart and 2D vector. The source and the browser version had them.
- A nonlinear or global fit whose parameters cannot be told apart (such as `b` and `c` in `a + b*c*x`) could be reported without a warning. The fit now says that it is ill-conditioned. Fitted values do not change.

## [0.5.3] - 2026-12-22

### Fixed
- A possible rare crash while a calculation or an Assistant request runs: Python's garbage collector could delete Qt objects on the worker thread. It now runs on the window's own thread only.
- Moving a tab to a new window failed after an earlier detached window was closed.
- Memory grew by about 4 MB each time a graph tab was opened and closed. Closed tabs, the Plot window, the guides and right-click menus are now deleted.
- The stdio MCP server kept a hidden window for every project it had opened.

## [0.5.2] - 2026-12-21

### Fixed
- A rare crash when a check in the graph's series list is cleared or set: the list rebuilt itself while Qt still used the changed row.

## [0.5.1] - 2026-12-21

### Fixed
- The MCP server resolves relative paths under the system Documents folder, also when Windows keeps it in a synced cloud folder.

## [0.5.0] - 2026-12-21

### Added
- **Background mode**: `--background [file.xyp|data.csv] [--python job.py] [--save out.xyp] [--export out.png] [--overwrite]` runs a script on a project with no window. Exit code 0 is success, 1 a run error, 2 a wrong argument. `--save` and `--export` keep an existing file unless `--overwrite` is given.
- **Stdio MCP server**: `--mcp` lets an AI chat add data, make and check graphs (`show_graph` returns a PNG), and save or export files with no window. Relative paths are under `Documents\XYplane`, and a file is replaced only with `overwrite=true`. The `app_*` tools control a running window and wait for its approval card.
- **xyplane-cli.exe**: a console build next to `XYplane.exe` for `--background` and `--mcp`.
- Setting "Start the MCP server when XYplane starts" (off by default). A running server writes its address to `%LOCALAPPDATA%\XYplane\mcp.json` and removes it when it stops.

## [0.4.0] - 2026-12-17

### Added
- **Assistant agent**: with an Anthropic model, the Assistant reads the project, runs several steps for one request and asks before it changes anything. Stop ends a request, New chat starts a new conversation, and the model box switches models.
- **Browse Analyses**: a dialog at the top of the Analyze and Statistics menus. It lists every analysis with a picture made from sample data and a short tutorial animation. Start sets the analysis up on your data in the same dialog.
- **Data reader** tool: shows the X and Y under the cursor, snaps to the nearest point and reads its curve name and point number. Arrow keys move along and between curves.
- **Settings**: a Numbers tab (Data reader digits, Result digits, scientific notation) and an Export tab (default format and resolution, transparent background, mm or inch for board sizes).
- Saving keeps the previous file as `.xyp.bak`.
- A lock file marks a project open in another window and warns before you open it twice. Saving asks first when the file changed on disk.
- Long imports and analysis Apply show a progress window with Cancel after half a second.
- Fit result tables list the Condition number; nonlinear and global fits also list Converged and Iterations. An ill-conditioned or unconverged fit gets a warning.
- The status bar shows how many points a log axis could not draw.
- Result sheets record the version that made them.
- Unhandled errors show in the status bar.

### Changed
- Saving writes to disk and checks the new file before it replaces the old one.
- A damaged project file opens with the fixable problems repaired and reports "Repaired: ...".
- Release builds use pinned dependency versions.
- Update check opens only the XYplane GitHub Releases address.
- Property step sizes for line widths and font sizes are 0.5 pt.

### Fixed
- Linear and polynomial fits with large, narrow X values gave standard errors (and so t, p and confidence intervals) about a million times too small.
- Polynomial fits with the same data gave wrong coefficients.
- A damaged project file raised an unhandled error.

## [0.3.1] - 2026-12-15

### Added
- **Result graphs**: an analysis of a graph leaves the graph unchanged and makes a result graph with the original curves and the result. It sits under its graph in the project tree and moves with it. Its Analysis & Statistics panel shows the analysis that made it.
- Link lines in the project tree also join a graph to the graphs made from it.

### Changed
- The analysis panel is titled **Analysis & Statistics** and picks analyses in one box, like Properties Selection.
- Toughness shades the area under the curve by default; turn **Shade the area** off for the table only.
- Project tree indent is 8 px; a graph's fold arrow sits after its name.
- Selected book cells are a flat fill, and clicking a cell no longer tints the whole column.

### Fixed
- Sheet tab names no longer cut off when the tab is chosen.
- The top line of the current tab stays straight to both ends.
- Menus and toolbar icons sit in the middle of their rows.

## [0.3.0] - 2026-12-15

### Added
- **Choose the columns of each axis, panel or curve**: Double Y, Multiple Y Axes, Panels, Stacked Panels, Offset Lines and Waterfall show Sheet, X and Y per axis, panel or curve under the Plot picker preview. Later ones share the first sheet and X until "Same sheet and X as ..." is turned off; each may then come from another book with its own X column. Add or remove axes, panels and curves. These types work with no columns selected.
- **Move items between folders**: drag books, graphs, boards and notes onto a folder in the project tree. One undo step; open tabs stay open.
- **Toughness** can shade the area under the curve.
- **Needed fields glow orange** in analysis forms until they have a value.
- **Recovery**: a backup 10 s after each change; the backup of a session that ended without closing is copied to `Documents\XYplane\Recovered`, and `File ▸ Open Recovered Folder` opens it.

### Changed
- Curves of 2000 points or more are thinned before drawing with the same pixels, so large graphs redraw about ten times faster.
- Properties: the series list is titled **Shown on graph** and sits above Selection. With several layers, Selection groups the axes and series under each layer.
- Right panels keep the same margins at both edges and beside the scroll bar; check box labels and long row labels no longer clip.

### Fixed
- Small windows that flashed for a moment (unit labels, status pill, picker chips, removed sheet tabs).

## [0.2.0] - 2026-12-14

### Added
- **Report view for analysis results**: Result sheets open as a report with each table (parameters, statistics, ANOVA, ...) one under the other; `Report | Data` switches to the columns.
- **Materials analyses**: `Analyze ▸ Materials` Elastic Modulus (Fit, Chord, Tangent), Offset Yield, Tensile Strength and Toughness, with unit-aware strain and stress and X ranges dragged on the graph.
- **3D graphs**: Rotate 3D tool, turntable views, one axis corner and a floor grid.
- **All picker plot types draw**: statistics, 3D, special-coordinate and parallel plots, and double-Y, multi-Y, panel, offset and marginal layouts.
- **Series**: hide a series without removing it, a Series check list in Properties, drop lines, stacking, error bar settings and colour presets; right-click menus for series, axes, legend, frame, page, text and shapes. The legend drags with the Pointer tool.
- **Note editor**, DOE and Reliability guides, and Assistant keys stored in the Windows Credential Manager.

### Changed
- **UI rebuilt on a shared kit** to match the design: new page bar, panels, Book column headers with numbered role chips, editor tabs and status bar. Narrow windows dock the side panels.
- **Project tree**: one project per window (the top row, briefcase icon); books, graphs, boards and notes always sit in folders. `File ▸ New Project` starts a new XYplane window. The working folder is marked with a dot, board numbers no longer shift the rows, and older files are reshaped on open.
- Multiple regression lists Root MSE in its statistics table. Axis titles stay those of the first series when it is hidden.

## [0.1.1] - 2026-12-11

### Added
- **Windows Installer & CI/CD**: Inno Setup 6 installer (`XYplane-0.1.1-Setup.exe`) with install directory choice, Start Menu/Desktop shortcuts, `.xyp` file association, and uninstaller; `SHA256SUMS.txt` checksum generation; GitHub Actions CI (`ci.yml`) and tag-triggered release build (`release.yml`).
- **Unified Settings & Workspace Persistence**: `File ▸ Settings` dialog (`General`, `Autosave`, `Assistant` tabs), `File ▸ Open Recent` (up to 10 projects with automatic pruning and `Clear Recent`), last used directory memory, and window/panel width persistence via `QSettings`.
- **Crash Logging & Recovery**: Automatic crash logs in `AppData\Local\XYplane\logs` (capped at 20 files), `Help ▸ Open Logs Folder`, periodic recovery backups in `AppData\Local\XYplane\recovery`, and startup recovery prompt (`Recover` / `Discard` / `Later`).
- **Usability & Update Checker**: Command-line `.xyp`/data file opening on startup (`sys.argv`) and asynchronous GitHub Releases version checking in `Help ▸ Check for Updates`.
- **Graph Tools & Formatting**: Graph toolbar tools (`Zoom` box, `Data reader`, `Mask points` / `Unmask points`), per-point formatting (`Points` section), inline double-click legend text editing, `All series` two-level formatting inheritance, hollow markers, 7 fill hatch patterns, and interactive `_FrameMinimap` dragging.
- **Branding**: Updated two-tier light app icon (`XYplane` monogram on 4-panel paper plane for OS/favicon sizes, full coordinate emblem for large branding).

## [0.1.0] - 2026-12-10

### Added
- Initial public release under `GPL-3.0-or-later`.
- Data worksheets with frozen 4-row metadata headers, formula engine, unit conversions, and CSV / Excel / `.opju` import.
- Publication-ready 2D, statistical, contour, surface, and multivariate plotting with 300 dpi raster and vector PDF/SVG export.
- Live-preview analysis engine (Fitting, Signal Processing, Calculus, Peaks, Statistics, DOE, Reliability).
- Overview workspace, Boards (`Fit` / `Grid` / `Free`), Full screen presentation, 2×2 split tabs, detached windows, and built-in AI Assistant + local Streamable HTTP MCP server.
