# Território 3D

Plataforma 3D de inteligência territorial e avaliação de impactos cumulativos (AIC) para unidades industriais no Brasil. Primeira unidade carregada: **Bracell — fábrica de celulose e papel tissue em Lençóis Paulista (SP)**, com raio de análise de até 50 km (28 municípios).

Serve de apoio empírico à tese *Materialidade sistêmica cumulativa*: a análise parte do território (sítio, bacia, componentes) e só depois retorna à empresa.

## Como abrir

```bash
npm install
```

```bash
npm run dev -- --port 3210
```

Abra `http://localhost:3210`. Vistas: `?visao=globo|analise|tiles` (na análise, `&modo=agua|residuos|populacao|queimadas`). Links diretos: `?aba=agua|aic|territorio|empresas|leis|fontes` e `?raio=1|5|10|25|50`.

`npm install` não copia o motor 3D para `public/`; se a pasta `public/cesium` não existir, rode:

```bash
rsync -a node_modules/cesium/Build/Cesium/ public/cesium/
```

Capturas de tela em alta resolução (Chrome instalado):

```bash
node scripts/captura.mjs docs/capturas/saida.jpg "http://localhost:3210/?aba=agua" 15000
```

## O que a plataforma faz

| Área | Conteúdo |
|---|---|
| Cena 3D | Relevo (SRTM), imagens Copernicus e NASA, fábrica extrudada, raios de 1/5/10/25/50 km, colunas 3D para usinas e para licenças/projetos |
| Imagens de satélite | Sentinel-2 sem nuvens ano a ano (2016–2024), HLS Sentinel-2 e Landsat diários (30 m), MODIS, VIIRS, Landsat 2000, luzes noturnas; temáticas: NDVI, temperatura, aerossóis, NO₂ e SO₂ (Sentinel-5P), chuva, umidade do solo, água superficial |
| Camadas | 30+ camadas vetoriais por dimensão (água, biodiversidade, social, clima, infraestrutura, econômico, conformidade, ações futuras), cada uma com fonte, data de acesso e limitações |
| Análise (deck.gl) | Água outorgada e queimadas somadas em hexágonos, fluxos de resíduos entre municípios em arcos, população e vulnerabilidade por setor censitário |
| Sítio 3D (3DTilesRendererJS) | Relevo e fábrica no padrão OGC 3D Tiles, ficha por edificação, medição de distância, desnível e perfil; recebe levantamentos de drone |
| Relevo sombreado (rayshader) | Camada opcional no globo e figura 3D do entorno de 10 km em `docs/capturas/` |
| Linha do tempo | 2014–2026: troca o mosaico Sentinel-2 e filtra queimadas, IQA e emergências químicas por ano |
| Síntese | Alertas por raio (triagem, não causalidade) e trajetórias |
| Água e cenários | Pontos de captação outorgados, volume por finalidade, maiores usuários, calendário de renovação; balanço oficial em duas escalas; simulador 2026–2046 de novos empreendimentos com limiares ajustáveis |
| Impactos cumulativos | Etapas do método, materialidade da empresa × território, registro de outras ações por classe de previsibilidade |
| Trajetória | 533 séries municipais (MapBiomas, AdaptaBrasil, IBGE, ANA, SNIS, DATASUS) com comparação entre municípios e mapa coroplético |
| Empresas | Estabelecimentos ativos (CNPJ) por setor e município; lista nominal de pessoas jurídicas |
| Leis | 882 normas federais, estaduais e municipais classificadas por componente e instrumento |

## Arquitetura

- **Next.js (App Router) + TypeScript + Tailwind**, exportação estática (`output: "export"`): publica em Netlify ou qualquer servidor de arquivos.
- **CesiumJS** carregado de `public/cesium` (sem token: relevo por Terrain Tiles/SRTM; imagens por serviços públicos).
- **Turf.js** para ponto-em-polígono nos cenários; **floating-ui** para dicas e cartões; **AntV Infographic** para infográficos.
- **Dados** em `public/data/<unidade>/` (GeoJSON + JSON), gerados por `pipeline/` em Python. `catalogo.json` guarda a proveniência de cada conjunto.
- **Supabase/PostGIS**: esquema pronto em `supabase/migrations/0001_esquema.sql`; ainda não provisionado (exige conta).

```
app/ components/ lib/        interface e controlador da cena (lib/globe.ts)
pipeline/                    etapas de dados, parametrizadas por unidade
public/data/<unidade>/       camadas, indicadores e catálogo de fontes
data/                        brutos, cache e registro de licenças
docs/                        capturas e notas de licenciamento
tools/blender/               complementos Blosm e BlenderGIS
supabase/migrations/         esquema PostGIS
```

## Publicar na internet

Passo a passo em [`docs/publicar_no_github.md`](docs/publicar_no_github.md).

## Licenças das ferramentas

CesiumJS e 3DTilesRendererJS: Apache-2.0. deck.gl e three.js: MIT. rayshader: GPL-3 e OpenDroneMap: AGPL-3.0, usados só como programas externos que geram arquivos; o código deles não está neste repositório.

## Brasil inteiro

Para acrescentar uma unidade, inclua um registro em `pipeline/facilities.json` (id, empresa, lat, lon, código IBGE, raios) e rode as etapas com o id:

```bash
cd pipeline && python3 s01_territorio.py minha-unidade
```

Fontes de cobertura nacional: IBGE (malhas, BC250, SIDRA), FUNAI, CNUC/MMA, ANEEL, ANM, ANA (CNARH, balanço hídrico, ISH), Receita Federal (CNPJ), MapBiomas, AdaptaBrasil, NASA GIBS e Copernicus. Camadas hoje restritas a São Paulo (DataGEO, CETESB, DAEE): UGRHI, balanço por sub-UGRHI, IQA, focos por ano, áreas contaminadas, emergências químicas, aterros. O registro de licenças e as leis municipais dependem de coleta por território.

## Etapas do pipeline

| Etapa | Produz | Fonte |
|---|---|---|
| `s01_territorio` | raios, municípios, contexto estadual | IBGE |
| `s02_camadas`, `s02b_ucs` | hidrografia, vias, energia, TI, UCs, mineração, usinas, ISH, IQA, queimadas, áreas contaminadas | IBGE BC250, FUNAI, CNUC, ANM, ANEEL, ANA, DataGEO/CETESB |
| `s03_agua`, `s03b`, `s03c`, `s03d` | captações, resumo de água, sub-bacias, balanço ANA | ANA/CNARH, CRHi-SP |
| `s04_indicadores` | séries municipais | MapBiomas, AdaptaBrasil, IBGE, ANA, SNIS, DATASUS |
| `s05_leis` | marco legal classificado | coleta do pesquisador |
| `s06_previstos` | licenças, processos e projetos | CETESB, CBH-TJ, ANEEL, ARTESP, RIMAs |
| `s20_empresas_cnpj`, `s20b_empresas` | empresas ativas | Receita Federal |
| `s05b_leis_repo` | catálogo legal ampliado (6 mil normas, por função e usuário) | repositório ctresb/leis + coleta municipal |
| `s07_sitio3d` | edificações e modelo 3D do sítio | Microsoft Building Footprints, OpenStreetMap |
| `s08_saneamento_residuos` | saneamento, resíduos, aterros e projeção populacional | SNIS/SINISA, CETESB, ANA, SEADE |
| `s09_social` | saúde, educação, habitação, emprego, vulnerabilidade por setor | DATASUS, INEP, Siconfi, IBGE, SEADE |
| `s10_riscos` | cadeias de impacto, pontos de atenção e contingências propostas | camadas e indicadores acima; estrutura da ISO 14091 |
| `s11_fluxos` | fluxos de resíduos entre municípios | CETESB, SINISA |
| `s12_tiles3d` | relevo e sítio em OGC 3D Tiles | Terrain Tiles/SRTM, `s07_sitio3d` |
| `s13_odm` | plano de voo, processamento e importação de drone (ver `docs/drone_odm.md`) | OpenDroneMap |
| `s14_relevo mapa` / `cena` | relevo sombreado e figura 3D; exige R com `rayshader` | Terrain Tiles/SRTM |
| `s90_publicacao` | omite dados pessoais e verifica antes de publicar; rodar depois de qualquer etapa acima | — |
| `s99_exportar_tese` | pasta `dados_secundarios_tese/` com tudo em CSV e GeoJSON | — |

## Limites que precisam constar na tese

- **Proximidade não é causalidade.** Os alertas são triagem.
- **Licença futura não existe como registro.** O horizonte de 20 anos combina validades e renovações de licenças vigentes, processos em análise, projetos anunciados e planos aprovados, classificados pela escala de previsibilidade citada por Sánchez (2023, Fig. 4.5).
- **Vazão outorgada é teto autorizado**, não consumo medido.
- **Q95 das sub-bacias é implícita** (demanda no cadastro ÷ percentual oficial de 2024); deve ser substituída pela Q95 do Plano de Bacia da UGRHI 13.
- **O simulador é triagem aritmética**, não modelo hidrológico: sem propagação de montante a jusante, sem sazonalidade, sem regularização por reservatórios.
- **Escala muda a leitura**: a microbacia local aparece crítica e o tronco do Tietê, com baixo comprometimento. A fronteira do sistema precisa ser declarada.
- Classificações automáticas (leis por palavra-chave; temas "territorialmente mediados") são do pesquisador/plataforma, não das fontes.
- Usuários de água e empresários pessoa física são omitidos ou contados só de forma agregada.

Lacunas conhecidas estão em `public/data/<unidade>/lacunas_*.json`, em `indicadores.json` (`lacunas`) e em `docs/licenciamento_lacunas.md`.

## Modelo 3D da fábrica

`pipeline/s07_sitio3d.py` monta o modelo do sítio industrial: 292 pegadas de edificações (Microsoft Global ML Building Footprints + edifícios nomeados no OpenStreetMap), chaminés, lagoas, subestações e vias internas. Na cena, os edifícios são volumes extrudados e clicáveis; o botão "Ver a fábrica de perto" aproxima a câmera e troca para imagem de alta resolução (`?vista=fabrica`).

**As alturas são estimadas** por tipologia, área e forma da pegada (caldeira 85 m, chaminés 120 m, galpões 22–26 m etc.). Nenhuma fonte traz altura medida para este sítio; o modelo é ilustrativo e não serve para estudo de dispersão, sombra ou visibilidade.

O mesmo modelo sai em glTF binário (`data/modelos/<unidade>.glb` e `public/data/<unidade>/modelo_sitio.glb`), na convenção do Blender: metros, origem no centroide da unidade, X = leste, Y = cima, −Z = norte. Para refinar no Blender (complementos Blosm e BlenderGIS em `tools/blender/`): importar o `.glb`, corrigir alturas e volumes com base em plantas ou fotos, exportar de novo em glTF binário, salvar como `public/data/<unidade>/modelo.glb` e acrescentar a chave `"modelo"` (com fonte e data) ao `catalogo.json`. A cena passa a carregar o arquivo, já com a rotação e a altitude corretas; nesse caso, desligue a camada de edificações extrudadas. Para malhas grandes (3D Tiles), o CesiumJS lê `tileset.json` nativamente; o 3DTilesRendererJS é a alternativa se a cena migrar para three.js.
