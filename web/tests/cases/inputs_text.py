from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QPlainTextEdit, QTextBrowser, QTextEdit, QVBoxLayout, QWidget

SIZE = (420, 520)


def build():
    window = QWidget()
    window.setObjectName("top")
    outer = QVBoxLayout(window)

    plain = QPlainTextEdit()
    plain.setObjectName("plain")
    plain.setPlaceholderText("Write here")
    outer.addWidget(plain)

    composer = QPlainTextEdit()
    composer.setObjectName("KitMessageInput")
    composer.setFixedHeight(64)
    composer.setPlainText("one\ntwo")
    composer.document().setDocumentMargin(0)
    composer.setStyleSheet("QPlainTextEdit#KitMessageInput { padding: 4px 6px; border: 1px solid #b6c4d8;"
                           " border-radius: 4px; background: #ffffff; }")
    outer.addWidget(composer)

    note = QPlainTextEdit()
    note.setObjectName("note")
    note.setLineWrapMode(QPlainTextEdit.NoWrap)
    note.setStyleSheet("padding: 16px 20px; border: 0")
    outer.addWidget(note)

    rich = QTextEdit()
    rich.setObjectName("rich")
    rich.setHtml("<b>Bold</b> text")
    outer.addWidget(rich)

    browser = QTextBrowser()
    browser.setObjectName("ReportView")
    browser.setFrameShape(QFrame.NoFrame)
    browser.setOpenLinks(False)
    browser.document().setDocumentMargin(16)
    browser.setHtml("<h3>Report</h3><p>Some <a href='x:1'>link</a></p>")
    browser.setStyleSheet("QTextBrowser#ReportView { background: #f4f8fd; border: 0; }")
    outer.addWidget(browser)
    return window
