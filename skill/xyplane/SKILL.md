---
name: xyplane
description: Make scientific graphs and data analyses with XYplane and save them as editable .xyp projects. Use when the user asks to plot, graph, fit or analyze data (CSV, Excel or numbers in the chat) with XYplane, or asks for a .xyp file, or gives a .xyp file to read or change. Covers line, scatter, bar, contour, heatmap, 3D, statistics, ternary and polar graphs, curve fitting, statistics, peaks, reliability, design of experiments and multi-graph figures.
---

# XYplane

XYplane is a program for scientific graphs. This skill runs it without a window. The user gets an image and a
`.xyp` project that opens in the desktop program and in the browser version at
https://bokchoichalie.github.io/XYplane/app/.

## Steps

1. Run the setup once per conversation. It takes about a minute and needs network access to PyPI.

   ```bash
   bash scripts/setup.sh
   ```

2. Write a Python script and run it. `xy` is the open project, and it is already defined in the script.

   ```python
   book = xy.import_file("/path/data.csv")          # also .xlsx, .txt, .tsv, .dat, .opju
   print(xy.summary())                                # sheets, columns, units, graphs
   graph = xy.plot(book, "Strain", ["Stress"], kind="line+symbol", name="Tensile")
   xy.set_axis(graph, "x", title="Strain (%)")
   xy.set_axis(graph, "y", minimum=0, maximum=400, title="Stress (MPa)")
   xy.export(graph, "/path/tensile.png", dpi=300, overwrite=True)
   xy.export(graph, "/path/tensile.pdf", overwrite=True)
   xy.save("/path/tensile.xyp", overwrite=True)
   ```

   ```bash
   bash scripts/xy.sh job.py
   ```

3. Look at the PNG before you answer. Correct the ranges and titles if they are wrong.
4. Give the user the PNG (or PDF, SVG) and the `.xyp` file.

If the setup fails, tell the user what it printed. Do not draw the graph with another library and call it an
XYplane graph. Take fit results and statistics from `run_analysis`, not from your own calculation.

To change an existing project, make the first line of the script `xy = type(xy)("/path/project.xyp")`, and end it
with `xy.save(overwrite=True)` and `xy.close()`.

Errors that you can fix, such as a wrong column name, print one line that starts with `error:` and lists the names
that work. Books, graphs and boards are named by their id or their name.

## Data

- `xy.add_book(name, {"X": [1, 2], "Y": [3, 4]}, units={"Y": "MPa"}, roles={"E": "YErr"})`: data from the chat.
  The first column is X and the others are Y unless `roles` says X, Y, Z, YErr or Label. Returns the book id.
- `xy.import_file(path, name=None, sheets=None, separator=None, skip=0, header=None, encoding=None)`: returns the
  book id. `skip` drops lines at the top and `header` is the number of header rows (0 to 3: name, unit, long name).
  `xy.import_warnings` lists cells that were read as empty.
- `xy.read_data(book, sheet=None, columns=None, start=0, count=None)`: units, roles, formulas and values.
- `xy.set_column(book, "Stress", formula="Load / 12.5", unit="MPa")`: adds or changes a column. It also takes
  `values`, `name`, `role`, `title`, `legend`, `decimals`, and `convert=True` to convert the values to the new `unit`.
- `xy.add_sheet(book, columns, name)`, `xy.edit_rows(book, insert_at=, count=, delete=[...])`,
  `xy.delete_columns(book, [...])`, `xy.export_data(book, "/path/data.xlsx")` (or `.csv`).

## Graphs

- `xy.plot(book, x, y, kind="line", name=None, sheet=None, z=None, label=None, yerr=None, options=None)`: returns the
  graph id. `y` is a name or a list. One `x` serves every `y`, and a list gives one x for each y. `yerr` pairs with `y`.
  `z` is the height or color of a contour, heatmap or 3D kind, and colors the points of a scatter graph.
- `xy.plot_kinds()` prints what columns and options each kind takes. The kinds:
  - 2D: `line`, `scatter`, `line+symbol`, `line_series`, `drop_lines`, `area`, `fill_between`, `column`, `bar`,
    `grouped_columns`, `floating_column`
  - Several axes or panels: `double-y`, `multi-y`, `panels`, `stacked-panels`, `offset-lines`, `waterfall`
  - Statistics: `box-plot`, `grouped-box`, `violin`, `histogram`, `strip`, `interval`, `pareto`, `effects-pareto`,
    `control-chart`, `probability`, `qq-plot`, `kde-2d`, `marginal`, `scatter-matrix`, `pca-scores`, `pca-loadings`,
    `biplot`, `pca-scree`, `dendrogram`, `main-effects`, `interaction`, `parallel`
  - Contour and 3D: `contour`, `heatmap`, `surface`, `scatter-3d`, `bars-3d`, `trajectory-3d`, `vector-3d`,
    `waterfall-3d`
  - Special: `polar`, `polar-contour`, `smith`, `ternary`, `ternary-contour`, `vector`
- `xy.add_series(graph, book, y, x=None, kind=None, yerr=None, layer=0)`: `layer` 1 is the second axis or panel.

```python
xy.plot(book, "X", "Y", z="Height", kind="contour")
xy.plot(book, y="Diameter", kind="histogram", options={"bins": 20})
xy.plot(book, "t", ["Load", "Temp"], kind="double-y")
```

## Look

- `xy.set_axis(graph, axis, minimum=None, maximum=None, log=None, title=None)`: `axis` is "x", "y", "top", "right", or
  "y2" and so on. Give both limits or neither.
- `xy.set_title(graph, text)`: a title above the frame. Papers usually do without one.
- `xy.get_format(graph)` shows every value of the look, and `xy.set_format(graph, changes)` changes the ones you give,
  in the same shape. None puts a value back to automatic, or removes a series or an annotation.

  ```python
  xy.set_format(graph, {
      "frame": {"width_mm": 120}, "text": {"tick_pt": 14}, "legend": {"place": "inside_top_left"},
      "axes": {"x": {"step": 2, "grid_major": True}},
      "series": {0: {"color": "#C0392B", "marker": "circle", "name": "Steel"}, 1: {"dash": "dash"}}})
  ```

- `xy.annotate(graph, "text", 2.5, 300, text="Yield", font_pt=14)`: also "rect" and "ellipse" (`w_mm`, `h_mm`), and
  "line" and "arrow" (`x1`, `y1`, `x2`, `y2`), in the units of the axes.
- `xy.copy_format(graph, [other], scope="style")`: "all" copies ranges and sizes too.

## Analyses

- `xy.list_analyses()` prints the 86 analyses: fits (`fit.linear`, `fit.poly`, `fit.nl`, `fit.user`, ...), signal,
  calculus, peaks, curves, materials, statistics, ANOVA, multivariate, DOE and reliability.
  `xy.list_analyses("fit.nl")` adds the inputs, the parameters, their defaults and their choices. Look there first.
- `xy.run_analysis(analysis, item, inputs=None, params=None, series=None, sheet=None, update=None)`: `item` is a book or
  a graph. `inputs` is {key: column name or a list} and `params` is {key: value}. Returns the note, the table of
  results, the new columns, and for a graph the id of a copy with the curve on it (`"graph"`). The results are in the
  project and follow later changes of the data. `update` names an analysis to run again with other values.

```python
fit = xy.run_analysis("fit.linear", graph, series=0)
print(fit["note"], fit["table"])
xy.export(fit["graph"], "/path/fit.png", overwrite=True)
xy.run_analysis("stats.t2", book, inputs={"a": "Before", "b": "After"})
design = xy.run_analysis("doe.ccd", params={"factors": 2})["book"]    # makes a design table; no item
```

## Figures and files

- `xy.add_board([g1, g2, g3, g4], columns=2, gap_mm=5, width_mm=180, letters=True)`: several graphs in one figure with
  (a), (b), (c). Returns a board id for `export`. `xy.set_board(board, ...)` changes it. With more columns than rows
  the graphs fill column by column.
- `xy.export(graph_or_board, path, dpi=300, overwrite=False, transparent=False)`: `.png`, `.jpg`, `.tif`, `.svg` or
  `.pdf`.
- `xy.save(path, overwrite=False)`: the `.xyp` project.
- `xy.add_note(text)`, `xy.add_folder(name)`, `xy.move(item, folder)`, `xy.rename(item, name)`, `xy.duplicate(item)`,
  `xy.delete(item)`.
