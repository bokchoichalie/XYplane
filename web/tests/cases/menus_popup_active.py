import runpy
from pathlib import Path


def build():
    menu = runpy.run_path(str(Path(__file__).with_name("menus_popup.py")))["build"]()
    menu.setActiveAction(menu.actions()[3])
    return menu
