import os
import json
import math

from PyQt5.QtWidgets import (QMainWindow, QAction, QActionGroup,
                             QVBoxLayout, QLabel, QGridLayout,
                             QFileDialog, QFrame, QMessageBox, QColorDialog,
                             QInputDialog, QDialog, QTextEdit, QPushButton)
from PyQt5.QtGui import QIcon, QColor
from PyQt5.QtCore import Qt, QUrl, QUrlQuery
from qgis.gui import QgsMapCanvas, QgsMapToolZoom, QgsMapToolPan
from qgis.core import (QgsProject, QgsVectorLayer, QgsDistanceArea,
                       QgsMarkerSymbol, QgsSingleSymbolRenderer)

from map_tool import ConnectTool, infoTool
import icons  # noqa: F401 -- registers the ":/icons/..." Qt resources

# ---------------------------------------------------------------------------
# OBN Design -- Template (Nodes + Obstacles)
#
# Trimmed-down starting point for a new project: keeps only the map canvas,
# its navigation tools (Pan/Zoom/Info/Connect) and two point layers:
#   - nodes      -- e.g. receivers, stations, sample points
#   - obstacles  -- e.g. platforms, anchors, exclusion points
# Both can be loaded from a shapefile (or any OGR format) or from a plain
# whitespace-delimited .txt file with a header row (see nodes.txt /
# obstacles.txt for the expected format).
#
# Layers are data-driven: every entry in LAYER_DEFS gets its own
# Layers/View/Preferences menu entries, styling and persisted settings.
# To add a new point layer, add one entry there -- nothing else.
# ---------------------------------------------------------------------------

APP_VERSION = "1.0"
APP_PROJECT = "Template"

APP_DIR = os.path.dirname(os.path.realpath(__file__))

# Small JSON file, next to prmMenu.py, holding persisted app settings
# (input/output folders, layer colors/sizes, View checkboxes). Safe to
# delete -- the app falls back to the defaults below.
PARAMS_FILENAME = "template_params.json"

# CRS assumed for the X/Y columns of .txt files.
TXT_CRS = "epsg:31983"

# One entry per point layer, in drawing order (first one is drawn on top).
#   title  -- name shown in menus/messages
#   icon   -- Qt resource used in the Layers menu
#   shape  -- QgsSimpleMarkerSymbolLayer shape name
#   color/size/opacity -- default styling (overridable in Preferences)
LAYER_DEFS = {
    'nodes': dict(title='Nodes', icon=':/icons/nodes.png', shape='circle',
                  color='#0000ff', size=3, opacity=1.0),
    'obstacles': dict(title='Obstacles', icon=':/icons/polygon.png',
                      shape='triangle', color='#ff0000', size=4, opacity=1.0),
}

HELP_HTML = """
<h2>OBN Design Template -- Manual rapido</h2>
<p>Este e um template minimo, derivado do app OBN Design, com apenas o mapa
e duas camadas de pontos: <b>Nodes</b> e <b>Obstacles (obstrucoes)</b>.</p>
<p><b>Layers > Shapefiles</b> ou <b>Layers > txt files</b> -- carrega cada
camada a partir de um shapefile (qualquer formato que o OGR leia) ou de um
arquivo .txt delimitado por espacos/tabs, com uma linha de cabecalho.
Formato esperado do .txt:</p>
<ul>
<li><b>nodes.txt</b>: colunas <code>x y s l</code> (X, Y, station, line).</li>
<li><b>obstacles.txt</b>: colunas <code>x y name</code> (X, Y, e um nome/
identificador opcional).</li>
</ul>
<p><b>View</b> -- mostra/esconde cada camada carregada e a barra de status.</p>
<p><b>Preferences</b> -- pasta de entrada/saida (usada pelos dialogos "Open
file"), cor de fundo do mapa, e cor/tamanho de cada camada.</p>
<p>Barra de ferramentas: <b>Pan</b>, <b>Zoom In</b>, <b>Full Zoom</b>,
<b>Zoom Out</b>, <b>Info</b> (clique num ponto para ver seus atributos) e
<b>Connect</b> (clique em dois pontos para medir distancia/azimute).</p>
"""


class MainWindow(QMainWindow):
    def __init__(self):
        QMainWindow.__init__(self)
        self.setWindowTitle("OBN Design Template v%s" % APP_VERSION)
        self.setGeometry(500, 500, 1400, 800)
        self.project = QgsProject.instance()

        # input_dir: default folder shown by the "Open file" dialogs.
        # output_dir: kept for future use (nothing here writes to it yet).
        self.input_dir = APP_DIR
        self.output_dir = APP_DIR
        self.canvasColor = QColor(200, 200, 200)
        self.viewStatusbar = True

        # per-layer state, keyed like LAYER_DEFS
        self.layers = {}       # key -> loaded QgsVectorLayer
        self.styles = {key: dict(color=QColor(d['color']), size=d['size'],
                                 opacity=d['opacity'])
                       for key, d in LAYER_DEFS.items()}
        self.viewActions = {}  # key -> checkable "View <layer>" QAction

        self._loadParams()
        self.initUI()

    # ------------------------------------------------------------------
    # UI setup
    # ------------------------------------------------------------------
    def initUI(self):
        self.statusbar = self.statusBar()
        self.statusbar.showMessage('Ready')

        # Canvas
        frame = QFrame(self)
        self.setCentralWidget(frame)
        self.grid_layout = QGridLayout(frame)
        self.map_canvas = QgsMapCanvas()
        self.grid_layout.addWidget(self.map_canvas)
        self.map_canvas.setCanvasColor(self.canvasColor)
        # cache each layer's rendered image across zoom/pan and render
        # layers in parallel -- helps once a layer has many points.
        self.map_canvas.setCachingEnabled(True)
        self.map_canvas.setParallelRenderingEnabled(True)

        # coordinates / scale in the status bar
        self.lblXY = QLabel()
        self.lblXY.setFrameStyle(QFrame.Box)
        self.lblXY.setMinimumWidth(170)
        self.lblXY.setAlignment(Qt.AlignCenter)
        self.statusbar.setSizeGripEnabled(False)
        self.statusbar.addPermanentWidget(self.lblXY, 0)
        self.map_canvas.xyCoordinates.connect(self.showXY)

        self.lblScale = QLabel()
        self.lblScale.setFrameStyle(QFrame.StyledPanel)
        self.lblScale.setMinimumWidth(140)
        self.statusbar.addPermanentWidget(self.lblScale, 0)
        self.map_canvas.scaleChanged.connect(self.showScale)

        menubar = self.menuBar()

        # File
        fileMenu = menubar.addMenu('&File')
        exitAct = QAction(QIcon(":/icons/quit.png"), '&Exit', self)
        exitAct.setShortcut('Ctrl+Q')
        exitAct.setStatusTip('Exit application')
        exitAct.triggered.connect(self.close)
        fileMenu.addAction(exitAct)

        # Layers
        layerMenu = menubar.addMenu('Layers')
        ogrMenu = layerMenu.addMenu('Shapefiles')
        txtMenu = layerMenu.addMenu('txt files')
        for key, d in LAYER_DEFS.items():
            for menu, fmt, tip in ((ogrMenu, 'ogr', 'shapefile/OGR'),
                                   (txtMenu, 'txt', '.txt')):
                act = QAction(QIcon(d['icon']), d['title'], self)
                act.setStatusTip('Read %s file (%s)' % (d['title'], tip))
                act.triggered.connect(
                    lambda _=False, k=key, f=fmt: self.loadLayer(k, f))
                menu.addAction(act)

        # View
        viewMenu = menubar.addMenu('View')
        self.viewStatAct = QAction('View statusbar', self, checkable=True)
        self.viewStatAct.setChecked(self.viewStatusbar)
        self.viewStatAct.triggered.connect(self.toggleStatusbar)
        viewMenu.addAction(self.viewStatAct)
        self.statusbar.setVisible(self.viewStatusbar)

        for key, d in LAYER_DEFS.items():
            act = QAction('View %s layer' % d['title'].lower(), self,
                          checkable=True)
            act.triggered.connect(
                lambda checked, k=key: self.toggleLayer(k, checked))
            viewMenu.addAction(act)
            self.viewActions[key] = act

        # Preferences
        prefMenu = menubar.addMenu('Preferences')
        self._addMenuAction(prefMenu, 'Input folder...', self.setInputDir)
        self._addMenuAction(prefMenu, 'Output folder...', self.setOutputDir)
        prefMenu.addSeparator()
        self._addMenuAction(prefMenu, 'Canvas background color...',
                            self.colorDialog)
        prefMenu.addSeparator()
        for key, d in LAYER_DEFS.items():
            self._addMenuAction(prefMenu, '%s color...' % d['title'],
                                lambda _=False, k=key: self.setLayerColor(k))
            self._addMenuAction(prefMenu, '%s size...' % d['title'],
                                lambda _=False, k=key: self.setLayerSize(k))

        # Help
        helpMenu = menubar.addMenu('&Help')
        self._addMenuAction(helpMenu, 'Manual', self.showHelp)
        self._addMenuAction(helpMenu, 'About', self.showAbout)

        # Toolbar. Modal map tools (Pan, Zoom In, Info, Connect) are
        # checkable and mutually exclusive; Full Zoom / Zoom Out are
        # one-shot commands and don't change the active tool.
        self.toolbar = self.addToolBar("Map Tools")
        self.toolGroup = QActionGroup(self)
        self.toolGroup.setExclusive(True)

        self.tool_pan_tool = QgsMapToolPan(self.map_canvas)
        self.tool_zoomin = QgsMapToolZoom(self.map_canvas, False)
        self.tool_info = infoTool(self.map_canvas)
        self.tool_connect = ConnectTool(self.map_canvas)
        self.tool_connect.line_complete.connect(self.connect_complete)

        self.actionPan = self._addToolAction(
            "pan.png", 'Pan', "Ctrl+1", 'Pan mode', tool=self.tool_pan_tool)
        self.actionZoomin = self._addToolAction(
            "zoomin.png", 'Zoom In', "Ctrl+2", 'Zoom in mode',
            tool=self.tool_zoomin)
        self.actionFullZoom = self._addToolAction(
            "fullzoom.png", 'Full Zoom', "Ctrl+3", 'Zoom to full extent',
            slot=self.zoomExtent)
        self.actionZoomout = self._addToolAction(
            "zoomout.png", 'Zoom Out', "Ctrl+4", 'Zoom out',
            slot=self.zoomOut)
        self.actionInfo = self._addToolAction(
            "info.png", 'Info', "Ctrl+5",
            'Info mode -- click a point to see its attributes',
            tool=self.tool_info)
        self.connect_action = self._addToolAction(
            "distance.png", 'Connect', "Ctrl+6",
            'Click two points to measure distance/azimuth',
            tool=self.tool_connect)

        # start in Pan mode
        self.actionPan.trigger()

    def _addMenuAction(self, menu, text, slot):
        act = QAction(text, self)
        act.triggered.connect(slot)
        menu.addAction(act)
        return act

    def _addToolAction(self, icon, text, shortcut, tip, tool=None, slot=None):
        act = QAction(QIcon(":/icons/" + icon), text, self)
        act.setShortcut(shortcut)
        act.setStatusTip(tip)
        if tool is not None:
            act.setCheckable(True)
            self.toolGroup.addAction(act)
            act.triggered.connect(lambda: self.map_canvas.setMapTool(tool))
        else:
            act.triggered.connect(slot)
        self.toolbar.addAction(act)
        return act

    # ------------------------------------------------------------------
    # Layer management
    # ------------------------------------------------------------------
    def loadLayer(self, key, fmt):
        """Ask for a file and load it as layer `key` (fmt: 'ogr' or 'txt')."""
        title = LAYER_DEFS[key]['title']
        path, _ = QFileDialog.getOpenFileName(
            self, 'Open %s file' % title, self.input_dir,
            options=QFileDialog.DontUseNativeDialog)
        if not path:
            return

        if fmt == 'txt':
            # header row with (at least) x, y columns; any other column
            # (s/l for nodes, name for obstacles, ...) is auto-detected and
            # kept as an attribute, readable with the Info tool.
            url = QUrl.fromLocalFile(path)
            query = QUrlQuery()
            for k, v in (('type', 'regexp'), ('delimiter', r'\s+'),
                         ('crs', TXT_CRS), ('spatialIndex', 'yes'),
                         ('xField', 'x'), ('yField', 'y')):
                query.addQueryItem(k, v)
            url.setQuery(query)
            layer = QgsVectorLayer(url.toString(), key, 'delimitedtext')
        else:
            layer = QgsVectorLayer(path, key, 'ogr')

        if not layer.isValid():
            QMessageBox.warning(self, "Layers", "%s file NOT loaded:\n%s"
                                % (title, path))
            return

        old = self.layers.pop(key, None)
        if old is not None:
            self.project.removeMapLayer(old.id())
        self.project.addMapLayer(layer, False)
        self.layers[key] = layer
        self._applyStyle(key)

        self.viewActions[key].setChecked(True)
        self.refreshCanvas(zoom=True)
        self.statusbar.showMessage('%s loaded: %s (%d features)'
                                   % (title, os.path.basename(path),
                                      layer.featureCount()), 5000)

    def _applyStyle(self, key):
        layer = self.layers.get(key)
        if layer is None:
            return
        st = self.styles[key]
        symbol = QgsMarkerSymbol.createSimple({
            'color': st['color'].name(), 'size': str(st['size']),
            'name': LAYER_DEFS[key]['shape']})
        layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        layer.setOpacity(st['opacity'])
        layer.triggerRepaint()

    def refreshCanvas(self, zoom=False):
        """Show the loaded layers whose View checkbox is checked."""
        visible = [self.layers[k] for k in LAYER_DEFS
                   if k in self.layers and self.viewActions[k].isChecked()]
        self.map_canvas.setLayers(visible)
        if zoom:
            self.map_canvas.zoomToFullExtent()
        self.map_canvas.refresh()

    def toggleLayer(self, key, checked):
        if checked and key not in self.layers:
            QMessageBox.information(self, "Layers", "%s layer NOT loaded"
                                    % LAYER_DEFS[key]['title'])
            self.viewActions[key].setChecked(False)
            return
        self.refreshCanvas()

    # ------------------------------------------------------------------
    # Map tools
    # ------------------------------------------------------------------
    def zoomExtent(self):
        self.map_canvas.zoomToFullExtent()

    def zoomOut(self):
        self.map_canvas.zoomOut()

    def connect_complete(self, pt1, pt2):
        distance = QgsDistanceArea().measureLine([pt1, pt2]) / 1000
        angle = math.degrees(math.atan2(pt2.x() - pt1.x(), pt2.y() - pt1.y()))
        angle %= 360
        QMessageBox.information(self, "Distance and Azimuth",
            "Distance = %.3f km\nAzimuth = %.1f degrees" % (distance, angle))

    def showXY(self, p):
        """ SLOT. Show coordinates, rounded to 1 decimal place """
        self.lblXY.setText("%.1f | %.1f" % (p.x(), p.y()))

    def showScale(self, scale):
        """ SLOT. Show scale """
        self.lblScale.setText("Scale 1:%d" % round(scale))

    def toggleStatusbar(self, state):
        self.viewStatusbar = bool(state)
        self.statusbar.setVisible(self.viewStatusbar)
        self._saveParams()

    # ------------------------------------------------------------------
    # Preferences
    # ------------------------------------------------------------------
    def setInputDir(self):
        d = QFileDialog.getExistingDirectory(self, "Input folder", self.input_dir)
        if d:
            self.input_dir = d
            self._saveParams()

    def setOutputDir(self):
        d = QFileDialog.getExistingDirectory(self, "Output folder", self.output_dir)
        if d:
            self.output_dir = d
            self._saveParams()

    def colorDialog(self):
        col = QColorDialog.getColor(self.canvasColor, self)
        if col.isValid():
            self.canvasColor = col
            self.map_canvas.setCanvasColor(col)
            self._saveParams()

    def setLayerColor(self, key):
        col = QColorDialog.getColor(self.styles[key]['color'], self)
        if col.isValid():
            self.styles[key]['color'] = col
            self._applyStyle(key)
            self._saveParams()

    def setLayerSize(self, key):
        title = LAYER_DEFS[key]['title']
        val, ok = QInputDialog.getDouble(self, "%s size" % title,
                                         "Marker size:",
                                         self.styles[key]['size'], 0.5, 20.0, 1)
        if ok:
            self.styles[key]['size'] = val
            self._applyStyle(key)
            self._saveParams()

    # ------------------------------------------------------------------
    # Help
    # ------------------------------------------------------------------
    def showHelp(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Manual")
        dlg.resize(650, 500)
        layout = QVBoxLayout(dlg)
        text = QTextEdit(dlg)
        text.setReadOnly(True)
        text.setHtml(HELP_HTML)
        layout.addWidget(text)
        close_btn = QPushButton("Close", dlg)
        close_btn.clicked.connect(dlg.close)
        layout.addWidget(close_btn)
        dlg.exec_()

    def showAbout(self):
        QMessageBox.about(self, "About",
            "OBN Design Template v%s\n\n"
            "Minimal starting point (map canvas + Nodes/Obstacles layers), "
            "derived from the OBN Design app." % APP_VERSION)

    # ------------------------------------------------------------------
    # Persisted settings (small JSON file next to prmMenu.py).
    # Keys: input_dir, output_dir, canvas_color, view_statusbar and, per
    # layer, <key>_color / <key>_size / <key>_opacity / view_<key>_layer
    # (the latter is informational only: nothing is auto-loaded at start).
    # ------------------------------------------------------------------
    def _paramsFilePath(self):
        return os.path.join(APP_DIR, PARAMS_FILENAME)

    def _loadParams(self):
        try:
            with open(self._paramsFilePath(), 'r') as f:
                params = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(params, dict):
            return

        def _dir(key, default):
            val = params.get(key)
            return val if isinstance(val, str) and os.path.isdir(val) else default

        def _color(key, default):
            c = QColor(params.get(key) or '')
            return c if c.isValid() else default

        def _number(key, default):
            val = params.get(key)
            return val if isinstance(val, (int, float)) else default

        self.input_dir = _dir('input_dir', self.input_dir)
        self.output_dir = _dir('output_dir', self.output_dir)
        self.canvasColor = _color('canvas_color', self.canvasColor)
        self.viewStatusbar = bool(params.get('view_statusbar', self.viewStatusbar))
        for key, st in self.styles.items():
            st['color'] = _color(key + '_color', st['color'])
            st['size'] = _number(key + '_size', st['size'])
            st['opacity'] = _number(key + '_opacity', st['opacity'])

    def _saveParams(self):
        params = {
            'input_dir': self.input_dir,
            'output_dir': self.output_dir,
            'canvas_color': self.canvasColor.name(),
            'view_statusbar': self.viewStatusbar,
        }
        for key, st in self.styles.items():
            params[key + '_color'] = st['color'].name()
            params[key + '_size'] = st['size']
            params[key + '_opacity'] = st['opacity']
            params['view_%s_layer' % key] = self.viewActions[key].isChecked()
        try:
            with open(self._paramsFilePath(), 'w') as f:
                json.dump(params, f, indent=2)
        except OSError as e:
            self.statusbar.showMessage('Could not save settings: %s' % e, 5000)

    def closeEvent(self, event):
        self._saveParams()
        event.accept()
