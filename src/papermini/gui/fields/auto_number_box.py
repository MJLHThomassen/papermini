from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QDoubleSpinBox, QHBoxLayout, QSpinBox, QWidget


class AutoNumberBox(QWidget):
    """A number box with an Auto checkbox beside it. While Auto is ticked the box shows
    the automatic value greyed out, and ``value()`` is None. Unticking it carries on
    from the automatic value."""

    valueChanged = Signal()

    def __init__(self, spin: QSpinBox | QDoubleSpinBox, parent=None):
        super().__init__(parent)
        self._auto_value = 0.0
        self.spin = spin
        self.auto = QCheckBox("Auto")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(self.spin, 1)
        row.addWidget(self.auto)
        self.spin.valueChanged.connect(self.valueChanged)
        self.auto.toggled.connect(self._auto_toggled)

    def value(self) -> float | None:
        return None if self.auto.isChecked() else self.spin.value()

    def setValue(self, value: float | None) -> None:
        self.auto.blockSignals(True)
        self.auto.setChecked(value is None)
        self.auto.blockSignals(False)
        self._show(self._auto_value if value is None else value)
        self.spin.setEnabled(value is not None)

    def set_auto_value(self, value: float) -> None:
        """Show ``value`` as the automatic value while Auto is ticked."""
        self._auto_value = value
        if self.auto.isChecked():
            self._show(value)

    def setToolTip(self, text: str) -> None:
        super().setToolTip(text)
        self.spin.setToolTip(text)
        self.auto.setToolTip(text)

    def _show(self, value: float) -> None:
        """Show ``value`` in the box without reporting a change."""
        self.spin.blockSignals(True)
        if isinstance(self.spin, QSpinBox):
            self.spin.setValue(int(value))
        else:
            self.spin.setValue(value)
        self.spin.blockSignals(False)

    def _auto_toggled(self, on: bool) -> None:
        if on:
            self._show(self._auto_value)
        self.spin.setEnabled(not on)
        self.valueChanged.emit()
