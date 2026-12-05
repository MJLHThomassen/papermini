from __future__ import annotations

from collections.abc import Callable
from typing import get_args

from ...project.option import Option
from .double_spin_box import DoubleSpinBox
from .field import Field
from .spin_box import SpinBox


class NumberField(Field):
    """A number in a spin box, with the option's range, step, decimals and unit. A whole
    number setting gets a whole number box."""

    def __init__(self, option: Option, changed: Callable[..., None]) -> None:
        low, high = option.widget
        self.box: SpinBox | DoubleSpinBox
        if int in (option.type, *get_args(option.type)):
            self.box = SpinBox()
            self.box.setRange(int(low), int(high))
            self.box.setSingleStep(int(option.step))
        else:
            self.box = DoubleSpinBox()
            self.box.setRange(low, high)
            self.box.setSingleStep(option.step)
            self.box.setDecimals(option.decimals)
        self.box.setSuffix(self.suffix(option.unit))
        super().__init__(option, self.box)
        self.box.valueChanged.connect(changed)

    def value(self) -> float:
        return self.box.value()

    def set_value(self, value: float) -> None:
        if isinstance(self.box, SpinBox):
            self.box.setValue(int(value))
        else:
            self.box.setValue(value)
