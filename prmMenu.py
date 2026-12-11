import os
import json
import datetime

from PyQt5.QtWidgets import (QMainWindow, QAction, QActionGroup, QMenu,
                             QToolButton,
                             QVBoxLayout, QHBoxLayout, QLabel, QGridLayout,
                             QFileDialog, QFrame, QMessageBox, QColorDialog,
                             QDialog, QTextEdit, QPushButton, QListWidget,
                             QListWidgetItem, QAbstractItemView, QFormLayout,
                             QDoubleSpinBox, QSlider, QDialogButtonBox,
                             QComboBox, QCheckBox, QInputDialog, QLineEdit)
from PyQt5.QtGui import QIcon, QColor, QPixmap, QPainter, QPen, QFontMetrics
from PyQt5.QtCore import (Qt, QUrl, QUrlQuery, QVariant, QSize, QPoint,
                          QRectF, QEvent, QTimer)
from qgis.gui import (QgsMapCanvas, QgsMapToolZoom, QgsMapToolPan,
                      QgsProjectionSelectionDialog)
from qgis.core import (QgsProject, QgsVectorLayer,
                       QgsMarkerSymbol, QgsSingleSymbolRenderer,
                       QgsCoordinateReferenceSystem, QgsField, QgsFeature,
                       QgsGeometry, QgsPointXY, QgsSymbolLayerUtils,
                       QgsLineSymbol, QgsFillSymbol, QgsProviderRegistry,
                       QgsMapLayerType, QgsWkbTypes)

from map_tool import MeasureTool, infoTool
from map_panels import MovablePanel, DraggableLegend, clamp_to_parent
import snapshots
import icons  # noqa: F401 -- registers the ":/icons/..." Qt resources

# ---------------------------------------------------------------------------
# PRM analysis -- map viewer derived from the OBN Design app.
#
# Two kinds of layers:
#   - fixed ascii layers (LAYER_DEFS): PRM receivers (coord.txt) and OBN
#     receivers, from Load layers > New ascii layers;
#   - any number of GPKG/OGR layers, from Load layers > Input GPKG layers,
#     each with a user-given name.
#
# The fixed layers are data-driven: every entry in LAYER_DEFS gets its own
# Load layers/Preferences menu entries, styling and persisted settings.
# To add a new ascii point layer, add one entry there -- nothing else.
# ---------------------------------------------------------------------------

APP_NAME = "PRM analysis"
APP_VERSION = "1.0"
APP_PROJECT = "Template"

APP_DIR = os.path.dirname(os.path.realpath(__file__))

# Small JSON file, next to prmMenu.py, holding persisted app settings
# (input/output folders, layer colors/sizes, View checkboxes). Safe to
# delete -- the app falls back to the defaults below.
PARAMS_FILENAME = "template_params.json"

# Project file looked for in the Work Directory: opened automatically at
# startup (and offered when File > Work Directory switches to a folder that
# has one). Also the default name in File > Save Project As.
PROJECT_FILENAME = "prm_project.json"

# Default project CRS (File > Set Project CRS...): used for the map canvas
# and assumed for the X/Y columns of .txt files.
DEFAULT_CRS = "EPSG:31983"

# Institution logo drawn in the bottom-left corner of the map canvas (same
# idea as the PRIO logo in nodesqc); compiled into icons.py from coppe.png.
LOGO_RESOURCE = ":/icons/coppe.png"
TOOLBAR_ICON_SIZE = 36   # px (Qt default here was 25)
LOGO_HEIGHT = 44

# Marker shapes offered in Layer Preferences: (QGIS name, label).
MARKER_SHAPES = (
    ('circle', 'Circulo'), ('square', 'Quadrado'), ('diamond', 'Losango'),
    ('triangle', 'Triangulo'), ('equilateral_triangle', 'Triangulo equilatero'),
    ('pentagon', 'Pentagono'), ('hexagon', 'Hexagono'), ('star', 'Estrela'),
    ('cross_fill', 'Cruz cheia'), ('cross', 'Cruz (+)'), ('cross2', 'Xis (x)'),
    ('arrow', 'Seta'),
)
# shapes drawn only with a stroke (no fill) -- their stroke takes the color
LINE_ONLY_SHAPES = ('cross', 'cross2', 'line')

# Load layers > Input GPKG layers...: any number of vector layers (points,
# lines or polygons) from GeoPackage or any other OGR format. Each table
# loaded becomes its own layer, named by the user (a nickname -- the file
# name is suggested). Default colors cycle through this list.
GPKG_COLORS = ('#e0a000', '#8e24aa', '#00897b', '#d81b60', '#3949ab',
               '#6d4c41', '#7cb342', '#f4511e')
GPKG_FILTER = ("GeoPackage (*.gpkg);;"
               "Vector files (*.gpkg *.shp *.geojson *.json *.kml *.gml *.sqlite);;"
               "All files (*)")

# One entry per point layer, in drawing order (first one is drawn on top).
#   title  -- name shown in menus/messages
#   icon   -- Qt resource used in the Load layers menu
#   shape  -- QgsSimpleMarkerSymbolLayer shape name
#   color/size/opacity -- default styling (overridable in Preferences)
#   formats -- where it can be loaded from: 'txt' (Load layers > New ascii
#              layers); GPKG goes through Input GPKG layers (any layer)
#   group  -- a separator is put between groups in the Load layers menus
#   txt_columns -- optional: fixed column layout of a header-less ascii
#              file, as (name, type) pairs in file order -- first two
#              must be x, y. Without it the .txt must have a header row.
#   crs_warning -- optional: before loading, remind which project CRS the
#              coordinates will be read in (OK/Cancel)
#   txt_datetime -- optional: (year, julian day, hour, min, sec) column
#              names used to add a computed 'data_hora' attribute.
LAYER_DEFS = {
    # coord.txt: x y z ANO DIA(juliano) HORA MIN SEG -- no header
    'prm_receivers': dict(title='PRM receivers', icon=':/icons/nodes.png',
                          shape='square', color='#00a000', size=3,
                          opacity=1.0, formats=('txt',), group='receivers',
                          crs_warning=True,
                          txt_columns=(('x', float), ('y', float),
                                       ('z', float), ('ano', int),
                                       ('dia_juliano', int), ('hora', int),
                                       ('min', int), ('seg', float)),
                          txt_datetime=('ano', 'dia_juliano', 'hora',
                                        'min', 'seg')),
    'obn_receivers': dict(title='OBN receivers', icon=':/icons/nodes.png',
                          shape='diamond', color='#ff8c00', size=3,
                          opacity=1.0, formats=('txt',), group='receivers'),
}

HELP_HTML = """
<h2>PRM analysis 1.0 -- Manual rapido</h2>
<p>Visualizador de mapa derivado do app OBN Design: <b>PRM receivers</b> e
<b>OBN receivers</b> (ascii) e quantas camadas GPKG forem necessarias.</p>
<p><b>Load layers > Input GPKG layers...</b> (Ctrl+S) -- carrega quantas camadas
quiser (GeoPackage, shapefile ou qualquer formato que o OGR leia; pontos,
linhas ou poligonos; varios arquivos de uma vez). Para cada camada o
programa pede um <b>nome (apelido)</b>, sugerindo o nome do arquivo; a
camada entra no topo do Layer Order e pode ser renomeada depois (botao
direito &gt; Renomear camada). Nome e estilo ficam lembrados para a
proxima vez que o mesmo arquivo for carregado.</p>
<p><b>Load layers > New ascii layers</b> (arquivo .txt delimitado por
espacos/tabs) -- carrega <b>PRM receivers</b> e <b>OBN receivers</b>.
Formato esperado do .txt:</p>
<ul>
<li><b>OBN receivers</b>: com cabecalho, colunas <code>x y s l</code>
(X, Y, station, line) -- ver <code>nodes.txt</code>.</li>
<li><b>PRM receivers</b> (coord.txt, sem cabecalho): colunas <code>x y z ANO
DIA HORA MIN SEG</code> (DIA = dia juliano). O Info mostra tambem a
<code>data_hora</code> calculada.</li>
</ul>
<p><b>File</b> -- <b>Work Directory</b> (pasta inicial dos dialogos "Open
file"), <b>Set Project CRS</b> (CRS do mapa e das coordenadas dos .txt),
<b>New / Save / Save As / Open Project</b> (guarda as configuracoes -- CRS,
pasta, cores, View -- num arquivo .json do projeto; as camadas em si sao
recarregadas pelo menu Load layers) e <b>Show Project Info</b>. Se a Work
Directory tiver um <code>prm_project.json</code>, ele e aberto
automaticamente quando o programa inicia (e oferecido ao trocar de Work
Directory).</p>
<p><b>View</b> -- mostra/esconde a barra de status, o painel <b>Layer
Order</b> e a <b>Legend</b> (cada camada e ligada/desligada no checkbox do
Layer Order); <b>Reset panel positions</b>
devolve os dois aos cantos.</p>
<p><b>LAYER ORDER</b> (caixa sobre o mapa) -- arraste pelo titulo para
mover, pelo canto inferior direito para esticar. Checkbox liga/desliga a
camada; arraste as linhas para mudar a ordem (a de cima e desenhada por
cima). Duplo clique ou botao direito &gt; <b>Layer Preferences</b>:
simbolo, cor, tamanho e opacidade (com previa ao vivo). Botao direito tambem tem
<b>Zoom na camada</b>, <b>Remover camada</b> e <b>Descarregar Todas</b>.</p>
<p><b>Legenda</b> -- mostra simbolo, nome e numero de pontos das camadas
visiveis, na ordem do Layer Order. Arraste para mover; duplo clique volta ao
canto; o x fecha (reabrir em View &gt; Legend).</p>
<p><b>Preferences</b> -- cor de fundo do mapa e <b>Layer Preferences</b>
(cor, tamanho e opacidade de cada camada).</p>
<p>Barra de ferramentas: <b>Pan</b>, <b>Zoom In</b>, <b>Full Zoom</b>,
<b>Zoom Out</b>, <b>Info</b> (clique num ponto para ver seus atributos) e
<b>Connect</b> (Ctrl+6) -- dois modos, escolhidos na setinha ao lado do
icone ou com o botao direito sobre ele: <b>distancia/azimute</b> (clique os
pontos; a medida aparece ao vivo, com total acumulado; direito ou duplo
clique termina) e <b>area de poligono</b> (clique os vertices; area e
perimetro ao vivo; direito ou duplo clique fecha). Esc apaga, Backspace
desfaz o ultimo ponto, o cursor gruda em pontos proximos (segure Ctrl para
desligar),
<b>Snapshot</b> (Ctrl+7: salva o mapa como esta na tela, com Layer Order e
legenda, em PNG na pasta <code>SNAPSHOTS</code> da Work Directory) e
<b>Snapshots</b> (Ctrl+8: ver, reordenar, comparar 2 ou mais -- alternar ou
grade --, renomear e apagar os snapshots; tambem em Load layers).</p>
"""


class MainWindow(QMainWindow):
    def __init__(self):
        QMainWindow.__init__(self)
        self.setWindowTitle("%s %s" % (APP_NAME, APP_VERSION))
        # normal (non-maximized) size; Map.py opens the window maximized
        self.resize(1400, 900)
        self.project = QgsProject.instance()

        # File > Work Directory sets both: input_dir is where the "Open
        # file" dialogs start, output_dir is kept for future outputs.
        self.input_dir = APP_DIR
        self.output_dir = APP_DIR
        self.projectCRS = DEFAULT_CRS
        self.canvasColor = QColor(200, 200, 200)
        self.viewStatusbar = True

        # per-layer state, keyed like LAYER_DEFS
        self.layers = {}       # key -> loaded QgsVectorLayer
        self.styles = {key: dict(color=QColor(d['color']), size=d['size'],
                                 opacity=d['opacity'], shape=d['shape'])
                       for key, d in LAYER_DEFS.items()}
        # key -> visible on the map (toggled in the LAYER ORDER panel)
        self.layerVisible = {}

        # layers added with Input GPKG layers: key 'gpkg_<n>' -> dict(title
        # (the nickname), geom 'point'/'line'/'polygon', source, file,
        # visible). gpkgStyles remembers nickname + style per source, so
        # loading the same file/table again restores them (persisted).
        self.dynDefs = {}
        self.gpkgStyles = {}
        self._gpkgCounter = 0

        # on-canvas LAYER ORDER panel and legend (same idea as nodesqc):
        # layerOrder is top-first; panelGeom keeps where the user dragged/
        # stretched them ('legend': [x, y], 'layer_order': [x, y],
        # 'layer_order_size': [w, h]) -- missing key = default place/size.
        self.layerOrder = list(LAYER_DEFS)
        self.legendVisible = True
        self.layerOrderVisible = True
        self.panelGeom = {}

        # project file opened/saved with File > Open/Save Project (As)
        self.currentProjectPath = None
        # snapshot of the hard-coded defaults, used by File > New Project
        self._factoryDefaultParams = self._buildParamsDict()

        self._loadParams()
        self.initUI()
        self._syncUIFromState()

        # a prm_project.json in the Work Directory is opened automatically
        path = self._workDirProjectPath()
        if path:
            self._openProject(path, quiet=True)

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
        self.map_canvas.installEventFilter(self)   # keep panels inside on resize

        # LAYER ORDER panel (top-left): checkbox = visible, drag rows to
        # reorder (first row = drawn on top), right-click for style/remove.
        self.layerOrderList = QListWidget()
        self.layerOrderList.setDragDropMode(QAbstractItemView.InternalMove)
        self.layerOrderList.setDefaultDropAction(Qt.MoveAction)
        self.layerOrderList.setSelectionMode(QAbstractItemView.SingleSelection)
        self.layerOrderList.setIconSize(QSize(16, 16))
        self.layerOrderList.setContextMenuPolicy(Qt.CustomContextMenu)
        self.layerOrderList.itemChanged.connect(self._onLayerOrderItemChanged)
        self.layerOrderList.model().rowsMoved.connect(self._onLayerOrderRowsMoved)
        self.layerOrderList.customContextMenuRequested.connect(
            self._layerOrderContextMenu)
        self.layerOrderList.itemDoubleClicked.connect(
            lambda item: self.editLayerStyle(item.data(Qt.UserRole)))
        self.layerOrderPanel = MovablePanel(
            self.map_canvas, "LAYER ORDER", self.layerOrderList,
            on_moved=lambda pos: self._panelMoved('layer_order', pos),
            on_resized=self._layerOrderResized,
            on_close=lambda: self.setLayerOrderVisible(False))
        self.layerOrderPanel.hide()

        # COPPE logo (bottom-left): mouse-transparent, never blocks the map;
        # kept in the corner on resize (eventFilter) and included in
        # snapshots since it is a child of the canvas.
        self.logoLabel = None
        logo = QPixmap(LOGO_RESOURCE)
        if not logo.isNull():
            self.logoLabel = QLabel(self.map_canvas)
            self.logoLabel.setPixmap(logo.scaledToHeight(
                LOGO_HEIGHT, Qt.SmoothTransformation))
            self.logoLabel.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            self.logoLabel.adjustSize()
            self.logoLabel.raise_()   # above the map; panels raise above it
            self._positionLogo()

        # Legend (top-right): symbol + name + point count of every visible
        # layer, in layer order. Drag to move, double-click = back to corner.
        self.legend = DraggableLegend(
            self.map_canvas,
            on_moved=lambda pos: self._panelMoved('legend', pos),
            on_reset=self._resetLegendPosition,
            on_close=lambda: self.setLegendVisible(False))
        self.legend.hide()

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

        self.lblCRS = QLabel()
        self.lblCRS.setFrameStyle(QFrame.StyledPanel)
        self.lblCRS.setMinimumWidth(100)
        self.lblCRS.setAlignment(Qt.AlignCenter)
        self.statusbar.addPermanentWidget(self.lblCRS, 0)

        menubar = self.menuBar()

        # File
        fileMenu = menubar.addMenu('&File')
        self._addMenuAction(fileMenu, 'Work Directory...', self.setWorkDir,
            tip='Default folder for the "Open file" dialogs (Layers) and '
                'for anything the app writes')
        self._addMenuAction(fileMenu, 'Set Project CRS...', self.setProjectCRS,
            tip="Choose this project's coordinate reference system (map "
                "canvas and X/Y of .txt files)")
        fileMenu.addSeparator()
        self._addMenuAction(fileMenu, 'New Project', self.newProject,
            shortcut='Ctrl+N',
            tip='Unload every layer and reset folder/CRS/Preferences/View '
                'to their defaults (asks for confirmation first)')
        self._addMenuAction(fileMenu, 'Save Project', self.saveProject,
            shortcut='Ctrl+Shift+S',
            tip='Save the current settings to the open project file -- or, '
                'if none is open yet, behaves like Save Project As')
        self._addMenuAction(fileMenu, 'Save Project As...', self.saveProjectAs,
            tip='Save the current settings to a new (or different) project '
                '.json file')
        self._addMenuAction(fileMenu, 'Open Project...', self.openProjectFile,
            tip='Load settings from a project .json file previously saved '
                'with Save Project (As)')
        self._addMenuAction(fileMenu, 'Show Project Info...',
            self.showProjectInfo,
            tip='List every current value: project file, CRS, folder, '
                'loaded layers and their styling')
        fileMenu.addSeparator()
        exitAct = QAction(QIcon(":/icons/quit.png"), '&Exit', self)
        exitAct.setShortcut('Ctrl+Q')
        exitAct.setStatusTip('Exit application')
        exitAct.triggered.connect(self.close)
        fileMenu.addAction(exitAct)

        # Load layers: Input GPKG layers (any number, each with a nickname)
        # and New ascii layers (one entry per LAYER_DEFS layer).
        layerMenu = self.layerMenu = menubar.addMenu('Load layers')
        gpkgAct = QAction(QIcon(':/icons/open.png'), 'Input GPKG layers...', self)
        gpkgAct.setStatusTip('Load one or more GeoPackage (or other OGR) layers; '
                             'each one gets a name you choose')
        gpkgAct.setShortcut('Ctrl+S')
        gpkgAct.triggered.connect(self.inputGpkgLayers)
        layerMenu.addAction(gpkgAct)
        for fmt, label, tip in (('txt', 'New ascii layers', 'ascii .txt'),):
            menu = layerMenu.addMenu(label)
            group = None
            for key, d in LAYER_DEFS.items():
                if fmt not in d['formats']:
                    continue
                if group is not None and d['group'] != group:
                    menu.addSeparator()
                group = d['group']
                act = QAction(QIcon(d['icon']), d['title'] + '...', self)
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

        viewMenu.addSeparator()
        self.actLayerOrder = QAction('Layer Order panel', self, checkable=True)
        self.actLayerOrder.setStatusTip('Show the LAYER ORDER box over the map')
        self.actLayerOrder.triggered.connect(self.setLayerOrderVisible)
        viewMenu.addAction(self.actLayerOrder)
        self.actLegend = QAction('Legend', self, checkable=True)
        self.actLegend.setStatusTip('Show the legend box over the map')
        self.actLegend.triggered.connect(self.setLegendVisible)
        viewMenu.addAction(self.actLegend)
        self._addMenuAction(viewMenu, 'Reset panel positions',
                            self.resetPanels,
                            tip='Put LAYER ORDER and the legend back in their '
                                'default corners and size')

        # Preferences
        prefMenu = menubar.addMenu('Preferences')
        self._addMenuAction(prefMenu, 'Canvas background color...',
                            self.colorDialog)
        stylesMenu = prefMenu.addMenu('Layer Preferences')
        for key, d in LAYER_DEFS.items():
            self._addMenuAction(stylesMenu, '%s...' % d['title'],
                                lambda _=False, k=key: self.editLayerStyle(k),
                                tip='Symbol, color, size and opacity of %s' % d['title'])

        # Help
        helpMenu = menubar.addMenu('&Help')
        self._addMenuAction(helpMenu, 'Manual', self.showHelp)
        self._addMenuAction(helpMenu, 'About', self.showAbout)

        # Toolbar. Modal map tools (Pan, Zoom In, Info, Connect) are
        # checkable and mutually exclusive; Full Zoom / Zoom Out are
        # one-shot commands and don't change the active tool.
        self.toolbar = self.addToolBar("Map Tools")
        self.toolbar.setIconSize(QSize(TOOLBAR_ICON_SIZE, TOOLBAR_ICON_SIZE))
        self.toolGroup = QActionGroup(self)
        self.toolGroup.setExclusive(True)

        self.tool_pan_tool = QgsMapToolPan(self.map_canvas)
        self.tool_zoomin = QgsMapToolZoom(self.map_canvas, False)
        self.tool_info = infoTool(self.map_canvas)
        self.tool_connect = MeasureTool(self.map_canvas, self)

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
            "distance.png", 'Connect', "Ctrl+6", '', tool=self.tool_connect)
        # Connect mode (as in nodesqc): distance/azimuth or polygon area,
        # chosen in the little arrow next to the icon or by right-clicking it
        self.connectModeMenu = QMenu(self)
        modeGroup = QActionGroup(self.connectModeMenu)
        self.connectModeActs = {}
        for mode, label in (('distance', 'Medir distancia / azimute'),
                            ('area', 'Medir area de poligono')):
            a = self.connectModeMenu.addAction(label)
            a.setCheckable(True)
            modeGroup.addAction(a)
            a.triggered.connect(lambda _=False, m=mode: self.setConnectMode(m))
            self.connectModeActs[mode] = a
        btn = self.toolbar.widgetForAction(self.connect_action)
        btn.setMenu(self.connectModeMenu)
        btn.setPopupMode(QToolButton.MenuButtonPopup)
        # Right-click on the toolbar: over Connect opens its mode menu,
        # anywhere else does nothing (no Qt "Map Tools" show/hide popup --
        # see also createPopupMenu below)
        self.toolbar.setContextMenuPolicy(Qt.CustomContextMenu)
        self.toolbar.customContextMenuRequested.connect(self._toolbarContextMenu)
        self.setConnectMode('distance', activate=False)

        # Snapshot shortcuts (same as nodesqc): save the map as shown to
        # <Work Directory>/SNAPSHOTS, and browse/compare/rename/delete them
        self.toolbar.addSeparator()
        self.actionSnapshot = self._addToolAction(
            "camera.png", 'Snapshot', "Ctrl+7",
            'Save a PNG snapshot of the map (with LAYER ORDER/legend) to '
            'the SNAPSHOTS subdirectory of the Work Directory',
            slot=lambda: snapshots.take_snapshot(self))
        self.actionSnapshots = self._addToolAction(
            "rolo.png", 'Snapshots', "Ctrl+8",
            'Browse, compare, rename and delete the PNG snapshots saved in '
            'SNAPSHOTS',
            slot=lambda: snapshots.view_snapshots(self))
        self.layerMenu.addSeparator()
        self._addMenuAction(self.layerMenu,
            'Snapshots (Ver / Comparar / Renomear / Apagar)...',
            lambda _=False: snapshots.view_snapshots(self),
            tip='Browse, compare, rename and delete the map snapshots (.png) '
                'saved in the SNAPSHOTS subdirectory')

        # start in Pan mode
        self.actionPan.trigger()

    def _addMenuAction(self, menu, text, slot, shortcut=None, tip=None):
        act = QAction(text, self)
        if shortcut:
            act.setShortcut(shortcut)
        if tip:
            act.setStatusTip(tip)
        act.triggered.connect(slot)
        menu.addAction(act)
        return act

    @staticmethod
    def _toolbarIcon(name):
        """Toolbar icon at TOOLBAR_ICON_SIZE: Qt never enlarges a QIcon past
        its source pixmap, so the small (24 px) PNGs are scaled up here."""
        pm = QPixmap(":/icons/" + name)
        if pm.isNull():
            return QIcon()
        return QIcon(pm.scaled(TOOLBAR_ICON_SIZE, TOOLBAR_ICON_SIZE,
                               Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _addToolAction(self, icon, text, shortcut, tip, tool=None, slot=None):
        act = QAction(self._toolbarIcon(icon), text, self)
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
        """Ask for a file and load it as layer `key` (fmt: 'gpkg' or 'txt')."""
        title = LAYER_DEFS[key]['title']
        if LAYER_DEFS[key].get('crs_warning') and not self._confirmProjectCRS(title):
            return
        path, _ = QFileDialog.getOpenFileName(
            self, 'Open %s file' % title, self.input_dir,
            options=QFileDialog.DontUseNativeDialog)
        if not path:
            return

        if fmt == 'txt' and LAYER_DEFS[key].get('txt_columns'):
            layer = self._readColumnsTxt(path, key)
            if layer is None:
                return
        elif fmt == 'txt':
            # header row with (at least) x, y columns; any other column
            # (s/l for OBN receivers, ...) is auto-detected and
            # kept as an attribute, readable with the Info tool.
            url = QUrl.fromLocalFile(path)
            query = QUrlQuery()
            for k, v in (('type', 'regexp'), ('delimiter', r'\s+'),
                         ('crs', self.projectCRS), ('spatialIndex', 'yes'),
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
        layer.setCustomProperty('prm_file', path)   # used to name snapshots
        self.project.addMapLayer(layer, False)
        self.layers[key] = layer
        self._applyStyle(key)

        self._setVisible(key, True)
        self.refreshCanvas(zoom=True)
        self.statusbar.showMessage('%s loaded: %s (%d features)'
                                   % (title, os.path.basename(path),
                                      layer.featureCount()), 5000)

    def _confirmProjectCRS(self, title):
        """ Warn that the file's X/Y will be read in the project CRS
        (File > Set Project CRS); returns False if the user cancels. """
        crs = QgsCoordinateReferenceSystem(self.projectCRS)
        desc = crs.description() if crs.isValid() else '?'
        reply = QMessageBox.warning(self, "CRS -- %s" % title,
            "Os %s serao carregados usando o CRS do projeto:\n\n"
            "    %s  --  %s\n\n"
            "Se as coordenadas do arquivo estiverem em outro CRS, cancele e "
            "ajuste em File > Set Project CRS... antes de carregar."
            % (title, self.projectCRS, desc),
            QMessageBox.Ok | QMessageBox.Cancel, QMessageBox.Ok)
        return reply == QMessageBox.Ok

    def _readColumnsTxt(self, path, key):
        """ Read a header-less, whitespace-delimited ascii file whose
        columns are fixed by LAYER_DEFS[key]['txt_columns'] into an
        in-memory point layer (with a spatial index). A non-numeric first
        line is taken as a header and skipped; any other bad line is
        skipped and reported. Returns the layer, or None on failure. """
        d = LAYER_DEFS[key]
        columns = d['txt_columns']
        dt_cols = d.get('txt_datetime')

        layer = QgsVectorLayer('Point?crs=%s' % self.projectCRS, key, 'memory')
        qtype = {float: QVariant.Double, int: QVariant.Int}
        fields = [QgsField(name, qtype[typ]) for name, typ in columns]
        if dt_cols:
            fields.append(QgsField('data_hora', QVariant.String))
        prov = layer.dataProvider()
        prov.addAttributes(fields)
        layer.updateFields()

        feats, bad = [], []
        try:
            with open(path, 'r', errors='replace') as f:
                for lineno, line in enumerate(f, 1):
                    parts = line.split()
                    if not parts:
                        continue
                    try:
                        if len(parts) < len(columns):
                            raise ValueError('expected %d columns, got %d'
                                             % (len(columns), len(parts)))
                        values = [typ(float(v)) if typ is int else typ(v)
                                  for (_, typ), v in zip(columns, parts)]
                    except ValueError:
                        if lineno == 1 and not feats:
                            continue          # header row
                        bad.append(lineno)
                        continue
                    row = dict(zip((c[0] for c in columns), values))
                    if dt_cols:
                        values.append(self._julianToText(*(row[c] for c in dt_cols)))
                    feat = QgsFeature(layer.fields())
                    feat.setGeometry(QgsGeometry.fromPointXY(
                        QgsPointXY(values[0], values[1])))
                    feat.setAttributes(values)
                    feats.append(feat)
        except OSError as e:
            QMessageBox.warning(self, "Layers", "Could not read %s:\n%s"
                                % (path, e))
            return None

        if not feats:
            QMessageBox.warning(self, "Layers",
                "%s: no valid lines in %s\nExpected columns: %s"
                % (d['title'], path, ' '.join(c[0] for c in columns)))
            return None
        prov.addFeatures(feats)
        prov.createSpatialIndex()
        layer.updateExtents()
        if bad:
            QMessageBox.warning(self, "Layers",
                "%s: %d line(s) skipped (wrong format), e.g. line(s) %s"
                % (d['title'], len(bad), ', '.join(map(str, bad[:10]))))
        return layer

    @staticmethod
    def _julianToText(year, jday, hour, minute, sec):
        """ (2026, 118, 16, 0, 0) -> '2026-04-28 16:00:00'; '' if invalid. """
        try:
            t = (datetime.datetime(int(year), 1, 1)
                 + datetime.timedelta(days=int(jday) - 1, hours=hour,
                                      minutes=minute, seconds=sec))
        except (ValueError, OverflowError):
            return ''
        return t.strftime('%Y-%m-%d %H:%M:%S')

    def _applyStyle(self, key):
        layer = self.layers.get(key)
        if layer is None:
            return
        st = self.styles[key]
        layer.setRenderer(QgsSingleSymbolRenderer(self._layerSymbol(key)))
        layer.setOpacity(st['opacity'])
        layer.triggerRepaint()

    def _visibleKeys(self):
        """Loaded + checked layers, in layer order (top first)."""
        return [k for k in self.layerOrder
                if k in self.layers and self._isVisible(k)]

    def refreshCanvas(self, zoom=False):
        """Show the loaded layers whose View checkbox is checked, in
        layer order, and refresh the LAYER ORDER panel and the legend."""
        self.map_canvas.setLayers([self.layers[k] for k in self._visibleKeys()])
        if zoom:
            self.map_canvas.zoomToFullExtent()
        self.map_canvas.refresh()
        self._updateLayerOrderPanel()
        self._updateLegend()

    def _unloadLayer(self, key):
        layer = self.layers.pop(key, None)
        if layer is not None:
            self.project.removeMapLayer(layer.id())
        self._setVisible(key, False)
        self.layerVisible.pop(key, None)
        if key in self.dynDefs:          # GPKG layers exist only while loaded
            del self.dynDefs[key]
            self.styles.pop(key, None)
            if key in self.layerOrder:
                self.layerOrder.remove(key)

    # ------------------------------------------------------------------
    # Input GPKG layers
    # ------------------------------------------------------------------
    def inputGpkgLayers(self):
        """ Load layers > Input GPKG layers...: pick one or more files
        (GeoPackage or any OGR format); every vector table in them is
        loaded as its own layer, ON TOP of the layer order, after asking
        a name for it (the file name -- plus the table name when the file
        has several -- is suggested). Cancel on a name skips that table.
        Layers already loaded stay; this can be used as often as needed. """
        paths, _ = QFileDialog.getOpenFileNames(
            self, 'Input GPKG layers', self.input_dir, GPKG_FILTER,
            options=QFileDialog.DontUseNativeDialog)
        loaded, problems = [], []
        for path in paths:
            fname = os.path.basename(path)
            stem = os.path.splitext(fname)[0]
            subs = [d for d in QgsProviderRegistry.instance().querySublayers(path)
                    if d.type() == QgsMapLayerType.VectorLayer
                    and d.wkbType() not in (QgsWkbTypes.NoGeometry,)]
            if not subs:
                problems.append("%s: nenhuma camada vetorial com geometria" % fname)
                continue
            for d in subs:
                layer = QgsVectorLayer(d.uri(), d.name() or stem, 'ogr')
                if not layer.isValid() or layer.geometryType() not in (
                        QgsWkbTypes.PointGeometry, QgsWkbTypes.LineGeometry,
                        QgsWkbTypes.PolygonGeometry):
                    problems.append("%s / %s: nao carregada" % (fname, d.name()))
                    continue
                remembered = self.gpkgStyles.get(d.uri(), {})
                default = remembered.get('name') or (
                    stem if len(subs) == 1 else "%s_%s" % (stem, d.name()))
                kind = {QgsWkbTypes.PointGeometry: 'pontos',
                        QgsWkbTypes.LineGeometry: 'linhas',
                        QgsWkbTypes.PolygonGeometry: 'poligonos'}[layer.geometryType()]
                name, ok = QInputDialog.getText(
                    self, 'Input GPKG layers -- nome da camada',
                    "Arquivo: %s\nTabela: %s  (%s, %d feicoes)\n\n"
                    "Nome (apelido) da camada no mapa:"
                    % (fname, d.name(), kind, layer.featureCount()),
                    QLineEdit.Normal, default)
                if not ok:
                    continue
                key = self._addGpkgLayer(layer, name.strip() or default, path, d.uri())
                loaded.append(self._title(key))
        if loaded:
            self.refreshCanvas(zoom=True)
            self._saveParams()
            self.statusbar.showMessage('GPKG layers loaded: %s'
                                       % ', '.join(loaded), 8000)
        if problems:
            QMessageBox.warning(self, 'Input GPKG layers', '\n'.join(problems))

    def _uniqueTitle(self, name, skip_key=None):
        taken = {self._title(k) for k in self.layers if k != skip_key}
        title, n = name, 2
        while title in taken:
            title = "%s (%d)" % (name, n)
            n += 1
        return title

    def _addGpkgLayer(self, layer, name, path, uri):
        self._gpkgCounter += 1
        key = 'gpkg_%d' % self._gpkgCounter
        kind = {QgsWkbTypes.PointGeometry: 'point',
                QgsWkbTypes.LineGeometry: 'line'}.get(layer.geometryType(), 'polygon')
        title = self._uniqueTitle(name)
        self.dynDefs[key] = dict(title=title, geom=kind, source=uri, file=path,
                                 )
        color = GPKG_COLORS[(self._gpkgCounter - 1) % len(GPKG_COLORS)]
        st = dict(color=QColor(color), size=2.0, opacity=1.0, shape='circle',
                  width=0.6, fill=False)
        saved = self.gpkgStyles.get(uri, {})
        if QColor(saved.get('color') or '').isValid():
            st['color'] = QColor(saved['color'])
        for k in ('size', 'opacity', 'width'):
            if isinstance(saved.get(k), (int, float)):
                st[k] = saved[k]
        if saved.get('shape') in dict(MARKER_SHAPES):
            st['shape'] = saved['shape']
        st['fill'] = bool(saved.get('fill', st['fill']))
        self.styles[key] = st
        layer.setName(title)
        layer.setCustomProperty('prm_file', path)
        self.project.addMapLayer(layer, False)
        self.layers[key] = layer
        self.layerOrder.insert(0, key)
        self._setVisible(key, True)
        self._applyStyle(key)
        self._rememberGpkg(key)
        return key

    def _rememberGpkg(self, key):
        """Store nickname + style of a GPKG layer by its source."""
        d = self.dynDefs.get(key)
        if d is None:
            return
        st = self.styles[key]
        self.gpkgStyles[d['source']] = dict(
            name=d['title'], color=st['color'].name(), size=st['size'],
            opacity=st['opacity'], shape=st['shape'], width=st['width'],
            fill=st['fill'])

    def renameLayer(self, key):
        """Layer Order > Renomear camada: change a GPKG layer's nickname."""
        d = self.dynDefs.get(key)
        if d is None:
            return
        name, ok = QInputDialog.getText(
            self, 'Renomear camada',
            "Arquivo: %s\n\nNovo nome da camada:" % os.path.basename(d['file']),
            QLineEdit.Normal, d['title'])
        if not ok or not name.strip():
            return
        d['title'] = self._uniqueTitle(name.strip(), skip_key=key)
        self.layers[key].setName(d['title'])
        self._rememberGpkg(key)
        self.refreshCanvas()
        self._saveParams()

    def removeLayer(self, key):
        """Layer Order > Remover camada: take the layer off the map (the
        file on disk is not touched)."""
        title = self._title(key)
        if QMessageBox.question(self, 'Remover camada',
                "Remover a camada '%s' do mapa?\n\n"
                "O arquivo original no disco nao sera apagado." % title,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        self._unloadLayer(key)
        self.refreshCanvas()
        self._saveParams()

    def unloadAllLayers(self):
        if not self.layers:
            return
        if QMessageBox.question(self, 'Descarregar Todas',
                "Remover todas as camadas do mapa?\n\n"
                "Os arquivos no disco nao serao apagados.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        for key in list(self.layers):
            self._unloadLayer(key)
        self.refreshCanvas()
        self._saveParams()

    def snapshot_base_name(self):
        """ (file base name, label) for a new snapshot, from the topmost
        layer actually drawn: the name of the file it came from (falls
        back to the next drawn layer with a file), and its title. """
        keys = self._visibleKeys()
        if not keys:
            return None, None
        for key in keys:
            path = self.layers[key].customProperty('prm_file', '')
            if path:
                return os.path.splitext(os.path.basename(path))[0], \
                    self._title(keys[0])
        return None, self._title(keys[0])

    def zoomToLayer(self, key):
        layer = self.layers.get(key)
        if layer is None:
            return
        extent = self.map_canvas.mapSettings().layerExtentToOutputExtent(
            layer, layer.extent())
        extent.scale(1.05)
        self.map_canvas.setExtent(extent)
        self.map_canvas.refresh()

    # ------------------------------------------------------------------
    # LAYER ORDER panel
    # ------------------------------------------------------------------
    @staticmethod
    def _shapeSymbol(shape, color, size):
        props = {'name': shape, 'color': color, 'size': str(size)}
        if shape in LINE_ONLY_SHAPES:
            props.update({'outline_color': color, 'outline_width': '0.5'})
        return QgsMarkerSymbol.createSimple(props)

    def _layerSymbol(self, key):
        """Symbol for layer `key` from its style: a marker for points, a
        line for lines, outline (+ optional translucent fill) for polygons."""
        st = self.styles[key]
        color = st['color'].name()
        kind = self._geomKind(key)
        if kind == 'line':
            return QgsLineSymbol.createSimple({'color': color,
                                               'width': str(st.get('width', 0.5))})
        if kind == 'polygon':
            fill = QColor(st['color'])
            fill.setAlpha(90)
            return QgsFillSymbol.createSimple({
                'color': '%d,%d,%d,%d' % fill.getRgb(),
                'style': 'solid' if st.get('fill') else 'no',
                'outline_color': color,
                'outline_width': str(st.get('width', 0.5))})
        return self._shapeSymbol(st['shape'], color, st['size'])

    # -- per-layer lookups that work for fixed (LAYER_DEFS) and GPKG layers
    def _def(self, key):
        return LAYER_DEFS.get(key) or self.dynDefs[key]

    def _title(self, key):
        return self._def(key)['title']

    def _geomKind(self, key):
        return self._def(key).get('geom', 'point')

    def _isVisible(self, key):
        return self.layerVisible.get(key, False)

    def _setVisible(self, key, visible):
        self.layerVisible[key] = bool(visible)

    def _symbolPixmap(self, key, size=16):
        """Preview of the layer's current marker (with its opacity)."""
        st = self.styles[key]
        src = QgsSymbolLayerUtils.symbolPreviewPixmap(self._layerSymbol(key),
                                                      QSize(size, size))
        pm = QPixmap(src.size())
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setOpacity(st['opacity'])
        p.drawPixmap(0, 0, src)
        p.end()
        return pm

    def _updateLayerOrderPanel(self):
        lst = self.layerOrderList
        lst.blockSignals(True)
        try:
            lst.clear()
            for key in self.layerOrder:
                layer = self.layers.get(key)
                if layer is None:
                    continue
                title = self._title(key)
                item = QListWidgetItem(QIcon(self._symbolPixmap(key)),
                                       "%s  (%d)" % (title, layer.featureCount()))
                item.setData(Qt.UserRole, key)
                item.setToolTip("%s -- %s\nDuplo clique / botao direito: "
                                "estilo, renomear, remover"
                                % (title, layer.customProperty('prm_file', '')
                                   or layer.source().split('?')[0]))
                item.setFlags((item.flags() | Qt.ItemIsUserCheckable
                               | Qt.ItemIsDragEnabled) & ~Qt.ItemIsDropEnabled)
                item.setCheckState(Qt.Checked if self._isVisible(key)
                                   else Qt.Unchecked)
                lst.addItem(item)
        finally:
            lst.blockSignals(False)
        self.actLayerOrder.setChecked(self.layerOrderVisible)
        show = self.layerOrderVisible and lst.count() > 0
        self.layerOrderPanel.setVisible(show)
        if show:
            self.layerOrderPanel.raise_()
            self._sizeLayerOrderPanel()
            self._placePanel(self.layerOrderPanel, 'layer_order',
                             lambda w: QPoint(10, 10))

    def _sizeLayerOrderPanel(self):
        panel, lst = self.layerOrderPanel, self.layerOrderList
        user = self.panelGeom.get('layer_order_size')
        if user:
            panel.resize(int(user[0]), int(user[1]))
            return
        fm = QFontMetrics(lst.font())
        text_w = max((fm.width(lst.item(i).text()) for i in range(lst.count())),
                     default=0)
        lst.setFixedHeight(min(270, lst.count() * (fm.height() + 10) + 10))
        panel.adjustSize()
        lst.setMinimumHeight(40)
        lst.setMaximumHeight(16777215)
        panel.resize(max(200, text_w + 90), panel.height())

    def _onLayerOrderItemChanged(self, item):
        key = item.data(Qt.UserRole)
        if key not in self.layers:
            return
        self._setVisible(key, item.checkState() == Qt.Checked)
        # rebuilding the list from inside its own signal is unsafe -- defer
        QTimer.singleShot(0, self.refreshCanvas)
        self._saveParams()

    def _onLayerOrderRowsMoved(self, *args):
        lst = self.layerOrderList
        order = [lst.item(i).data(Qt.UserRole) for i in range(lst.count())]
        self.layerOrder = order + [k for k in self.layerOrder if k not in order]
        QTimer.singleShot(0, self.refreshCanvas)
        self._saveParams()

    def _layerOrderContextMenu(self, pos):
        lst = self.layerOrderList
        item = lst.itemAt(pos)
        key = item.data(Qt.UserRole) if item is not None else None
        menu = QMenu(self)
        if key:
            menu.addAction('Layer Preferences (simbolo, cor, tamanho, opacidade)...'
                           ).triggered.connect(lambda _=False: self.editLayerStyle(key))
            if key in self.dynDefs:
                menu.addAction('Renomear camada...').triggered.connect(
                    lambda _=False: self.renameLayer(key))
            menu.addAction('Zoom na camada').triggered.connect(
                lambda _=False: self.zoomToLayer(key))
            menu.addSeparator()
            menu.addAction('Remover camada').triggered.connect(
                lambda _=False: self.removeLayer(key))
        else:
            menu.addAction('Ajustar tamanho aos nomes').triggered.connect(
                lambda _=False: self._layerOrderAutoSize())
        menu.addAction('Descarregar Todas').triggered.connect(
            lambda _=False: self.unloadAllLayers())
        menu.exec_(lst.viewport().mapToGlobal(pos))

    def _layerOrderResized(self, size):
        self.panelGeom['layer_order_size'] = [size.width(), size.height()]
        self._saveParams()

    def _layerOrderAutoSize(self):
        self.panelGeom.pop('layer_order_size', None)
        self._updateLayerOrderPanel()
        self._saveParams()

    def setLayerOrderVisible(self, visible):
        self.layerOrderVisible = bool(visible)
        self._updateLayerOrderPanel()
        self._saveParams()

    # ------------------------------------------------------------------
    # Legend
    # ------------------------------------------------------------------
    def _buildLegendPixmap(self, keys):
        font = self.font()
        title_font = self.font()
        title_font.setBold(True)
        fm, tfm = QFontMetrics(font), QFontMetrics(title_font)
        icon, pad, gap = 16, 8, 6
        row_h = max(icon, fm.height()) + 4
        rows = ["%s  (%d)" % (self._title(k), self.layers[k].featureCount())
                for k in keys]
        title = "LEGENDA"
        w = max([tfm.width(title) + 24] +
                [icon + gap + fm.width(r) for r in rows]) + 2 * pad
        h = pad + tfm.height() + 4 + row_h * len(rows) + pad
        pm = QPixmap(w, h)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(150, 150, 150), 1))
        p.setBrush(QColor(255, 255, 255, 225))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 5, 5)
        p.setPen(QColor(40, 40, 40))
        p.setFont(title_font)
        y = pad
        p.drawText(pad, y + tfm.ascent(), title)
        y += tfm.height() + 4
        p.setFont(font)
        for key, text in zip(keys, rows):
            p.drawPixmap(pad, y + (row_h - icon) // 2, self._symbolPixmap(key, icon))
            p.drawText(pad + icon + gap, y + (row_h + fm.ascent() - fm.descent()) // 2,
                       text)
            y += row_h
        p.end()
        return pm

    def _updateLegend(self):
        self.actLegend.setChecked(self.legendVisible)
        keys = self._visibleKeys()
        if not self.legendVisible or not keys:
            self.legend.hide()
            return
        pm = self._buildLegendPixmap(keys)
        self.legend.setPixmap(pm)
        self.legend.resize(pm.size())
        self.legend.show()
        self.legend.raise_()
        self._placePanel(self.legend, 'legend',
                         lambda w: QPoint(self.map_canvas.width() - w.width() - 10, 10))

    def setLegendVisible(self, visible):
        self.legendVisible = bool(visible)
        self._updateLegend()
        self._saveParams()

    def _resetLegendPosition(self):
        self.panelGeom.pop('legend', None)
        self._updateLegend()
        self._saveParams()

    # ------------------------------------------------------------------
    # Panel placement (shared by LAYER ORDER and the legend)
    # ------------------------------------------------------------------
    def _placePanel(self, widget, key, default_pos):
        pos = self.panelGeom.get(key)
        pos = QPoint(int(pos[0]), int(pos[1])) if pos else default_pos(widget)
        widget.move(clamp_to_parent(widget, pos))

    def _panelMoved(self, key, pos):
        self.panelGeom[key] = [pos.x(), pos.y()]
        self._saveParams()

    def resetPanels(self):
        self.panelGeom = {}
        self.layerOrderVisible = self.legendVisible = True
        self.refreshCanvas()
        self._saveParams()

    def _positionLogo(self):
        if self.logoLabel is not None:
            margin = 10
            self.logoLabel.move(margin, max(self.map_canvas.height()
                                            - self.logoLabel.height() - margin, 0))

    def eventFilter(self, obj, event):
        if obj is self.map_canvas and event.type() == QEvent.Resize:
            self._positionLogo()
            if self.layerOrderPanel.isVisible():
                self._placePanel(self.layerOrderPanel, 'layer_order',
                                 lambda w: QPoint(10, 10))
            if self.legend.isVisible():
                self._placePanel(self.legend, 'legend',
                                 lambda w: QPoint(self.map_canvas.width() - w.width() - 10, 10))
        return QMainWindow.eventFilter(self, obj, event)

    # ------------------------------------------------------------------
    # Map tools
    # ------------------------------------------------------------------
    def zoomExtent(self):
        self.map_canvas.zoomToFullExtent()

    def zoomOut(self):
        self.map_canvas.zoomOut()

    def _toolbarContextMenu(self, pos):
        if self.toolbar.actionAt(pos) is self.connect_action:
            self.connectModeMenu.exec_(self.toolbar.mapToGlobal(pos))

    def createPopupMenu(self):
        """No QMainWindow right-click popup ("Map Tools" toolbar toggle) on
        the menu bar or toolbar."""
        return None

    def setConnectMode(self, mode, activate=True):
        """Connect: 'distance' (distance/azimuth) or 'area' (polygon)."""
        self.tool_connect.setMode(mode)
        for m, a in self.connectModeActs.items():
            a.setChecked(m == mode)
        if mode == 'area':
            tip = ('Medir AREA: clique os vertices; direito/duplo clique fecha o '
                   'poligono, Esc apaga. Setinha/botao direito no icone troca o modo.')
            self.connect_action.setText('Connect (area)')
        else:
            tip = ('Medir DISTANCIA/azimute: clique os pontos; direito termina, Esc '
                   'apaga, Ctrl desliga o ima. Setinha/botao direito no icone troca o modo.')
            self.connect_action.setText('Connect (distancia)')
        self.connect_action.setStatusTip(tip)
        self.connect_action.setToolTip(tip)
        if activate:
            self.connect_action.setChecked(True)
            self.map_canvas.setMapTool(self.tool_connect)
            self.statusbar.showMessage(tip, 6000)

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
    def setWorkDir(self):
        """ File > Work Directory...: one folder used both as where the
        "Open file" dialogs start (input_dir) and for outputs (output_dir).
        Kept as two keys in the params/project .json for compatibility. """
        d = QFileDialog.getExistingDirectory(self, "Work Directory",
                                             self.output_dir or self.input_dir)
        if not d:
            return
        self.input_dir = d
        self.output_dir = d
        self._saveParams()
        path = self._workDirProjectPath()
        if path and path != self.currentProjectPath and QMessageBox.question(
                self, "Work Directory",
                "Esta pasta tem um projeto (%s).\nAbrir esse projeto agora?"
                % PROJECT_FILENAME,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes) == QMessageBox.Yes:
            self._openProject(path)

    def setProjectCRS(self):
        dlg = QgsProjectionSelectionDialog(self)
        dlg.setCrs(QgsCoordinateReferenceSystem(self.projectCRS))
        if not dlg.exec_():
            return
        new_crs = dlg.crs()
        if not new_crs.isValid():
            QMessageBox.warning(self, "Project CRS",
                                "CRS invalido, mantendo o anterior.")
            return
        self.projectCRS = new_crs.authid()
        self._applyCRS()
        self._saveParams()
        QMessageBox.information(self, "Project CRS",
            "CRS do projeto definido para: %s\n\n"
            "Vale para os proximos arquivos .txt carregados; camadas ja "
            "carregadas mantem o CRS com que foram lidas." % self.projectCRS)

    def _applyCRS(self):
        """ Push self.projectCRS onto the QGIS project, the map canvas
        (layers in other CRSs are reprojected on the fly) and the status
        bar readout. """
        crs = QgsCoordinateReferenceSystem(self.projectCRS)
        if crs.isValid():
            self.project.setCrs(crs)
            self.map_canvas.setDestinationCrs(crs)
        self.lblCRS.setText(self.projectCRS)

    def colorDialog(self):
        col = QColorDialog.getColor(self.canvasColor, self)
        if col.isValid():
            self.canvasColor = col
            self.map_canvas.setCanvasColor(col)
            self._saveParams()

    def editLayerStyle(self, key):
        """ Layer Preferences for one layer: symbol, color, marker size
        and opacity in a single dialog. Changes are previewed live on the map
        and legend; Cancel puts the previous style back. """
        if key not in self.styles:
            return
        st = self.styles[key]
        original = dict(st)

        dlg = QDialog(self)
        dlg.setWindowTitle("Layer Preferences -- %s" % self._title(key))
        form = QFormLayout(dlg)
        kind = self._geomKind(key)

        color_btn = QPushButton()
        color_btn.setMinimumWidth(80)

        def paint_btn():
            color_btn.setStyleSheet("background-color: %s;" % st['color'].name())

        def pick_color():
            c = QColorDialog.getColor(st['color'], dlg)
            if c.isValid():
                st['color'] = c
                paint_btn()
                fill_shapes()      # icons follow the new color
                preview()
        paint_btn()
        color_btn.clicked.connect(pick_color)

        shape_box = QComboBox()
        shape_box.setIconSize(QSize(16, 16))

        def fill_shapes():
            shape_box.blockSignals(True)
            shape_box.clear()
            for name, label in MARKER_SHAPES:
                icon = QgsSymbolLayerUtils.symbolPreviewIcon(
                    self._shapeSymbol(name, st['color'].name(), 3), QSize(16, 16))
                shape_box.addItem(icon, label, name)
            shape_box.setCurrentIndex(max(0, shape_box.findData(st['shape'])))
            shape_box.blockSignals(False)
        fill_shapes()
        if kind == 'point':
            form.addRow("Simbolo:", shape_box)
        form.addRow("Cor:", color_btn)

        size = QDoubleSpinBox()
        size.setRange(0.5, 20.0)
        size.setSingleStep(0.5)
        size.setDecimals(1)
        size.setSuffix(" mm")
        size.setValue(float(st['size']))
        width = QDoubleSpinBox()
        width.setRange(0.1, 10.0)
        width.setSingleStep(0.1)
        width.setDecimals(1)
        width.setSuffix(" mm")
        width.setValue(float(st.get('width', 0.5)))
        fill_chk = QCheckBox("Preenchido (cor translucida)")
        fill_chk.setChecked(bool(st.get('fill')))
        if kind == 'point':
            form.addRow("Tamanho:", size)
        else:
            form.addRow("Largura da linha:", width)
        if kind == 'polygon':
            form.addRow("Preenchimento:", fill_chk)

        opac_row = QHBoxLayout()
        opac = QSlider(Qt.Horizontal)
        opac.setRange(0, 100)
        opac.setValue(int(round(float(st['opacity']) * 100)))
        opac_lbl = QLabel()
        opac_lbl.setMinimumWidth(40)
        opac_row.addWidget(opac, 1)
        opac_row.addWidget(opac_lbl)
        form.addRow("Opacidade:", opac_row)

        def preview(*_):
            st['shape'] = shape_box.currentData() or st['shape']
            st['size'] = size.value()
            if kind != 'point':
                st['width'] = width.value()
                st['fill'] = fill_chk.isChecked()
            st['opacity'] = opac.value() / 100.0
            opac_lbl.setText("%d%%" % opac.value())
            self._applyStyle(key)
            self._updateLayerOrderPanel()
            self._updateLegend()
        size.valueChanged.connect(preview)
        shape_box.currentIndexChanged.connect(preview)
        width.valueChanged.connect(preview)
        fill_chk.toggled.connect(preview)
        opac.valueChanged.connect(preview)
        opac_lbl.setText("%d%%" % opac.value())

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dlg)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)

        if dlg.exec_() != QDialog.Accepted:
            st.update(original)
        self._rememberGpkg(key)
        self._applyStyle(key)
        self._updateLayerOrderPanel()
        self._updateLegend()
        self._saveParams()

    # ------------------------------------------------------------------
    # Help
    # ------------------------------------------------------------------
    def _showHtmlDialog(self, title, html, width=650, height=500):
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(width, height)
        layout = QVBoxLayout(dlg)
        text = QTextEdit(dlg)
        text.setReadOnly(True)
        text.setHtml(html)
        layout.addWidget(text)
        close_btn = QPushButton("Close", dlg)
        close_btn.clicked.connect(dlg.close)
        layout.addWidget(close_btn)
        dlg.exec_()

    def showHelp(self):
        self._showHtmlDialog("Manual", HELP_HTML)

    def showAbout(self):
        QMessageBox.about(self, "About",
            "%s %s\n\n"
            "Map viewer for PRM/OBN receivers and GPKG layers, "
            "derived from the OBN Design app." % (APP_NAME, APP_VERSION))

    # ------------------------------------------------------------------
    # Settings / project files.
    # The same dict (_buildParamsDict) is written to the app's own
    # params file (next to prmMenu.py, restored at every start) and to
    # the project .json files of File > Save Project (As) / Open Project.
    # Keys: input_dir, output_dir, project_crs, canvas_color,
    # view_statusbar and, per layer, <key>_color / <key>_size /
    # <key>_opacity / view_<key>_layer. Layers themselves are NOT saved --
    # reload them from the Load layers menu after opening a project.
    # ------------------------------------------------------------------
    def _paramsFilePath(self):
        return os.path.join(APP_DIR, PARAMS_FILENAME)

    def _buildParamsDict(self):
        params = {
            'input_dir': self.input_dir,
            'output_dir': self.output_dir,
            'project_crs': self.projectCRS,
            'canvas_color': self.canvasColor.name(),
            'view_statusbar': self.viewStatusbar,
            'layer_order': list(self.layerOrder),
            'layer_order_visible': self.layerOrderVisible,
            'legend_visible': self.legendVisible,
            'panel_geometry': dict(self.panelGeom),
            'gpkg_styles': dict(self.gpkgStyles),
        }
        for key in LAYER_DEFS:
            st = self.styles[key]
            params[key + '_color'] = st['color'].name()
            params[key + '_size'] = st['size']
            params[key + '_opacity'] = st['opacity']
            params[key + '_shape'] = st['shape']
            params['view_%s_layer' % key] = self._isVisible(key)
        return params

    def _applyParams(self, params):
        """ Set the in-memory state from a params dict; anything missing
        or invalid keeps its current value. Doesn't touch the widgets --
        call _syncUIFromState() afterwards once the UI exists. """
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
        crs = params.get('project_crs')
        if isinstance(crs, str) and QgsCoordinateReferenceSystem(crs).isValid():
            self.projectCRS = crs
        self.canvasColor = _color('canvas_color', self.canvasColor)
        self.viewStatusbar = bool(params.get('view_statusbar', self.viewStatusbar))
        order = params.get('layer_order')
        if isinstance(order, list):
            order = [k for k in order if k in LAYER_DEFS]
            self.layerOrder = order + [k for k in LAYER_DEFS if k not in order]
        self.layerOrderVisible = bool(params.get('layer_order_visible',
                                                 self.layerOrderVisible))
        self.legendVisible = bool(params.get('legend_visible', self.legendVisible))
        geom = params.get('panel_geometry')
        if isinstance(geom, dict):
            self.panelGeom = {k: v for k, v in geom.items()
                              if isinstance(v, list) and len(v) == 2
                              and all(isinstance(n, (int, float)) for n in v)}
        gs = params.get('gpkg_styles')
        if isinstance(gs, dict):
            self.gpkgStyles = {k: v for k, v in gs.items() if isinstance(v, dict)}
        for key in LAYER_DEFS:
            st = self.styles[key]
            st['color'] = _color(key + '_color', st['color'])
            st['size'] = _number(key + '_size', st['size'])
            st['opacity'] = _number(key + '_opacity', st['opacity'])
            shape = params.get(key + '_shape')
            if shape in dict(MARKER_SHAPES):
                st['shape'] = shape

    def _syncUIFromState(self):
        """ Push the in-memory state onto the widgets (statusbar, canvas
        color, CRS, layer styles) and redraw -- used at startup and by
        File > Open/New Project. """
        self.viewStatAct.setChecked(self.viewStatusbar)
        self.statusbar.setVisible(self.viewStatusbar)
        self.map_canvas.setCanvasColor(self.canvasColor)
        self._applyCRS()
        for key in self.layers:
            self._applyStyle(key)
        self.refreshCanvas()

    def _loadParams(self):
        try:
            with open(self._paramsFilePath(), 'r') as f:
                self._applyParams(json.load(f))
        except (OSError, ValueError):
            pass

    def _writeJson(self, path, params):
        with open(path, 'w') as f:
            json.dump(params, f, indent=2)

    def _saveParams(self):
        """ Persist the settings to the app's params file and, if a
        project is open, to that project's .json too -- so a change made
        while a project is open isn't left only in the app's defaults. """
        params = self._buildParamsDict()
        try:
            self._writeJson(self._paramsFilePath(), params)
        except OSError as e:
            self.statusbar.showMessage('Could not save settings: %s' % e, 5000)
        if self.currentProjectPath:
            try:
                self._writeJson(self.currentProjectPath, params)
            except OSError as e:
                QMessageBox.warning(self, "Project",
                    "A opcao foi alterada para esta sessao, mas nao foi "
                    "possivel atualizar o projeto aberto (%s): %s"
                    % (self.currentProjectPath, e))

    def newProject(self):
        reply = QMessageBox.question(self, "New Project",
            "Start a new project?\n\nEvery layer currently on the map will "
            "be unloaded, and all settings (folder, CRS, Preferences, View) "
            "will go back to their defaults. Anything not already written "
            "to a project file (Save Project) will be lost. Files on disk "
            "are not touched.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if reply != QMessageBox.Yes:
            return
        for key in list(self.layers):
            self._unloadLayer(key)
        self.currentProjectPath = None
        self._applyParams(self._factoryDefaultParams)
        self._syncUIFromState()
        self._saveParams()
        self._updateTitle()
        QMessageBox.information(self, "New Project",
            "New project started -- settings reset to their defaults. Use "
            "File > Work Directory... to choose where to read/write this "
            "project's files.")

    def saveProject(self):
        """ File > Save Project: write straight to the open project file;
        with no project open yet, behaves like Save Project As. """
        if not self.currentProjectPath:
            self.saveProjectAs()
            return
        try:
            self._writeJson(self.currentProjectPath, self._buildParamsDict())
        except OSError as e:
            QMessageBox.warning(self, "Save Project",
                "Could not save project (%s): %s" % (self.currentProjectPath, e))
            return
        self.statusbar.showMessage("Project saved: %s"
                                   % self.currentProjectPath, 4000)

    def saveProjectAs(self):
        default_dir = self.output_dir or self.input_dir or APP_DIR
        path, _ = QFileDialog.getSaveFileName(self, "Save Project As",
            os.path.join(default_dir, PROJECT_FILENAME), "JSON (*.json)",
            options=QFileDialog.DontUseNativeDialog)
        if not path:
            return
        if not path.lower().endswith('.json'):
            path += '.json'
        try:
            self._writeJson(path, self._buildParamsDict())
        except OSError as e:
            QMessageBox.warning(self, "Save Project",
                                "Could not save project (%s): %s" % (path, e))
            return
        self.currentProjectPath = path
        self._updateTitle()
        QMessageBox.information(self, "Save Project",
                                "Project saved to:\n%s" % path)

    def openProjectFile(self):
        """ File > Open Project: apply the settings saved in a project
        .json. Layers are not stored there -- reload them from Layers. """
        default_dir = self.output_dir or self.input_dir or APP_DIR
        path, _ = QFileDialog.getOpenFileName(self, "Open Project",
            default_dir, "JSON (*.json)",
            options=QFileDialog.DontUseNativeDialog)
        if path:
            self._openProject(path)

    def _workDirProjectPath(self):
        """Path of PROJECT_FILENAME in the Work Directory, if it exists."""
        path = os.path.join(self.input_dir, PROJECT_FILENAME)
        return path if os.path.isfile(path) else None

    def _openProject(self, path, quiet=False):
        """ Apply a project .json and make it the open project (later
        changes are saved back to it). quiet=True (startup): report in the
        status bar instead of a dialog. """
        try:
            with open(path, 'r') as f:
                params = json.load(f)
            if not isinstance(params, dict):
                raise ValueError("not a project file")
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Open Project",
                                "Could not read project (%s): %s" % (path, e))
            return False
        self._applyParams(params)
        self.currentProjectPath = path
        self._syncUIFromState()
        self._saveParams()
        self._updateTitle()
        if quiet:
            self.statusbar.showMessage("Project opened from Work Directory: %s"
                                       % path, 8000)
        else:
            QMessageBox.information(self, "Open Project",
                                    "Project loaded from:\n%s" % path)
        return True

    def showProjectInfo(self):
        """ File > Show Project Info: read-only dump of the current
        settings and loaded layers. """
        p = self._buildParamsDict()
        lines = ["<h3>Project file</h3>"]
        if self.currentProjectPath:
            lines.append("<p><b>%s</b></p>" % self.currentProjectPath)
        else:
            lines.append("<p>(none -- using the app's own default settings)</p>")
        lines.append("<h3>Folder / CRS</h3>")
        lines.append("<p>Work directory: %s<br>Project CRS: %s<br>"
                     "Canvas color: %s</p>"
                     % (p['input_dir'], p['project_crs'], p['canvas_color']))
        lines.append("<h3>Layers</h3><p>")
        rows = []
        for key, d in LAYER_DEFS.items():
            layer = self.layers.get(key)
            loaded = ("loaded (%d features, %s), %s"
                      % (layer.featureCount(), layer.crs().authid(),
                         "visible" if p['view_%s_layer' % key] else "hidden")
                      if layer else "not loaded")
            rows.append("<b>%s</b>: %s %s, size %.1f, opacity %.2f -- %s"
                        % (d['title'], dict(MARKER_SHAPES)[p[key + '_shape']],
                           p[key + '_color'], p[key + '_size'],
                           p[key + '_opacity'], loaded))
        for key, d in self.dynDefs.items():
            st, layer = self.styles[key], self.layers[key]
            rows.append("<b>%s</b> (GPKG, %s): %s, %s -- %d features, %s, %s"
                        % (d['title'], d['geom'], os.path.basename(d['file']),
                           st['color'].name(), layer.featureCount(),
                           layer.crs().authid(),
                           "visible" if self._isVisible(key) else "hidden"))
        lines.append("<br>".join(rows) + "</p>")
        lines.append("<p>Layer order (topo primeiro): %s</p>" % " &gt; ".join(
            self._title(k) for k in self.layerOrder))
        self._showHtmlDialog("Project Info", "".join(lines), 600, 400)

    def _updateTitle(self):
        title = "%s %s" % (APP_NAME, APP_VERSION)
        if self.currentProjectPath:
            title += " -- %s" % os.path.basename(self.currentProjectPath)
        self.setWindowTitle(title)

    def closeEvent(self, event):
        self._saveParams()
        event.accept()
