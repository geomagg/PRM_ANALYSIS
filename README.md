# OBN Design Template (Nodes + Obstacles)

Ponto de partida minimo para um novo projeto em **PyQt5 + PyQGIS**, derivado
do app "OBN Design" (mapMenu.py original). Mantem apenas o essencial do mapa
e das ferramentas de navegacao, com duas camadas de pontos: **Nodes** e
**Obstacles** (obstrucoes).

## O que tem aqui

| Arquivo | Descricao |
|---|---|
| `prm` | Script de entrada (`#!/usr/bin/python3`) -- inicializa o QGIS e chama `Map.py` |
| `Map.py` | Cria a `QgsApplication`, instancia `MainWindow` e roda o loop do Qt |
| `prmMenu.py` | Janela principal -- canvas do mapa, menus, toolbar, carregamento das camadas Nodes/Obstacles |
| `map_tool.py` | Ferramentas de mapa reutilizaveis: `ConnectTool` (distancia/azimute), `infoTool` (identificar feicao), `RectSelectTool`/`CircleSelectTool`/`PointPickTool`/`MoveSelectionTool` (prontas para quando o projeto precisar de selecao/edicao de pontos -- nao usadas no template ainda) |
| `icons.py` / `icons.qrc` | Recursos Qt compilados (icones do menu/toolbar) -- `icons.qrc` e a fonte, `icons.py` e o resultado de `pyrcc5 icons.qrc -o icons.py` |
| `*.png` | Icones-fonte usados no `icons.qrc` (guardados para o caso de precisar recompilar `icons.py`) |
| `nodes.txt` | Exemplo de arquivo de nodes (formato .txt) |
| `obstacles.txt` | Exemplo de arquivo de obstrucoes (formato .txt) |
| `prm.spec` | Spec do PyInstaller, para empacotar como executavel standalone |

## Como rodar

Requer PyQt5 e PyQGIS instalados (mesmo ambiente do app OBN Design original).

```bash
./prm      # ou simplesmente `prm`, com o alias do ~/.bashrc
# ou
python3 -c "from qgis.core import QgsApplication; from Map import Map; app = QgsApplication([], True); Map(app); app.exitQgis()"
```

## Camadas

Ambas sao camadas de **pontos**, carregaveis via **Layers > Shapefiles**
(qualquer formato que o OGR leia) ou **Layers > txt files** (texto
delimitado por espacos/tabs, com uma linha de cabecalho):

- **nodes.txt**: colunas `x y s l` (X, Y, station, line) -- mesmo formato do
  app OBN Design original.
- **obstacles.txt**: colunas `x y name` (X, Y, e um identificador opcional,
  ex.: nome da plataforma/ancora). Qualquer coluna extra alem de X/Y e
  detectada automaticamente e fica disponivel como atributo (visivel com a
  ferramenta **Info** da toolbar).

Nodes sao desenhados como circulos azuis, Obstacles como triangulos
vermelhos (cores/tamanhos ajustaveis em **Preferences**).

## Persistencia

Um pequeno arquivo `template_params.json` (criado ao lado de `prmMenu.py`
na primeira vez que algo e alterado em Preferences/View) guarda a pasta de
entrada/saida, cores/tamanhos das camadas e quais camadas ficam marcadas em
**View** -- para que a janela reabra do jeito que foi deixada. E seguro
apagar esse arquivo a qualquer momento; o app volta aos padroes.

## Como estender

As camadas sao definidas por dados: cada entrada do dicionario `LAYER_DEFS`
em `prmMenu.py` ganha automaticamente seus itens em **Layers > Shapefiles**,
**Layers > txt files**, **View** e **Preferences** (cor/tamanho), alem da
persistencia em `template_params.json`. Para adicionar uma nova camada de
pontos (por exemplo, "shots"), basta uma linha:

```python
'shots': dict(title='Shots', icon=':/icons/shot.png', shape='square',
              color='#00aa00', size=2, opacity=1.0),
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
