---
name: xyplane
description: Make scientific graphs with XYplane and save them as editable .xyp projects. Use when the user asks to plot or graph data (CSV, Excel or numbers in the chat) with XYplane, or asks for a .xyp file, or gives a .xyp file to read or change.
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
   book = xy.import_file("/path/data.csv")          # also .xlsx, .txt, .tsv, .dat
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
XYplane graph.

## Calls

- `xy.add_book(name, {"X": [1, 2], "Y": [3, 4]}, units={"Y": "MPa"}, roles={"E": "YErr"})`: data from the chat.
  The first column is X and the others are Y unless `roles` says X, Y, Z, YErr or Label. Returns the book id.
- `xy.import_file(path, name=None)`: returns the book id. `xy.import_warnings` lists cells that were read as empty.
- `xy.plot(book, x, y, kind="line", name=None, sheet=None)`: `y` is a name or a list. Returns the graph id.
- `xy.plot_kinds()`: `line`, `scatter`, `line+symbol`, `column`, `bar`, `area`, `drop_lines`, and `fill_between`,
  `grouped_columns`, `floating_column`, which need two Y columns.
- `xy.set_axis(graph, "x" or "y", minimum=None, maximum=None, log=None, title=None)`: give both limits or neither.
- `xy.set_title(graph, text)`: a title above the frame. Papers usually do without one.
- `xy.export(graph, path, dpi=300, overwrite=False)`: `.png`, `.jpg`, `.tif`, `.svg` or `.pdf`.
- `xy.save(path, overwrite=False)`: the `.xyp` project.

To change an existing project, make the first line of the script `xy = type(xy)("/path/project.xyp")`, and end it
with `xy.save(overwrite=True)` and `xy.close()`.

Errors that you can fix, such as a wrong column name, print one line that starts with `error:`.
