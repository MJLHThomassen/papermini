from __future__ import annotations

from collections.abc import Callable

from ...project.option import Option
from .auto_number_box import AutoNumberBox
from .field import Field
from .number_field import NumberField


class AutoNumberField(Field):
    """A number in a spin box with an Auto checkbox beside it, for a setting that is
    worked out automatically while it is None. The box has the option's range, step,
    decimals and unit."""

    def __init__(self, option: Option, changed: Callable[..., None]) -> None:
        # the number field only builds the box, from the option
        number = NumberField(option, lambda: None)
        self._box = AutoNumberBox(number.box)
        super().__init__(option, self._box)
        self._box.valueChanged.connect(changed)

    def value(self) -> float | None:
        return self._box.value()

    def set_value(self, value: float | None) -> None:
        self._box.setValue(value)
