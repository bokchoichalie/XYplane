"""The scenes the analysis picker plays for a chosen analysis: the panel filled in and pressed through, the
result."""

import copy

import pytest
from PySide6.QtCore import QEvent, QPointF
from PySide6.QtGui import QColor, QUndoStack
from PySide6.QtWidgets import QApplication, QWidget

from xyplane.ui import analysis_picker as ap, theme
from xyplane.ui.analysis_ops import OPS


@pytest.fixture(scope="module", autouse=True)
def _app():
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


def make_picker():
    return ap.AnalysisPicker(None, lambda op: None, lambda op: True)


def test_tutorial_chips_are_the_sections_and_the_result():
    picker = make_picker()
    picker.choose(OPS["materials.tensile"])
    assert picker.step_labels() == ["Input", "Method", "Output", "Result"]
    assert picker.step_key() == "input" and picker.chips[0].isChecked() and picker.playing


def test_tutorial_scenes_in_order_and_stop_after_two_laps():
    picker = make_picker()
    picker.choose(OPS["signal.fft_filter"])
    seen = [picker.step_key()]
    while picker.playing:
        picker.step()
        seen.append(picker.step_key())
        assert len(seen) < 40
    lap = ["input", "input", "method", "method", "output", "result"]
    assert seen == lap + lap
    assert picker.laps == 2 and not picker.playing


def test_tutorial_chip_follows_the_scene_and_a_click_shows_its_first_scene():
    picker = make_picker()
    picker.choose(OPS["signal.fft_filter"])
    picker.step()
    assert picker.step_key() == "input" and picker.chips[0].isChecked()
    picker.step()
    assert picker.step_key() == "method" and picker.chips[1].isChecked() and not picker.chips[0].isChecked()
    picker.step()
    assert picker.chips[1].isChecked()
    picker.chips[1].click()
    assert picker.step_index == 2 and not picker.playing and picker.chips[1].isChecked()
    picker.chips[1].click()
    assert picker.chips[1].isChecked()
    picker.replay()
    assert picker.playing and picker.step_index == 0


def test_tutorial_hover_pauses_the_timer_step():
    picker = make_picker()
    picker.show()
    picker.choose(OPS["signal.fft_filter"])
    QApplication.sendEvent(picker.preview, QEvent(QEvent.Enter))
    picker._tick()
    assert picker.step_index == 0
    QApplication.sendEvent(picker.preview, QEvent(QEvent.Leave))
    picker._tick()
    assert picker.step_index == 1
    picker.close()


def test_tutorial_input_names_the_columns_and_units():
    picker = make_picker()
    picker.choose(OPS["materials.tensile"])
    note = picker.preview_note.text()
    assert "Tensile test of a steel bar" in note and "X: Strain (%)  Y: Stress (MPa)" in note


def test_tutorial_method_names_the_changed_settings():
    picker = make_picker()
    picker.choose(OPS["signal.fft_filter"])
    picker.pick_step(1)
    assert picker.preview_note.text() == "Method: Low Pass, cutoff frequency 15"
    picker.choose(OPS["materials.tensile"])
    picker.pick_step(1)
    assert picker.preview_note.text() == "Default settings"


def test_tutorial_balloons_say_what_to_do_in_order():
    scenes = ap.tutorial_scenes(OPS["signal.fft_filter"])
    assert [(s.key, s.number, s.balloon) for s in scenes[:-1]] == [
        ("input", 1, "Choose X and Y"), ("input", 2, "Press Next"),
        ("method", 3, "Set Cutoff frequency to 15"), ("method", 4, "Press Next"),
        ("output", 5, "Press Apply")]
    assert scenes[-1].key == "result" and scenes[-1].balloon == ""
    # Input names come from the analysis; a method with nothing changed keeps its defaults.
    assert [s.balloon for s in ap.tutorial_scenes(OPS["stats.t2"])[:3]] == [
        "Choose Column A and Column B", "Press Next", "Keep the defaults"]
    # Marks are fields too.
    assert ap.tutorial_scenes(OPS["materials.modulus"])[2].balloon.startswith("Set From X to ")


def _ring_pixels(scene):
    """The accent pixels on the left edge of the ring of a scene, over the rows of its button."""
    ring = scene.target.adjusted(-3, -3, 3, 3)
    image = scene.picture.toImage()
    accent = QColor(theme.ACCENT)
    y = int(ring.center().y())
    near = [image.pixelColor(x, y) for x in range(int(ring.left()) - 2, int(ring.left()) + 3)]
    return [c for c in near if abs(c.red() - accent.red()) + abs(c.green() - accent.green())
            + abs(c.blue() - accent.blue()) < 60]


def test_tutorial_ring_is_drawn_on_the_button_that_is_pressed():
    scenes = ap.tutorial_scenes(OPS["signal.fft_filter"])
    assert scenes[0].target is None and scenes[2].target is None
    for index in (1, 3, 4):
        scene = scenes[index]
        assert scene.target is not None and _ring_pixels(scene)
        assert len(scene.clicks) == 1 and scene.target.contains(scene.clicks[0])
        # The button itself sits inside the ring, below the panel text.
        assert 0 < scene.target.left() < scene.target.right() < ap.PREVIEW_SIZE.width()
        assert scene.target.bottom() < ap.PREVIEW_SIZE.height() - ap.BALLOON_STRIP
    # Next sits left of Apply's place on a later page: the two rings are on different buttons.
    assert scenes[1].target != scenes[4].target


def _cursor_at(image, point):
    """Whether the outline of the cursor, drawn in ink, is just below and right of `point`."""
    ink = QColor(theme.INK)
    for dx in range(0, 3):
        for dy in range(1, 14):
            c = image.pixelColor(int(point.x()) + dx, int(point.y()) + dy)
            if abs(c.red() - ink.red()) + abs(c.green() - ink.green()) + abs(c.blue() - ink.blue()) < 90:
                return True
    return False


def test_tutorial_cursor_moves_to_each_box_and_clicks_it():
    scenes = ap.tutorial_scenes(OPS["signal.fft_filter"])
    scene = scenes[0]
    # X, then Y.
    assert len(scene.clicks) == 2 and scene.clicks[0].y() < scene.clicks[1].y()
    start = QPointF(250, 200)
    # Before the first click: the panel without the boxes, the cursor where it sets out.
    first = ap.cursor_frame(scene, start, 0).toImage()
    assert _cursor_at(first, start)
    bare, boxed = scene.plain.toImage(), scene.picture.toImage()
    box_pixels = [(x, y) for x in range(0, bare.width(), 2) for y in range(0, bare.height(), 2)
                  if bare.pixel(x, y) != boxed.pixel(x, y) and abs(x - start.x()) + abs(y - start.y()) > 30]
    assert box_pixels and all(first.pixel(x, y) == bare.pixel(x, y) for x, y in box_pixels)
    halfway = ap.cursor_frame(scene, start, ap.MOVE_MS / 2).toImage()
    middle = QPointF((start.x() + scene.clicks[0].x()) / 2, (start.y() + scene.clicks[0].y()) / 2)
    assert _cursor_at(halfway, middle)
    # The boxes show from the first click on, and the cursor rests on the last point.
    end = ap.cursor_frame(scene, start, ap.motion_ms(scene)).toImage()
    assert _cursor_at(end, scene.clicks[-1])
    assert ap.cursor_frame(scene, start, ap.MOVE_MS + 1).toImage() != ap.cursor_frame(scene, start, ap.MOVE_MS - 1).toImage()


def test_tutorial_only_the_box_clicked_last_is_lit():
    scene = ap.tutorial_scenes(OPS["signal.fft_filter"])[0]
    start = QPointF(250, 200)
    assert len(scene.stages) == 2 and scene.stages[-1].toImage() == scene.picture.toImage()
    bare, first, second = (s.toImage() for s in (scene.plain, *scene.stages))
    x_row = [(x, int(scene.clicks[0].y())) for x in range(bare.width())]
    row = [(x, int(scene.clicks[1].y())) for x in range(bare.width())]
    # After the X click only X is lit; after the Y click only Y.
    assert any(first.pixel(x, y) != bare.pixel(x, y) for x, y in x_row)
    assert all(first.pixel(x, y) == bare.pixel(x, y) for x, y in row)
    assert any(second.pixel(x, y) != bare.pixel(x, y) for x, y in row)
    assert all(second.pixel(x, y) == bare.pixel(x, y) for x, y in x_row)
    step = ap.MOVE_MS + ap.CLICK_MS
    after_x = ap.cursor_frame(scene, start, step + ap.MOVE_MS / 2).toImage()
    far = [(x, y) for x, y in row if abs(x - scene.clicks[1].x()) > 40 and abs(x - scene.clicks[0].x()) > 40]
    assert far and all(after_x.pixel(x, y) == bare.pixel(x, y) for x, y in far)


def test_tutorial_scene_times_give_a_setting_longer_than_a_button():
    scenes = ap.tutorial_scenes(OPS["signal.fft_filter"])
    boxes, button, result = scenes[2], scenes[3], scenes[-1]
    assert ap.scene_ms(boxes) == ap.motion_ms(boxes) + ap.HOLD_MS["boxes"] > ap.scene_ms(button)
    assert ap.scene_ms(result) == ap.REVEAL_MS + ap.HOLD_MS["result"]
    picker = make_picker()
    picker.show()
    picker.choose(OPS["signal.fft_filter"])
    assert picker.timer.isSingleShot() and picker.timer.interval() == ap.scene_ms(picker.scenes[0])
    picker._tick()
    assert picker.timer.interval() == ap.scene_ms(picker.scenes[1])
    picker.close()


def test_tutorial_cursor_sets_out_from_the_last_click_of_the_scene_before():
    picker = make_picker()
    picker.choose(OPS["signal.fft_filter"])
    picker.go_to(1)
    assert picker.cursor_start() == picker.scenes[0].clicks[-1]
    picker.finish_reveal()
    assert _cursor_at(picker.preview.pixmap().toImage(), picker.scenes[1].clicks[-1])


def test_tutorial_result_reveals_then_gives_the_key_value():
    picker = make_picker()
    picker.choose(OPS["materials.tensile"])
    picker.pick_step(3)
    assert picker.step_key() == "result" and picker.preview_note.text() == ""
    picker.finish_reveal()
    assert picker.preview_note.text() == "Tensile Strength (MPa) 461.4"
    assert picker.preview.pixmap().toImage() == ap.thumbnail(OPS["materials.tensile"], ap.PREVIEW_SIZE).toImage()


def test_tutorial_result_shows_the_first_row_of_the_shown_columns():
    picker = make_picker()
    picker.choose(OPS["stats.t2"])
    picker.pick_step(3)
    picker.finish_reveal()
    assert picker.preview_note.text().startswith("p-value ")


def test_tutorial_make_analysis_has_a_method_scene_an_apply_ring_and_the_design():
    picker = make_picker()
    picker.choose(OPS["doe.ccd"])
    assert picker.step_labels() == ["Method", "Result"]
    assert picker.steps == ["method", "method", "result"]
    assert picker.step_key() == "method" and picker.preview_note.text().startswith("Method: ")
    scenes = picker.scenes
    assert scenes[0].balloon.startswith("Set Number of factors to 2") and scenes[1].balloon == "Press Apply"
    assert "Temperature, Time" in scenes[0].caption
    assert scenes[0].target is None and _ring_pixels(scenes[1])
    picker.pick_step(1)
    picker.finish_reveal()
    assert picker.preview_note.text().startswith("13 runs. Temperature is across, Time is up.")


def test_tutorial_scenes_are_made_once_per_analysis():
    op = OPS["signal.fft_filter"]
    first = ap.tutorial_scenes(op)
    assert ap.tutorial_scenes(op) is first
    assert [s.key for s in first] == ["input", "input", "method", "method", "output", "result"]


def test_tutorial_choosing_again_does_not_make_the_scenes_again(monkeypatch):
    picker = make_picker()
    picker.choose(OPS["signal.smooth"])
    monkeypatch.setattr(ap, "_panel_scenes", lambda *a, **k: pytest.fail("scenes made again"))
    picker.choose(OPS["signal.fft_filter"])
    picker.choose(OPS["signal.smooth"])
    assert picker.scenes


def test_tutorial_result_marks_the_range_on_the_input():
    plain = ap.tutorial_scenes(OPS["signal.smooth"])[-1]
    sample = analysis_samples_for("signal.smooth")
    assert plain.base.toImage() == ap.input_picture(OPS["signal.smooth"], sample.chosen, ap.PREVIEW_SIZE).toImage()
    marked = ap.tutorial_scenes(OPS["materials.modulus"])[-1]
    sample = analysis_samples_for("materials.modulus")
    assert marked.base.toImage() != ap.input_picture(OPS["materials.modulus"], sample.chosen,
                                                     ap.PREVIEW_SIZE).toImage()


def analysis_samples_for(op_id):
    from xyplane.ui import analysis_samples
    return analysis_samples.build(OPS[op_id])


def test_tutorial_scenes_leave_the_users_project_and_window_alone():
    from xyplane.ui.analysis_panel import AnalysisPanel
    # Panels other tests left behind are not this test's business; only the ones the scenes make are.
    import livewidgets
    earlier = {id(w) for w in livewidgets.top_level_widgets() if isinstance(w, AnalysisPanel)}
    window = QWidget()
    window.undo_stack = QUndoStack(window)
    project = analysis_samples_for("signal.fft_filter").project
    before = [copy.deepcopy(node.meta) for node in project.root.children]
    picker = ap.AnalysisPicker(window, lambda op: None, lambda op: True)
    for op_id in ("signal.fft_filter", "materials.modulus", "stats.t2", "doe.ccd"):
        picker.choose(OPS[op_id])
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert [node.meta for node in project.root.children] == before
    assert all("analyses" not in node.meta for node in project.root.children)
    assert window.undo_stack.count() == 0
    # The panels the scenes were grabbed from are gone.
    assert not [w for w in livewidgets.top_level_widgets() if isinstance(w, AnalysisPanel) and id(w) not in earlier]


def test_tutorial_every_analysis_has_panel_scenes():
    for op in OPS.values():
        keys = [s.key for s in ap.tutorial_scenes(op)]
        assert keys[-1] == "result" and len(keys) > 1, op.id
        assert all(s.picture.size() == ap.PREVIEW_SIZE for s in ap.tutorial_scenes(op)), op.id
