"""The stand-in as a whole: every widget module loads, and no private name clashes with the application."""

import sys
from pathlib import Path

from PySide6 import QtWidgets

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))


def test_every_widget_module_loads():
    assert QtWidgets.BROKEN == {}


def test_no_private_name_of_the_application_is_taken():
    import check_names
    assert check_names.clashes() == []


def test_no_private_name_is_a_method_here_and_data_there():
    import check_names
    assert check_names.kind_clashes() == []
