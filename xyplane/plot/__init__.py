"""Graph renderer.

render(graph, project, painter, rect)       Draw on any QPainter (screen, image, SVG, PDF).
export(graph, project, path, fmt, dpi)      Write png, svg or pdf (also jpg, tif).
build_scene(graph, project)                 Geometry for hit tests; draw it with draw_scene(scene, painter, rect).
The Graph.settings format is described in `xyplane.plot.settings`.
"""

from xyplane.plot.export import export, pixel_size, render_image
from xyplane.plot.render import build_scene, draw_scene, render

__all__ = ["render", "export", "render_image", "pixel_size", "build_scene", "draw_scene"]
