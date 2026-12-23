/* Catálogo de imagens de satélite — todas de acesso público, cobertura nacional/global. */
export type Imagery = {
  id: string;
  grupo: "Copernicus" | "NASA" | "Referência";
  titulo: string;
  descricao: string;
  url: string; // modelo {z}/{x}/{y}; {time} quando há dimensão temporal
  maxLevel: number;
  credito: string;
  anos?: number[]; // mosaicos anuais (linha do tempo)
  time?: "diario" | "fixo";
  overlay?: boolean; // camada temática semitransparente
  legenda?: string;
};

const GIBS = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best";
const gibs = (layer: string, set: string, ext: string) => `${GIBS}/${layer}/default/{time}/${set}/{z}/{y}/{x}.${ext}`;
const NASA = "NASA EOSDIS GIBS / Worldview";

export const S2_ANOS = [2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023, 2024];
export const s2Url = (ano: number) =>
  `https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless${ano === 2016 ? "" : "-" + ano}_3857/default/g/{z}/{y}/{x}.jpg`;

export const BASES: Imagery[] = [
  { id: "s2", grupo: "Copernicus", titulo: "Sentinel-2 sem nuvens (10 m)", descricao: "Mosaico anual do Sentinel-2 — permite comparar o território ano a ano.",
    url: "s2", maxLevel: 15, anos: S2_ANOS,
    credito: "Sentinel-2 cloudless — s2maps.eu, EOX IT Services GmbH (contém dados Copernicus Sentinel modificados)" },
  { id: "hls_s30", grupo: "NASA", titulo: "HLS Sentinel-2 (30 m, diário)", descricao: "Harmonized Landsat Sentinel-2: refletância de superfície do Sentinel-2 processada pela NASA.",
    url: gibs("HLS_S30_Nadir_BRDF_Adjusted_Reflectance", "GoogleMapsCompatible_Level12", "png"), maxLevel: 12, time: "diario", credito: NASA },
  { id: "hls_l30", grupo: "NASA", titulo: "HLS Landsat 8/9 (30 m, diário)", descricao: "Harmonized Landsat Sentinel-2: passagem do Landsat no dia escolhido.",
    url: gibs("HLS_L30_Nadir_BRDF_Adjusted_Reflectance", "GoogleMapsCompatible_Level12", "png"), maxLevel: 12, time: "diario", credito: NASA },
  { id: "modis", grupo: "NASA", titulo: "MODIS Terra cor verdadeira (250 m, diário)", descricao: "Imagem diária — útil para fumaça de queimadas e nebulosidade.",
    url: gibs("MODIS_Terra_CorrectedReflectance_TrueColor", "GoogleMapsCompatible_Level9", "jpg"), maxLevel: 9, time: "diario", credito: NASA },
  { id: "viirs", grupo: "NASA", titulo: "VIIRS NOAA-20 cor verdadeira (diário)", descricao: "Imagem diária do sensor VIIRS.",
    url: gibs("VIIRS_NOAA20_CorrectedReflectance_TrueColor", "GoogleMapsCompatible_Level9", "jpg"), maxLevel: 9, time: "diario", credito: NASA },
  { id: "landsat2000", grupo: "NASA", titulo: "Landsat WELD — ano 2000 (30 m)", descricao: "Mosaico anual histórico do Landsat: referência do território no ano 2000.",
    url: gibs("Landsat_WELD_CorrectedReflectance_TrueColor_Global_Annual", "GoogleMapsCompatible_Level12", "jpg").replace("{time}", "2000-12-01"), maxLevel: 12, time: "fixo", credito: NASA },
  { id: "noite", grupo: "NASA", titulo: "Luzes noturnas — Black Marble 2016", descricao: "Luminosidade noturna (VIIRS): proxy de urbanização e atividade industrial.",
    url: gibs("VIIRS_Black_Marble", "GoogleMapsCompatible_Level8", "png").replace("{time}", "2016-01-01"), maxLevel: 8, time: "fixo", credito: NASA },
  { id: "esri", grupo: "Referência", titulo: "Imagem de alta resolução (Esri)", descricao: "Mosaico comercial de alta resolução; data variável por local.",
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", maxLevel: 18, credito: "Esri, Maxar, Earthstar Geographics" },
  { id: "osm", grupo: "Referência", titulo: "Mapa de ruas (OpenStreetMap)", descricao: "Base cartográfica colaborativa.",
    url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png", maxLevel: 18, credito: "© colaboradores do OpenStreetMap" },
];

export const TEMATICAS: Imagery[] = [
  { id: "ndvi", grupo: "NASA", titulo: "Vigor da vegetação — NDVI (8 dias)", descricao: "MODIS Terra NDVI: vigor da cobertura vegetal (eucalipto, cana, vegetação nativa).",
    url: gibs("MODIS_Terra_NDVI_8Day", "GoogleMapsCompatible_Level9", "png"), maxLevel: 9, time: "diario", overlay: true, credito: NASA, legenda: "marrom = baixo · verde = alto" },
  { id: "lst", grupo: "NASA", titulo: "Temperatura da superfície (dia)", descricao: "MODIS Terra LST diurna.",
    url: gibs("MODIS_Terra_Land_Surface_Temp_Day", "GoogleMapsCompatible_Level7", "png"), maxLevel: 7, time: "diario", overlay: true, credito: NASA, legenda: "azul = frio · vermelho = quente" },
  { id: "aod", grupo: "NASA", titulo: "Aerossóis — profundidade óptica (MAIAC)", descricao: "Carga de partículas na atmosfera: fumaça de queimadas e poeira.",
    url: gibs("MODIS_Combined_MAIAC_L2G_AerosolOpticalDepth", "GoogleMapsCompatible_Level7", "png"), maxLevel: 7, time: "diario", overlay: true, credito: NASA, legenda: "amarelo = baixo · vermelho escuro = alto" },
  { id: "no2", grupo: "Copernicus", titulo: "NO₂ troposférico — Sentinel-5P TROPOMI", descricao: "Dióxido de nitrogênio (combustão industrial e veicular), satélite Copernicus Sentinel-5P.",
    url: gibs("TROPOMI_L2_Nitrogen_Dioxide_Tropospheric_Column", "GoogleMapsCompatible_Level6", "png"), maxLevel: 6, time: "diario", overlay: true, credito: "Copernicus Sentinel-5P TROPOMI, via NASA GIBS" },
  { id: "so2", grupo: "Copernicus", titulo: "SO₂ — Sentinel-5P TROPOMI", descricao: "Dióxido de enxofre na coluna atmosférica.",
    url: gibs("TROPOMI_L2_Sulfur_Dioxide_Total_Vertical_Column", "GoogleMapsCompatible_Level6", "png"), maxLevel: 6, time: "diario", overlay: true, credito: "Copernicus Sentinel-5P TROPOMI, via NASA GIBS" },
  { id: "chuva", grupo: "NASA", titulo: "Precipitação — GPM IMERG", descricao: "Taxa de precipitação estimada por satélite.",
    url: gibs("IMERG_Precipitation_Rate", "GoogleMapsCompatible_Level6", "png"), maxLevel: 6, time: "diario", overlay: true, credito: NASA },
  { id: "solo", grupo: "NASA", titulo: "Umidade do solo na zona radicular — SMAP", descricao: "SMAP L4: umidade do solo, indicador de seca agrícola.",
    url: gibs("SMAP_L4_Analyzed_Root_Zone_Soil_Moisture", "GoogleMapsCompatible_Level6", "png"), maxLevel: 6, time: "diario", overlay: true, credito: NASA },
  { id: "agua_sup", grupo: "NASA", titulo: "Extensão de água superficial — OPERA/HLS", descricao: "Água superficial detectada em imagens Landsat/Sentinel-2 (30 m).",
    url: gibs("OPERA_L3_Dynamic_Surface_Water_Extent-HLS", "GoogleMapsCompatible_Level12", "png"), maxLevel: 12, time: "diario", overlay: true, credito: NASA },
];
