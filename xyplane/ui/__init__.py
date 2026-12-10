"""Main window and its plug-in API (`xyplane.ui.mainwindow.MainWindow`).

window.register_editor(kind, factory)   kind: 'book' | 'graph' | 'board' | 'note'. factory(item, window) -> QWidget.
                                         Opening the item in the Project tree opens it as a tab. No editor: placeholder tab.
editor.editor_kind                      Every editor widget sets it to its kind. Toolbar groups follow it.
editor.properties_widget()              Optional. The widget the PROPERTIES panel shows while the editor is current.
                                         MainWindow swaps the panel on current_editor_changed; editors never hide it.
window.refresh_properties(editor)       Call it when properties_widget() of `editor` would return something else.
                                         It acts only while `editor` is the current editor.
window.set_properties(widget_or_None)   Show a widget in the PROPERTIES panel directly; None shows the empty state.
window.set_analysis_widget(widget_or_None)  Content of the ANALYSIS panel above PROPERTIES; None shows the empty hint.
window.expand_analysis(True/False)      Open or fold the ANALYSIS panel. It starts folded. window.analysis_expanded reads it.
window.status_message(text)             Message in the status bar.
window.project, window.project_changed  Current Project; signal(project) after New, Open and tree changes.
window.commands                         CommandRegistry. Register a Command once; use window.add_to_menu(menu, id)
                                         and window.add_to_toolbar(id, kind=None) to show it. kind None: always shown.
                                         kind 'book' | 'graph' | 'board' | 'note': shown only while the current editor
                                         (the active tab area when split) has that editor_kind.
                                         window.add_toolbar_separator(kind=None) follows the same rule.
                                         MainWindow calls commands.refresh() on every current_editor_changed; call it
                                         yourself only when other state that a command's `enabled` reads changes.
window.undo_stack                       The project QUndoStack. The window shows `*` while the stack is not at its saved
                                         state. window.mark_modified() is only for changes that are not on the stack.
window.active_undo_stack                The stack that Undo and Redo use: the Overview's own stack while the Overview is
                                         on (an editor with an `undo_stack` attribute), otherwise window.undo_stack.
window.data_edit_hooks                  List of callables hook(book). A sheet edit of `book` opens an undo macro, pushes
                                         the edit, then calls window.data_edited(book), which runs the hooks. Whatever
                                         a hook pushes on the undo stack is part of that edit's single undo step.
                                         Undo and redo do not call hooks. Hooks must not raise.
Project tree                            window.add_nodes(folder_or_None, nodes), window.remove_nodes(nodes),
                                         window.refresh_tree(): change project and tree, no undo.
                                         window.push_add_nodes(nodes, text, folder=None): add as one undo step
                                         (folder default: window.target_folder()) and select the first node.
                                         window.new_item(kind) uses it. A plug-in that adds items pushes them with
                                         push_add_nodes, so New and Import undo in one step.
window.parent_folder(node)              The Folder that holds `node`, or None for the root and for unknown nodes.
window.next_name(label)                 "label N" with N one above the highest "label N" in the project.
window.open_item(node),window.close_item(node), window.current_editor(), window.current_editor_changed.
window.register_overview(factory)       factory(window) -> QWidget, the Overview workspace; built when Overview is first
                                         turned on. The toolbar button Overview (command view.overview) is enabled once a
                                         factory is registered.
window.set_overview(on), window.toggle_overview(), window.overview_active
                                         Overview fills the center and hides the tab areas. While it is on,
                                         window.current_editor() is the Overview editor (editor_kind 'board'), so board
                                         toolbar buttons and Properties follow it. The 'graph' toolbar buttons show too;
                                         the Overview editor's graph_target() gives the GraphEditor they act on (the
                                         selected graph). open_item turns it off. A new or opened project turns it off
                                         and drops the Overview, so the next one starts fresh.
window.set_tree_badges(map_or_None)     {node id: (number, selected)}: number squares left of the icons of tree rows, e.g.
                                         the place of a graph on a board. None removes them. Board editors call it for
                                         the current editor.
"""
