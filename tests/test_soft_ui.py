def test_pressed_and_reduced_motion(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )
    from docparse import soft_ui

    app = QApplication.instance() or QApplication([])
    window = QWidget()
    window.setStyleSheet(soft_ui.STYLE)
    layout = QVBoxLayout(window)
    entry = QLineEdit()
    button = QPushButton("Test")
    layout.addWidget(entry)
    layout.addWidget(button)
    soft_ui.finish(window)
    window.show()
    app.processEvents()
    effect = button.graphicsEffect()
    assert effect.motion.duration() == 150
    assert entry.findChild(soft_ui.Recess).testAttribute(
        Qt.WidgetAttribute.WA_TransparentForMouseEvents
    )
    monkeypatch.setattr(soft_ui, "kde_reduced_motion", lambda: True)
    clicks = []
    button.clicked.connect(lambda: clicks.append(True))
    QTest.mousePress(button, Qt.MouseButton.LeftButton)
    assert effect.depth == 1 and not clicks
    QTest.mouseRelease(button, Qt.MouseButton.LeftButton)
    assert effect.depth == 0 and clicks == [True]
    entry.setFocus()
    QTest.keyClicks(entry, "notes")
    assert entry.text() == "notes"
    window.close()
