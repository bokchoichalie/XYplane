"""Main window and its plug-in API (`xyplane.ui.mainwindow.MainWindow`).

window.register_editor(kind, factory)   kind: 'book' | 'graph' | 'board' | 'note'. factory(item, window) -> QWidget.
                                         Opening the item in the Project tree opens it as a tab. No editor: placeholder tab.
editor.editor_kind                      Every editor widget sets it to its kind. Toolbar groups follow it.
editor.properties_widget()              Optional. The widget the PROPERTIES panel shows while the editor is current.
                                         MainWindow swaps the panel on current_editor_changed; editors never hide it.
window.refresh_properties(editor)       Call it when properties_widget() of `editor` would return something else.
                                         It acts only while `editor` is the current editor.
window.set_properties(widget_or_None)   Show a widget in the PROPERTIES panel directly; None shows the empty state.
window.show_project_panel()              Open the Project and Assistant overlay when the side panels are collapsed.
window.set_analysis_widget(widget_or_None)  Content of the ANALYSIS panel above PROPERTIES; None shows the empty hint.
window.expand_analysis(True/False)      Open or fold the ANALYSIS panel. It starts folded. window.analysis_expanded reads it.
window.status_message(text)             Message in the status bar.
window.project, window.project_changed  Current Project; signal(project) after New, Open and tree changes.
window.commands                         CommandRegistry. Register a Command once; use window.add_to_menu(menu, id)
                                         and window.add_to_toolbar(id, kind=None) to show it. kind None: always shown.
                                         kind 'book' | 'graph' | 'board' | 'note': shown only while the current editor
                                         (the active tab area when split) has that editor_kind.
                                         add_to_toolbar accepts before=command_id to position a button before an existing one.
                                         window.add_toolbar_separator(kind=None) follows the same rule.
                                         MainWindow calls commands.refresh() on every current_editor_changed; call it
                                         yourself only when other state that a command's `enabled` reads changes.
window.undo_stack                       The project QUndoStack. The window shows `*` while the stack is not at its saved
                                         state. window.mark_modified() is only for changes that are not on the stack.
window.undo_stack.group_changes(title)  A context manager that records edits as one Undo step, starting the macro
                                         when the first command is pushed or an inner macro begins.
window.active_undo_stack                The stack that Undo and Redo use: the Overview's own stack while the Overview is
                                         on (an editor with an `undo_stack` attribute), otherwise window.undo_stack.
                                         A plot type conversion in Overview uses the project stack until the layout changes.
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
window.open_item(node, after=None), window.close_item(node), window.current_editor(), window.current_editor_changed.
                                         An item opened with `after` goes to the right of that main-window tab.
window.set_editor_tab_label(editor, text, tip)
                                         Update the editor's tab label and tooltip while preserving its item identity.
window.register_overview(factory)       factory(window) -> QWidget, the Overview workspace; built when Overview is first
                                         turned on. The toolbar button Overview (command view.overview) is enabled once a
                                         factory is registered.
window.remove_nodes(nodes) is not undoable. window.push_remove_nodes(nodes, text=None) deletes as one undo step: undo
                                         puts every node back in its folder at its old place and opens the tabs again that
                                         were open. window.delete_items(nodes) is the user path (Delete key and menu of the
                                         tree, command tree.delete): a Book that graphs use is deleted only after a question
                                         that lists those graphs (graphs_using_book(project, book)).
Detached windows                        window.detach_tab(editor, pos=None) shows a tab in a window of its own (tab menu
                                         "Move to new window", or drag the tab out of the main window; drop_tab(editor, None,
                                         "window", pos)). The window shares the project and has its own Properties panel,
                                         menu bar and toolbar. While it is the active window, window.current_editor() is its
                                         editor, so commands, toolbar groups and Properties follow it; activating the main
                                         window gives current_editor() back to the main tabs. window.return_to_main(target=None)
                                         or closing the window makes the editor a tab again. A new or opened project, and
                                         deleting the item, close the windows. window.detached_windows lists them.
window.all_editors(kind=None)           Editors in all main tab areas and independent windows, optionally filtered by kind.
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
Zoom API (editors)                      editor.zoom_factor() (1.0 = 100%), editor.set_zoom(f), editor.zoom_fit(),
                                         editor.zoom_changed Signal(float), optional editor.zoom_enabled().
                                         xyplane.ui.statusbar.install(window) shows [Fit] [-] NN% [+] in the status bar
                                         for the current editor and hides it when the editor has no zoom API. Ctrl+=,
                                         Ctrl+-, Ctrl+0 (Fit) and Ctrl+1 (100%) act on the current editor.
                                         Sheet: 25-400%, Fit is 100%. Graph: the page size on screen, Fit is the page
                                         fitted to the window. Board: Free layout only.
Selection statistics (editors)          editor.stats_changed Signal(dict_or_None) and editor.last_stats: Count, Mean
                                         and SD of the selected cells, shown by the status bar. None: still computing. {}: no
                                         selection.
"""
