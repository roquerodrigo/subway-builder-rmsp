# RMSP — São Paulo para Subway Builder

[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-db61a2?logo=githubsponsors&logoColor=white&style=for-the-badge)](https://github.com/sponsors/roquerodrigo)

Gera uma cidade jogável da **Região Metropolitana de São Paulo inteira** (capital + ABC +
Guarulhos + Osasco/Barueri + Mogi + periferia) para o jogo
[Subway Builder](https://www.subwaybuilder.com). O bbox cobre todo o extent da Pesquisa OD
(~157 × 101 km), para que nenhuma zona de demanda fique fora do mapa.

A cidade traz ruas, prédios 3D, parques, água (represas Billings/Guarapiranga, rios
Tietê/Pinheiros), aeroportos com nome (Congonhas, Guarulhos, Campo de Marte), a malha de
pedestres por onde os passageiros caminham até as estações e **demanda de passageiros real**
da Pesquisa Origem-Destino do Metrô-SP.

**Requer Subway Builder 1.8.0 ou mais novo.** O mapa é instalado como um mod mínimo, que só
registra a cidade; os arquivos ficam na pasta de dados do jogo, que os serve sozinho — não é
preciso Railyard.

```
subway-builder-rmsp/
├── src/rmsp/             # gerador (pacote Python, CLI `rmsp`)
│   ├── config.py         #   Settings: bbox, zoom, knobs, URLs, paths  (fonte única)
│   ├── cli.py            #   comandos: sources generate walkgraph demand specials routes validate install bundle all
│   ├── sources.py        #   download do PBF (Geofabrik) + clip no bbox (osmium)
│   ├── generate.py       #   arquivos não-demanda via depot (ruas/prédios/água/aeroportos/PMTiles)
│   ├── map_generator.py  #   ajustes do depot às camadas que o jogo 1.8 lê
│   ├── building_index.py #   ids e alturas dos prédios no índice
│   ├── tile_layers.py    #   camadas parks/airports e rótulos de aeroporto nos tiles
│   ├── building_tags.py  #   tags OSM dos prédios (nome, tipo, endereço…) pelo id do índice
│   ├── coastline.py      #   água do mapa esquemático (coastline.geojson)
│   ├── terrain.py        #   relevo 3D (terrain_dem.pmtiles)
│   ├── preview.py        #   preview da cidade na tela de novo jogo (preview.webp)
│   ├── walk_graph.py     #   malha de pedestres (walk_graph.bin.gz) a partir do OSM
│   ├── demand.py         #   baixa o demand_data da release do subway-builder-rmsp-demand-data
│   ├── specials.py       #   pontos de demanda especial (aeroportos por padrão) via depot
│   ├── routing.py        #   OSRM (rota viária dos pops)
│   ├── game_mod.py       #   o mod mínimo que registra a cidade
│   ├── publish.py        #   instala no jogo / empacota o .zip da release
│   └── validate.py · external.py · geojson.py · demand_filter.py
├── tests/                # pytest (funções puras)
└── data/                 # gitignored: sources/ build/ tiles/ (gerado em runtime)
```

## Instalar no jogo

1. Baixe o `RMSP-<versão>.zip` da [última release](https://github.com/roquerodrigo/subway-builder-rmsp/releases/latest).
2. Extraia o conteúdo na **pasta de dados do jogo**, mantendo as pastas `mods/` e `cities/`:
   - macOS: `~/Library/Application Support/metro-maker4`
   - Windows: `%APPDATA%\metro-maker4`
   - Linux: `~/.config/metro-maker4`
3. Abra o jogo e **ative o mod São Paulo (RMSP)** no gerenciador de mods (o jogo instala mods
   novos desativados); depois de reiniciar, escolha **Selecionar cidade → 🇧🇷 → São
   Paulo**.

Se você instalou uma versão anterior pelo Railyard, desinstale-a por lá antes: as duas
registrariam a mesma cidade. Saves antigos continuam abrindo.

## Pré-requisitos (para gerar o mapa)

Os arquivos não-demanda são gerados pela biblioteca oficial
[`depot`](https://github.com/Subway-Builder-Modded/depot) (instalada via `uv sync`),
que chama várias ferramentas de linha de comando — todas precisam estar no `PATH`:

```bash
brew install osmium-tool tippecanoe pmtiles osrm-backend gdal jq sqlite node openjdk uv
npm install -g mapshaper
curl -L -o ~/.local/bin/planetiler.jar \
  "$(gh api repos/onthegomap/planetiler/releases/latest \
     --jq '.assets[]|select(.name=="planetiler.jar").browser_download_url')"

uv sync
```

> O `depot.MapGen` valida essas ferramentas no construtor e **falha** se alguma faltar.
> O pré-filtro de prédios (`generate.py`) descarta as estruturas menores que ~100 m² antes do
> mapshaper: a Overture entrega ~7 M estruturas para a metrópole e o mapshaper estoura a memória
> com todas. A geração completa dos tiles da RMSP leva ~30 min.

## Uso

Pipeline completo (baixa fontes, gera tudo e valida), depois instalar ou empacotar:

```bash
uv run rmsp all
uv run rmsp install                 # copia o mod e os arquivos para a pasta de dados do jogo
uv run rmsp bundle --version X.Y.Z  # gera dist/RMSP-X.Y.Z.zip para a release
```

Ou passo a passo:

```bash
uv run rmsp sources     # baixa o PBF (Geofabrik) e recorta no bbox
uv run rmsp generate    # depot + relevo, água do esquemático, tags dos prédios e preview -> data/build + data/tiles
uv run rmsp walkgraph   # malha de pedestres -> data/build/walk_graph.bin.gz
uv run rmsp demand      # baixa o demand_data.json da release do subway-builder-rmsp-demand-data
uv run rmsp specials    # injeta os aeroportos (ou todos os POIs com RMSP_SPECIAL_DEMAND=1)
uv run rmsp routes      # OSRM: tempo e distância de carro, descarta trajetos < 1 km
uv run rmsp validate    # confere os arquivos contra o formato que o jogo lê
```

`uv run rmsp debug` reabre o jogo com DevTools, porta do DevTools Protocol e o servidor de
controle do jogo, gravando o console em `logs/`.

## Pipeline de dados

### Fontes baixadas

| Fonte | O que fornece | Onde |
|---|---|---|
| **Geofabrik Sudeste** (OSM PBF, ~1,5 GB) | ruas, água, aeroportos, rótulos, malha de pedestres e grafo OSRM | `sources` |
| **Overture Maps** (prédios) | pegadas e alturas dos prédios (baixado pelo `depot`) | `generate` |
| **Demanda** ([demand-data](https://github.com/roquerodrigo/subway-builder-rmsp-demand-data)) | `demand_data.json` pronto (Pesquisa OD 2023 + CNEFE/Censo + GeoSampa) | `demand` |

### O que vai para o jogo

Tudo fica em `cities/data/RMSP/`, com os nomes que o jogo procura:

| Arquivo | Conteúdo |
|---|---|
| `demand_data.json.gz` | pontos e grupos de passageiros (Σ residents == Σ jobs == Σ pop.size) |
| `buildings_index.bin.gz` | prédios para colisão, com alturas e ids — um prédio demolido pela obra some do mapa 3D e não volta a colidir |
| `building_tags.json.gz` | tags OSM dos prédios (nome, tipo, amenity, loja, endereço, marca…), pelo mesmo id — os mods as leem pela API de prédios do jogo |
| `coastline.geojson.gz` | represas, rios e mar desenhados atrás das linhas no mapa esquemático |
| `walk_graph.bin.gz` | malha de pedestres: o jogo leva os passageiros pelas ruas até as estações (sem ela, a caminhada seria em linha reta) |
| `roads.geojson.gz`, `runways_taxiways.geojson.gz` | ruas e pistas |
| `ocean_depth_index.json.gz` | profundidade das represas para construir sob a água |
| `terrain_dem.pmtiles` | relevo (Terrarium, zoom 6–13): com o terreno 3D ligado nas configurações, o mapa ganha a Serra do Mar, a Cantareira e o sombreamento do relevo |
| `tiles.pmtiles` | mapa base com as camadas do jogo: prédios (com `id`), `parks`, `airports` (com rótulos), `commercial`, água, rótulos de cidade/bairro |

O `preview.webp` vai embutido no mod: é o mapa escuro da região com o contorno da RMSP que
aparece ao escolher São Paulo na tela de novo jogo.

### Demanda

A demanda de commuters é modelada no projeto
[subway-builder-rmsp-demand-data](https://github.com/roquerodrigo/subway-builder-rmsp-demand-data)
e baixada pronta da release, no pacote com **100% das viagens observadas** (35,7 milhões de
viagens/dia; 28,1 milhões depois do descarte dos trajetos curtos). Sobre ela o RMSP:

- **`specials`** — injeta os **aeroportos** (Guarulhos, Congonhas, Campo de Marte) como pontos
  `AIR_*`, que o jogo trata com horários próprios; a demanda publicada não os tem. Com
  `RMSP_SPECIAL_DEMAND=1`, injeta todos os POIs curados de `specials.py` (universidades,
  shoppings, parques, estádios, hospitais…), ligados à população por gravidade.
- **`routes`** — roteia cada commute na malha viária (OSRM, em paralelo) para obter
  `drivingSeconds`/`drivingDistance` reais e **descarta os trajetos de carro < 1 km**. O jogo 1.8
  não lê mais o `drivingPath` dos grupos, então nenhuma geometria é gravada.

### Variáveis de ambiente

| Var | Default | Efeito |
|---|---|---|
| `RMSP_DEMAND_URL` | release v4.0.0-rc.1, pacote 100% | pacote de demanda baixado pelo `demand` (zip de um dimensionamento ou `demand_data.json.gz`) |
| `RMSP_AIRPORT_DEMAND` | `1` | injeta a demanda dos aeroportos |
| `RMSP_SPECIAL_DEMAND` | `0` | injeta todos os POIs de demanda especial |
| `RMSP_MIN_DRIVING_DISTANCE_M` | `1000` | descarta commutes de carro abaixo disso (0 desliga) |
| `RMSP_ROUTE_STRAIGHT_LINE` | `0` | distância em linha reta entre os pontos (pula o OSRM) |
| `RMSP_WALK_GRAPH_MIN_COMPONENT_NODES` | `100` | descarta ilhas menores da malha de pedestres |
| `RMSP_DIFFICULTY` | `hard` | dificuldade mostrada na seleção de cidade |
| `RMSP_MAXZOOM` | `15` | zoom máximo das tiles (detalhe) |
| `RMSP_BUILD_WORKERS` | `0` (auto) | nº de processos nas passadas por-feature do build |
| `RMSP_GAME_DATA_DIR` | pasta do macOS | destino do `rmsp install` |

A lista completa, com os defaults, está em [`.env.example`](.env.example).

## Notas técnicas

- **Mod mínimo**: o jogo 1.8 serve sozinho os arquivos e os tiles de
  `cities/data/<CÓDIGO>/` para qualquer cidade registrada; o mod só chama `registerCity`
  (nome, visão inicial, população, país, dificuldade e o preview da tela de novo jogo); o
  filtro do país o jogo cria sozinho. O jogo só traz a bandeira de alguns países e mostra os outros pela
  sigla, então o mod troca a sigla "BR" pela bandeira do Brasil.
- **Prédios**: o campo de fundação do índice é a **profundidade de fundação** (subsolos) que o
  jogo lê ao tunelar sob prédios — não os andares acima. Os ids são numerados no pré-filtro e
  compartilhados entre o índice e os tiles.
- **Ferramentas externas**: osmium e osrm-\* são binários nativos (Homebrew), chamados por
  `src/rmsp/external.py`; o `depot` usa as suas próprias (ver Pré-requisitos).

Inspirado no ecossistema [Subway Builder Modded](https://github.com/Subway-Builder-Modded).

## Apoie o projeto

Este projeto é desenvolvido e mantido em tempo pessoal. Se for útil para você, considere [patrocinar o trabalho](https://github.com/sponsors/roquerodrigo) — é o que mantém o desenvolvimento, os testes e as publicações acontecendo.

## Licença

**GPL v3** (ver [`LICENSE`](LICENSE)). O projeto depende da biblioteca
[`depot`](https://github.com/Subway-Builder-Modded/depot), licenciada sob GPL v3, então
o conjunto é distribuído sob os mesmos termos.
