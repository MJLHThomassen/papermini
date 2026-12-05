from __future__ import annotations

import html
from dataclasses import replace
from functools import partial
from typing import Any, ClassVar, cast

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...pipeline.segmentation import segment
from ...pipeline.segmentation.segmenter_registry import SegmenterRegistry
from ...pipeline.token_options import TokenOptions
from ...project import sizes
from ...project.figure_settings import FigureSettings
from ...project.size_calculator import SizeCalculator
from ...project.style_preset import StylePreset
from ...support.font_library import FontLibrary
from ..fields.combo_box import ComboBox
from ..fields.dimensions_field import DimensionsField
from ..fields.field import Field
from ..fields.field_factory import FieldFactory
from ..fields.font_field import FontField
from ..fields.model_field import ModelField
from ..fields.size_field import SizeField
from ..preferences import Preferences
from ..step import Step
from ..theme_service import ThemeService
from ..views.qt_fonts import QtFonts
from ..widgets.elided_label import ElidedLabel
from .field_visibility import FieldVisibility
from .figure_fields import (
    FIELD_SETTINGS,
    NAME_FIELDS,
    OPTIONS,
    PER_IMAGE,
    RESETS,
    SECTIONS,
    SPECIAL_FIELDS,
    STYLE_AFTER,
    TWINS,
)
from .section import Section


class FigurePanel(QScrollArea):
    """Edits a FigureSettings; emits ``changed`` with a new copy on every edit.
    Shows the groups of one workflow step at a time (``set_step``)."""

    changed = Signal(object)
    applyToAll = Signal(object)  # the settings to copy (those of the shown step)
    exportPiece = Signal()  # the Miniature step's Export button (SVG or PNG)
    styleChosen = Signal(str)  # the name of the style preset picked
    styleToAll = Signal()  # give every figure the shown figure's style
    styleSave = Signal()  # save the shown figure's style as a preset
    stylesManage = Signal()  # open the style presets in the preferences

    def __init__(
        self,
        prefs: Preferences,
        size_calculator: SizeCalculator,
        fonts: FontLibrary,
        qt_fonts: QtFonts,
        themes: ThemeService,
        parent=None,
    ):
        super().__init__(parent)
        self._prefs = prefs
        self._size_calculator = size_calculator
        self._themes = themes
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._s = FigureSettings()
        options = FigureSettings.options()
        self._factory = FieldFactory(
            {
                **SPECIAL_FIELDS,
                "font": partial(FontField, fonts=fonts, qt_fonts=qt_fonts),
                "dimensions": partial(
                    DimensionsField,
                    height=options["height_mm"],
                    width=options["width_mm"],
                    themes=themes,
                ),
                "model": partial(ModelField, themes=themes),
            },
            themes,
        )
        self._visibility = FieldVisibility()
        self._fields: dict[str, Field] = {}
        self._shown: dict[str, Any] = {}  # field values as last shown or emitted
        self._rows: dict[str, tuple[QFormLayout, QWidget]] = {}  # to hide rows
        self._row_sections: dict[str, str] = {}  # the section each row is in
        # each switch, with the section whose header it is in
        self._switches: dict[str, tuple[QCheckBox, Section]] = {}
        self._resets: dict[str, QPushButton] = {}
        self._labels: list[QLabel] = []  # the form labels, lined up
        self._step = Step.SOURCE
        self._empty = True
        self._measuring = False  # (all sections shown, of both kinds of figure)
        self._auto_method: str | None = None
        self._size_table = sizes.BUILTIN
        self._size_label = ""
        self._figure_width: float | None = None
        self._styles: list[StylePreset] = []
        self._loading = True
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(18, 16, 14, 16)
        lay.setSpacing(0)
        self._build_header(lay)
        self._build_empty_state(lay)
        self._build_kind_row(lay)
        self._build_sections(lay)
        self._build_hints()
        self._line_up_labels()
        self._build_buttons(lay)
        self.setWidget(body)
        self.size_field: SizeField = self.field("dimensions")
        self.token_text_switch = self._switch("token_text")
        self._loading = False
        self.refresh_icons()
        self._min_width = self._widest_step()
        self.set_step(Step.SOURCE)
        self.set_empty(True)

    # region building
    def _build_header(self, lay: QVBoxLayout) -> None:
        self.title = ElidedLabel("No figure selected")  # a long name never widens it
        self.title.setObjectName("PanelTitle")
        lay.addWidget(self.title)
        self.subtitle = QLabel("Settings for the selected figure")
        self.subtitle.setObjectName("PanelSub")
        lay.addWidget(self.subtitle)
        lay.addSpacing(10)
        self.step_hint = QLabel()
        self.step_hint.setObjectName("StepHint")
        self.step_hint.setWordWrap(True)
        lay.addWidget(self.step_hint)
        lay.addSpacing(8)

    def _build_empty_state(self, lay: QVBoxLayout) -> None:
        """Build what is shown instead of the settings when no figure is selected."""
        self.empty_box = QWidget()
        self.empty_box.setObjectName("PanelEmpty")
        ev = QVBoxLayout(self.empty_box)
        ev.setContentsMargins(12, 0, 12, 0)
        ev.setSpacing(10)
        self.empty_icon = QLabel()
        self.empty_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_title = QLabel("No figure selected")
        self.empty_title.setObjectName("EmptyTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_text = QLabel()
        self.empty_text.setObjectName("Muted")
        self.empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_text.setWordWrap(True)
        ev.addStretch(2)
        for w in (self.empty_icon, self.empty_title, self.empty_text):
            ev.addWidget(w)
        ev.addStretch(3)  # a little above the middle looks centred
        lay.addWidget(self.empty_box, 1)

    def _build_kind_row(self, lay: QVBoxLayout) -> None:
        """Build the Kind, above the sections of the Miniature step."""
        kind = self._factory.build("kind", OPTIONS["kind"], self._emit)
        self._fields["kind"] = kind
        self.kind_row = QWidget()
        kh = QHBoxLayout(self.kind_row)
        kh.setContentsMargins(2, 0, 0, 12)
        kh.setSpacing(12)
        label = QLabel(kind.label)
        label.setObjectName("FormLabel")
        label.setToolTip(kind.tooltip)
        kh.addWidget(label)
        kh.addWidget(kind.widget, 1)
        lay.addWidget(self.kind_row)
        self._labels.append(label)

    def _build_style_row(self, lay: QVBoxLayout) -> None:
        """Build the Style, under the sections a style leaves alone: the style preset
        the figure has, and a menu to give it to every figure or save it as a preset."""
        self.style_row = QWidget()
        sh = QHBoxLayout(self.style_row)
        sh.setContentsMargins(2, 12, 0, 12)
        sh.setSpacing(2)
        label = QLabel("Style")
        label.setObjectName("FormLabel")
        tip = (
            "A style preset sets how the piece looks: the kind of figure, the border, "
            "the tabs, the back side, the text and the colors. It leaves the size, the "
            "labels and the background removal as they are. Pick one to give it to "
            "this figure."
        )
        label.setToolTip(tip)
        sh.addWidget(label)
        sh.addSpacing(10)
        self.style_box = ComboBox()
        self.style_box.setToolTip(tip)
        self.style_box.activated.connect(self._style_picked)
        sh.addWidget(self.style_box, 1)
        self.style_menu = QMenu(self)
        self.a_style_all = self.style_menu.addAction(
            "Apply this style to all figures", self.styleToAll.emit
        )
        self.a_style_save = self.style_menu.addAction(
            "Save this style as a preset…", self.styleSave.emit
        )
        self.style_menu.addSeparator()
        self.style_menu.addAction("Manage style presets…", self.stylesManage.emit)
        self.style_button = QToolButton()
        self.style_button.setObjectName("StyleMenu")
        self.style_button.setToolTip(
            "Apply this style to all figures, or save it as a preset"
        )
        self.style_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.style_button.setMenu(self.style_menu)
        self.style_button.setCursor(Qt.CursorShape.PointingHandCursor)
        sh.addWidget(self.style_button)
        lay.addWidget(self.style_row)
        self._labels.append(label)

    def _build_sections(self, lay: QVBoxLayout) -> None:
        self.sections: list[Section] = []
        for _, title, names in SECTIONS:
            box = Section(self._prefs, self._themes, title)
            for name in names:
                if name in RESETS:
                    self._add_reset(box.form, name)
                else:
                    self._add_field(box, name)
                    self._row_sections[name] = title
            lay.addWidget(box)
            if title == STYLE_AFTER:
                self._build_style_row(lay)
            self.sections.append(box)

    def _add_field(self, box: Section, name: str) -> None:
        field = self._factory.build(name, OPTIONS[name], self._emit)
        form = box.form
        self._fields[name] = field
        if field.switch is not None:
            box.set_switch(field.switch)
            self._switches[field.switch_name] = (field.switch, box)
        if field.row is None:
            return
        self._rows[name] = (form, field.row)
        self._labels += field.labels
        if not field.label:
            form.addRow(field.row)
            return
        form.addRow(field.label, field.row)
        label = form.labelForField(field.row)
        assert isinstance(label, QLabel)
        label.setObjectName("FormLabel")
        label.setToolTip(field.tooltip)
        self._labels.append(label)

    def _add_reset(self, form: QFormLayout, name: str) -> None:
        """Add a button that puts the settings of ``name`` in RESETS back to their
        defaults."""
        b = QPushButton(OPTIONS[name].label)
        b.setObjectName("ResetButton")
        b.setToolTip(OPTIONS[name].tooltip)
        b.clicked.connect(lambda: self._reset(RESETS[name]))
        form.addRow(b)
        self._rows[name] = (form, b)
        self._resets[name] = b

    def _build_hints(self) -> None:
        """Build the notes under some fields, hidden until there is something to say."""
        (self.font_warning,) = self._hints_under("font", "WarnBox")
        # the size's squares and base, and a warning for a wide figure
        self.size_hint, self.size_warning = self._hints_under("size", "Hint", "WarnBox")
        self.size_hint.setVisible(True)
        # how auto found the figure, and the licence of a non-commercial model while it
        # is the one used
        self.auto_hint, self.licence_hint = self._hints_under(
            "model", "MethodBox", "LicenceBox"
        )
        for hint in (self.auto_hint, self.licence_hint):
            hint.setTextFormat(Qt.TextFormat.RichText)
        (self.ring_hint,) = self._hints_under("token_border_mm", "Hint")  # curved text
        (self.overlap_hint,) = self._hints_under("tab_overlap_mm", "Hint")

    def _hints_under(self, name: str, *object_names: str) -> list[QLabel]:
        """Add hidden notes under the field ``name``, one per object name."""
        form, row = self._rows[name]
        index = cast(tuple[int, Any], form.getWidgetPosition(row))[0]
        hints = []
        for offset, object_name in enumerate(object_names, 1):
            hint = QLabel()
            hint.setObjectName(object_name)
            hint.setWordWrap(True)
            hint.setVisible(False)
            form.insertRow(index + offset, hint)
            hints.append(hint)
        return hints

    def _line_up_labels(self) -> None:
        """Give the labels one width, so the fields form one column."""
        widest = max((label.sizeHint().width() for label in self._labels), default=0)
        for label in self._labels:
            label.setMinimumWidth(widest)

    def _build_buttons(self, lay: QVBoxLayout) -> None:
        lay.addSpacing(12)
        self.apply_all = QPushButton("Apply to all figures")
        self.apply_all.clicked.connect(
            lambda: self.applyToAll.emit(self.step_settings())
        )
        lay.addWidget(self.apply_all)
        lay.addSpacing(8)
        self.export_piece = QPushButton("Export…")  # (Miniature step: this figure's)
        self.export_piece.setToolTip(
            "Save this figure as an SVG (the piece with its cut line, for Inkscape or a "
            "cutting machine) or a PNG (a picture of the piece, for a virtual tabletop)  "
            "(Ctrl+E)"
        )
        self.export_piece.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_piece.clicked.connect(self.exportPiece)
        lay.addWidget(self.export_piece)
        lay.addStretch()

    def _switch(self, name: str) -> Any:
        """Return the switch of the field ``name``."""
        return self._fields[name].switch

    def _font(self) -> FontField:
        font = self._fields["font"]
        assert isinstance(font, FontField)
        return font

    def _widest_step(self) -> int:
        """The width that shows every control of every step, measured with each step's
        groups shown (hidden widgets do not count in a minimum size)."""
        body = self.widget()
        assert body is not None  # (set in __init__)
        layout = body.layout()
        assert layout is not None
        widths = []
        self._empty = False
        self._measuring = True
        for box in self.sections:  # (a folded group still needs its room when opened)
            box.body.setVisible(True)
        for step in Step:
            self._step = step
            self._sync_sections()
            layout.activate()
            widths.append(body.minimumSizeHint().width())
        self._measuring = False
        for box in self.sections:
            box._toggle(box.header.isChecked(), remember=False)
        frame = 2 * self.frameWidth() + self.verticalScrollBar().sizeHint().width()
        return max(widths) + frame

    # endregion

    # region style
    def set_styles(self, presets: list[StylePreset]) -> None:
        """Offer the style presets ``presets``, in this order."""
        self._styles = list(presets)
        self._sync_style()

    def style_name(self) -> str:
        """Return the name of the style preset the shown figure has, or ""."""
        return self.style_box.currentData() or ""

    def _sync_style(self) -> None:
        """List the presets, with the one the shown figure has selected, or Custom at
        the end when it has none of them."""
        match = next((p for p in self._styles if p.matches(self._s)), None)
        box = self.style_box
        box.blockSignals(True)
        try:
            box.clear()
            for p in self._styles:
                box.addItem(p.name, p.name)
            if match is None:
                box.addItem("Custom", "")
                box.setCurrentIndex(box.count() - 1)
            else:
                box.setCurrentIndex(self._styles.index(match))
        finally:
            box.blockSignals(False)

    def _style_picked(self, index: int) -> None:
        name = self.style_box.itemData(index)
        if name:
            self.styleChosen.emit(name)

    # endregion

    def minimumSizeHint(self) -> QSize:
        """Never narrower than its widest step, so no control is cut off at the right
        (the header checkboxes are the first to go); the window keeps to this."""
        return QSize(self._min_width, super().minimumSizeHint().height())

    def set_empty(
        self, empty: bool, message: str = "Add images to see their settings here."
    ):
        """No figure selected: a clear message instead of a wall of disabled fields."""
        self._empty = empty
        for w in (self.title, self.subtitle, self.step_hint, self.apply_all):
            w.setVisible(not empty)
        self.export_piece.setVisible(not empty and self._step == Step.MINIATURE)
        self.empty_box.setVisible(empty)
        self.empty_text.setText(message)
        self._sync_sections()

    def set_step(self, step: Step):
        """Show the settings of one workflow step."""
        self._step = step
        self.export_piece.setVisible(not self._empty and step == Step.MINIATURE)
        self._sync_sections()
        self.verticalScrollBar().setValue(0)

    def step(self) -> Step:
        return self._step

    def step_settings(self) -> set:
        """Return the settings shown now, minus the per-image ones that applying
        settings to all figures never copies."""
        return self._step_fields(self._step) - PER_IMAGE

    def step_of(self, names: set[str]) -> Step | None:
        """Return the first step that edits one of the settings ``names``, or None
        when no step does."""
        return next((s for s in Step if names & self._step_fields(s)), None)

    @staticmethod
    def _step_fields(step: Step) -> set:
        """Return the FigureSettings fields edited in ``step``, with the kind of figure
        in the miniature step."""
        return {
            k
            for st, _, names in SECTIONS
            if st == step
            for name in names
            if name not in RESETS
            for k in FIELD_SETTINGS.get(name, (name,))
        } | ({"kind"} if step == Step.MINIATURE else set())

    def is_token(self) -> bool:
        """Whether the figure shown is a token (its Kind field)."""
        return self._fields["kind"].value() == "token"

    def _sync_sections(self):
        kind = "token" if self.is_token() else "mini"
        self.kind_row.setVisible(not self._empty and self._step == Step.MINIATURE)
        self.style_row.setVisible(not self._empty and self._step == Step.MINIATURE)
        for box, (step, title, names) in zip(self.sections, SECTIONS, strict=True):
            box.setVisible(
                not self._empty
                and step == self._step
                and (
                    self._measuring
                    or (
                        self._section_applies(title, kind)
                        and self._has_rows(box, names)
                    )
                )
            )
        self.step_hint.setText(
            self._step.token_hint if kind == "token" else self._step.hint
        )
        if self._step == Step.SHEET:
            return  # the window shows the sheet panel in this step
        title = self._step.title.lower()
        self.apply_all.setText(f"Apply {title} settings to all figures")
        self.apply_all.setToolTip(
            "Copies the settings shown here to every figure"
            + {
                Step.SOURCE: ", except the crop and mask file",
                Step.MINIATURE: ", except the labels and a token's Area",
            }[self._step]
        )

    def _has_rows(self, box: Section, names: tuple[str, ...]) -> bool:
        """Whether ``box`` has a switch or shows one of the rows of ``names``."""
        return box.switch is not None or any(
            self._rows[n][0].isRowVisible(self._rows[n][1])
            for n in names
            if n in self._rows
        )

    def _section_applies(self, title: str, kind: str) -> bool:
        """Whether the section ``title`` does something for a figure of ``kind`` in the
        current state."""
        return self._visibility.section_applies(
            title, kind == "token", not self._value("no_tab")
        )

    def refresh_icons(self):
        self.empty_icon.setPixmap(
            self._themes.pixmap("sliders", self._themes.current.muted, 40)
        )
        self.size_field.refresh_icons()
        self.style_button.setIcon(self._themes.icon("more", self._themes.current.muted))

    # region values
    def set_settings(self, s: FigureSettings, title: str = "", stem: str = ""):
        self._loading = True
        try:
            self._s = s
            self.title.setText(title)
            for field in self._fields.values():
                field.show(s)
            for name in NAME_FIELDS:
                self.field(name).setPlaceholderText(stem or "file name")
            self._sync_visible()
            self.set_empty(False)
            self._shown = self._read()
        finally:
            self._loading = False
        self._sync_style()

    def settings(self) -> FigureSettings:
        """Current settings: fields whose widget was not touched keep their exact
        value (a loaded 42.25 mm or dpi 3000 is not rounded/clamped by a widget)."""
        read = self._read()
        changed = {k: v for k, v in read.items() if v != self._shown.get(k)}
        return replace(self._s, **changed)

    def _read(self) -> dict[str, Any]:
        vals: dict[str, Any] = {}
        token = self.is_token()
        for name, field in self._fields.items():
            # a setting with a field for each kind of figure: read the one in use
            if (name in TWINS.values() and token) or (name in TWINS and not token):
                continue
            vals.update(field.read())
        return vals

    OVERLAP_HINTS: ClassVar = {
        "unused": "No effect on this figure: its bottom is wider than the tab, so the overlap "
        "is already inside the outline. It only matters for narrow feet or tails.",
        "narrow": "Only {joint:.1f} mm of paper joins the tab to the figure (its bottom is "
        "narrow), which may tear when folded. Raise the overlap to strengthen it.",
        "narrow_auto": "Only {joint:.1f} mm of paper joins the tab to the figure, which "
        "may tear when folded. The figure is narrower than the tab, so the automatic "
        "overlap adds nothing. Use a narrower tab, or turn off Auto and set an overlap.",
    }

    def set_overlap_hint(self, kind=None, joint: float = 0.0):
        """Show the note under the tab overlap field: None, "unused" or "narrow" (with
        the joint width). A narrow joint under the automatic overlap gets a note of its
        own."""
        if kind == "narrow" and self._fields["tab_overlap_mm"].value() is None:
            kind = "narrow_auto"
        show = kind in self.OVERLAP_HINTS and not self._value("no_tab")
        if show:
            self.overlap_hint.setText(self.OVERLAP_HINTS[kind].format(joint=joint))
        self.overlap_hint.setVisible(show)

    @staticmethod
    def auto_method_text(method: str) -> str:
        """Describe in words which model "auto" picked for a figure (the Mini's ``method``)."""
        if method == "alpha":
            chosen = "the image's own transparency"
        elif method == "mask":
            chosen = "your mask image file"
        else:
            chosen = f"{html.escape(method)} (the image has no transparency)"
        return f"<b>Chosen method:</b> {chosen}"

    def set_auto_method(self, method: str | None):
        """Note under 'Model': how "auto" found the selected figure (the method of its
        last build), or None while that is not known yet."""
        self._auto_method = method
        if method:
            self.auto_hint.setText(self.auto_method_text(method))
        self._sync_auto_hint()

    # endregion

    # region fonts
    def set_installed_fonts(self, names) -> None:
        """List the fonts installed on this computer (found in the background) after the
        bundled ones."""
        self._loading, loading = True, self._loading
        try:
            self._font().set_installed(names)
        finally:
            self._loading = loading
        self._sync_font_warning()

    def _sync_font_warning(self) -> None:
        font = self._font()
        missing = font.missing()
        self.font_warning.setText(
            f"{font.value()} is not on this computer: this figure prints in "
            f"{FontLibrary.DEFAULT}."
            if missing
            else ""
        )
        self.font_warning.setVisible(missing)

    # endregion

    def set_size_table(self, table: sizes.SizeTable, label: str = ""):
        """The project's creature size table and its name (its preset, or that it is the
        project's own), for the hint under Creature size."""
        self._size_table = table
        self._size_label = label
        self._sync_size_hint()

    def set_figure_width(self, width_mm: float | None):
        """The width the selected figure was built at (None while not known), for the
        warning when it is wider than its creature size's squares."""
        self._figure_width = width_mm
        self._sync_size_hint()

    def show_size(self, s: FigureSettings):
        """Show the settings after the window matched them to the creature size: a picked
        size's filled-in values, or Custom after a hand edit. Emits nothing."""
        self._loading = True
        try:
            self._s = s
            self._fields["size"].show(s)
            if s.size != sizes.CUSTOM:  # (Custom: leave the field being edited alone)
                self._fields["dimensions"].show(s)
                for name, option in OPTIONS.items():
                    if option.sized and name in self._fields:
                        self._fields[name].show(s)
            self._sync_visible()
            self._shown = self._read()
        finally:
            self._loading = False

    def _sync_size_hint(self):
        size = self._value("size") or sizes.CUSTOM
        text = self._size_calculator.footprint_text(size, self._size_table)
        label = self._size_label
        self.size_hint.setText(f"{text} · {label}" if text and label else text)
        self.size_hint.setVisible(bool(text))
        warning = (
            ""
            if self.is_token()
            else self._size_calculator.width_warning(
                size, self._figure_width or 0, self._size_table
            )
        )
        self.size_warning.setText(warning)
        self.size_warning.setVisible(bool(warning))

    def _sync_auto_hint(self):
        model = self._value("model")
        method = self._auto_method
        self.auto_hint.setVisible(bool(method) and model == "auto")
        used = (
            method if model == "auto" else model
        )  # (auto: what it picked, once known)
        if used and SegmenterRegistry.non_commercial(used):
            self.licence_hint.setText(
                f"<b>Non-commercial use only.</b> You are responsible for not using "
                f"{html.escape(segment.ONNX_MODELS[used].title)} commercially, for "
                f"example to make minis you sell. For commercial use, pick "
                f"{' or '.join(SegmenterRegistry.free_models())}."
            )
            self.licence_hint.setToolTip(SegmenterRegistry.licence_notice(used))
        self.licence_hint.setVisible(
            bool(used) and SegmenterRegistry.non_commercial(used)
        )

    def set_auto_fill_gaps(self, px: int):
        """The gap filling the last build picked automatically, shown while Auto is on."""
        self.field("fill_gaps").set_auto_value(px)

    def set_auto_overlap(self, mm: float):
        """The tab overlap the last build worked out, shown while Auto is on."""
        self.field("tab_overlap_mm").set_auto_value(mm)

    def set_aspect(self, aspect):
        """The selected figure's own width / height, for the linked size fields."""
        self.size_field.set_aspect(aspect)

    def set_crop(self, crop):
        """Crop set by dragging a box on the Source view."""
        self._fields["crop"].set_value(crop)
        self._emit()

    def set_token_area(self, area):
        """A token's framing set by dragging the figure in the Miniature view."""
        self._fields["token_area"].set_value(area)
        self._emit()

    def field(self, name: str) -> Any:
        """Return the input widget of the setting ``name``: in the field of that name,
        or else in the field that edits it with others. Without a setting of that
        name, return the input widget of the field ``name``."""
        own = self._fields.get(name)
        if own is not None and name in own.inputs:
            return own.inputs[name]
        for field in self._fields.values():
            if name in field.inputs:
                return field.inputs[name]
        return self._fields[name].widget

    def _value(self, name: str) -> Any:
        """Return the value the field ``name`` shows."""
        return self._fields[name].value()

    def is_shown(self, name: str) -> bool:
        """Whether a field is shown in its step: its row, in a section that does
        something for the figure. A section's switch is always shown."""
        if name in self._switches:
            return True
        form, w = self._rows[name]
        kind = "token" if self.is_token() else "mini"
        return form.isRowVisible(w) and self._section_applies(
            self._row_sections[name], kind
        )

    def _sync_visible(self):
        """Only show the fields that do something in the current state; a group that
        is switched off shows only its header."""
        val = self._value
        tab = not val("no_tab")
        token = self.is_token()
        for switch, box in self._switches.values():  # off: only the header
            box.set_active(switch.isChecked())
        show = self._visibility.shown(val)
        text = val("token_text")
        self._sync_ring(
            token and text != "none" and val("token_text_style") == "curved"
        )
        for name, visible in show.items():
            form, w = self._rows[name]
            form.setRowVisible(w, visible)
        read, d = self._read(), FigureSettings()
        for name, b in self._resets.items():  # only when there is something to reset
            b.setEnabled(any(read[n] != getattr(d, n) for n in RESETS[name]))
        if not tab:
            self.overlap_hint.setVisible(False)
        self._sync_sections()
        self._sync_auto_hint()
        self._sync_size_hint()
        self._sync_font_warning()

    def _sync_ring(self, curved: bool) -> None:
        """Curved text needs a ring at least this wide: the field stops there, and says so."""
        w = self.field("token_border_mm")
        least = (
            TokenOptions.min_ring_mm(self._value("token_text_mm")) if curved else 0.0
        )
        w.blockSignals(True)
        w.setMinimum(least)
        w.blockSignals(False)
        self.ring_hint.setText(
            f"Curved text of this size needs a ring of at least {least:g} "
            "mm. A smaller text size allows a narrower ring."
            if curved
            else ""
        )
        self.ring_hint.setVisible(curved)

    def _sync_twins(self, s: FigureSettings) -> None:
        """Show ``s`` in the field of the kind not in use too (the label has a field for
        minis and one for tokens), so switching kind keeps what was typed."""
        for token_field, mini_field in TWINS.items():
            self._fields[mini_field if self.is_token() else token_field].show(s)

    def _reset(self, names):
        """Put ``names`` back to their defaults, as one change."""
        d = FigureSettings()
        self._loading = True
        try:
            for name in names:
                self._fields[name].set_value(getattr(d, name))
        finally:
            self._loading = False
        self._emit()

    def _emit(self, *_):
        if self._loading:
            return
        self._sync_visible()
        new = self.settings()
        self._loading = True
        try:
            self._sync_twins(new)
        finally:
            self._loading = False
        self._shown = self._read()
        if new != self._s:
            self._s = new
            self._sync_style()
            self.changed.emit(new)

    # endregion
