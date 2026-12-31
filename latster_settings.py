import os
import sys

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from media_core.config import FIT_MODES, RANGES
from media_core.packs import PackError, has_backup, pack_slug
from platform_api.desktop import is_wayland, open_url
from platform_api.paths import asset_path

FIT_OPTIONS = [
    ("cover", "Cover (fill display, crop excess)"),
    ("contain", "Contain (fit full image inside)"),
    ("stretch", "Stretch (fill width & height)"),
    ("center", "Center (original size)"),
]

WAYLAND = is_wayland()
_WAYLAND_CMD = (
    "latster-media-displayer toggle"
    if getattr(sys, "frozen", False) or os.path.realpath(__file__).startswith("/opt/latster/")
    else "latster-media-displayer.py toggle"
)
WAYLAND_NOTE = (
    "Wayland: the built-in shortcut only fires while an X11 window has focus. "
    f"Bind `{_WAYLAND_CMD}` in your desktop keyboard settings to use it everywhere."
)


def logo_path():
    return asset_path("latster_logo.png", anchor_file=__file__)


def load_logo_pixmap(size=24):
    path = logo_path()
    if not path:
        return None
    pm = QPixmap(path)
    if pm.isNull():
        return None
    if pm.width() == size and pm.height() == size:
        return pm
    return pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)


SETTINGS_QSS = """
QMainWindow, QDialog, QWidget#settings-root {
    background: #11141c;
    color: #eef2f7;
    font-size: 13px;
}
QWidget#topbar {
    background: #0c0f15;
    border-bottom: 1px solid rgba(238, 242, 247, 20);
}
QWidget#sidebar-pane {
    background: #0c0f15;
    border-right: 1px solid rgba(238, 242, 247, 20);
    min-width: 184px;
    max-width: 184px;
}
QPushButton.nav-tab {
    background: transparent;
    border: none;
    border-radius: 10px;
    padding: 10px 12px;
    min-height: 18px;
    text-align: left;
    color: rgba(238, 242, 247, 165);
    font-weight: 600;
}
QPushButton.nav-tab:checked,
QPushButton.nav-tab:checked:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(224, 49, 49, 60), stop:1 rgba(153, 27, 27, 38));
    border: none;
    color: #eef2f7;
}
QPushButton.nav-tab:hover:!checked {
    background: rgba(255, 255, 255, 14);
    border: none;
    color: #eef2f7;
}
QScrollArea, QScrollArea > QWidget > QWidget, QWidget#page-content {
    background: #11141c;
    border: none;
}
QLabel {
    color: #eef2f7;
    background: transparent;
}
QLabel.dim-label {
    color: rgba(238, 242, 247, 132);
    font-size: 11px;
}
QLabel.about-title {
    font-size: 20px;
    font-weight: 800;
    color: #eef2f7;
}
QLabel.about-body {
    color: rgba(238, 242, 247, 194);
    font-size: 13px;
}
QLabel.group-title {
    color: #e03131;
    font-weight: 700;
    font-size: 11px;
    letter-spacing: 0.6px;
    padding-top: 6px;
}
QLabel.wayland-note {
    background: rgba(255, 196, 70, 25);
    border: 1px solid rgba(255, 196, 70, 72);
    border-radius: 10px;
    padding: 8px 12px;
    color: #ffe08a;
    font-size: 12px;
}
QPushButton {
    background: rgba(255, 255, 255, 13);
    border: 1px solid rgba(238, 242, 247, 30);
    border-radius: 10px;
    padding: 6px 12px;
    color: #eef2f7;
    min-height: 20px;
}
QPushButton:hover {
    background: rgba(238, 242, 247, 28);
    border-color: rgba(224, 49, 49, 128);
}
QPushButton:disabled {
    color: rgba(238, 242, 247, 80);
    border-color: rgba(238, 242, 247, 16);
}
QPushButton.suggested-action {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #e03131, stop:1 #991b1b);
    border: none;
    color: #ffffff;
    font-weight: 700;
}
QPushButton.suggested-action:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #f03e3e, stop:1 #b02121);
}
QPushButton.danger-btn:hover {
    background: rgba(224, 49, 49, 52);
    border-color: rgba(224, 49, 49, 166);
    color: #ff8787;
}
QLineEdit, QSpinBox, QComboBox {
    background: rgba(255, 255, 255, 13);
    border: 1px solid rgba(238, 242, 247, 30);
    border-radius: 10px;
    padding: 4px 10px;
    color: #eef2f7;
    min-height: 24px;
}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
    border-color: #e03131;
}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
    color: rgba(238, 242, 247, 80);
    border-color: rgba(238, 242, 247, 16);
}
QSpinBox {
    padding-right: 26px;
}
QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border;
    width: 22px;
    background: rgba(255, 255, 255, 16);
    border-left: 1px solid rgba(238, 242, 247, 22);
}
QSpinBox::up-button {
    subcontrol-position: top right;
    border-top-right-radius: 9px;
    border-bottom: 1px solid rgba(238, 242, 247, 18);
}
QSpinBox::down-button {
    subcontrol-position: bottom right;
    border-bottom-right-radius: 9px;
}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {
    background: rgba(224, 49, 49, 140);
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 24px;
    border-left: 1px solid rgba(238, 242, 247, 22);
}
QComboBox QAbstractItemView {
    background: #141822;
    color: #eef2f7;
    selection-background-color: rgba(224, 49, 49, 160);
    border: 1px solid rgba(238, 242, 247, 30);
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 4px 2px 4px 0;
}
QScrollBar::handle:vertical {
    background: rgba(238, 242, 247, 50);
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(224, 49, 49, 190);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
    height: 0;
}
QMessageBox {
    background: #11141c;
    color: #eef2f7;
}
"""


class ToggleSwitch(QAbstractButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(46, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):
        return self.minimumSizeHint()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        h = float(self.height())
        r = h / 2.0
        enabled = self.isEnabled()

        if self.isChecked():
            grad = QLinearGradient(0.0, 0.0, w, h)
            alpha = 255 if enabled else 110
            grad.setColorAt(0.0, QColor(224, 49, 49, alpha))
            grad.setColorAt(1.0, QColor(153, 27, 27, alpha))
            painter.setBrush(grad)
            painter.setPen(Qt.PenStyle.NoPen)
        else:
            painter.setBrush(QColor(238, 242, 247, 46 if enabled else 22))
            painter.setPen(QPen(QColor(238, 242, 247, 36 if enabled else 18), 1.0))

        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), r - 0.5, r - 0.5)

        knob_d = h - 6.0
        kx = (w - knob_d - 3.0) if self.isChecked() else 3.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 245 if enabled else 140))
        painter.drawEllipse(QRectF(kx, 3.0, knob_d, knob_d))


class SettingsWindow(QMainWindow):
    closed = Signal()

    def __init__(self, app, selected_id=None):
        super().__init__()
        self.app = app
        self.selected_id = selected_id
        self._syncing = False
        self._capturing_hotkey = False

        self.setWindowTitle("Latster Media Displayer")
        self.setMinimumSize(720, 540)
        self.resize(760, 600)
        self.setStyleSheet(SETTINGS_QSS)

        win_pm = load_logo_pixmap(48)
        if win_pm is not None:
            self.setWindowIcon(QIcon(win_pm))

        central = QWidget(self)
        central.setObjectName("settings-root")
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        topbar = QWidget(central)
        topbar.setObjectName("topbar")
        tb_layout = QHBoxLayout(topbar)
        tb_layout.setContentsMargins(14, 10, 14, 10)
        tb_layout.setSpacing(8)

        hdr_pm = load_logo_pixmap(24)
        if hdr_pm is not None:
            logo_lbl = QLabel(topbar)
            logo_lbl.setPixmap(hdr_pm)
            tb_layout.addWidget(logo_lbl)

        title_lbl = QLabel("Latster Media Displayer", topbar)
        title_lbl.setStyleSheet("font-weight: 800; font-size: 14px;")
        tb_layout.addWidget(title_lbl)
        tb_layout.addStretch(1)

        new_btn = QPushButton("New Display", topbar)
        new_btn.setProperty("class", "suggested-action")
        new_btn.clicked.connect(lambda: self.app.start_new_display_overlay())
        tb_layout.addWidget(new_btn)

        outer.addWidget(topbar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        side_box = QWidget(central)
        side_box.setObjectName("sidebar-pane")
        sv = QVBoxLayout(side_box)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(0)

        self.nav_pane = QWidget(side_box)
        nl = QVBoxLayout(self.nav_pane)
        nl.setContentsMargins(8, 10, 8, 10)
        nl.setSpacing(4)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons = []
        for idx, label in enumerate(("Displays", "Settings", "Theme Packs", "About Latster")):
            btn = QPushButton(label, self.nav_pane)
            btn.setCheckable(True)
            btn.setProperty("class", "nav-tab")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.nav_group.addButton(btn, idx)
            nl.addWidget(btn)
            self.nav_buttons.append(btn)
        nl.addStretch(1)
        sv.addWidget(self.nav_pane, 1)

        tips = QLabel("New Display to drag & click\nDrag edges to resize\nRight-click display for menu", side_box)
        tips.setProperty("class", "dim-label")
        tips.setWordWrap(True)
        tips.setContentsMargins(14, 6, 14, 14)
        sv.addWidget(tips)

        self.stack = QStackedWidget(central)
        self.stack.setMinimumWidth(520)
        self.stack.addWidget(self._displays_page())
        self.stack.addWidget(self._settings_page())
        self.stack.addWidget(self._packs_page())
        self.stack.addWidget(self._about_page())

        self.nav_group.idClicked.connect(self.stack.setCurrentIndex)
        self.nav_buttons[0].setChecked(True)
        self.stack.setCurrentIndex(0)

        body.addWidget(side_box)
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)
        self.setCentralWidget(central)

        self.sync_from_config(selected_id)

    def closeEvent(self, event):
        self.closed.emit()
        super().closeEvent(event)

    def _page(self, rows):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        content.setObjectName("page-content")
        content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        grid = QGridLayout(content)
        grid.setContentsMargins(20, 18, 20, 20)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(11)
        grid.setColumnStretch(0, 1)

        r = 0
        for entry in rows:
            if isinstance(entry, str):
                hdr = QLabel(entry.upper(), content)
                hdr.setProperty("class", "group-title")
                grid.addWidget(hdr, r, 0, 1, 2)
                r += 1
                continue
            title, widget = entry[0], entry[1]
            note = entry[2] if len(entry) > 2 else None
            if title is None:
                grid.addWidget(widget, r, 0, 1, 2)
                r += 1
                continue

            left = QVBoxLayout()
            left.setContentsMargins(0, 0, 0, 0)
            left.setSpacing(2)
            lbl = QLabel(title, content)
            left.addWidget(lbl)
            if note:
                sub = QLabel(note, content)
                sub.setWordWrap(True)
                sub.setProperty("class", "dim-label")
                left.addWidget(sub)
            grid.addLayout(left, r, 0)
            grid.addWidget(widget, r, 1, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            r += 1

        grid.setRowStretch(r, 1)
        scroll.setWidget(content)
        return scroll

    def _displays_page(self):
        sel_row = QWidget()
        sel_l = QHBoxLayout(sel_row)
        sel_l.setContentsMargins(0, 0, 0, 0)
        sel_l.setSpacing(6)
        self.disp_combo = QComboBox(sel_row)
        self.disp_combo.setMinimumWidth(185)
        self.disp_combo.currentIndexChanged.connect(self._on_display_selected)
        self.btn_del_disp = QPushButton("Delete", sel_row)
        self.btn_del_disp.setProperty("class", "danger-btn")
        self.btn_del_disp.clicked.connect(self._on_delete_display)
        sel_l.addWidget(self.disp_combo)
        sel_l.addWidget(self.btn_del_disp)

        self.entry_name = QLineEdit()
        self.entry_name.setMinimumWidth(185)
        self.entry_name.editingFinished.connect(self._on_name_commit)

        self.lbl_source = QLabel("None")
        self.lbl_source.setProperty("class", "dim-label")
        self.lbl_source.setMaximumWidth(280)
        self.lbl_source.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        src_btns = QWidget()
        sb_l = QHBoxLayout(src_btns)
        sb_l.setContentsMargins(0, 0, 0, 0)
        sb_l.setSpacing(6)
        self.btn_pick_file = QPushButton("Attach Image / GIF…", src_btns)
        self.btn_pick_file.setProperty("class", "suggested-action")
        self.btn_pick_file.clicked.connect(self._on_pick_file)
        self.btn_pick_folder = QPushButton("Attach Folder…", src_btns)
        self.btn_pick_folder.clicked.connect(self._on_pick_folder)
        self.btn_clear_media = QPushButton("Clear", src_btns)
        self.btn_clear_media.clicked.connect(self._on_clear_media)
        sb_l.addWidget(self.btn_pick_file)
        sb_l.addWidget(self.btn_pick_folder)
        sb_l.addWidget(self.btn_clear_media)

        self.combo_fit = QComboBox()
        self.combo_fit.setMaximumWidth(270)
        for ident, label in FIT_OPTIONS:
            self.combo_fit.addItem(label, ident)
        self.combo_fit.currentIndexChanged.connect(self._on_fit_changed)

        self.spin_radius = self._spin_for_display("corner_radius", 1)

        rate_box = QWidget()
        rb_l = QHBoxLayout(rate_box)
        rb_l.setContentsMargins(0, 0, 0, 0)
        rb_l.setSpacing(6)
        self.spin_mins = self._make_spinbox(*RANGES["interval_minutes"], on_change=self._on_rate_changed, parent=rate_box)
        self.spin_secs = self._make_spinbox(*RANGES["interval_seconds"], on_change=self._on_rate_changed, parent=rate_box)
        rb_l.addWidget(self.spin_mins)
        rb_l.addWidget(QLabel("min", rate_box))
        rb_l.addWidget(self.spin_secs)
        rb_l.addWidget(QLabel("sec", rate_box))

        self.spin_w = self._spin_for_display("width", 10)
        self.spin_h = self._spin_for_display("height", 10)

        self.sw_locked = ToggleSwitch()
        self.sw_locked.toggled.connect(lambda checked: self._push_disp("locked", checked))
        self.sw_visible = ToggleSwitch()
        self.sw_visible.toggled.connect(lambda checked: self._push_disp("visible", checked))

        self._disp_controls = [
            self.btn_del_disp,
            self.entry_name,
            self.btn_pick_file,
            self.btn_pick_folder,
            self.btn_clear_media,
            self.combo_fit,
            self.spin_radius,
            self.spin_w,
            self.spin_h,
            self.sw_locked,
            self.sw_visible,
        ]

        self.empty_banner = QLabel("No displays yet. Click 'New Display' above to drag and create one on your desktop.")
        self.empty_banner.setWordWrap(True)
        self.empty_banner.setProperty("class", "dim-label")

        return self._page([
            (None, self.empty_banner),
            "Active Display",
            ("Select display", sel_row),
            ("Display name", self.entry_name),
            "Attached Media",
            ("Current source", self.lbl_source),
            ("Choose media", src_btns),
            ("Folder change rate", rate_box, "Cycles first to last in folder (minutes + seconds)"),
            "Shape & Approach",
            ("Image fit mode", self.combo_fit),
            ("Corner radius (px)", self.spin_radius, "Rounds edges while keeping a 4-sided shape"),
            "Size & Behavior",
            ("Width (px)", self.spin_w),
            ("Height (px)", self.spin_h),
            ("Lock position & size", self.sw_locked),
            ("Visible", self.sw_visible),
        ])

    def _settings_page(self):
        self.sw_autostart = ToggleSwitch()
        self.sw_autostart.toggled.connect(self._on_autostart_toggled)

        self.sw_pause_obscured = ToggleSwitch()
        self.sw_pause_obscured.toggled.connect(lambda checked: self._push_global("pause_when_obscured", checked))

        self.combo_def_fit = QComboBox()
        self.combo_def_fit.setMaximumWidth(270)
        for ident, label in FIT_OPTIONS:
            self.combo_def_fit.addItem(label, ident)
        self.combo_def_fit.currentIndexChanged.connect(
            lambda _i: self._push_global("default_fit_mode", self.combo_def_fit.currentData())
        )

        self.spin_def_radius = self._make_spinbox(
            *RANGES["corner_radius"],
            on_change=lambda val: self._push_global("default_corner_radius", int(val)),
        )

        def_rate_box = QWidget()
        dr_l = QHBoxLayout(def_rate_box)
        dr_l.setContentsMargins(0, 0, 0, 0)
        dr_l.setSpacing(6)
        self.spin_def_mins = self._make_spinbox(
            *RANGES["interval_minutes"], on_change=self._on_def_rate_changed, parent=def_rate_box
        )
        self.spin_def_secs = self._make_spinbox(
            *RANGES["interval_seconds"], on_change=self._on_def_rate_changed, parent=def_rate_box
        )
        dr_l.addWidget(self.spin_def_mins)
        dr_l.addWidget(QLabel("min", def_rate_box))
        dr_l.addWidget(self.spin_def_secs)
        dr_l.addWidget(QLabel("sec", def_rate_box))

        hotkey_row = self._hotkey_row()

        pause_note = (
            "Reduces CPU usage when windows cover a display (Wayland tracks XWayland and minimized windows)"
            if WAYLAND
            else "Reduces CPU usage when windows cover a display"
        )
        return self._page([
            "Startup & Performance",
            ("Start on desktop startup", self.sw_autostart, "Automatically restore displays when you log in"),
            ("Pause GIFs when covered", self.sw_pause_obscured, pause_note),
            "Defaults for New Displays",
            ("Default fit mode", self.combo_def_fit),
            ("Default corner radius (px)", self.spin_def_radius),
            ("Default folder rate", def_rate_box),
            "Shortcut",
            ("Global shortcut", hotkey_row, "Show / hide all displays"),
            (None, self.hotkey_note),
            *([(None, self.wayland_note)] if WAYLAND else []),
        ])

    def _packs_page(self):
        pack_intro = QLabel("Export displays and media into a shareable pack, or import a .latster pack.")
        pack_intro.setWordWrap(True)
        pack_intro.setProperty("class", "dim-label")

        pack_box = QWidget()
        pb_l = QHBoxLayout(pack_box)
        pb_l.setContentsMargins(0, 0, 0, 0)
        pb_l.setSpacing(8)
        self.btn_export_pack = QPushButton("Export .latster Pack…", pack_box)
        self.btn_export_pack.setProperty("class", "suggested-action")
        self.btn_export_pack.clicked.connect(self._on_export_pack)
        self.btn_import_pack = QPushButton("Import .latster Pack…", pack_box)
        self.btn_import_pack.clicked.connect(self._on_import_pack)
        self.btn_revert_pack = QPushButton("Revert Last Pack", pack_box)
        self.btn_revert_pack.clicked.connect(self._on_revert_pack)
        pb_l.addWidget(self.btn_export_pack)
        pb_l.addWidget(self.btn_import_pack)
        pb_l.addWidget(self.btn_revert_pack)
        pb_l.addStretch(1)

        return self._page([
            "Theme Packs",
            (None, pack_intro),
            (None, pack_box),
        ])

    def _about_page(self):
        container = QWidget()
        container.setObjectName("page-content")
        outer = QVBoxLayout(container)
        outer.setContentsMargins(28, 28, 28, 28)
        outer.setSpacing(14)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

        about_pm = load_logo_pixmap(84)
        if about_pm is not None:
            logo = QLabel(container)
            logo.setPixmap(about_pm)
            logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            outer.addWidget(logo)

        title = QLabel("Latster Desktop Series", container)
        title.setProperty("class", "about-title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        body = QLabel(
            "The Latster Desktop Series is a collection of customization apps "
            "built by someone who got tired of trying to find good ones.",
            container,
        )
        body.setProperty("class", "about-body")
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.setFixedWidth(400)
        body.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.MinimumExpanding)

        more_lbl = QLabel("MORE FROM LATSTER", container)
        more_lbl.setProperty("class", "group-title")
        more_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        link_btn = QPushButton("Latster Music Widget on GitHub →", container)
        link_btn.setToolTip("https://github.com/Latster/latster-music-widget")
        link_btn.clicked.connect(lambda: open_url(self, "https://github.com/Latster/latster-music-widget"))

        outer.addWidget(title)
        outer.addWidget(body, alignment=Qt.AlignmentFlag.AlignHCenter)
        outer.addSpacing(8)
        outer.addWidget(more_lbl)
        outer.addWidget(link_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(container)
        return scroll

    def _make_spinbox(self, lo, hi, step=1, on_change=None, parent=None):
        w = QSpinBox(parent)
        w.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.PlusMinus)
        w.setKeyboardTracking(False)
        w.setRange(lo, hi)
        w.setSingleStep(step)
        if on_change is not None:
            w.valueChanged.connect(on_change)
        return w

    def _spin_for_display(self, key, step=1):
        lo, hi = RANGES[key]
        return self._make_spinbox(lo, hi, step=step, on_change=lambda val: self._push_disp(key, int(val)))

    def _current_display(self):
        displays = self.app.cfg.get("displays", [])
        if not displays:
            return None
        for d in displays:
            if d["id"] == self.selected_id:
                return d
        return displays[0]

    def _push_disp(self, key, value):
        if self._syncing:
            return
        d = self._current_display()
        if d is None:
            return
        self.app.update_display(d["id"], {key: value})

    def _push_global(self, key, value):
        if self._syncing:
            return
        self.app.update_global({key: value})

    def _on_display_selected(self, _index):
        if self._syncing:
            return
        ident = self.disp_combo.currentData()
        if ident:
            self.selected_id = ident
            self.sync_from_config(ident)

    def _on_delete_display(self):
        d = self._current_display()
        if d is not None:
            self.app.remove_display(d["id"])

    def _on_name_commit(self):
        if self._syncing:
            return
        d = self._current_display()
        if d is None:
            return
        txt = self.entry_name.text().strip()
        if txt:
            self.app.update_display(d["id"], {"name": txt})

    def _on_pick_file(self):
        d = self._current_display()
        if d is not None:
            self.app.pick_file_for_display(d["id"], parent=self)

    def _on_pick_folder(self):
        d = self._current_display()
        if d is not None:
            self.app.pick_folder_for_display(d["id"], parent=self)

    def _on_clear_media(self):
        d = self._current_display()
        if d is not None:
            self.app.update_display(d["id"], {"source_type": "none", "source_path": ""}, reload_media_needed=True)

    def _on_fit_changed(self, _index):
        if self._syncing:
            return
        ident = self.combo_fit.currentData()
        if ident in FIT_MODES:
            self._push_disp("fit_mode", ident)

    def _on_rate_changed(self, _val):
        if self._syncing:
            return
        d = self._current_display()
        if d is None:
            return
        mins = self.spin_mins.value()
        secs = self.spin_secs.value()
        if mins == 0 and secs == 0:
            secs = 5
            self._syncing = True
            self.spin_secs.setValue(secs)
            self._syncing = False
        self.app.update_display(d["id"], {"interval_minutes": mins, "interval_seconds": secs})

    def _on_def_rate_changed(self, _val):
        if self._syncing:
            return
        mins = self.spin_def_mins.value()
        secs = self.spin_def_secs.value()
        if mins == 0 and secs == 0:
            secs = 5
            self._syncing = True
            self.spin_def_secs.setValue(secs)
            self._syncing = False
        self.app.update_global({"default_interval_minutes": mins, "default_interval_seconds": secs})

    def _show_message(self, title, body, is_error=False):
        if is_error:
            QMessageBox.critical(self, title, body)
        else:
            QMessageBox.information(self, title, body)

    def _on_export_pack(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Export .latster Pack")
        dlg.setModal(True)
        layout = QVBoxLayout(dlg)
        form = QFormLayout()
        entry_name = QLineEdit("Latster Media Pack", dlg)
        entry_author = QLineEdit(os.environ.get("USER") or os.environ.get("USERNAME") or "", dlg)
        form.addRow("Pack name", entry_name)
        form.addRow("Author", entry_author)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            dlg,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Choose Save File…")
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)

        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        pack_name = entry_name.text().strip()
        author = entry_author.text().strip()
        if not pack_name:
            self._show_message("Export failed", "Pack name cannot be empty.", is_error=True)
            return

        default_name = f"{pack_slug(pack_name)}.latster"
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save .latster Pack",
            default_name,
            "Latster Theme Packs (*.latster)",
        )
        if not save_path:
            return
        if not save_path.lower().endswith(".latster"):
            save_path += ".latster"

        try:
            written, warnings = self.app.export_pack(save_path, pack_name, author)
        except PackError as exc:
            self._show_message("Export failed", str(exc), is_error=True)
            return

        msg = f"Saved pack to:\n{written}"
        if warnings:
            msg += "\n\nSkipped missing media:\n" + "\n".join(f"- {w}" for w in warnings)
        self._show_message("Pack exported", msg)

    def _on_import_pack(self):
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Import .latster Pack",
            "",
            "Latster Theme Packs (*.latster *.zip);;All Files (*)",
        )
        if not chosen:
            return
        try:
            res = self.app.import_pack(chosen)
        except PackError as exc:
            self._show_message("Import failed", str(exc), is_error=True)
            return

        manifest = res["manifest"]
        pname = manifest.get("pack_name", "Pack")
        author = manifest.get("author", "")
        by_txt = f" by {author}" if author else ""
        self._show_message("Pack imported", f"Applied '{pname}'{by_txt}.")

    def _on_revert_pack(self):
        try:
            self.app.revert_last_pack()
        except PackError as exc:
            self._show_message("Revert failed", str(exc), is_error=True)
            return
        self._show_message("Pack reverted", "Restored the previous display configuration.")

    def _on_autostart_toggled(self, checked):
        if self._syncing:
            return
        self.app.set_autostart_enabled(checked)

    def _hotkey_row(self):
        box = QWidget()
        hl = QHBoxLayout(box)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        self.hotkey_btn = QPushButton("Off (click to set)", box)
        self.hotkey_btn.setMinimumWidth(170)
        self.hotkey_btn.clicked.connect(self.begin_hotkey_capture)
        self.hotkey_btn.installEventFilter(self)
        clear = QPushButton("Clear", box)
        clear.clicked.connect(self.on_clear_hotkey)
        hl.addWidget(self.hotkey_btn)
        hl.addWidget(clear)

        self.hotkey_note = QLabel()
        self.hotkey_note.setWordWrap(True)
        self.hotkey_note.setProperty("class", "dim-label")
        self.wayland_note = QLabel(WAYLAND_NOTE)
        self.wayland_note.setWordWrap(True)
        self.wayland_note.setProperty("class", "wayland-note")
        return box

    def eventFilter(self, obj, event):
        if obj is self.hotkey_btn and self._capturing_hotkey:
            if event.type() == QEvent.Type.KeyPress:
                return self._handle_hotkey_keypress(event)
            if event.type() == QEvent.Type.FocusOut:
                self.end_hotkey_capture()
        return super().eventFilter(obj, event)

    def begin_hotkey_capture(self):
        if self._capturing_hotkey:
            return
        self._capturing_hotkey = True
        self.app.suspend_hotkey()
        self.hotkey_btn.setText("Press keys… (Esc cancels)")
        self.hotkey_btn.setProperty("class", "suggested-action")
        self.hotkey_btn.style().unpolish(self.hotkey_btn)
        self.hotkey_btn.style().polish(self.hotkey_btn)
        self.hotkey_btn.setFocus()

    def end_hotkey_capture(self, restore_binding=True):
        if not self._capturing_hotkey:
            return
        self._capturing_hotkey = False
        self.hotkey_btn.setProperty("class", "")
        self.hotkey_btn.style().unpolish(self.hotkey_btn)
        self.hotkey_btn.style().polish(self.hotkey_btn)
        if restore_binding:
            self.app.apply_hotkey()
        self.refresh_hotkey_ui()

    def _handle_hotkey_keypress(self, event):
        key = event.key()
        if key in (
            Qt.Key.Key_Shift,
            Qt.Key.Key_Control,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
            Qt.Key.Key_AltGr,
            Qt.Key.Key_CapsLock,
            Qt.Key.Key_NumLock,
        ):
            return True
        if key == Qt.Key.Key_Escape:
            self.end_hotkey_capture()
            return True
        mods = event.modifiers()
        if key == Qt.Key.Key_Backspace and mods == Qt.KeyboardModifier.NoModifier:
            self.on_clear_hotkey()
            return True
        seq = QKeySequence(mods.value | key).toString(QKeySequence.SequenceFormat.PortableText)
        self._capturing_hotkey = False
        self.hotkey_btn.setProperty("class", "")
        self.hotkey_btn.style().unpolish(self.hotkey_btn)
        self.hotkey_btn.style().polish(self.hotkey_btn)
        self.app.update_global({"hotkey": seq})
        self.app.apply_hotkey()
        self.refresh_hotkey_ui()
        return True

    def on_clear_hotkey(self):
        self._capturing_hotkey = False
        self.hotkey_btn.setProperty("class", "")
        self.hotkey_btn.style().unpolish(self.hotkey_btn)
        self.hotkey_btn.style().polish(self.hotkey_btn)
        self.app.update_global({"hotkey": ""})
        self.app.apply_hotkey()
        self.refresh_hotkey_ui()

    def refresh_hotkey_ui(self):
        if self._capturing_hotkey:
            return
        key = self.app.cfg.get("hotkey", "")
        self.hotkey_btn.setText(key if key else "Off (click to set)")
        notes = {
            "off": "Click and press a shortcut (for example Ctrl+Alt+D). Backspace clears it.",
            "ok": "Active: press this combination anytime to show or hide all displays.",
            "failed": "Could not register that shortcut (another app probably uses it).",
            "unsupported": "Global shortcuts are not available on this platform.",
        }
        self.hotkey_note.setText(notes.get(self.app.hotkey_status, ""))

    def sync_from_config(self, focus_id=None):
        if focus_id:
            self.selected_id = focus_id
        self._syncing = True
        try:
            displays = self.app.cfg.get("displays", [])
            self.disp_combo.clear()
            for d in displays:
                self.disp_combo.addItem(f"{d['name']} ({d['width']}×{d['height']})", d["id"])

            has_disp = len(displays) > 0
            self.empty_banner.setVisible(not has_disp)
            for w in self._disp_controls:
                w.setEnabled(has_disp)

            cur = self._current_display()
            if cur is not None:
                self.selected_id = cur["id"]
                idx = self.disp_combo.findData(cur["id"])
                if idx >= 0:
                    self.disp_combo.setCurrentIndex(idx)
                self.entry_name.setText(cur["name"])
                if cur["source_type"] == "none" or not cur["source_path"]:
                    self.lbl_source.setText("None attached")
                    self.lbl_source.setToolTip("")
                else:
                    tag = "Folder" if cur["source_type"] == "folder" else "File"
                    fm = self.lbl_source.fontMetrics()
                    elided = fm.elidedText(f"{tag}: {os.path.basename(cur['source_path'])}", Qt.TextElideMode.ElideMiddle, 265)
                    self.lbl_source.setText(elided)
                    self.lbl_source.setToolTip(cur["source_path"])
                fit_idx = self.combo_fit.findData(cur["fit_mode"])
                if fit_idx >= 0:
                    self.combo_fit.setCurrentIndex(fit_idx)
                self.spin_radius.setValue(cur["corner_radius"])
                self.spin_mins.setValue(cur["interval_minutes"])
                self.spin_secs.setValue(cur["interval_seconds"])
                is_folder = cur["source_type"] == "folder"
                self.spin_mins.setEnabled(is_folder)
                self.spin_secs.setEnabled(is_folder)
                self.spin_w.setValue(cur["width"])
                self.spin_h.setValue(cur["height"])
                self.sw_locked.setChecked(bool(cur["locked"]))
                self.sw_visible.setChecked(bool(cur["visible"]))
                self.btn_clear_media.setEnabled(cur["source_type"] != "none")
            else:
                self.entry_name.setText("")
                self.lbl_source.setText("None")
                self.spin_mins.setEnabled(False)
                self.spin_secs.setEnabled(False)

            self.sw_autostart.setChecked(bool(self.app.cfg.get("autostart", False)))
            self.sw_pause_obscured.setChecked(bool(self.app.cfg.get("pause_when_obscured", True)))
            def_fit_idx = self.combo_def_fit.findData(self.app.cfg.get("default_fit_mode", "cover"))
            if def_fit_idx >= 0:
                self.combo_def_fit.setCurrentIndex(def_fit_idx)
            self.spin_def_radius.setValue(self.app.cfg.get("default_corner_radius", 16))
            self.spin_def_mins.setValue(self.app.cfg.get("default_interval_minutes", 1))
            self.spin_def_secs.setValue(self.app.cfg.get("default_interval_seconds", 0))
            self.btn_revert_pack.setEnabled(has_backup())
            self.refresh_hotkey_ui()
        finally:
            self._syncing = False
