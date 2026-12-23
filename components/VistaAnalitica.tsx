"use client";
/* Vista analítica (deck.gl): agrega e compara grandezas que no globo aparecem ponto a ponto.
   As classes de cor são fixas, para que dois recortes (raio, fonte, ano) possam ser comparados entre si. */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Deck, MapView, type Layer, type PickingInfo } from "@deck.gl/core";
import { ArcLayer, BitmapLayer, ColumnLayer, GeoJsonLayer, PolygonLayer, TextLayer } from "@deck.gl/layers";
import { HexagonLayer } from "@deck.gl/aggregation-layers";
import { TileLayer } from "@deck.gl/geo-layers";
import type { AppState } from "./Platform";
import { dataUrl, fmt, fmtVol, getJson, type FC, type Municipio } from "@/lib/data";
import { s2Url } from "@/lib/imagery";
import { COR_IPVS, LAYERS } from "@/lib/layers";
import { comporFigura } from "@/lib/legend";
import { Bars, CursorTip, Fonte, Seg, Stat, Switch } from "./ui";

type Modo = "agua" | "residuos" | "populacao" | "queimadas";
type Cap = { pos: [number, number]; vol: number; usuario: string; finalidade: string; fonte: string; municipio: string; km: number };
type Foco = { pos: [number, number]; ano: number; km: number };
type Fluxo = { origem: string; destino: string; unidade_destino: string; de: [number, number]; para: [number, number]; t_ano: number; km_reta: number; nota: string | null; iqr: number | null; ano_destino: number };
type Local = { origem: string; codigo_ibge: string; t_ano: number | null; iqr: number | null; enquadramento: string | null; tipo_unidade: string | null; ano_destino: number };
type Setor = { cd_setor: string; municipio: string; bairro: string | null; distrito: string; situacao: string; area_km2: number; pop_2022: number | null; ipvs_grupo: number | null; ipvs_nome: string; dist_km: number };
type Dica = { x: number; y: number; title: string; subtitle: string } | null;
type Ficha = { titulo: string; sub: string; linhas: [string, string][]; nota?: string | null } | null;
type RGB = [number, number, number];

const MODOS: { v: Modo; l: string; titulo: string; pergunta: string }[] = [
  { v: "agua", l: "Água", titulo: "Onde a água outorgada se concentra", pergunta: "Altura = volume anual somado em cada hexágono. Clique para ver quem capta ali." },
  { v: "residuos", l: "Resíduos", titulo: "Quem manda resíduos para quem", pergunta: "Arcos ligam o município ao aterro de destino; a espessura acompanha as toneladas por ano." },
  { v: "populacao", l: "População", titulo: "Onde vive a população mais vulnerável", pergunta: "Altura = habitantes por km² no setor censitário; cor = vulnerabilidade social (IPVS 2022)." },
  { v: "queimadas", l: "Queimadas", titulo: "Onde o fogo se repete", pergunta: "Altura = número de focos detectados no hexágono, no ano ou no período." },
];
const rgb = (h: string): RGB => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as RGB;
const CL_AGUA = [{ max: 1e4, cor: "#1e3a5f", rotulo: "até 10 mil m³/ano" }, { max: 1e5, cor: "#2563a8", rotulo: "10 a 100 mil" }, { max: 1e6, cor: "#38bdf8", rotulo: "100 mil a 1 milhão" }, { max: 1e7, cor: "#fde047", rotulo: "1 a 10 milhões" }, { max: Infinity, cor: "#f97316", rotulo: "mais de 10 milhões" }];
const CL_FOGO = [{ max: 1, cor: "#7c4a1e", rotulo: "1 foco" }, { max: 3, cor: "#b45309", rotulo: "2 a 3" }, { max: 7, cor: "#f59e0b", rotulo: "4 a 7" }, { max: 15, cor: "#ef4444", rotulo: "8 a 15" }, { max: Infinity, cor: "#fecaca", rotulo: "16 ou mais" }];
const classe = (cl: { max: number }[], v: number) => cl.findIndex((c) => v <= c.max) + 0.5;   // centro da classe → cor exata
const ZOOM: Record<number, number> = { 1: 12.4, 5: 11.2, 10: 10.4, 25: 9.4, 50: 8.5 };

export default function VistaAnalitica({ app, mudarRaio }: { app: AppState; mudarRaio: (km: number) => void }) {
  const { fac, muns, raio } = app;
  const el = useRef<HTMLDivElement>(null);
  const deck = useRef<Deck<MapView> | null>(null);
  const [modo, setModo] = useState<Modo>(() => { const m = new URLSearchParams(window.location.search).get("modo"); return MODOS.some((x) => x.v === m) ? (m as Modo) : "agua"; });
  const [hex, setHex] = useState(2500);
  const [fonte, setFonte] = useState<"todas" | "superficial" | "subterranea">("todas");
  const [anoFogo, setAnoFogo] = useState(0);
  const [nomes, setNomes] = useState(true);
  const [dica, setDica] = useState<Dica>(null);
  const [ficha, setFicha] = useState<Ficha>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [caps, setCaps] = useState<Cap[] | null>(null);
  const [focos, setFocos] = useState<Foco[] | null>(null);
  const [res, setRes] = useState<{ fluxos: Fluxo[]; disposicao_local: Local[] } | null>(null);
  const [setores, setSetores] = useState<FC<Setor> | null>(null);
  const [raios, setRaios] = useState<FC<{ raio_km: number }> | null>(null);
  const [malha, setMalha] = useState<FC | null>(null);
  const [sitio, setSitio] = useState<FC | null>(null);

  // ——— dados
  useEffect(() => {
    let ok = true; const u = (a: string) => dataUrl(fac.id, a);
    type P = Record<string, unknown>;
    getJson<FC>(u("captacoes.geojson")).then((d) => ok && setCaps((d?.features ?? []).filter((f) => { const p = f.properties as P; return p.tipo === "Captação" && p.vigente_cadastro && Number(p.volume_anual_m3) > 0; })
      .map((f) => { const p = f.properties as P; return { pos: f.geometry.coordinates as unknown as [number, number], vol: Number(p.volume_anual_m3), usuario: String(p.usuario ?? "Não informado"), finalidade: String(p.finalidade ?? "—"), fonte: String(p.fonte), municipio: String(p.municipio ?? "—"), km: Number(p.dist_km) }; })));
    getJson<FC>(u("focos_queimadas.geojson")).then((d) => ok && setFocos((d?.features ?? []).map((f) => ({ pos: f.geometry.coordinates as unknown as [number, number], ano: Number((f.properties as P).ano), km: Number((f.properties as P).dist_km) }))));
    getJson<{ fluxos: Fluxo[]; disposicao_local: Local[] }>(u("fluxos_residuos.json")).then((d) => ok && setRes(d ?? { fluxos: [], disposicao_local: [] }));
    getJson<FC<Setor>>(u("setores_censitarios.geojson")).then((d) => ok && setSetores(d));
    getJson<FC<{ raio_km: number }>>(u("raios.geojson")).then((d) => ok && setRaios(d));
    getJson<FC>(u("municipios.geojson")).then((d) => ok && setMalha(d));
    getJson<FC>(u("unidade.geojson")).then((d) => ok && setSitio(d));
    return () => { ok = false; };
  }, [fac.id]);

  // ——— ciclo de vida do deck.gl
  const camera = useCallback((km: number, ms = 0) => ({ longitude: fac.lon, latitude: fac.lat, zoom: ZOOM[km] ?? 9.4, pitch: 52, bearing: -14, maxPitch: 75, transitionDuration: ms }), [fac.lat, fac.lon]);
  useEffect(() => {
    if (!el.current) return;
    const d = new Deck({
      parent: el.current as HTMLDivElement, views: new MapView({ repeat: false }), controller: true, initialViewState: camera(raio), layers: [],
      onError: (e: Error) => { console.error("deck.gl", e); setErro(e.message); }, getCursor: ({ isDragging, isHovering }) => (isDragging ? "grabbing" : isHovering ? "pointer" : "grab"),
      onClick: (i: PickingInfo) => { if (!i.object) setFicha(null); },
    }) as unknown as Deck<MapView>;
    deck.current = d;
    (window as unknown as { __deck?: unknown }).__deck = d;   // inspeção em desenvolvimento
    return () => { d.finalize(); deck.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => { deck.current?.setProps({ initialViewState: camera(raio, 900) as never }); }, [raio, camera]);
  useEffect(() => { setDica(null); setFicha(null); }, [modo, raio, fonte, anoFogo, hex]);

  // ——— recortes
  const capsR = useMemo(() => (caps ?? []).filter((c) => c.km <= raio && (fonte === "todas" || c.fonte === fonte)), [caps, raio, fonte]);
  const focosR = useMemo(() => (focos ?? []).filter((f) => f.km <= raio), [focos, raio]);
  const focosA = useMemo(() => (anoFogo ? focosR.filter((f) => f.ano === anoFogo) : focosR), [focosR, anoFogo]);
  const setoresR = useMemo(() => (setores?.features ?? []).filter((s) => s.properties.dist_km <= raio), [setores, raio]);
  const municipio = useMemo(() => new Map(muns.map((m) => [m.codigo_ibge, m])), [muns]);
  const locais = useMemo(() => (res?.disposicao_local ?? []).map((l) => ({ ...l, m: municipio.get(l.codigo_ibge) as Municipio })).filter((l) => l.m), [res, municipio]);
  const anosFogo = useMemo(() => [...new Set((focos ?? []).map((f) => f.ano))].sort(), [focos]);
  const tMax = Math.max(1, ...(res?.fluxos ?? []).map((f) => f.t_ano));

  // ——— camadas
  const camadas = useMemo(() => {
    const L: (Layer | false)[] = [];
    const passa = (title: (o: never) => string, subtitle: string | ((o: never) => string)) => (i: PickingInfo) => {
      setDica(i.object ? { x: i.x, y: i.y, title: title(i.object as never), subtitle: typeof subtitle === "string" ? subtitle : subtitle(i.object as never) } : null);
      return false;
    };
    L.push(new TileLayer({ id: "s2", data: s2Url(2024), minZoom: 0, maxZoom: 14, tileSize: 256,
      renderSubLayers: (p) => { const b = p.tile.bbox as { west: number; south: number; east: number; north: number }; return new BitmapLayer(p, { data: undefined, image: p.data as never, bounds: [b.west, b.south, b.east, b.north], tintColor: [118, 128, 145], desaturate: 0.45 }); } }) as unknown as Layer);
    if (malha) L.push(new GeoJsonLayer({ id: "malha", data: malha as never, filled: false, stroked: true, getLineColor: [226, 232, 240, 90], getLineWidth: 1, lineWidthUnits: "pixels" }));
    const r = raios?.features.find((f) => f.properties.raio_km === raio);
    if (r) L.push(new GeoJsonLayer({ id: "raio", data: r as never, filled: false, stroked: true, getLineColor: [52, 211, 153, 230], getLineWidth: 2, lineWidthUnits: "pixels" }));
    if (sitio) L.push(new GeoJsonLayer({ id: "sitio", data: sitio as never, filled: true, stroked: true, getFillColor: [52, 211, 153, 110], getLineColor: [52, 211, 153, 255], getLineWidth: 2, lineWidthUnits: "pixels" }));

    if (modo === "agua") L.push(new HexagonLayer<Cap>({
      id: "agua", data: capsR, gpuAggregation: false, getPosition: (d) => d.pos, radius: hex, coverage: 0.86, extruded: true, pickable: true, opacity: 0.88,
      getColorValue: (ps: Cap[]) => classe(CL_AGUA, ps.reduce((a, p) => a + p.vol, 0)), colorDomain: [0, CL_AGUA.length], colorRange: CL_AGUA.map((c) => rgb(c.cor)), colorScaleType: "quantize",
      getElevationValue: (ps: Cap[]) => ps.reduce((a, p) => a + p.vol, 0), elevationDomain: [0, 1.25e8], elevationRange: [0, 24000], elevationScale: raio >= 25 ? 1 : 0.35,
      material: { ambient: 0.55, diffuse: 0.6, shininess: 24, specularColor: [40, 50, 60] },
      onHover: passa((o: { points: Cap[] }) => `${fmtVol(o.points.reduce((a, p) => a + p.vol, 0))}/ano`, (o: { points: Cap[] }) => `${o.points.length} ${o.points.length === 1 ? "captação" : "captações"} no hexágono`),
      onClick: (i: PickingInfo) => {
        const ps = (i.object as { points?: Cap[] } | undefined)?.points; if (!ps) return false;
        const t = ps.reduce((a, p) => a + p.vol, 0); const top = [...ps].sort((a, b) => b.vol - a.vol).slice(0, 8);
        setFicha({ titulo: `${fmtVol(t)} por ano`, sub: `${ps.length} captações vigentes neste hexágono`, linhas: top.map((p) => [`${p.usuario} · ${p.finalidade}`, fmtVol(p.vol)]), nota: ps.length > 8 ? `Mostrando as 8 maiores de ${ps.length}.` : null });
        return true;
      },
    }) as unknown as Layer);

    if (modo === "queimadas") L.push(new HexagonLayer<Foco>({
      id: "queimadas", data: focosA, gpuAggregation: false, getPosition: (d) => d.pos, radius: hex, coverage: 0.86, extruded: true, pickable: true, opacity: 0.88,
      getColorValue: (ps: Foco[]) => classe(CL_FOGO, ps.length), colorDomain: [0, CL_FOGO.length], colorRange: CL_FOGO.map((c) => rgb(c.cor)), colorScaleType: "quantize",
      getElevationValue: (ps: Foco[]) => ps.length, elevationDomain: [0, 60], elevationRange: [0, 24000], elevationScale: raio >= 25 ? 1 : 0.35,
      onHover: passa((o: { points: Foco[] }) => `${o.points.length} ${o.points.length === 1 ? "foco" : "focos"}`, anoFogo ? `Ano ${anoFogo}` : "2015 a 2026"),
      onClick: (i: PickingInfo) => {
        const ps = (i.object as { points?: Foco[] } | undefined)?.points; if (!ps) return false;
        const c = new Map<number, number>(); ps.forEach((p) => c.set(p.ano, (c.get(p.ano) ?? 0) + 1));
        setFicha({ titulo: `${ps.length} ${ps.length === 1 ? "foco" : "focos"} de calor`, sub: anoFogo ? `Neste hexágono, em ${anoFogo}` : "Neste hexágono, por ano", linhas: [...c].sort((a, b) => a[0] - b[0]).map(([a, n]) => [String(a), String(n)]), nota: "Foco de calor não é área queimada nem indica quem causou o fogo." });
        return true;
      },
    }) as unknown as Layer);

    if (modo === "populacao") L.push(new GeoJsonLayer<Setor>({
      id: "populacao", data: setoresR as never, extruded: true, filled: true, pickable: true, opacity: 0.85, wireframe: false,
      getElevation: (f) => ((f.properties.pop_2022 ?? 0) / Math.max(1e-3, f.properties.area_km2)) * (raio >= 25 ? 0.35 : 0.12),
      getFillColor: (f) => [...rgb(COR_IPVS[f.properties.ipvs_grupo ?? 0] ?? "#64748b"), f.properties.ipvs_grupo ? 225 : 70] as never,
      updateTriggers: { getElevation: raio },
      onHover: passa((o: { properties: Setor }) => `${fmt(o.properties.pop_2022 ?? 0)} moradores · ${o.properties.ipvs_nome}`, (o: { properties: Setor }) => `${o.properties.bairro ?? o.properties.distrito} · ${o.properties.municipio}`),
      onClick: (i: PickingInfo) => {
        const p = (i.object as { properties?: Setor } | undefined)?.properties; if (!p) return false;
        setFicha({ titulo: p.bairro ?? p.distrito, sub: `${p.municipio} · setor ${p.situacao}`, linhas: [["População (2022)", fmt(p.pop_2022 ?? 0)], ["Densidade", `${fmt((p.pop_2022 ?? 0) / Math.max(1e-3, p.area_km2))} hab/km²`], ["Vulnerabilidade (IPVS 2022)", p.ipvs_nome], ["Distância à unidade", `${fmt(p.dist_km, 1)} km`]] });
        return true;
      },
    }) as unknown as Layer);

    if (modo === "residuos" && res) {
      L.push(new ColumnLayer<(typeof locais)[number]>({
        id: "aterros-locais", data: locais, diskResolution: 24, radius: 1300, extruded: true, pickable: true, getPosition: (d) => [d.m.lon_ref, d.m.lat_ref], getElevation: (d) => (d.t_ano ?? 0) * 0.25,
        getFillColor: (d) => (d.iqr === null ? [100, 116, 139, 220] : d.iqr > 7 ? [34, 197, 94, 220] : [220, 38, 38, 235]),
        onHover: passa((o: Local) => `${o.t_ano ? `${fmt(o.t_ano)} t/ano` : "tonelagem não informada"} · IQR ${o.iqr === null ? "—" : fmt(o.iqr, 1)}`, (o: Local) => `${o.origem}: dispõe no próprio município`),
        onClick: (i: PickingInfo) => { const o = i.object as Local | undefined; if (!o) return false;
          setFicha({ titulo: o.origem, sub: "Disposição no próprio município", linhas: [["Resíduos dispostos (SINISA 2023)", o.t_ano ? `${fmt(o.t_ano)} t/ano` : "não informado"], ["Unidade declarada", o.tipo_unidade ?? "—"], [`IQR (CETESB ${o.ano_destino})`, o.iqr === null ? "—" : `${fmt(o.iqr, 1)} · ${o.enquadramento}`]] }); return true; },
      }) as unknown as Layer);
      L.push(new ArcLayer<Fluxo>({
        id: "fluxos", data: res.fluxos, pickable: true, getSourcePosition: (d) => d.de, getTargetPosition: (d) => d.para, getSourceColor: [253, 224, 71, 235], getTargetColor: [249, 115, 22, 255],
        getWidth: (d) => (d.t_ano / tMax) * 22, widthMinPixels: 1.5, getHeight: 0.55, autoHighlight: true, highlightColor: [255, 255, 255, 180],
        onHover: passa((o: Fluxo) => `${fmt(o.t_ano)} t/ano`, (o: Fluxo) => `${o.origem} → ${o.destino}`),
        onClick: (i: PickingInfo) => { const o = i.object as Fluxo | undefined; if (!o) return false;
          setFicha({ titulo: `${o.origem} → ${o.destino}`, sub: o.unidade_destino, linhas: [["Resíduos enviados", `${fmt(o.t_ano)} t/ano (SINISA 2023)`], ["Distância em linha reta", `${fmt(o.km_reta)} km`], [`IQR do aterro (CETESB ${o.ano_destino})`, o.iqr === null ? "—" : fmt(o.iqr, 1)]], nota: o.nota }); return true; },
      }) as unknown as Layer);
    }
    if (nomes) L.push(new TextLayer<Municipio>({ id: "nomes", data: muns.filter((m) => m.dist_km <= raio + 12), getPosition: (d) => [d.lon_ref, d.lat_ref], getText: (d) => d.nome, getSize: 12.5, getColor: [241, 245, 249, 235], characterSet: "auto",
      fontFamily: getComputedStyle(document.body).fontFamily, fontWeight: 700, fontSettings: { sdf: true }, outlineWidth: 3, outlineColor: [5, 8, 15, 255], getPixelOffset: [0, 14], parameters: { depthCompare: "always" } }) as unknown as Layer);
    L.push(new PolygonLayer({ id: "marco", data: [fac], getPolygon: () => { const d = 0.004; return [[fac.lon - d, fac.lat], [fac.lon, fac.lat - d], [fac.lon + d, fac.lat], [fac.lon, fac.lat + d]]; }, extruded: true, getElevation: raio >= 25 ? 9000 : 2600, getFillColor: [52, 211, 153, 210], pickable: true, onHover: passa(() => fac.empresa, "Unidade em análise") }) as unknown as Layer);
    return L.filter(Boolean) as Layer[];
  }, [malha, raios, raio, sitio, modo, capsR, focosA, setoresR, res, locais, hex, anoFogo, tMax, nomes, muns, fac]);
  useEffect(() => { deck.current?.setProps({ layers: camadas }); }, [camadas]);

  // ——— leitura dos números
  const volume = capsR.reduce((a, c) => a + c.vol, 0);
  const top10 = [...capsR].sort((a, b) => b.vol - a.vol).slice(0, 10).reduce((a, c) => a + c.vol, 0);
  const pop = setoresR.reduce((a, s) => a + (s.properties.pop_2022 ?? 0), 0);
  const popAlta = setoresR.filter((s) => (s.properties.ipvs_grupo ?? 0) >= 5).reduce((a, s) => a + (s.properties.pop_2022 ?? 0), 0);
  const enviado = (res?.fluxos ?? []).reduce((a, f) => a + f.t_ano, 0);
  const m = MODOS.find((x) => x.v === modo)!;
  const cat = app.cat[{ agua: "captacoes", residuos: "fluxos_residuos", populacao: "setores_censitarios", queimadas: "focos_queimadas" }[modo]];
  const legenda = modo === "agua" ? CL_AGUA : modo === "queimadas" ? CL_FOGO : modo === "populacao" ? LAYERS.find((l) => l.id === "setores_censitarios")?.legenda ?? []
    : [{ cor: "#fde047", rotulo: "Arco: saída do município" }, { cor: "#f97316", rotulo: "Arco: chegada ao aterro" }, { cor: "#22c55e", rotulo: "Coluna: aterro local adequado (IQR acima de 7)" }, { cor: "#dc2626", rotulo: "Coluna: aterro local inadequado" }];
  const exportar = async () => {
    const d = deck.current; const cv = el.current?.querySelector("canvas"); if (!d || !cv) return;
    d.redraw("figura");
    const a = document.createElement("a");
    a.href = await comporFigura(cv.toDataURL("image/png"), m.titulo, `${fac.empresa} — ${fac.municipio} (${fac.uf}) · raio de ${raio} km${modo === "queimadas" ? ` · ${anoFogo || "2015 a 2026"}` : ""}`,
      [{ titulo: m.l, cor: "#34d399", itens: [{ id: modo, rotulo: m.titulo, cor: "#34d399", simbolo: "ponto", classes: legenda, fonte: cat?.fonte }] }, { titulo: "Imagem", cor: "#94a3b8", itens: [{ id: "s2", rotulo: "Sentinel-2 sem nuvens, 2024", cor: "#64748b", simbolo: "imagem", fonte: "Sentinel-2 cloudless (EOX)" }] }]);
    a.download = `${fac.id}_analise_${modo}_${raio}km.png`; a.click();
  };
  const carregando = { agua: !caps, residuos: !res, populacao: !setores, queimadas: !focos }[modo];

  return (
    <div className="absolute inset-0 z-10 bg-ink">
      <div ref={el} className="absolute inset-0" />
      {erro && <div className="absolute left-1/2 top-24 z-20 -translate-x-1/2 rounded-xl bg-red-500/20 px-4 py-2 text-xs text-red-200">A vista analítica encontrou um erro: {erro}</div>}
      <aside className="glass rise absolute bottom-3 left-3 top-[76px] z-20 flex w-[330px] flex-col overflow-hidden rounded-2xl">
        <div className="border-b border-white/[0.07] p-3.5">
          <Seg value={modo} onChange={setModo} options={MODOS.map((x) => ({ v: x.v, l: x.l }))} size="sm" />
          <h2 className="mt-2.5 text-[15px] font-bold leading-tight text-white">{m.titulo}</h2>
          <p className="mt-1 text-[12px] leading-snug text-slate-300">{m.pergunta}</p>
          <div className="mt-2.5 flex items-center justify-between gap-2"><span className="text-[11px] font-medium text-slate-400">Raio</span><Seg value={raio} onChange={mudarRaio} options={fac.raios_km.map((k) => ({ v: k, l: `${k} km` }))} size="sm" /></div>
        </div>
        <div className="scroll flex-1 overflow-y-auto p-3.5">
          {carregando && <div className="text-xs text-slate-400">Carregando dados…</div>}
          {(modo === "agua" || modo === "queimadas") && (
            <div className="mb-3 flex items-center justify-between gap-2"><span className="text-[11px] font-medium text-slate-400">Raio do hexágono</span><Seg value={hex} onChange={setHex} options={[{ v: 1000, l: "1 km" }, { v: 2500, l: "2,5 km" }, { v: 5000, l: "5 km" }]} size="sm" /></div>
          )}
          {modo === "agua" && !carregando && (<>
            <div className="mb-3 flex items-center justify-between gap-2"><span className="text-[11px] font-medium text-slate-400">Fonte</span><Seg value={fonte} onChange={setFonte} options={[{ v: "todas", l: "Todas" }, { v: "superficial", l: "Rios" }, { v: "subterranea", l: "Poços" }]} size="sm" /></div>
            <div className="grid grid-cols-2 gap-2"><Stat label="Volume outorgado" value={fmt(volume / 1e6, 1)} unit="Mm³/ano" /><Stat label="Captações" value={fmt(capsR.length)} /></div>
            {capsR.length > 10 && <p className="mt-2 text-[12px] leading-snug text-slate-200">As 10 maiores captações respondem por <b className="text-white">{fmt((top10 / volume) * 100)} %</b> do volume outorgado neste raio.</p>}
          </>)}
          {modo === "residuos" && res && (<>
            <div className="grid grid-cols-2 gap-2"><Stat label="Enviam para fora" value={res.fluxos.length} unit="municípios" /><Stat label="Total enviado" value={fmt(enviado / 1e3)} unit="mil t/ano" /></div>
            <div className="mt-3"><Bars items={res.fluxos.map((f) => ({ label: f.origem, sub: `→ ${f.destino}${f.nota ? " *" : ""}`, value: f.t_ano, cor: "#f59e0b" }))} unit={(v) => `${fmt(v)} t`} /></div>
            {res.fluxos.some((f) => f.nota) && <p className="mt-2 text-[10.5px] leading-snug text-slate-400">* Destino mudou depois de 2023: tonelagem de 2023, destino de 2025.</p>}
            <p className="mt-1 text-[10.5px] leading-snug text-slate-400">Esta vista mostra os 28 municípios, qualquer que seja o raio.</p>
          </>)}
          {modo === "populacao" && setores && (<>
            <div className="grid grid-cols-2 gap-2"><Stat label="Moradores" value={fmt(pop)} /><Stat label="Alta vulnerabilidade" value={fmt(popAlta)} tone={popAlta ? "warn" : undefined} /></div>
            <p className="mt-2 text-[12px] leading-snug text-slate-200">{pop ? <>De cada 100 moradores no raio, <b className="text-white">{fmt((popAlta / pop) * 100)}</b> vivem em setores de vulnerabilidade alta ou muito alta.</> : "Nenhum setor com população neste raio."}</p>
            {raio === 50 && <p className="mt-1 text-[10.5px] leading-snug text-amber-200/90">Os setores cobrem só os municípios a até 25 km. No raio de 50 km a contagem está incompleta.</p>}
          </>)}
          {modo === "queimadas" && focos && (<>
            <Stat label={anoFogo ? `Focos em ${anoFogo}` : "Focos de 2015 a 2026"} value={fmt(focosA.length)} />
            <div className="mt-3 flex h-24 items-end gap-1" role="group" aria-label="Focos por ano">
              {anosFogo.map((a) => { const n = focosR.filter((f) => f.ano === a).length; const mx = Math.max(1, ...anosFogo.map((b) => focosR.filter((f) => f.ano === b).length));
                return <button key={a} type="button" onClick={() => setAnoFogo(anoFogo === a ? 0 : a)} aria-pressed={anoFogo === a} title={`${a}: ${n} focos`} className="flex h-full flex-1 flex-col items-center justify-end gap-1"><span className="w-full rounded-t" style={{ height: `${(n / mx) * 74}px`, minHeight: 2, background: !anoFogo || anoFogo === a ? "#f59e0b" : "rgba(245,158,11,.28)" }} /><span className={`text-[9.5px] tabular-nums ${anoFogo === a ? "font-bold text-white" : "text-slate-400"}`}>{String(a).slice(2)}</span></button>; })}
            </div>
            <p className="mt-1 text-[10.5px] text-slate-400">Clique num ano para filtrar; clique de novo para voltar ao período. 2026 é parcial.</p>
          </>)}
          <div className="mt-3.5 border-t border-white/[0.07] pt-3">
            <div className="mb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500">Legenda</div>
            {legenda.map((c) => <div key={c.rotulo} className="mb-0.5 flex items-center gap-2 text-[11.5px] text-slate-200"><i className="h-2.5 w-3.5 rounded-sm" style={{ background: c.cor }} />{c.rotulo}</div>)}
            <label className="mt-2 flex cursor-pointer items-center justify-between text-[11.5px] text-slate-300">Nomes dos municípios<Switch on={nomes} onChange={setNomes} label="Nomes dos municípios" /></label>
          </div>
          <Fonte>Fonte: {cat?.fonte ?? "—"}. {cat?.limitacoes} Imagem de fundo: Sentinel-2 cloudless 2024 (EOX, dados Copernicus modificados). Fundo plano: a altura representa o dado, não o relevo.</Fonte>
          <button type="button" onClick={exportar} className="mt-2.5 w-full rounded-lg bg-white/10 py-2 text-[12px] font-semibold text-white hover:bg-white/15">Exportar figura com legenda e fontes</button>
        </div>
      </aside>
      {ficha && (
        <div className="glass rise absolute left-[354px] top-[76px] z-30 w-[330px] rounded-2xl p-3.5">
          <div className="flex items-start gap-2"><div className="min-w-0 flex-1"><div className="text-[14px] font-bold leading-snug text-white">{ficha.titulo}</div><div className="text-[11.5px] text-slate-400">{ficha.sub}</div></div>
            <button type="button" onClick={() => setFicha(null)} aria-label="Fechar" className="grid h-7 w-7 place-items-center rounded-lg text-slate-400 hover:bg-white/10 hover:text-white">✕</button></div>
          <dl className="mt-1.5">{ficha.linhas.map(([k, v], i) => <div key={i} className="flex justify-between gap-3 border-b border-white/[0.05] py-1.5 text-[12px] last:border-0"><dt className="min-w-0 text-slate-300">{k}</dt><dd className="shrink-0 text-right font-semibold text-white">{v}</dd></div>)}</dl>
          {ficha.nota && <p className="mt-1.5 text-[10.5px] leading-snug text-slate-400">{ficha.nota}</p>}
        </div>
      )}
      {dica && <CursorTip {...dica} />}
    </div>
  );
}
