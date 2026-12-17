"""Unified Settings dialog combining General, Numbers, Export, Autosave, and Assistant tabs."""

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFontComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from xyplane import assistant_provider as api
from xyplane import credentials, prefs
from xyplane.ui import assistant
from xyplane.ui.assistant_mcp import MCPSettings
from xyplane.ui.kit import CheckBox, push_button


class SettingsDialog(QDialog):
    """Modal settings dialog with General, Numbers, Export, Autosave, and optional Assistant tabs."""

    def __init__(self, window):
        super().__init__(window)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(460)
        self.window = window
        self.chat = getattr(getattr(window, "_assistant", None), "content", None)
        self._assistant_dirty = False
        self._loading_assistant = False

        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)

        self._build_general_tab()
        self._build_numbers_tab()
        self._build_export_tab()
        self._build_autosave_tab()
        if self.chat is not None:
            self._build_assistant_tab()

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _build_general_tab(self):
        tab = QWidget()
        form = QFormLayout(tab)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.font_combo = QFontComboBox()
        self.font_combo.setCurrentFont(QFont(prefs.default_font()))
        form.addRow("Default graph font", self.font_combo)

        hint = QLabel("The font applies to newly created graphs.")
        hint.setWordWrap(True)
        hint.setObjectName("EmptyHint")
        form.addRow(hint)

        self.tabs.addTab(tab, "General")

    def _build_numbers_tab(self):
        tab = QWidget()
        form = QFormLayout(tab)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.reader_digits = QComboBox()
        self.reader_digits.addItem("Auto", None)
        for n in range(prefs.MIN_DIGITS, prefs.MAX_DIGITS + 1):
            self.reader_digits.addItem(str(n), n)
        self.reader_digits.setCurrentIndex(max(0, self.reader_digits.findData(prefs.reader_digits())))
        self.reader_digits.setToolTip("Significant digits of the Data reader. Auto follows the tick step of the axis.")
        form.addRow("Data reader digits", self.reader_digits)

        self.result_digits = QSpinBox()
        self.result_digits.setRange(prefs.MIN_DIGITS, prefs.MAX_DIGITS)
        self.result_digits.setValue(prefs.result_digits())
        self.result_digits.setToolTip("Significant digits of the values an analysis shows.")
        form.addRow("Result digits", self.result_digits)

        self.sci_exponent = QComboBox()
        for exp in prefs.SCI_EXPONENTS:
            self.sci_exponent.addItem(f"1e{exp}", exp)
        self.sci_exponent.setCurrentIndex(max(0, self.sci_exponent.findData(prefs.sci_exponent())))
        self.sci_exponent.setToolTip("A value at or above this, or below its reciprocal, shows as 1.2e5.")
        form.addRow("Scientific notation", self.sci_exponent)

        hint = QLabel("These change how numbers read on screen. Stored values and calculations stay as they are.")
        hint.setWordWrap(True)
        hint.setObjectName("EmptyHint")
        form.addRow(hint)

        self.tabs.addTab(tab, "Numbers")

    def _build_export_tab(self):
        tab = QWidget()
        form = QFormLayout(tab)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.export_format = QComboBox()
        for fmt in prefs.EXPORT_FORMATS:
            self.export_format.addItem(fmt.upper(), fmt)
        idx = self.export_format.findData(prefs.default_export_format())
        self.export_format.setCurrentIndex(max(0, idx))
        form.addRow("Default export format", self.export_format)

        self.export_dpi = QSpinBox()
        self.export_dpi.setRange(1, 2400)
        self.export_dpi.setSuffix(" dpi")
        self.export_dpi.setValue(prefs.default_export_dpi())
        form.addRow("Default export resolution", self.export_dpi)

        self.export_transparent = QCheckBox("Transparent background")
        self.export_transparent.setChecked(prefs.export_transparent())
        self.export_transparent.setToolTip("PNG, SVG, PDF and TIF leave the page background out. "
                                           "JPG cannot be transparent and keeps a white page.")
        form.addRow(self.export_transparent)

        self.size_unit = QComboBox()
        self.size_unit.addItem("mm", "mm")
        self.size_unit.addItem("inch", "inch")
        self.size_unit.setCurrentIndex(max(0, self.size_unit.findData(prefs.size_unit())))
        self.size_unit.setToolTip("The unit of the figure width and offsets of a board.")
        form.addRow("Size unit", self.size_unit)

        hint = QLabel("Format and resolution apply to newly created graphs and boards.")
        hint.setWordWrap(True)
        hint.setObjectName("EmptyHint")
        form.addRow(hint)

        self.tabs.addTab(tab, "Export")

    def _build_autosave_tab(self):
        tab = QWidget()
        form = QFormLayout(tab)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.autosave_enabled = QCheckBox("Enable automatic backup")
        self.autosave_enabled.setChecked(prefs.autosave_enabled())
        form.addRow(self.autosave_enabled)

        self.autosave_interval = QSpinBox()
        self.autosave_interval.setRange(1, 120)
        self.autosave_interval.setSuffix(" min")
        self.autosave_interval.setValue(prefs.autosave_interval_min())
        self.autosave_interval.setEnabled(self.autosave_enabled.isChecked())
        self.autosave_enabled.toggled.connect(self.autosave_interval.setEnabled)
        form.addRow("Backup interval", self.autosave_interval)

        hint = QLabel("Recovery backups protect unsaved work if XYplane closes unexpectedly.")
        hint.setWordWrap(True)
        hint.setObjectName("EmptyHint")
        form.addRow(hint)

        self.tabs.addTab(tab, "Autosave")

    def _build_assistant_tab(self):
        tab = QWidget()
        form = QFormLayout(tab)
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self._assistant_form = form

        self.provider = QComboBox()
        self.provider.addItems(api.PROVIDERS)
        self.provider.setCurrentText(self.chat.provider)
        self.model = QLineEdit()
        self.url = QLineEdit()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)

        for label, widget in (
            ("Provider", self.provider),
            ("Model", self.model),
            ("Base URL", self.url),
            ("API key", self.key),
        ):
            form.addRow(label, widget)

        self.remember = CheckBox("Remember key")
        self.remember.setChecked(self.chat.remember)
        self.forget_button = push_button("Forget key")
        self.remember_row = QWidget()
        remember_layout = QHBoxLayout(self.remember_row)
        remember_layout.setContentsMargins(0, 0, 0, 0)
        remember_layout.addWidget(self.remember, 1)
        remember_layout.addWidget(self.forget_button)
        form.addRow(self.remember_row)
        self.key_note = QLabel()
        self.key_note.setWordWrap(True)
        self.key_note.setObjectName("EmptyHint")
        form.addRow(self.key_note)

        self.values = QCheckBox("Send data values")
        self.values.setChecked(self.chat.values)
        form.addRow(self.values)

        self.assistant_hint = QLabel("Choose a model that supports tool calling.")
        self.assistant_hint.setWordWrap(True)
        form.addRow(self.assistant_hint)

        mcp_btn = QPushButton("External MCP…")
        mcp_btn.clicked.connect(self._open_mcp_settings)
        form.addRow(mcp_btn)

        self._assistant_tab = tab
        self.tabs.addTab(tab, "Assistant")

        self.provider.currentTextChanged.connect(self._on_provider_changed)
        self.model.textEdited.connect(self._mark_assistant_dirty)
        self.url.textEdited.connect(self._on_url_edited)
        self.key.textEdited.connect(self._mark_assistant_dirty)
        self.values.toggled.connect(self._mark_assistant_dirty)
        self.remember.toggled.connect(self._mark_assistant_dirty)
        self.remember.toggled.connect(self._update_key_note)
        self.forget_button.clicked.connect(self._forget_key)
        self._load_assistant_provider(self.provider.currentText())

    def _mark_assistant_dirty(self, *_):
        if not self._loading_assistant:
            self._assistant_dirty = True

    def _on_provider_changed(self, provider):
        self._mark_assistant_dirty()
        self._load_assistant_provider(provider)

    def _on_url_edited(self, _):
        self._mark_assistant_dirty()
        self.key.clear()

    def _load_assistant_provider(self, provider):
        self._loading_assistant = True
        try:
            model, url = self.chat.profile(provider)
            self.model.setText(model)
            self.url.setText(url)
            url_enabled = provider in ("Local", "OpenAI compatible")
            key_enabled = provider != "Local"
            self.url.setEnabled(url_enabled)
            self.key.setEnabled(key_enabled)
            self._assistant_form.setRowVisible(self.url, url_enabled)
            self._assistant_form.setRowVisible(self.key, key_enabled)
            self._assistant_form.setRowVisible(self.remember_row, key_enabled)
            self._assistant_form.setRowVisible(self.key_note, key_enabled)
            self.key.setText(self.chat.key_for(provider, url) if key_enabled else "")
            self._update_key_note()
        finally:
            self._loading_assistant = False

    def _update_key_note(self, *_):
        if not credentials.available() or self.chat.key_store_failed:
            self.key_note.setText(assistant.UNAVAILABLE_NOTE)
        elif not self.remember.isChecked():
            self.key_note.setText(assistant.SESSION_NOTE)
        else:
            self.key_note.setText(assistant.STORED_NOTE)

    def _forget_key(self):
        self.chat.forget_key(self.provider.currentText())
        self.key.clear()
        self._update_key_note()

    def _open_mcp_settings(self):
        mcp_dialog = MCPSettings(self.chat)
        mcp_dialog.exec()
        mcp_dialog.token.clear()
        mcp_dialog.deleteLater()

    def accept(self):
        if self.chat is not None and self._assistant_dirty:
            provider = self.provider.currentText()
            model = self.model.text().strip()
            url = self.url.text().strip().rstrip("/")
            key = self.key.text().strip()
            try:
                if self.url.isEnabled():
                    api.check_url(provider, url)
                if not model or (not key and provider != "Local"):
                    raise ValueError("Enter a model and the API key.")
            except ValueError as error:
                self.assistant_hint.setText(str(error))
                self.tabs.setCurrentWidget(self._assistant_tab)
                return
            self.chat.configure(provider, model, url, key, self.values.isChecked(), self.remember.isChecked())

        prefs.set_default_font(self.font_combo.currentFont().family())
        prefs.set_default_export_format(self.export_format.currentData())
        prefs.set_default_export_dpi(self.export_dpi.value())
        prefs.set_export_transparent(self.export_transparent.isChecked())
        prefs.set_size_unit(self.size_unit.currentData())
        prefs.set_reader_digits(self.reader_digits.currentData())
        prefs.set_result_digits(self.result_digits.value())
        prefs.set_sci_exponent(self.sci_exponent.currentData())
        prefs.set_autosave_enabled(self.autosave_enabled.isChecked())
        prefs.set_autosave_interval_min(self.autosave_interval.value())
        super().accept()

    def done(self, result):
        if self.chat is not None and hasattr(self, "key"):
            self.key.clear()
        super().done(result)
