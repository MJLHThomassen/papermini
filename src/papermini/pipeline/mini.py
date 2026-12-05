from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, ClassVar

import numpy as np
from PIL import Image

from .cut_path import CutPath
from .style import Style
from .tab_label import LABEL_SHOWS, NUMBER_SHOWS, TabLabel
from .text_fitter import TextFitter
from .text_item import NUMBER_PLACEHOLDER, TextItem
from .token_info import TokenInfo

if TYPE_CHECKING:
    from ..support.font_library import FontLibrary


@dataclass
class Mini:
    """A finished miniature in millimetres (origin top-left, y down)."""

    # a tab joint is narrow, and may tear when folded, when it is narrower than this
    # width and than this share of the tab's width
    NARROW_JOINT_MM: ClassVar[float] = 10.0
    NARROW_JOINT_SHARE: ClassVar[float] = 0.6

    name: str
    width_mm: float
    height_mm: float
    art: Image.Image  # RGBA, covers 0..width_mm x 0..height_mm
    cut: CutPath  # in mm
    folds: list[tuple[float, float, float]] = field(default_factory=list)  # x0, x1, y
    labels: list[tuple[float, float, float]] = field(
        default_factory=list
    )  # cx, cy, rot
    label: str = ""
    style: Style = field(default_factory=Style)
    # extra lines of text, such as the text on the back of a double-sided mini
    texts: list[TextItem] = field(default_factory=list)
    figure_height_mm: float = 0.0  # measured height of the drawing (one side)
    figure_width_mm: float = 0.0  # measured width of the drawing
    aspect: float = 1.0  # width / height of the drawing in the image
    tab_overlap_used: bool = True  # False: the tab overlap changed nothing here
    tab_overlap_mm: float = 0.0  # how far the tab reaches up past the fold
    tab_joint_mm: float = 0.0  # paper joining tab and figure (0: no tab)
    tab_width_mm: float = 0.0
    close_px: int = 0  # closing radius used (the automatic one if unset)
    # the cut line and folds in pixels of the source image (front side), to show
    # on the original artwork what is kept and what is cut away
    source_cut: CutPath | None = None
    source_folds: list[tuple[float, float, float]] = field(default_factory=list)
    source_top: float = (
        0.0  # above this row the piece is the double-sided back, not the image
    )
    # what background removal found (outer edges and holes), in source image pixels
    source_outline: list[np.ndarray] = field(default_factory=list)
    # how the figure was found: "alpha" (the image's own transparency), "mask" (a mask
    # image file) or the model that ran; for model "auto", the one it picked
    method: str = ""
    # what each tab prints (one per entry of ``labels``, its text set and its size fitted
    # to the tab), the room for text on a tab (w, h mm), where the back side's number
    # goes (cx, cy, w, h mm), and this copy's number (None: the placeholder)
    tab_labels: list[TabLabel] = field(default_factory=list)
    tab_room: tuple[float, float] = (0.0, 0.0)
    number_box: tuple[float, float, float, float] | None = None
    number: int | None = None
    # "mini" (a standing miniature) or "token" (a flat round token); a token's circle,
    # ring, text and framing
    kind: str = "mini"
    token: TokenInfo | None = None

    @property
    def joint_is_narrow(self) -> bool:
        """Whether the paper joining the tab to the figure is narrow enough to tear when
        folded. A miniature without a tab has no joint."""
        return bool(self.tab_width_mm) and self.narrow_joint(
            self.tab_joint_mm, self.tab_width_mm
        )

    @classmethod
    def narrow_joint(cls, joint_mm: float, tab_width_mm: float) -> bool:
        """Tell whether ``joint_mm`` of paper is too narrow to hold a tab
        ``tab_width_mm`` wide."""
        return joint_mm < min(
            cls.NARROW_JOINT_MM, cls.NARROW_JOINT_SHARE * tab_width_mm
        )

    @property
    def numbered(self) -> bool:
        """Whether the miniature shows its copy number anywhere."""
        if self.token is not None:
            return self.token.text in ("number", "label_number")
        return self.number_box is not None or any(
            tab.shows in NUMBER_SHOWS for tab in self.tab_labels
        )

    def text_items(self, fonts: FontLibrary) -> list[TextItem]:
        """Every text on the miniature: the tab labels and numbers, the back text and the
        back side's number, sized in the fonts of ``fonts``. On a tab showing both, the
        number goes above the label (on the fold's side), as large as fits."""
        st = self.style
        if self.token is not None:
            return self.token.text_items(self.label, self.number, st.font, fonts)
        num = NUMBER_PLACEHOLDER if self.number is None else str(self.number)
        room_w, room_h = self.tab_room
        items: list[TextItem] = []
        for (cx, cy, rot), tab in zip(self.labels, self.tab_labels):
            what, color = tab.shows, tab.color
            label = (tab.text or "") if what in LABEL_SHOWS else ""
            number = what in NUMBER_SHOWS
            if label and not number:
                items.append(TextItem("label", label, cx, cy, rot, tab.size_mm, color))
            elif number and not label:
                items.append(
                    TextItem(
                        "number",
                        num,
                        cx,
                        cy,
                        rot,
                        TextFitter.number_size(fonts, num, room_w, room_h, st.font),
                        color,
                        True,
                    )
                )
            elif number:
                ls, gap = tab.size_mm, 0.15 * tab.size_mm
                ns = max(
                    ls,
                    TextFitter.number_size(
                        fonts, num, room_w, room_h - ls - gap, st.font
                    ),
                )
                block = ns + gap + ls
                up = (
                    -1.0 if rot == 0 else 1.0
                )  # towards the fold (the back tab is upside down)
                items.append(
                    TextItem(
                        "number",
                        num,
                        cx,
                        cy + up * (block - ns) / 2,
                        rot,
                        ns,
                        color,
                        True,
                    )
                )
                items.append(
                    TextItem(
                        "label",
                        label,
                        cx,
                        cy - up * (block - ls) / 2,
                        rot,
                        ls,
                        color,
                    )
                )
        items += self.texts
        if self.number_box is not None:
            cx, cy, w, h = self.number_box
            items.append(
                TextItem(
                    "number",
                    num,
                    cx,
                    cy,
                    180.0,
                    TextFitter.number_size(fonts, num, w, h, st.font),
                    st.back_text_color,
                    True,
                )
            )
        return items

    def png_bytes(self) -> bytes:
        buf = io.BytesIO()
        self.art.save(buf, "PNG", optimize=True)
        return buf.getvalue()
