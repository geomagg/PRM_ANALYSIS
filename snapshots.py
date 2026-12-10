"""Map snapshots (ported from nodesqc): save the map canvas as a PNG in
<Work Directory>/SNAPSHOTS and browse/compare/rename/delete them.

    take_snapshot(window)   -- toolbar "Snapshot"
    view_snapshots(window)  -- toolbar "Snapshots"

`window` is the main window; it must provide map_canvas, output_dir /
input_dir and snapshot_base_name() (file name used for a new snapshot).
"""
import os
import re
import json
import math

from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout,
                             QLabel, QListWidget, QAbstractItemView,
                             QPushButton, QMessageBox, QInputDialog,
                             QLineEdit, QMenu, QShortcut, QStackedWidget,
                             QWidget, QSizePolicy)
from PyQt5.QtGui import QPixmap, QKeySequence, QDesktopServices
from PyQt5.QtCore import Qt, QUrl, QDateTime

SNAPSHOTS_SUBDIR = "SNAPSHOTS"
ORDER_FILENAME = "_snapshots_order.json"


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------
def sanitize_name(text):
    """User text -> safe '<name>.png' (None if nothing usable is left)."""
    name = (text or '').strip()
    if name.lower().endswith('.png'):
        name = name[:-4].rstrip()
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', name)
    name = re.sub(r'\s+', '_', name).strip('._')
    return name + '.png' if name else None


def fmt_size(n_bytes):
    n_bytes = float(n_bytes)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n_bytes < 1024.0:
            return "%.1f %s" % (n_bytes, unit)
        n_bytes /= 1024.0
    return "%.1f TB" % n_bytes


def snapshots_dir(window):
    """<Work Directory>/SNAPSHOTS, created on demand."""
    base = window.output_dir or window.input_dir or os.getcwd()
    path = os.path.join(base, SNAPSHOTS_SUBDIR)
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return base
    return path


def _load_order(folder):
    try:
        with open(os.path.join(folder, ORDER_FILENAME)) as f:
            data = json.load(f)
        return [x for x in data if isinstance(x, str)] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_order(folder, names):
    try:
        with open(os.path.join(folder, ORDER_FILENAME), 'w') as f:
            json.dump(list(names), f, indent=1)
    except OSError:
        pass


def _ordered(mtimes, saved_order):
    """New snapshots (not in the saved drag order) first, newest first,
    then the saved order minus files that no longer exist."""
    known = [f for f in (saved_order or []) if f in mtimes]
    known_set = set(known)
    fresh = sorted((f for f in mtimes if f not in known_set),
                   key=lambda f: mtimes[f], reverse=True)
    return fresh + known


class ScaledPixmapLabel(QLabel):
    """QLabel that keeps the original pixmap and rescales it (aspect
    kept) to its own size whenever it is resized."""

    def __init__(self, parent=None):
        QLabel.__init__(self, parent)
        self._orig = None
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(160, 120)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setStyleSheet("background-color: #202020; color: #dddddd;")

    def setOriginalPixmap(self, pixmap):
        self._orig = pixmap if (pixmap is not None and not pixmap.isNull()) else None
        if self._orig is None:
            self.clear()
        self._rescale()

    def resizeEvent(self, event):
        QLabel.resizeEvent(self, event)
        self._rescale()

    def _rescale(self):
        if self._orig is not None:
            self.setPixmap(self._orig.scaled(self.width(), self.height(),
                                             Qt.KeepAspectRatio,
                                             Qt.SmoothTransformation))


# ----------------------------------------------------------------------
# Snapshot (toolbar camera)
# ----------------------------------------------------------------------
def take_snapshot(window):
    """Grab the map canvas exactly as shown -- map plus the panels drawn
    over it (LAYER ORDER, legend), which are child widgets of the canvas
    -- and save it as a PNG in SNAPSHOTS. Named after the file of the
    top visible layer (_2, _3... if taken), else label/snapshot + time."""
    title = 'Snapshot'
    pixmap = window.map_canvas.grab()
    if pixmap.isNull():
        QMessageBox.warning(window, title, "Nao foi possivel capturar o mapa.")
        return None
    folder = snapshots_dir(window)
    stamp = QDateTime.currentDateTime().toString("yyyyMMdd_HHmmss")
    file_base, label = window.snapshot_base_name()
    if file_base and sanitize_name(file_base):
        stem = sanitize_name(file_base)[:-4]
        fname, k = stem + '.png', 2
        while os.path.exists(os.path.join(folder, fname)):
            fname = "%s_%d.png" % (stem, k)
            k += 1
    elif label and sanitize_name(label):
        fname = "%s_%s.png" % (sanitize_name(label)[:-4], stamp)
    else:
        fname = "snapshot_%s.png" % stamp
    path = os.path.join(folder, fname)
    if not pixmap.save(path, "PNG"):
        QMessageBox.warning(window, title, "Falha ao salvar o snapshot em:\n%s" % path)
        return None
    QMessageBox.information(window, title, "Snapshot salvo em:\n%s" % path)
    return path


# ----------------------------------------------------------------------
# Snapshots (toolbar film roll): browse / compare / rename / delete
# ----------------------------------------------------------------------
def view_snapshots(window):
    """List every PNG in SNAPSHOTS with a live preview. Drag to reorder
    (saved in SNAPSHOTS/_snapshots_order.json, also the A, B, C order of
    Comparar). Select 2+ (Ctrl/Shift+click) to compare; double-click or
    Renomear to rename; Apagar / Delete key deletes the selection."""
    title = 'Snapshots'
    folder = snapshots_dir(window)
    try:
        entries = [f for f in os.listdir(folder) if f.lower().endswith('.png')]
    except OSError as e:
        QMessageBox.warning(window, title, "Nao foi possivel ler a pasta SNAPSHOTS:\n%s" % e)
        return
    if not entries:
        QMessageBox.information(window, title, "Nenhum snapshot salvo em:\n%s" % folder)
        return
    mtimes = {}
    for f in entries:
        try:
            mtimes[f] = os.path.getmtime(os.path.join(folder, f))
        except OSError:
            mtimes[f] = 0
    entries = _ordered(mtimes, _load_order(folder))

    dialog = QDialog(window)
    dialog.setWindowTitle(title)
    dialog.resize(900, 560)
    outer = QVBoxLayout(dialog)
    outer.addWidget(QLabel("Pasta: %s" % folder))
    totals_label = QLabel()
    outer.addWidget(totals_label)

    body = QHBoxLayout()
    lst = QListWidget()
    lst.setMaximumWidth(300)
    lst.setSelectionMode(QAbstractItemView.ExtendedSelection)
    lst.setDragDropMode(QAbstractItemView.InternalMove)
    lst.setDefaultDropAction(Qt.MoveAction)
    lst.setContextMenuPolicy(Qt.CustomContextMenu)
    lst.setToolTip("Arraste para reordenar. Botao direito: comparar, renomear, apagar.")
    for fname in entries:
        lst.addItem(fname)
    body.addWidget(lst)
    preview = ScaledPixmapLabel()
    preview.setText("Selecione um snapshot para visualizar.")
    preview.setMinimumSize(400, 300)
    body.addWidget(preview, 1)
    outer.addLayout(body, 1)

    def names():
        return [lst.item(i).text() for i in range(lst.count())]

    def save_order():
        _save_order(folder, names())

    def show_preview(fname):
        pm = QPixmap(os.path.join(folder, fname))
        if pm.isNull():
            preview.setOriginalPixmap(None)
            preview.setText("Nao foi possivel abrir:\n%s" % fname)
        else:
            preview.setOriginalPixmap(pm)

    def update_totals():
        total = 0
        for f in names():
            try:
                total += os.path.getsize(os.path.join(folder, f))
            except OSError:
                pass
        totals_label.setText("%d snapshot(s), %s no total" % (lst.count(), fmt_size(total)))

    lst.model().rowsMoved.connect(lambda *a: save_order())
    lst.currentItemChanged.connect(lambda cur, prev: show_preview(cur.text()) if cur else None)
    update_totals()
    lst.setCurrentRow(0)

    row = QHBoxLayout()
    open_btn = QPushButton("Abrir no Visualizador do Sistema")
    folder_btn = QPushButton("Abrir Pasta")
    compare_btn = QPushButton("Comparar...")
    compare_btn.setToolTip("Selecione 2 ou mais snapshots (Ctrl+clique / Shift+clique).")
    rename_btn = QPushButton("Renomear...")
    delete_btn = QPushButton("Apagar...")
    delete_btn.setToolTip("Apaga TODOS os snapshots selecionados (tecla Delete).")
    close_btn = QPushButton("Fechar")
    for b in (open_btn, folder_btn, compare_btn, rename_btn):
        row.addWidget(b)
    row.addStretch()
    row.addWidget(delete_btn)
    row.addWidget(close_btn)
    outer.addLayout(row)

    def update_buttons():
        n = len(lst.selectedItems())
        compare_btn.setEnabled(n >= 2)
        compare_btn.setText("Comparar (%d)..." % n if n >= 2 else "Comparar...")
        rename_btn.setEnabled(n == 1)
        delete_btn.setEnabled(n >= 1)
        delete_btn.setText("Apagar (%d)..." % n if n > 1 else "Apagar...")

    lst.itemSelectionChanged.connect(update_buttons)
    update_buttons()

    def do_open_system():
        items = lst.selectedItems()
        if items:
            path = os.path.join(folder, items[0].text())
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
                QMessageBox.warning(dialog, title, "Nao foi possivel abrir:\n%s" % path)

    def do_open_folder():
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(folder)):
            QMessageBox.warning(dialog, title, "Nao foi possivel abrir a pasta:\n%s" % folder)

    def do_delete():
        items = lst.selectedItems()
        if not items:
            return
        sel = [it.text() for it in sorted(items, key=lst.row)]
        shown = "\n".join(sel[:15]) + ("\n... (+%d)" % (len(sel) - 15) if len(sel) > 15 else "")
        if QMessageBox.question(dialog, title,
                "Apagar %d snapshot(s)? Essa acao nao pode ser desfeita.\n\n%s"
                % (len(sel), shown),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        errors = []
        first_row = min(lst.row(it) for it in items)
        for it in list(items):
            try:
                os.remove(os.path.join(folder, it.text()))
            except FileNotFoundError:
                pass
            except OSError as e:
                errors.append("%s: %s" % (it.text(), e))
                continue
            lst.takeItem(lst.row(it))
        if errors:
            QMessageBox.warning(dialog, title,
                "Alguns arquivos nao puderam ser apagados:\n" + "\n".join(errors))
        update_totals()
        save_order()
        if lst.count() == 0:
            preview.setOriginalPixmap(None)
            preview.setText("Nenhum snapshot restante.")
        else:
            lst.setCurrentRow(min(first_row, lst.count() - 1))
        update_buttons()

    def do_compare():
        items = lst.selectedItems()
        if len(items) >= 2:
            compare_snapshots(window, folder,
                              [it.text() for it in sorted(items, key=lst.row)])

    def do_rename():
        item = lst.currentItem()
        if item is None:
            return
        new = rename_snapshot(dialog, folder, item.text())
        if new:
            item.setText(new)
            show_preview(new)
            save_order()

    lst.itemDoubleClicked.connect(lambda it: do_rename())
    rename_btn.clicked.connect(do_rename)
    open_btn.clicked.connect(do_open_system)
    folder_btn.clicked.connect(do_open_folder)
    compare_btn.clicked.connect(do_compare)
    delete_btn.clicked.connect(do_delete)
    close_btn.clicked.connect(dialog.close)
    QShortcut(QKeySequence(Qt.Key_Delete), lst).activated.connect(do_delete)

    def context_menu(pos):
        item = lst.itemAt(pos)
        if item is not None and not item.isSelected():
            lst.clearSelection()
            item.setSelected(True)
            lst.setCurrentItem(item)
        n = len(lst.selectedItems())
        if n == 0:
            return
        menu = QMenu(dialog)
        act_cmp = menu.addAction("Comparar (%d)..." % n)
        act_cmp.setEnabled(n >= 2)
        act_ren = menu.addAction("Renomear...")
        act_ren.setEnabled(n == 1)
        act_open = menu.addAction("Abrir no Visualizador do Sistema")
        menu.addSeparator()
        act_del = menu.addAction("Apagar (%d)..." % n if n > 1 else "Apagar...")
        chosen = menu.exec_(lst.viewport().mapToGlobal(pos))
        {act_cmp: do_compare, act_ren: do_rename, act_open: do_open_system,
         act_del: do_delete}.get(chosen, lambda: None)()

    lst.customContextMenuRequested.connect(context_menu)
    dialog.exec_()


def rename_snapshot(parent, folder, fname):
    """Ask a new name and rename the PNG; returns the new name or None.
    Never overwrites an existing snapshot."""
    title = 'Renomear Snapshot'
    text, ok = QInputDialog.getText(parent, title,
        "Novo nome para:\n%s\n\n(.png e adicionado automaticamente)" % fname,
        QLineEdit.Normal, os.path.splitext(fname)[0])
    if not ok:
        return None
    new = sanitize_name(text)
    if new is None:
        QMessageBox.warning(parent, title, "Nome invalido.")
        return None
    if new == fname:
        return None
    if os.path.exists(os.path.join(folder, new)):
        QMessageBox.warning(parent, title, "Ja existe um snapshot com esse nome:\n%s" % new)
        return None
    try:
        os.rename(os.path.join(folder, fname), os.path.join(folder, new))
    except OSError as e:
        QMessageBox.warning(parent, title, "Nao foi possivel renomear:\n%s" % e)
        return None
    return new


def compare_snapshots(window, folder, fnames):
    """Compare 2+ snapshots (A, B, C... in list order). Alternar: one
    image at a time (Space/Right = next, Left = previous, 1-9 = jump);
    Grade (G): all side by side."""
    names = list(fnames)
    n = len(names)
    letters = [chr(ord('A') + i) if i < 26 else str(i + 1) for i in range(n)]
    pixmaps = [QPixmap(os.path.join(folder, f)) for f in names]

    dialog = QDialog(window)
    dialog.setWindowTitle("Comparar Snapshots (%d)" % n)
    dialog.resize(1000, 680)
    vbox = QVBoxLayout(dialog)
    stack = QStackedWidget()
    vbox.addWidget(stack, 1)

    flip_page = QWidget()
    flip_box = QVBoxLayout(flip_page)
    flip_box.setContentsMargins(0, 0, 0, 0)
    flip_title = QLabel()
    flip_title.setAlignment(Qt.AlignCenter)
    flip_box.addWidget(flip_title)
    flip_img = ScaledPixmapLabel()
    flip_box.addWidget(flip_img, 1)
    stack.addWidget(flip_page)

    grid_page = QWidget()
    grid = QGridLayout(grid_page)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setSpacing(4)
    n_cols = max(1, int(math.ceil(math.sqrt(n))))
    for i, (fname, pm) in enumerate(zip(names, pixmaps)):
        cell = QWidget()
        cbox = QVBoxLayout(cell)
        cbox.setContentsMargins(0, 0, 0, 0)
        cap = QLabel("%s: %s" % (letters[i], fname))
        cap.setAlignment(Qt.AlignCenter)
        cbox.addWidget(cap)
        img = ScaledPixmapLabel()
        if pm.isNull():
            img.setText("Nao foi possivel abrir")
        else:
            img.setOriginalPixmap(pm)
        cbox.addWidget(img, 1)
        grid.addWidget(cell, i // n_cols, i % n_cols)
    stack.addWidget(grid_page)

    state = {'idx': 0}

    def show_current():
        i = state['idx']
        flip_title.setText("%s: %s   (%d de %d)" % (letters[i], names[i], i + 1, n))
        if pixmaps[i].isNull():
            flip_img.setOriginalPixmap(None)
            flip_img.setText("Nao foi possivel abrir:\n%s" % names[i])
        else:
            flip_img.setOriginalPixmap(pixmaps[i])

    row = QHBoxLayout()
    prev_btn = QPushButton("< Anterior")
    next_btn = QPushButton("Proximo >  (espaco)")
    grid_btn = QPushButton("Grade (G)")
    grid_btn.setCheckable(True)
    close_btn = QPushButton("Fechar")

    def go(i):
        state['idx'] = i % n
        if grid_btn.isChecked():
            grid_btn.setChecked(False)
        show_current()

    def set_grid(on):
        stack.setCurrentIndex(1 if on else 0)
        prev_btn.setEnabled(not on)
        next_btn.setEnabled(not on)

    prev_btn.clicked.connect(lambda: go(state['idx'] - 1))
    next_btn.clicked.connect(lambda: go(state['idx'] + 1))
    grid_btn.toggled.connect(set_grid)
    close_btn.clicked.connect(dialog.close)
    for b in (prev_btn, next_btn, grid_btn):
        row.addWidget(b)
    row.addStretch()
    row.addWidget(close_btn)
    vbox.addLayout(row)

    QShortcut(QKeySequence(Qt.Key_Space), dialog).activated.connect(lambda: go(state['idx'] + 1))
    QShortcut(QKeySequence(Qt.Key_Right), dialog).activated.connect(lambda: go(state['idx'] + 1))
    QShortcut(QKeySequence(Qt.Key_Left), dialog).activated.connect(lambda: go(state['idx'] - 1))
    QShortcut(QKeySequence(Qt.Key_G), dialog).activated.connect(grid_btn.toggle)
    for k in range(min(n, 9)):
        QShortcut(QKeySequence(Qt.Key_1 + k), dialog).activated.connect(lambda i=k: go(i))

    show_current()
    dialog.exec_()
