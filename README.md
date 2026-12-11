# PRM analysis 1.0

Visualizador de mapa em **PyQt5 + PyQGIS**, derivado do app "OBN Design"
(mapMenu.py original) e do nodesqc: **PRM receivers** e **OBN receivers**
(ascii) e quantas camadas GPKG forem necessarias, com Layer Order, legenda,
snapshots e projetos.

## O que tem aqui

| Arquivo | Descricao |
|---|---|
| `prm` | Script de entrada (`#!/usr/bin/python3`) -- inicializa o QGIS e chama `Map.py` |
| `Map.py` | Cria a `QgsApplication`, instancia `MainWindow` e roda o loop do Qt |
| `prmMenu.py` | Janela principal -- canvas do mapa, menus, toolbar, carregamento das camadas |
| `snapshots.py` | Snapshots do mapa (PNG em `SNAPSHOTS/`) e o visualizador: ver, reordenar, comparar, renomear, apagar |
| `map_panels.py` | Caixas flutuantes sobre o mapa (Layer Order e Legenda): mover, esticar, fechar |
| `map_tool.py` | Ferramentas de mapa reutilizaveis: `ConnectTool` (distancia/azimute), `infoTool` (identificar feicao), `RectSelectTool`/`CircleSelectTool`/`PointPickTool`/`MoveSelectionTool` (prontas para quando o projeto precisar de selecao/edicao de pontos -- nao usadas no template ainda) |
| `icons.py` / `icons.qrc` | Recursos Qt compilados (icones do menu/toolbar) -- `icons.qrc` e a fonte, `icons.py` e o resultado de `pyrcc5 icons.qrc -o icons.py` |
| `coppe.png` | Logo COPPE/UFRJ desenhado no canto inferior esquerdo do mapa (compilado no `icons.py`; aparece tambem nos snapshots) |
| `*.png` | Icones-fonte usados no `icons.qrc` (guardados para o caso de precisar recompilar `icons.py`) |
| `nodes.txt` | Exemplo no formato `x y s l` (OBN receivers) |
| `obstacles.txt` | Exemplo antigo (`x y name`), nao usado mais pelo menu |
| `prm.spec` | Spec do PyInstaller, para empacotar como executavel standalone |

## Como rodar

Requer PyQt5 e PyQGIS instalados (mesmo ambiente do app OBN Design original).

```bash
./prm      # ou simplesmente `prm`, com o alias do ~/.bashrc
# ou
python3 -c "from qgis.core import QgsApplication; from Map import Map; app = QgsApplication([], True); Map(app); app.exitQgis()"
```

## Camadas

Carregadas pelo menu **Load layers** (mesma organizacao do nodesqc):

- **Input GPKG layers...** (Ctrl+S): quantas camadas quiser, de GeoPackage,
  shapefile ou qualquer formato que o OGR leia (pontos, linhas ou
  poligonos; da para escolher varios arquivos de uma vez, e cada tabela
  de um .gpkg vira uma camada). Para cada camada o programa **pede um
  nome (apelido)**, sugerindo o nome do arquivo (e da tabela). A camada
  entra no topo do Layer Order; carregar de novo nao substitui as
  anteriores. Botao direito no Layer Order > **Renomear camada...** muda o
  apelido depois. Nome e estilo ficam lembrados (`gpkg_styles` nas
  configuracoes/projeto) para a proxima vez que o mesmo arquivo/tabela
  for carregado.
- **New ascii layers**: **PRM receivers** e **OBN receivers** -- texto
  delimitado por espacos/tabs.

Formatos dos .txt:

- **OBN receivers**: com cabecalho, colunas `x y s l` (X, Y, station,
  line) -- mesmo formato do app OBN Design original (ver `nodes.txt`).
- **PRM receivers** (`coord.txt`, **sem cabecalho**): colunas
  `x y z ANO DIA HORA MIN SEG`, com DIA = dia juliano. Vira uma camada em
  memoria com esses campos e mais um `data_hora` calculado
  (ex.: `2026 118 16 0 0` -> `2026-04-28 16:00:00`), visivel no **Info**.
  O layout fica em `txt_columns`/`txt_datetime` no `LAYER_DEFS`.
Qualquer coluna extra alem de X/Y e detectada automaticamente e fica
disponivel como atributo (visivel com a ferramenta **Info** da toolbar).

PRM receivers sao desenhados como quadrados verdes e OBN receivers como
losangos laranja (simbolo/cor/tamanho/opacidade ajustaveis no Layer Order
ou em **Preferences > Layer Preferences**). Nodes/obstaculos em GPKG entram
pelo **Input GPKG layers**.

## Layer Order e Legenda (mesmo esquema do nodesqc)

- **LAYER ORDER** -- caixa sobre o mapa (canto superior esquerdo). Arraste
  pelo titulo para mover e pelo canto inferior direito para esticar. O
  checkbox liga/desliga a camada; arrastar as linhas muda a ordem de
  desenho (a de cima fica por cima). Duplo clique ou botao direito >
  **Layer Preferences**: simbolo (circulo, quadrado, losango, triangulo,
  estrela, cruz, xis...), cor, tamanho e opacidade, com previa ao vivo
  (Cancel desfaz). Botao direito tambem tem **Zoom na camada**, **Remover
  camada** (tira do mapa, nao apaga o arquivo) e **Descarregar Todas**.
- **Legenda** -- caixa sobre o mapa (canto superior direito) com simbolo,
  nome e numero de pontos das camadas visiveis, na ordem do Layer Order.
  Arraste para mover; duplo clique volta ao canto.
- O x fecha cada caixa; reabra em **View > Layer Order panel** / **View >
  Legend**. **View > Reset panel positions** devolve as duas aos cantos.
- Ordem, posicoes, tamanho e visibilidade das caixas sao salvos junto com
  as demais configuracoes (e no projeto, se houver um aberto).
- O codigo dos paineis fica em `map_panels.py`.

## Connect: distancia e area (mesmo esquema do nodesqc)

O botao **Connect** (Ctrl+6) tem dois modos, escolhidos na setinha ao lado
do icone ou com o botao direito sobre ele:

- **Medir distancia / azimute** -- clique os pontos; a distancia e o
  azimute do trecho aparecem ao vivo ao lado do cursor, com o total
  acumulado quando ha varios pontos.
- **Medir area de poligono** -- clique os vertices; area (m2 / ha / km2) e
  perimetro aparecem ao vivo, com o poligono desenhado.

Botao direito ou duplo clique termina/fecha (a medida fica no mapa ate o
proximo clique); **Esc** apaga; **Backspace** desfaz o ultimo ponto. O
cursor gruda (ima) em pontos de camadas visiveis a menos de 12 px -- segure
**Ctrl** para desligar. Os resultados tambem vao para a barra de status.
A ferramenta e a `MeasureTool` em `map_tool.py`.

## Snapshots (mesmo esquema do nodesqc)

Dois botoes no fim da barra de ferramentas:

- **Snapshot** (camera, Ctrl+7) -- salva o mapa exatamente como esta na
  tela (com LAYER ORDER e legenda) em PNG na pasta `SNAPSHOTS` da Work
  Directory. O nome vem do arquivo da camada visivel no topo (ex.:
  `coord.png`, `coord_2.png`...).
- **Snapshots** (rolo, Ctrl+8; tambem em **Load layers > Snapshots (Ver /
  Comparar / Renomear / Apagar)...**) -- lista com previa; arraste para
  reordenar; selecione 2 ou mais para **Comparar** (alternar com
  espaco/setas/1-9, ou **Grade** com G); **Renomear** (ou duplo clique);
  **Apagar** (ou tecla Delete); abrir no visualizador do sistema ou abrir a
  pasta.

## Persistencia

Um pequeno arquivo `template_params.json` (criado ao lado de `prmMenu.py`
na primeira vez que algo e alterado) guarda a Work Directory, o CRS, os
estilos das camadas, a ordem do Layer Order e a posicao/visibilidade das
caixas -- para que a janela reabra do jeito que foi deixada. Cada camada e
ligada/desligada no checkbox do **Layer Order** (o menu View so cuida da
barra de status e das caixas). E seguro
apagar esse arquivo a qualquer momento; o app volta aos padroes.

Pelo menu **File** da para guardar essas mesmas configuracoes (pasta de
trabalho, CRS, cores/tamanhos, View) num arquivo `.json` de projeto:
**New Project** (Ctrl+N), **Save Project** (Ctrl+Shift+S), **Save Project
As...**, **Open Project...** e **Show Project Info...** -- mesmo esquema do
nodesqc. Enquanto um projeto esta aberto, cada alteracao tambem e gravada
no `.json` dele. Se a **Work Directory** tiver um `prm_project.json`, ele e aberto
automaticamente quando o PRM inicia (e, ao trocar de Work Directory para
uma pasta que tenha um, o app pergunta se deve abri-lo); salve com esse
nome (sugerido pelo Save Project As) para isso funcionar. As configuracoes
gerais do app continuam em `template_params.json`, na pasta do programa --
e e por ele que o PRM sabe qual e a Work Directory ao iniciar.
As camadas em si nao vao para o projeto: depois de abrir,
recarregue-as pelo menu **Load layers**. **Work Directory...** e **Set Project
CRS...** (CRS do mapa e das coordenadas dos `.txt`, padrao EPSG:31983)
tambem ficam no File.

## Como estender

As camadas sao definidas por dados: cada entrada do dicionario `LAYER_DEFS`
em `prmMenu.py` ganha automaticamente seus itens em **Load layers > New ascii
layers** (campo `formats`), **View** e
**Preferences** (cor/tamanho), alem da
persistencia em `template_params.json`. Para adicionar uma nova camada de
pontos (por exemplo, "shots"), basta uma linha:

```python
'shots': dict(title='Shots', icon=':/icons/shot.png', shape='cross',
              color='#00aa00', size=2, opacity=1.0,
              formats=('gpkg', 'txt'), group='shots'),
```

A ordem das entradas e a ordem de desenho (a primeira fica por cima).
Camadas de poligono/linha ou com comportamento especial ainda precisam de
codigo proprio -- use `loadLayer()` / `_applyStyle()` como ponto de partida.

Funcionalidades do app original **nao** trazidas para ca (adicione de volta
apenas o que o novo projeto realmente precisar, reaproveitando o codigo do
`mapMenu.py` original como referencia): Design > Generate Nodes/Shots,
Computations (Fold Map, Azimuth Map, Fold Rose, Survey Report), CMP cache,
Edit (Select/Delete/Move pontos), camadas de poligono (pol2/polshot/halo),
raster de batimetria, logo overlay.
