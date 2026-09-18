import os, json
from PyQt5.QtWidgets import (QMainWindow, QAction, QMenu, QVBoxLayout,
                             qApp, QLabel, QGridLayout, QFileDialog, QFrame,
                             QMessageBox, QColorDialog, QInputDialog, QDialog,
                             QTextEdit, QPushButton)
from PyQt5.QtGui import QIcon, QColor
from PyQt5.QtCore import Qt
from qgis.gui import (QgsMapCanvas, QgsMapToolZoom, QgsMapToolPan)
from qgis.core import (QgsProject, QgsVectorLayer, QgsDistanceArea,
                       QgsMarkerSymbol, QgsSingleSymbolRenderer)
from map_tool import ConnectTool
from map_tool import infoTool
import math
import icons

# ---------------------------------------------------------------------------
# OBN Design -- Template (Nodes + Obstacles)
#
# Trimmed-down starting point for a new project: keeps only the map canvas,
# its navigation tools (Pan/Zoom/Info/Connect) and the two layers that most
# projects built on this base will need from day one:
#   - nodes      (point layer)  -- e.g. receivers, stations, sample points
#   - obstacles  (point layer)  -- e.g. platforms, anchors, exclusion points
# Both can be loaded from a shapefile (or any OGR format) or from a plain
# whitespace-delimited .txt file with a header row (see nodes.txt /
# obstacles.txt for the expected format).
#
# Everything specific to the original OBN Design app (Design/Generate,
# Computations, Survey Report, fold/azimuth maps, sail/shots, CMP cache,
# Edit select/delete/move, ...) was intentionally left out -- add back only
# what the new project actually needs, following the same patterns used
# here (one *Input() method per layer/format, self.replaceLayerInLay(),
# self.showVisibleMapLayers() to (re)apply renderers and redraw).
# ---------------------------------------------------------------------------

APP_VERSION = "1.0"
APP_PROJECT = "Template"

# Small JSON file, next to mapMenu.py, holding persisted app settings
# (input/output folders, layer colors/sizes, View checkboxes) so they
# survive across restarts. Safe to delete -- the app falls back to the
# hardcoded defaults below.
PARAMS_FILENAME = "template_params.json"

HELP_HTML = """
<h2>OBN Design Template -- Manual rapido</h2>
<p>Este e um template minimo, derivado do app OBN Design, com apenas o mapa
e duas camadas de pontos: <b>Nodes</b> e <b>Obstacles (obstrucoes)</b>.</p>
<p><b>Layers > Shapefiles</b> ou <b>Layers > txt files</b> -- carrega cada
camada a partir de um shapefile (qualquer formato que o OGR leia) ou de um
arquivo .txt delimitado por espacos, com uma linha de cabecalho. Formato
esperado do .txt:</p>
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
        self.project = QgsProject()
        global curr_dir
        curr_dir = os.path.dirname(os.path.realpath(__file__))

        # input_dir: default folder shown by the "Open file" dialogs.
        # output_dir: kept for symmetry with the full app / future use by
        # whatever this template grows into (nothing here writes to it yet).
        self.input_dir = curr_dir
        self.output_dir = curr_dir

        # default layer styling (color/size/opacity), persisted like the
        # full app's Layer Preferences -- see _loadParams/_saveParams.
        self.nodesColor = QColor(0, 0, 255)
        self.nodesSize = 3
        self.nodesOpacity = 1.0
        self.obstaclesColor = QColor(255, 0, 0)
        self.obstaclesSize = 4
        self.obstaclesOpacity = 1.0
        self.canvasColor = QColor(200, 200, 200)

        # View menu checkboxes -- also persisted, so the app reopens with
        # the same layers checked as when it was closed.
        self.viewStatusbar = True
        self.viewNodesLayer = False
        self.viewObstaclesLayer = False

        self._loadParams()

        self.initUI()

        global lay
        lay = []

        self.showVisibleMapLayers(silent=True)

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
        # performance: cache each layer's rendered image and reuse it across
        # zoom/pan when the data hasn't changed, and render layers in
        # parallel -- helps once a layer has many points.
        self.map_canvas.setCachingEnabled(True)
        self.map_canvas.setParallelRenderingEnabled(True)

        # coordinates bar
        self.lblXY = QLabel()
        self.lblXY.setFrameStyle(QFrame.Box)
        self.lblXY.setMinimumWidth(170)
        self.lblXY.setAlignment(Qt.AlignCenter)
        self.statusbar.setSizeGripEnabled(False)
        self.statusbar.addPermanentWidget(self.lblXY, 0)
        self.map_canvas.xyCoordinates.connect(self.showXY)

        # Scale bar
        self.lblScale = QLabel()
        self.lblScale.setFrameStyle(QFrame.StyledPanel)
        self.lblScale.setMinimumWidth(140)
        self.statusbar.addPermanentWidget(self.lblScale, 0)
        self.map_canvas.scaleChanged.connect(self.showScale)

        # Menu bar
        menubar = self.menuBar()

        # File
        fileMenu = menubar.addMenu('&File')
        exitAct = QAction(QIcon(":/icons/quit.png"), '&Exit', self)
        exitAct.setShortcut('Ctrl+Q')
        exitAct.setStatusTip('Exit application')
        exitAct.triggered.connect(qApp.quit)
        fileMenu.addAction(exitAct)

        # Layers
        layerMenu = menubar.addMenu('Layers')

        typeMenu = QMenu('Shapefiles', self)
        readActNodes = QAction(QIcon(":/icons/nodes.png"), 'Nodes', self)
        readActNodes.setStatusTip('Read Nodes file (shapefile/OGR)')
        readActObs = QAction(QIcon(":/icons/polygon.png"), 'Obstacles', self)
        readActObs.setStatusTip('Read Obstacles file (shapefile/OGR)')
        typeMenu.addAction(readActNodes)
        typeMenu.addAction(readActObs)
        layerMenu.addMenu(typeMenu)
        readActNodes.triggered.connect(self.ogrNodesInput)
        readActObs.triggered.connect(self.ogrObstaclesInput)

        typeMenu1 = QMenu('txt files', self)
        readActNodesTxt = QAction(QIcon(":/icons/nodes.png"), 'Nodes', self)
        readActNodesTxt.setStatusTip('Read Nodes file (.txt)')
        readActObsTxt = QAction(QIcon(":/icons/polygon.png"), 'Obstacles', self)
        readActObsTxt.setStatusTip('Read Obstacles file (.txt)')
        typeMenu1.addAction(readActNodesTxt)
        typeMenu1.addAction(readActObsTxt)
        layerMenu.addMenu(typeMenu1)
        readActNodesTxt.triggered.connect(self.txtNodesInput)
        readActObsTxt.triggered.connect(self.txtObstaclesInput)

        # View
        viewMenu = menubar.addMenu('View')

        self.viewStatAct = QAction('View statusbar', self, checkable=True)
        self.viewStatAct.setChecked(self.viewStatusbar)
        self.viewStatAct.triggered.connect(self.toggleStatusbar)
        viewMenu.addAction(self.viewStatAct)
        if self.viewStatusbar:
            self.statusbar.show()
        else:
            self.statusbar.hide()

        self.actShowNodesLayer = QAction('View nodes layer', self, checkable=True)
        self.actShowNodesLayer.setChecked(self.viewNodesLayer)
        self.actShowNodesLayer.triggered.connect(self.showLayer)
        viewMenu.addAction(self.actShowNodesLayer)

        self.actShowObstaclesLayer = QAction('View obstacles layer', self, checkable=True)
        self.actShowObstaclesLayer.setChecked(self.viewObstaclesLayer)
        self.actShowObstaclesLayer.triggered.connect(self.showLayer)
        viewMenu.addAction(self.actShowObstaclesLayer)

        # Preferences
        prefMenu = menubar.addMenu('Preferences')

        setInputAct = QAction('Input folder...', self)
        setInputAct.triggered.connect(self.setInputDir)
        prefMenu.addAction(setInputAct)

        setOutputAct = QAction('Output folder...', self)
        setOutputAct.triggered.connect(self.setOutputDir)
        prefMenu.addAction(setOutputAct)

        prefMenu.addSeparator()

        bgColorAct = QAction('Canvas background color...', self)
        bgColorAct.triggered.connect(self.colorDialog)
        prefMenu.addAction(bgColorAct)

        prefMenu.addSeparator()

        nodesColorAct = QAction('Nodes color...', self)
        nodesColorAct.triggered.connect(self.setNodesColor)
        prefMenu.addAction(nodesColorAct)

        nodesSizeAct = QAction('Nodes size...', self)
        nodesSizeAct.triggered.connect(self.setNodesSize)
        prefMenu.addAction(nodesSizeAct)

        obsColorAct = QAction('Obstacles color...', self)
        obsColorAct.triggered.connect(self.setObstaclesColor)
        prefMenu.addAction(obsColorAct)

        obsSizeAct = QAction('Obstacles size...', self)
        obsSizeAct.triggered.connect(self.setObstaclesSize)
        prefMenu.addAction(obsSizeAct)

        # Help
        helpMenu = menubar.addMenu('&Help')
        helpAct = QAction('Manual', self)
        helpAct.triggered.connect(self.showHelp)
        helpMenu.addAction(helpAct)
        aboutAct = QAction('About', self)
        aboutAct.triggered.connect(self.showAbout)
        helpMenu.addAction(aboutAct)

        # Toolbar
        self.toolbar = self.addToolBar("Map Tools")

        self.actionPan = QAction(QIcon(":/icons/pan.png"), 'Pan', self)
        self.actionPan.setShortcut("Ctrl+1")
        self.actionPan.setCheckable(True)
        self.actionPan.setStatusTip('Pan mode')
        self.toolbar.addAction(self.actionPan)
        self.actionPan.triggered.connect(self.tool_pan)
        self.tool_pan_tool = QgsMapToolPan(self.map_canvas)

        self.actionZoomin = QAction(QIcon(":/icons/zoomin.png"), 'Zoom In', self)
        self.actionZoomin.setShortcut("Ctrl+2")
        self.actionZoomin.setCheckable(True)
        self.actionZoomin.setStatusTip('Zoom in mode')
        self.toolbar.addAction(self.actionZoomin)
        self.actionZoomin.triggered.connect(self.zoom_in)
        self.tool_zoomin = QgsMapToolZoom(self.map_canvas, False)

        self.actionFullZoom = QAction(QIcon(":/icons/fullzoom.png"), 'Full Zoom', self)
        self.actionFullZoom.setShortcut("Ctrl+3")
        self.actionFullZoom.setCheckable(True)
        self.actionFullZoom.setStatusTip('Full zoom mode')
        self.toolbar.addAction(self.actionFullZoom)
        self.actionFullZoom.triggered.connect(self.zoomExtent)

        self.actionZoomout = QAction(QIcon(":/icons/zoomout.png"), 'Zoom Out', self)
        self.actionZoomout.setShortcut("Ctrl+4")
        self.actionZoomout.setCheckable(True)
        self.actionZoomout.setStatusTip('Zoom out mode')
        self.toolbar.addAction(self.actionZoomout)
        self.actionZoomout.triggered.connect(self.zoomOut)

        self.actionInfo = QAction(QIcon(":/icons/info.png"), 'Info', self)
        self.actionInfo.setShortcut("Ctrl+5")
        self.actionInfo.setCheckable(True)
        self.actionInfo.setStatusTip('Info mode -- click a point to see its attributes')
        self.toolbar.addAction(self.actionInfo)
        self.actionInfo.triggered.connect(self.setInfoMode)
        self.tool_info = infoTool(self.map_canvas)

        self.connect_action = QAction(QIcon(":/icons/distance.png"), "Connect", self)
        self.connect_action.setCheckable(True)
        self.connect_action.setStatusTip('Click two points to measure distance/azimuth')
        self.toolbar.addAction(self.connect_action)
        self.connect_action.triggered.connect(self.connect_pt)
        self.tool_connect = ConnectTool(self.map_canvas)
        self.tool_connect.line_complete.connect(self.connect_complete)

        # start in Pan mode
        self.map_canvas.setMapTool(self.tool_pan_tool)
        self.actionPan.setChecked(True)

    # ------------------------------------------------------------------
    # Layer management -- same pattern as the full OBN Design app:
    # replaceLayerInLay() swaps in the freshly loaded layer, then
    # showVisibleMapLayers() (re)applies each layer's renderer/opacity
    # and redraws the canvas from whatever's checked in the View menu.
    # ------------------------------------------------------------------
    def replaceLayerInLay(self, name, new_layer):
        existing = [x for x in lay if x.name() == name]
        for old in existing:
            lay.remove(old)
            try:
                self.project.instance().removeMapLayer(old.id())
            except Exception:
                pass
        lay.append(new_layer)

    def showVisibleMapLayers(self, silent=False):
        # silent=True: used right after startup, so a restored "View"
        # checkbox for a layer that isn't actually loaded yet (nothing is
        # auto-loaded at startup in this template) is quietly unchecked
        # instead of popping up a "NOT loaded" warning the user didn't
        # trigger.
        lay1 = []
        self.project.instance().addMapLayers(lay)

        nodes_layer = next((x for x in lay if x.name() == 'nodes'), None)
        if nodes_layer:
            if self.actShowNodesLayer.isChecked():
                isymbol = QgsMarkerSymbol.createSimple({
                    'color': self.nodesColor.name(),
                    'size': str(self.nodesSize), 'name': 'circle'})
                nodes_layer.setRenderer(QgsSingleSymbolRenderer(isymbol))
                nodes_layer.setOpacity(self.nodesOpacity)
                lay1.append(nodes_layer)
        elif self.actShowNodesLayer.isChecked():
            if not silent:
                QMessageBox.about(self, "Layers", "Nodes layer NOT loaded")
            self.actShowNodesLayer.setChecked(False)

        obstacles_layer = next((x for x in lay if x.name() == 'obstacles'), None)
        if obstacles_layer:
            if self.actShowObstaclesLayer.isChecked():
                isymbol = QgsMarkerSymbol.createSimple({
                    'color': self.obstaclesColor.name(),
                    'size': str(self.obstaclesSize), 'name': 'triangle'})
                obstacles_layer.setRenderer(QgsSingleSymbolRenderer(isymbol))
                obstacles_layer.setOpacity(self.obstaclesOpacity)
                lay1.append(obstacles_layer)
        elif self.actShowObstaclesLayer.isChecked():
            if not silent:
                QMessageBox.about(self, "Layers", "Obstacles layer NOT loaded")
            self.actShowObstaclesLayer.setChecked(False)

        self.project.instance().addMapLayers(lay1)
        self.map_canvas.setLayers(lay1)
        self.map_canvas.zoomToFullExtent()

    def showLayer(self):
        self._saveParams()
        self.showVisibleMapLayers()

    # ------------------------------------------------------------------
    # Layer loading -- one *Input() per layer x format, same convention
    # as the full app (ogrNodesInput/txtNodesInput/...). Add a new pair
    # here (plus a menu entry above) for every extra layer this template
    # grows into.
    # ------------------------------------------------------------------
    def ogrNodesInput(self):
        path = QFileDialog.getOpenFileName(self, 'Open file', self.input_dir,
                                            options=QFileDialog.DontUseNativeDialog)
        if path[0]:
            layer = QgsVectorLayer(path[0], 'nodes', 'ogr')
            if layer.isValid():
                self.replaceLayerInLay('nodes', layer)
                self.actShowNodesLayer.setChecked(True)
                self.showVisibleMapLayers()
                QMessageBox.about(self, "Layers", "Nodes shapefile loaded")
            else:
                QMessageBox.about(self, "Layers", "Nodes shapefile NOT loaded")

    def txtNodesInput(self):
        path = QFileDialog.getOpenFileName(self, 'Open file', self.input_dir,
                                            options=QFileDialog.DontUseNativeDialog)
        if path[0]:
            filename = "file://" + path[0]
            # expects a header row with (at least) X, Y columns -- S/L
            # (station/line) are read too, when present, same as the full
            # app's nodes.txt.
            uri = filename + "?delimiter=%s&crs=epsg:31983&spatialIndex=yes&xField=%s&yField=%s" \
                % ("  ", "X", "Y")
            layer = QgsVectorLayer(uri, "nodes", "delimitedtext")
            if layer.isValid():
                self.replaceLayerInLay('nodes', layer)
                self.actShowNodesLayer.setChecked(True)
                self.showVisibleMapLayers()
                QMessageBox.about(self, "Layers", "Nodes txt layer loaded")
            else:
                QMessageBox.about(self, "Layers", "Nodes txt-delimited NOT loaded")

    def ogrObstaclesInput(self):
        path = QFileDialog.getOpenFileName(self, 'Open file', self.input_dir,
                                            options=QFileDialog.DontUseNativeDialog)
        if path[0]:
            layer = QgsVectorLayer(path[0], 'obstacles', 'ogr')
            if layer.isValid():
                self.replaceLayerInLay('obstacles', layer)
                self.actShowObstaclesLayer.setChecked(True)
                self.showVisibleMapLayers()
                QMessageBox.about(self, "Layers", "Obstacles shapefile loaded")
            else:
                QMessageBox.about(self, "Layers", "Obstacles shapefile NOT loaded")

    def txtObstaclesInput(self):
        path = QFileDialog.getOpenFileName(self, 'Open file', self.input_dir,
                                            options=QFileDialog.DontUseNativeDialog)
        if path[0]:
            filename = "file://" + path[0]
            # expects a header row with (at least) X, Y -- any extra
            # column (e.g. NAME) is auto-detected and kept as an
            # attribute, readable with the Info tool.
            uri = filename + "?delimiter=%s&crs=epsg:31983&spatialIndex=yes&xField=%s&yField=%s" \
                % ("  ", "X", "Y")
            layer = QgsVectorLayer(uri, "obstacles", "delimitedtext")
            if layer.isValid():
                self.replaceLayerInLay('obstacles', layer)
                self.actShowObstaclesLayer.setChecked(True)
                self.showVisibleMapLayers()
                QMessageBox.about(self, "Layers", "Obstacles txt layer loaded")
            else:
                QMessageBox.about(self, "Layers", "Obstacles txt-delimited NOT loaded")

    # ------------------------------------------------------------------
    # Map tools
    # ------------------------------------------------------------------
    def tool_pan(self):
        self.map_canvas.setMapTool(self.tool_pan_tool)
        self.actionPan.setChecked(True)

    def zoom_in(self):
        self.map_canvas.setMapTool(self.tool_zoomin)
        self.actionZoomin.setChecked(True)

    def zoomExtent(self):
        self.map_canvas.zoomToFullExtent()

    def zoomOut(self):
        self.map_canvas.zoomOut()

    def setInfoMode(self):
        self.map_canvas.setMapTool(self.tool_info)
        self.actionInfo.setChecked(True)

    def connect_pt(self):
        self.map_canvas.setMapTool(self.tool_connect)
        self.connect_action.setChecked(True)

    def connect_complete(self, pt1, pt2):
        distance_calc = QgsDistanceArea()
        distance = distance_calc.measureLine([pt1, pt2]) / 1000
        angle = math.degrees(math.atan2(pt2.x() - pt1.x(), pt2.y() - pt1.y()))
        if angle < 0:
            angle += 360
        QMessageBox.information(self, "Distance and Azimuth",
            "Distance = %.3f km\nAzimuth = %.1f degrees" % (distance, angle))

    def showXY(self, p):
        """ SLOT. Show coordinates, rounded to 1 decimal place """
        self.lblXY.setText("%.1f | %.1f" % (p.x(), p.y()))

    def showScale(self, scale):
        """ SLOT. Show scale """
        self.lblScale.setText("Scale 1:" + str(round(scale)))

    def toggleStatusbar(self, state):
        self.viewStatusbar = bool(state)
        self._saveParams()
        if state:
            self.statusbar.show()
        else:
            self.statusbar.hide()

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

    def setNodesColor(self):
        col = QColorDialog.getColor(self.nodesColor, self)
        if col.isValid():
            self.nodesColor = col
            self._saveParams()
            self.showVisibleMapLayers()

    def setNodesSize(self):
        val, ok = QInputDialog.getDouble(self, "Nodes size", "Marker size:",
                                          self.nodesSize, 0.5, 20.0, 1)
        if ok:
            self.nodesSize = val
            self._saveParams()
            self.showVisibleMapLayers()

    def setObstaclesColor(self):
        col = QColorDialog.getColor(self.obstaclesColor, self)
        if col.isValid():
            self.obstaclesColor = col
            self._saveParams()
            self.showVisibleMapLayers()

    def setObstaclesSize(self):
        val, ok = QInputDialog.getDouble(self, "Obstacles size", "Marker size:",
                                          self.obstaclesSize, 0.5, 20.0, 1)
        if ok:
            self.obstaclesSize = val
            self._saveParams()
            self.showVisibleMapLayers()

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
        dlg.setLayout(layout)
        dlg.exec_()

    def showAbout(self):
        QMessageBox.about(self, "About",
            "OBN Design Template v%s\n\n"
            "Minimal starting point (map canvas + Nodes/Obstacles layers), "
            "derived from the OBN Design app." % APP_VERSION)

    # ------------------------------------------------------------------
    # Persisted settings (small JSON file next to mapMenu.py)
    # ------------------------------------------------------------------
    def _paramsFilePath(self):
        return os.path.join(curr_dir, PARAMS_FILENAME)

    def _loadParams(self):
        try:
            with open(self._paramsFilePath(), 'r') as f:
                params = json.load(f)
        except Exception:
            return

        self.input_dir = params.get('input_dir', self.input_dir)
        self.output_dir = params.get('output_dir', self.output_dir)

        def _color(key, default):
            val = params.get(key)
            if isinstance(val, str) and val:
                c = QColor(val)
                if c.isValid():
                    return c
            return default

        self.canvasColor = _color('canvas_color', self.canvasColor)
        self.nodesColor = _color('nodes_color', self.nodesColor)
        self.nodesSize = params.get('nodes_size', self.nodesSize)
        self.nodesOpacity = params.get('nodes_opacity', self.nodesOpacity)
        self.obstaclesColor = _color('obstacles_color', self.obstaclesColor)
        self.obstaclesSize = params.get('obstacles_size', self.obstaclesSize)
        self.obstaclesOpacity = params.get('obstacles_opacity', self.obstaclesOpacity)

        self.viewStatusbar = params.get('view_statusbar', self.viewStatusbar)
        self.viewNodesLayer = params.get('view_nodes_layer', self.viewNodesLayer)
        self.viewObstaclesLayer = params.get('view_obstacles_layer', self.viewObstaclesLayer)

    def _saveParams(self):
        params = {
            'input_dir': self.input_dir,
            'output_dir': self.output_dir,
            'canvas_color': self.canvasColor.name(),
            'nodes_color': self.nodesColor.name(),
            'nodes_size': self.nodesSize,
            'nodes_opacity': self.nodesOpacity,
            'obstacles_color': self.obstaclesColor.name(),
            'obstacles_size': self.obstaclesSize,
            'obstacles_opacity': self.obstaclesOpacity,
            'view_statusbar': self.viewStatusbar,
            'view_nodes_layer': self.actShowNodesLayer.isChecked() if hasattr(self, 'actShowNodesLayer') else self.viewNodesLayer,
            'view_obstacles_layer': self.actShowObstaclesLayer.isChecked() if hasattr(self, 'actShowObstaclesLayer') else self.viewObstaclesLayer,
        }
        try:
            with open(self._paramsFilePath(), 'w') as f:
                json.dump(params, f, indent=2)
        except Exception:
            pass

    def closeEvent(self, event):
        self.viewNodesLayer = self.actShowNodesLayer.isChecked()
        self.viewObstaclesLayer = self.actShowObstaclesLayer.isChecked()
        self._saveParams()
        event.accept()
