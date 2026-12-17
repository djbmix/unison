"""Interfaz gráfica de Unison (PySide6)."""
from __future__ import annotations

import csv
import os
import subprocess
import sys
import time
from datetime import datetime
from typing import List, Optional

from PySide6.QtCore import QPoint, QSettings, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
    QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
    QProgressBar, QProgressDialog, QPushButton, QSlider, QStackedWidget, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import theme
from .scanner import (
    AUDIO_EXTS, MODE_EXACT, MODE_HASH, MODE_SIMILAR, AudioFile, Cancelled, DupGroup,
    Scanner, apply_rule,
)

ROLE = Qt.UserRole
PAGE_DROP, PAGE_SCAN, PAGE_RESULTS = 0, 1, 2

MODES = [
    ("Exacto · nombre + duración + tamaño", MODE_EXACT,
     "Solo copias idénticas: mismo nombre, misma duración y mismo tamaño. "
     "Con la confirmación por hash se descarta cualquier falso positivo."),
    ("Idéntico · contenido (hash SHA-256)", MODE_HASH,
     "Archivos byte a byte idénticos aunque tengan nombres distintos. Es el método más fiable."),
    ("Similar · artista + título", MODE_SIMILAR,
     "Misma canción con nombre distinto o en otro formato (por ejemplo MP3 y FLAC). "
     "Revisa cada grupo antes de eliminar."),
]
COLS = ["Acción", "Archivo", "Carpeta", "Formato", "Duración", "Bitrate", "Tamaño", "Modificado"]
DEFAULT_WIDTHS = [150, 300, 330, 70, 80, 90, 90, 140]

RULES = [
    ("Recomendada (mejor calidad)", "recommended"),
    ("Ninguna (desmarcar todo)", "none"),
    ("La más antigua", "oldest"),
    ("La más nueva", "newest"),
    ("Ruta más corta", "shortest"),
    ("La de mayor tamaño", "largest"),
]


# --------------------------------------------------------------------------
def fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def fmt_dur(s: Optional[float]) -> str:
    if not s:
        return "—"
    s = int(round(s))
    return f"{s // 60}:{s % 60:02d}"


# --------------------------------------------------------------------------
class ScanWorker(QThread):
    progress = Signal(str, int, int, int)
    done = Signal(object, int)
    failed = Signal(str)

    def __init__(self, paths, mode, confirm_hash, tolerance):
        super().__init__()
        self.paths, self.mode, self.confirm_hash, self.tolerance = paths, mode, confirm_hash, tolerance
        self._cancel = False
        self._last = 0.0

    def cancel(self):
        self._cancel = True

    def _emit(self, phase, cur, total, found):
        now = time.monotonic()
        if now - self._last > 0.06 or (total and cur >= total):
            self._last = now
            self.progress.emit(phase, cur, total, found)

    def run(self):
        try:
            sc = Scanner(
                self.paths, self.mode, self.confirm_hash, self.tolerance,
                on_progress=self._emit, cancelled=lambda: self._cancel,
            )
            groups = sc.run()
            self.done.emit(groups, sc.total_files)
        except Cancelled:
            self.done.emit(None, 0)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


# --------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("Unison", "Unison")
        self.dark = self.settings.value("dark", True, type=bool)
        self.pal = theme.DARK if self.dark else theme.LIGHT
        self.sources: List[str] = []
        self.groups: List[DupGroup] = []
        self.worker: Optional[ScanWorker] = None
        self.playing_path: Optional[str] = None

        self.setWindowTitle("Unison")
        self.setWindowIcon(QIcon(QPixmap.fromImage(theme.make_app_image(256))))
        self.resize(1180, 780)
        self.setMinimumSize(980, 620)
        self.setAcceptDrops(True)

        self._build_ui()
        self._build_player()
        self._apply_theme()
        self._on_mode_changed()
        self._update_sources_label()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(22, 18, 22, 10)
        lay.setSpacing(14)

        # Barra superior
        top = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(theme.logo_pixmap(40))
        top.addWidget(logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(QLabel("Unison", objectName="title"))
        col.addWidget(QLabel("Encuentra y limpia música duplicada", objectName="muted"))
        top.addLayout(col)
        top.addStretch()
        self.theme_btn = QPushButton(objectName="ghost")
        self.theme_btn.clicked.connect(self._toggle_theme)
        top.addWidget(self.theme_btn)
        lay.addLayout(top)

        # Opciones
        opts = QFrame(objectName="panel")
        ol = QVBoxLayout(opts)
        ol.setContentsMargins(16, 12, 16, 12)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(QLabel("Modo de búsqueda"))
        self.mode_combo = QComboBox()
        for label, key, _ in MODES:
            self.mode_combo.addItem(label, key)
        self.mode_combo.setMinimumWidth(300)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        row.addWidget(self.mode_combo)
        self.hash_chk = QCheckBox("Confirmar con hash")
        self.hash_chk.setChecked(True)
        row.addWidget(self.hash_chk)
        self.tol_label = QLabel("Diferencia de duración")
        self.tol_spin = QDoubleSpinBox()
        self.tol_spin.setRange(0.0, 15.0)
        self.tol_spin.setSingleStep(0.5)
        self.tol_spin.setValue(2.0)
        self.tol_spin.setSuffix(" s")
        row.addWidget(self.tol_label)
        row.addWidget(self.tol_spin)
        row.addStretch()
        self.add_btn = QPushButton("Añadir carpeta…")
        self.add_btn.clicked.connect(self._pick_folder)
        self.scan_btn = QPushButton("Escanear", objectName="primary")
        self.scan_btn.clicked.connect(self.start_scan)
        self.clear_btn = QPushButton("Limpiar")
        self.clear_btn.clicked.connect(self._clear_all)
        for b in (self.add_btn, self.clear_btn, self.scan_btn):
            row.addWidget(b)
        ol.addLayout(row)
        self.mode_desc = QLabel(objectName="muted")
        self.mode_desc.setWordWrap(True)
        ol.addWidget(self.mode_desc)
        lay.addWidget(opts)

        # Páginas
        self.stack = QStackedWidget()
        self.stack.addWidget(self._page_drop())
        self.stack.addWidget(self._page_scan())
        self.stack.addWidget(self._page_results())
        lay.addWidget(self.stack, 1)

        self.statusBar().setSizeGripEnabled(False)

    def _page_drop(self) -> QWidget:
        self.dropzone = QFrame(objectName="dropzone")
        self.dropzone.setProperty("drag", False)
        v = QVBoxLayout(self.dropzone)
        v.setAlignment(Qt.AlignCenter)
        v.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(theme.logo_pixmap(96))
        icon.setAlignment(Qt.AlignCenter)
        v.addWidget(icon)
        t = QLabel("Arrastra aquí tu backup de música", objectName="h2")
        t.setAlignment(Qt.AlignCenter)
        v.addWidget(t)
        s = QLabel("Carpetas o discos completos. Busco en todas las subcarpetas.\n"
                   + "Formatos: " + ", ".join(sorted(e[1:].upper() for e in AUDIO_EXTS if e not in
                                                   (".oga", ".aifc", ".alac", ".mp4"))),
                   objectName="muted")
        s.setAlignment(Qt.AlignCenter)
        s.setWordWrap(True)
        v.addWidget(s)
        self.sources_label = QLabel(objectName="muted")
        self.sources_label.setAlignment(Qt.AlignCenter)
        self.sources_label.setWordWrap(True)
        v.addWidget(self.sources_label)
        b = QPushButton("Seleccionar carpeta…", objectName="primary")
        b.clicked.connect(self._pick_folder)
        bl = QHBoxLayout()
        bl.addStretch()
        bl.addWidget(b)
        bl.addStretch()
        v.addLayout(bl)
        return self.dropzone

    def _page_scan(self) -> QWidget:
        w = QFrame(objectName="panel")
        v = QVBoxLayout(w)
        v.setAlignment(Qt.AlignCenter)
        v.setContentsMargins(80, 40, 80, 40)
        v.setSpacing(12)
        self.phase_label = QLabel("Preparando…", objectName="h2")
        self.phase_label.setAlignment(Qt.AlignCenter)
        v.addWidget(self.phase_label)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        v.addWidget(self.progress)
        self.count_label = QLabel(objectName="muted")
        self.count_label.setAlignment(Qt.AlignCenter)
        v.addWidget(self.count_label)
        cb = QPushButton("Cancelar")
        cb.clicked.connect(self._cancel_scan)
        bl = QHBoxLayout()
        bl.addStretch()
        bl.addWidget(cb)
        bl.addStretch()
        v.addLayout(bl)
        return w

    def _page_results(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar por nombre o ruta…")
        self.search.textChanged.connect(self._apply_filter)
        bar.addWidget(self.search, 1)
        self.fmt_combo = QComboBox()
        self.fmt_combo.setMinimumWidth(170)
        self.fmt_combo.currentIndexChanged.connect(self._apply_filter)
        bar.addWidget(self.fmt_combo)
        bar.addWidget(QLabel("Selección automática"))
        self.rule_combo = QComboBox()
        for label, key in RULES:
            self.rule_combo.addItem(label, key)
        self.rule_combo.activated.connect(self._on_rule)
        bar.addWidget(self.rule_combo)
        eb = QPushButton("Expandir")
        eb.clicked.connect(lambda: self.tree.expandAll())
        cb = QPushButton("Contraer")
        cb.clicked.connect(lambda: self.tree.collapseAll())
        self.cols_btn = QPushButton("Columnas ▾")
        self.cols_btn.setToolTip("Elige qué columnas ver. También con clic derecho en los encabezados.")
        self.cols_btn.clicked.connect(lambda: self._columns_menu().exec(
            self.cols_btn.mapToGlobal(QPoint(0, self.cols_btn.height()))))
        bar.addWidget(eb)
        bar.addWidget(cb)
        bar.addWidget(self.cols_btn)
        v.addLayout(bar)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(8)
        self.tree.setHeaderLabels(COLS)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setUniformRowHeights(True)
        self.tree.setIndentation(14)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self._toggle_item(it))
        self.tree.currentItemChanged.connect(lambda *_: self._update_buttons())
        h = self.tree.header()
        h.setSectionResizeMode(QHeaderView.Interactive)
        h.setStretchLastSection(True)
        h.setMinimumSectionSize(50)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        self.tree.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        for i, wd in enumerate(DEFAULT_WIDTHS):
            self.tree.setColumnWidth(i, wd)
        h.setContextMenuPolicy(Qt.CustomContextMenu)
        h.customContextMenuRequested.connect(
            lambda pos: self._columns_menu().exec(h.mapToGlobal(pos)))
        state = self.settings.value("header_state")
        if state:
            h.restoreState(state)
        v.addWidget(self.tree, 1)
        QShortcut(QKeySequence(Qt.Key_Space), self.tree, activated=self._toggle_current)

        # Fila de acciones sobre la selección + reproductor
        row = QHBoxLayout()
        row.setSpacing(10)
        self.play_btn = QPushButton("▶  Reproducir")
        self.play_btn.clicked.connect(self._play_current)
        self.seek = QSlider(Qt.Horizontal)
        self.seek.setMinimumWidth(180)
        self.seek.setMaximumWidth(320)
        self.seek.sliderMoved.connect(lambda p: self.player.setPosition(p))
        self.time_label = QLabel("0:00 / 0:00", objectName="muted")
        row.addWidget(self.play_btn)
        row.addWidget(self.seek)
        row.addWidget(self.time_label)
        row.addStretch()
        self.del_one_btn = QPushButton("Enviar solo esta a la papelera")
        self.del_one_btn.setToolTip("Envía únicamente la copia seleccionada a la papelera, sin tocar las demás marcadas.")
        self.del_one_btn.clicked.connect(lambda: self._trash_one(self.tree.currentItem()))
        self.only_btn = QPushButton("Conservar solo esta")
        self.only_btn.clicked.connect(lambda: self._keep_only(self.tree.currentItem()))
        self.toggle_btn = QPushButton("Alternar (Espacio)")
        self.toggle_btn.clicked.connect(self._toggle_current)
        row.addWidget(self.del_one_btn)
        row.addWidget(self.only_btn)
        row.addWidget(self.toggle_btn)
        v.addLayout(row)

        # Resumen y acciones finales
        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.summary = QLabel(objectName="summary")
        row2.addWidget(self.summary, 1)
        self.sim_chk = QCheckBox("Modo simulación")
        self.sim_chk.setToolTip("Muestra qué se eliminaría sin tocar ningún archivo.")
        row2.addWidget(self.sim_chk)
        self.export_btn = QPushButton("Exportar CSV")
        self.export_btn.clicked.connect(self._export_csv)
        row2.addWidget(self.export_btn)
        self.del_btn = QPushButton("Enviar marcadas a la papelera", objectName="danger")
        self.del_btn.clicked.connect(self._delete_marked)
        row2.addWidget(self.del_btn)
        v.addLayout(row2)
        return w

    def _build_player(self):
        self.player = QMediaPlayer(self)
        self.audio_out = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_out)
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(lambda d: self.seek.setRange(0, d))
        self.player.playbackStateChanged.connect(self._on_play_state)
        self.player.errorOccurred.connect(
            lambda *_: self.statusBar().showMessage("No se puede reproducir este formato aquí.", 5000))

    # ----------------------------------------------------------------- tema
    def _apply_theme(self):
        self.pal = theme.DARK if self.dark else theme.LIGHT
        QApplication.instance().setStyleSheet(theme.build_qss(self.pal))
        self.theme_btn.setText("☀  Modo claro" if self.dark else "☾  Modo oscuro")
        self._restyle_tree()

    def _toggle_theme(self):
        self.dark = not self.dark
        self.settings.setValue("dark", self.dark)
        self._apply_theme()

    # ------------------------------------------------------- arrastrar/soltar
    def _set_drag(self, on: bool):
        self.dropzone.setProperty("drag", on)
        self.dropzone.style().unpolish(self.dropzone)
        self.dropzone.style().polish(self.dropzone)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._set_drag(True)

    def dragLeaveEvent(self, e):
        self._set_drag(False)

    def dropEvent(self, e):
        self._set_drag(False)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        self.add_sources(paths, scan=True)

    # --------------------------------------------------------------- fuentes
    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Elige la carpeta o disco con tu música")
        if d:
            self.add_sources([d], scan=True)

    def add_sources(self, paths: List[str], scan: bool = False):
        for p in paths:
            p = os.path.normpath(p)
            if os.path.exists(p) and p not in self.sources:
                self.sources.append(p)
        self._update_sources_label()
        if scan and self.sources and not (self.worker and self.worker.isRunning()):
            self.start_scan()

    def _update_sources_label(self):
        if self.sources:
            names = "\n".join(self.sources[:6]) + (f"\n… y {len(self.sources) - 6} más" if len(self.sources) > 6 else "")
            self.sources_label.setText(f"Origen:\n{names}")
        else:
            self.sources_label.setText("")
        busy = bool(self.worker and self.worker.isRunning())
        self.scan_btn.setEnabled(bool(self.sources) and not busy)
        self.clear_btn.setEnabled(bool(self.sources) and not busy)
        self.add_btn.setEnabled(not busy)

    def _clear_all(self):
        self._stop_player()
        self.sources.clear()
        self.groups = []
        self.tree.clear()
        self._update_sources_label()
        self.stack.setCurrentIndex(PAGE_DROP)

    def _on_mode_changed(self):
        key = self.mode_combo.currentData()
        self.hash_chk.setVisible(key == MODE_EXACT)
        self.tol_label.setVisible(key == MODE_SIMILAR)
        self.tol_spin.setVisible(key == MODE_SIMILAR)
        self.mode_desc.setText(next(d for _, k, d in MODES if k == key))

    # ---------------------------------------------------------------- escaneo
    def start_scan(self):
        if not self.sources or (self.worker and self.worker.isRunning()):
            return
        self._stop_player()
        self.stack.setCurrentIndex(PAGE_SCAN)
        self.phase_label.setText("Preparando…")
        self.progress.setRange(0, 0)
        self.count_label.setText("")
        self.worker = ScanWorker(list(self.sources), self.mode_combo.currentData(),
                                 self.hash_chk.isChecked(), self.tol_spin.value())
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()
        self._update_sources_label()

    def _cancel_scan(self):
        if self.worker:
            self.worker.cancel()
            self.phase_label.setText("Cancelando…")

    def _on_progress(self, phase, cur, total, found):
        self.phase_label.setText(phase)
        if total:
            self.progress.setRange(0, total)
            self.progress.setValue(cur)
            self.count_label.setText(f"{cur:,} de {total:,} archivos · {found} grupos encontrados")
        else:
            self.progress.setRange(0, 0)
            self.count_label.setText(f"{cur:,} archivos de audio encontrados")

    def _on_failed(self, msg):
        self._update_sources_label()
        self.stack.setCurrentIndex(PAGE_DROP)
        QMessageBox.critical(self, "Unison", f"Ocurrió un error durante el escaneo:\n{msg}")

    def _on_done(self, groups, total):
        self.worker = None
        self._update_sources_label()
        if groups is None:
            self.stack.setCurrentIndex(PAGE_DROP)
            return
        if not groups:
            self.stack.setCurrentIndex(PAGE_DROP)
            QMessageBox.information(
                self, "Unison",
                f"No se encontraron duplicados.\nArchivos de audio analizados: {total:,}.")
            return
        self.groups = groups
        for g in self.groups:
            apply_rule(g, "recommended")
        self.rule_combo.setCurrentIndex(0)
        exts = sorted({f.ext for g in groups for f in g.files})
        self.fmt_combo.blockSignals(True)
        self.fmt_combo.clear()
        self.fmt_combo.addItem("Todos los formatos", "")
        for e in exts:
            self.fmt_combo.addItem(e[1:].upper(), e)
        self.fmt_combo.blockSignals(False)
        self.search.clear()
        self._populate()
        self.stack.setCurrentIndex(PAGE_RESULTS)
        self.statusBar().showMessage(
            f"{total:,} archivos analizados · {len(groups)} grupos de duplicados", 8000)

    # --------------------------------------------------------------- árbol
    def _populate(self):
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        for g in self.groups:
            top = QTreeWidgetItem(self.tree)
            top.setData(0, ROLE, g)
            top.setText(1, g.label)
            top.setToolTip(1, g.label)
            top.setText(6, fmt_size(g.total_size))
            for f in g.files:
                it = QTreeWidgetItem(top)
                it.setData(0, ROLE, f)
                it.setText(1, f.name)
                it.setText(2, f.folder)
                it.setText(3, f.ext[1:].upper())
                it.setText(4, fmt_dur(f.duration))
                it.setText(5, f"{f.bitrate} kbps" if f.bitrate else "—")
                it.setText(6, fmt_size(f.size))
                it.setText(7, datetime.fromtimestamp(f.mtime).strftime("%Y-%m-%d %H:%M"))
                it.setToolTip(1, f.path)
                it.setToolTip(2, f.path)
        self._restyle_tree()
        if len(self.groups) <= 150:
            self.tree.expandAll()
        self.tree.setUpdatesEnabled(True)
        self._apply_filter()
        self._update_summary()

    def _style_group(self, top: QTreeWidgetItem, g: DupGroup):
        kept = sum(f.keep for f in g.files)
        top.setText(0, f"{len(g.files)} copias")
        bold = QFont(top.font(1))
        bold.setBold(True)
        for c in range(8):
            top.setBackground(c, QBrush(QColor(self.pal["panel2"])))
            top.setFont(c, bold)
            top.setForeground(c, QBrush(QColor(self.pal["text"])))
        top.setForeground(0, QBrush(QColor(self.pal["muted"])))
        if kept == 0:
            top.setForeground(0, QBrush(QColor(self.pal["danger"])))

    def _style_file(self, it: QTreeWidgetItem, f: AudioFile):
        p = self.pal
        it.setText(0, "✔ CONSERVAR" if f.keep else "✖ ELIMINAR")
        base = QFont(it.font(1))
        base.setStrikeOut(not f.keep)
        base.setBold(False)
        for c in range(1, 8):
            it.setFont(c, base)
            it.setForeground(c, QBrush(QColor(p["text"] if f.keep else p["muted"])))
        b = QFont(base)
        b.setStrikeOut(False)
        b.setBold(True)
        it.setFont(0, b)
        it.setForeground(0, QBrush(QColor(p["keep"] if f.keep else p["danger"])))

    def _restyle_tree(self):
        if not hasattr(self, "tree"):
            return
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            self._style_group(top, top.data(0, ROLE))
            for j in range(top.childCount()):
                ch = top.child(j)
                self._style_file(ch, ch.data(0, ROLE))

    def _refresh_group_item(self, top: QTreeWidgetItem):
        g = top.data(0, ROLE)
        self._style_group(top, g)
        for j in range(top.childCount()):
            ch = top.child(j)
            self._style_file(ch, ch.data(0, ROLE))

    def _apply_filter(self):
        q = self.search.text().strip().lower()
        ext = self.fmt_combo.currentData() or ""
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            g: DupGroup = top.data(0, ROLE)
            ok = True
            if ext:
                ok = any(f.ext == ext for f in g.files)
            if ok and q:
                ok = q in g.label.lower() or any(q in f.path.lower() for f in g.files)
            top.setHidden(not ok)

    def _on_rule(self):
        rule = self.rule_combo.currentData()
        for g in self.groups:
            apply_rule(g, rule)
        for i in range(self.tree.topLevelItemCount()):
            self._refresh_group_item(self.tree.topLevelItem(i))
        self._update_summary()

    def _update_summary(self):
        n = sum(1 for g in self.groups for f in g.files if not f.keep)
        size = sum(f.size for g in self.groups for f in g.files if not f.keep)
        self.summary.setText(
            f"{len(self.groups)} grupos · {n} archivos marcados para eliminar · {fmt_size(size)} por liberar")
        self.del_btn.setEnabled(n > 0)
        self.del_btn.setText(f"Enviar marcadas a la papelera ({n})" if n else "Enviar marcadas a la papelera")
        self._update_buttons()

    def _update_buttons(self):
        it = self.tree.currentItem()
        is_file = bool(it and isinstance(it.data(0, ROLE), AudioFile))
        for b in (self.del_one_btn, self.only_btn, self.toggle_btn, self.play_btn):
            b.setEnabled(is_file)

    # ---------------------------------------------------------------- columnas
    def _columns_menu(self) -> QMenu:
        m = QMenu(self)
        for i, name in enumerate(COLS):
            a = m.addAction(name)
            a.setCheckable(True)
            a.setChecked(not self.tree.isColumnHidden(i))
            if i == 0:
                a.setEnabled(False)  # la columna Acción siempre visible
            else:
                a.toggled.connect(lambda on, c=i: self.tree.setColumnHidden(c, not on))
        m.addSeparator()
        m.addAction("Restablecer columnas", self._reset_columns)
        return m

    def _reset_columns(self):
        for i, wd in enumerate(DEFAULT_WIDTHS):
            self.tree.setColumnHidden(i, False)
            self.tree.setColumnWidth(i, wd)

    # ------------------------------------------------------ elegir qué queda
    def _file_item(self, it) -> Optional[QTreeWidgetItem]:
        if it is not None and isinstance(it.data(0, ROLE), AudioFile):
            return it
        return None

    def _keep_only(self, it):
        it = self._file_item(it)
        if not it:
            return
        top = it.parent()
        f: AudioFile = it.data(0, ROLE)
        for j in range(top.childCount()):
            top.child(j).data(0, ROLE).keep = top.child(j).data(0, ROLE) is f
        self._refresh_group_item(top)
        self._update_summary()

    def _toggle_current(self):
        self._toggle_item(self.tree.currentItem())

    def _toggle_item(self, it):
        it = self._file_item(it)
        if not it:
            return
        top = it.parent()
        f: AudioFile = it.data(0, ROLE)
        if f.keep and sum(x.keep for x in top.data(0, ROLE).files) <= 1:
            self.statusBar().showMessage(
                "Cada grupo debe conservar al menos una copia.", 4000)
            return
        f.keep = not f.keep
        self._refresh_group_item(top)
        self._update_summary()

    def _context_menu(self, pos):
        it = self._file_item(self.tree.itemAt(pos))
        if not it:
            return
        self.tree.setCurrentItem(it)
        f: AudioFile = it.data(0, ROLE)
        m = QMenu(self)
        m.addAction("Enviar solo esta a la papelera", lambda: self._trash_one(it))
        m.addAction("Conservar solo esta", lambda: self._keep_only(it))
        m.addAction("Alternar conservar / eliminar", self._toggle_current)
        m.addSeparator()
        m.addAction("Reproducir", self._play_current)
        m.addAction("Mostrar en Finder", lambda: self._reveal(f.path))
        m.addAction("Copiar ruta", lambda: QApplication.clipboard().setText(f.path))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    @staticmethod
    def _reveal(path: str):
        if sys.platform == "darwin":
            subprocess.run(["open", "-R", path])
        elif sys.platform.startswith("win"):
            subprocess.run(["explorer", "/select,", os.path.normpath(path)])
        else:
            subprocess.run(["xdg-open", os.path.dirname(path)])

    # ------------------------------------------------------------ reproductor
    def _play_current(self):
        it = self._file_item(self.tree.currentItem())
        if not it:
            return
        f: AudioFile = it.data(0, ROLE)
        state = self.player.playbackState()
        if self.playing_path == f.path and state == QMediaPlayer.PlayingState:
            self.player.pause()
            return
        if self.playing_path != f.path:
            self.player.setSource(QUrl.fromLocalFile(f.path))
            self.playing_path = f.path
        self.player.play()

    def _stop_player(self):
        self.player.stop()
        self.player.setSource(QUrl())
        self.playing_path = None
        self.seek.setValue(0)
        self.time_label.setText("0:00 / 0:00")

    def _on_play_state(self, state):
        self.play_btn.setText("⏸  Pausar" if state == QMediaPlayer.PlayingState else "▶  Reproducir")

    def _on_position(self, pos):
        if not self.seek.isSliderDown():
            self.seek.setValue(pos)
        self.time_label.setText(f"{fmt_dur(pos / 1000)} / {fmt_dur(self.player.duration() / 1000)}")

    # --------------------------------------------------------------- exportar
    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar reporte", "unison_duplicados.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh)
                w.writerow(["grupo", "accion", "archivo", "ruta", "formato", "duracion_s",
                            "bitrate_kbps", "tamano_bytes", "modificado", "sha256"])
                for i, g in enumerate(self.groups, 1):
                    for f in g.files:
                        w.writerow([i, "conservar" if f.keep else "eliminar", f.name, f.path,
                                    f.ext[1:], round(f.duration or 0, 2), f.bitrate or "", f.size,
                                    datetime.fromtimestamp(f.mtime).isoformat(sep=" ", timespec="seconds"),
                                    f.sha256 or ""])
            self.statusBar().showMessage(f"Reporte guardado en {path}", 6000)
        except OSError as e:
            QMessageBox.critical(self, "Unison", f"No se pudo guardar el archivo:\n{e}")

    # --------------------------------------------------------------- eliminar
    def _delete_marked(self):
        """Envía a la papelera TODAS las copias marcadas como ELIMINAR."""
        marked = [(g, f) for g in self.groups for f in g.files if not f.keep]
        if not marked:
            return
        if any(not any(f.keep for f in g.files) for g in self.groups):
            QMessageBox.warning(self, "Unison", "Hay grupos sin ninguna copia marcada para conservar.")
            return
        self._trash(marked)

    def _trash_one(self, it):
        """Envía a la papelera solo la copia seleccionada."""
        it = self._file_item(it)
        if not it:
            return
        self._trash([(it.parent().data(0, ROLE), it.data(0, ROLE))])

    def _trash(self, marked):
        n = len(marked)
        size = sum(f.size for _, f in marked)
        sample = "\n".join(f"• {f.path}" for _, f in marked[:12])
        more = f"\n… y {n - 12} más" if n > 12 else ""
        what = "1 archivo" if n == 1 else f"{n} archivos"

        if self.sim_chk.isChecked():
            QMessageBox.information(
                self, "Simulación",
                f"Se enviarían a la papelera {what} ({fmt_size(size)}).\n"
                f"No se ha tocado nada.\n\n{sample}{more}")
            return

        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Confirmar")
        box.setText(f"¿Enviar {what} a la papelera?")
        box.setInformativeText(f"Se liberarán {fmt_size(size)}. Podrás recuperarlos desde la papelera.\n\n{sample}{more}")
        yes = box.addButton("Enviar a la papelera", QMessageBox.DestructiveRole)
        box.addButton("Cancelar", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not yes:
            return

        try:
            from send2trash import send2trash
        except ImportError:
            QMessageBox.critical(self, "Unison", "Falta el módulo send2trash.")
            return

        self._stop_player()
        dlg = QProgressDialog("Enviando a la papelera…", "Detener", 0, n, self)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(400)
        failed, removed = [], []
        for i, (g, f) in enumerate(marked):
            dlg.setValue(i)
            QApplication.processEvents()
            if dlg.wasCanceled():
                break
            try:
                if os.path.exists(f.path):
                    send2trash(f.path)
                removed.append((g, f))
            except Exception as e:  # noqa: BLE001
                failed.append((f.path, str(e)))
        dlg.setValue(n)

        for g, f in removed:
            if f in g.files:
                g.files.remove(f)
        self.groups = [g for g in self.groups if len(g.files) > 1]
        for g in self.groups:  # que ningún grupo se quede sin copia conservada
            if not any(f.keep for f in g.files):
                g.files[0].keep = True
        self._populate()
        freed = sum(f.size for _, f in removed)
        msg = f"Enviados a la papelera: {len(removed)} archivos ({fmt_size(freed)} liberados)."
        if failed:
            msg += f"\n\nNo se pudieron eliminar {len(failed)}:\n" + "\n".join(
                f"• {p}: {e}" for p, e in failed[:8])
            QMessageBox.warning(self, "Unison", msg)
        else:
            self.statusBar().showMessage(msg, 8000)
        if not self.groups:
            self.stack.setCurrentIndex(PAGE_DROP)
            QMessageBox.information(self, "Unison", msg + "\n\nYa no quedan duplicados.")

    # ------------------------------------------------------------------ cierre
    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(3000)
        self.player.stop()
        self.settings.setValue("header_state", self.tree.header().saveState())
        super().closeEvent(e)
