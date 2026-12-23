/* Controlador imperativo da cena 3D (CesiumJS). Os componentes React apenas chamam estes métodos. */
import type * as C from "cesium";
import { loadCesium, createTerrain, type CesiumNS } from "./cesium";
import { BASES, TEMATICAS, s2Url, type Imagery } from "./imagery";
import { LAYERS, type LayerDef, type Props } from "./layers";
import { BASE } from "@/lib/base";

export type Facility = {
  id: string; empresa: string; unidade: string; tipo: string; municipio: string; uf: string;
  codigo_ibge: string; lat: number; lon: number; raios_km: number[]; setor_cnae?: string; fonte_localizacao?: string;
};
export type Picked = { layerId: string; titulo: string; nome: string; props: Props; lat?: number; lon?: number };
export type Hover = { x: number; y: number; nome: string; camada: string } | null;
export type Coluna = { id: string; lat: number; lon: number; altura: number; cor: string; nome: string; props: Props; raio?: number; prisma?: boolean };

type Geo = { type: string; coordinates: unknown };
type Feature = { type: "Feature"; properties: Props; geometry: Geo };

const DATA = (fid: string, file: string) => `${BASE}/data/${fid}/${file}`;

export class Globe {
  Cesium!: CesiumNS;
  viewer!: C.Viewer;
  facility!: Facility;
  private sources = new Map<string, C.CustomDataSource>();
  private loading = new Map<string, Promise<void>>();
  private overlays = new Map<string, C.ImageryLayer>();
  private base: C.ImageryLayer | null = null;
  private rings!: C.CustomDataSource;
  private cenario!: C.CustomDataSource;
  private year = 2024;
  private radius = 50;
  private clip = false;
  private stopOrbit: (() => void) | null = null;
  private placing: ((lat: number, lon: number) => void) | null = null;
  onHover: (h: Hover) => void = () => {};
  onPick: (p: Picked | null) => void = () => {};
  onCamera: (info: { alt: number; heading: number; pitch: number }) => void = () => {};

  static async create(el: HTMLElement, facility: Facility): Promise<Globe> {
    const g = new Globe();
    const Cesium = (g.Cesium = await loadCesium());
    g.facility = facility;
    Cesium.Ion.defaultAccessToken = "";
    const viewer = (g.viewer = new Cesium.Viewer(el, {
      baseLayer: false as unknown as C.ImageryLayer,
      terrainProvider: createTerrain(Cesium),
      animation: false, timeline: false, baseLayerPicker: false, geocoder: false, homeButton: false,
      sceneModePicker: false, navigationHelpButton: false, fullscreenButton: false, infoBox: false, selectionIndicator: false,
      requestRenderMode: true, maximumRenderTimeChange: Infinity,
      contextOptions: { webgl: { preserveDrawingBuffer: true } },
    }));
    (viewer.cesiumWidget.creditContainer as HTMLElement).style.display = "none";
    const scene = viewer.scene;
    scene.globe.depthTestAgainstTerrain = true;
    scene.globe.baseColor = Cesium.Color.fromCssColorString("#0b1220");
    scene.backgroundColor = Cesium.Color.fromCssColorString("#05080f");
    if (scene.skyAtmosphere) scene.skyAtmosphere.show = true;
    scene.fog.enabled = true;
    scene.verticalExaggeration = 2;
    scene.screenSpaceCameraController.enableCollisionDetection = true;
    g.rings = new Cesium.CustomDataSource("raios");
    g.cenario = new Cesium.CustomDataSource("cenario");
    await viewer.dataSources.add(g.rings);
    await viewer.dataSources.add(g.cenario);
    g.bindEvents();
    return g;
  }

  // ————————————————————————————————— interação
  private bindEvents() {
    const { Cesium, viewer } = this;
    const handler = new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas);
    let last = 0;
    handler.setInputAction((m: { endPosition: C.Cartesian2 }) => {
      const now = performance.now();
      if (now - last < 45) return;
      last = now;
      const e = this.entityAt(m.endPosition);
      viewer.scene.canvas.style.cursor = this.placing ? "crosshair" : e ? "pointer" : "";
      const meta = e && this.meta(e);
      this.onHover(meta ? { x: m.endPosition.x, y: m.endPosition.y, nome: meta.nome, camada: meta.titulo } : null);
    }, Cesium.ScreenSpaceEventType.MOUSE_MOVE);
    handler.setInputAction((c: { position: C.Cartesian2 }) => {
      if (this.placing) {
        const ray = viewer.camera.getPickRay(c.position);
        const pos = ray && viewer.scene.globe.pick(ray, viewer.scene);
        if (pos) {
          const k = Cesium.Cartographic.fromCartesian(pos);
          const cb = this.placing;
          this.placing = null;
          viewer.scene.canvas.style.cursor = "";
          cb(Cesium.Math.toDegrees(k.latitude), Cesium.Math.toDegrees(k.longitude));
        }
        return;
      }
      const e = this.entityAt(c.position);
      this.onPick(e ? this.meta(e) : null);
    }, Cesium.ScreenSpaceEventType.LEFT_CLICK);
    viewer.camera.changed.addEventListener(() => {
      const k = viewer.camera.positionCartographic;
      this.onCamera({ alt: k.height, heading: Cesium.Math.toDegrees(viewer.camera.heading), pitch: Cesium.Math.toDegrees(viewer.camera.pitch) });
    });
    viewer.camera.percentageChanged = 0.05;
  }

  private entityAt(pos: C.Cartesian2): C.Entity | null {
    const picked = this.viewer.scene.pick(pos);
    const id = picked && (picked as { id?: unknown }).id;
    return id instanceof this.Cesium.Entity ? id : null;
  }

  private meta(e: C.Entity): Picked | null {
    const x = e as C.Entity & { _layer?: string; _titulo?: string; _props?: Props; _ll?: [number, number] };
    if (!x._layer) return null;
    return { layerId: x._layer, titulo: x._titulo ?? x._layer, nome: e.name ?? "", props: x._props ?? {}, lat: x._ll?.[0], lon: x._ll?.[1] };
  }

  pickPoint(cb: ((lat: number, lon: number) => void) | null) {
    this.placing = cb;
    this.viewer.scene.canvas.style.cursor = cb ? "crosshair" : "";
  }

  // ————————————————————————————————— imagens de satélite
  private provider(im: Imagery, opt: { ano?: number; data?: string }) {
    const { Cesium } = this;
    let url = im.url === "s2" ? s2Url(opt.ano ?? 2024) : im.url;
    url = url.replace("{time}", im.time === "diario" && opt.data ? opt.data : "default");
    return new Cesium.UrlTemplateImageryProvider({ url, maximumLevel: im.maxLevel, credit: im.credito, enablePickFeatures: false });
  }

  setBase(id: string, opt: { ano?: number; data?: string } = {}) {
    const im = BASES.find((b) => b.id === id) ?? BASES[0];
    const layers = this.viewer.imageryLayers;
    const novo = new this.Cesium.ImageryLayer(this.provider(im, opt));
    layers.add(novo, 0);
    const antigo = this.base;
    this.base = novo;
    // remove a base anterior depois que a nova tiver carregado, para a transição não piscar
    if (antigo) setTimeout(() => { layers.remove(antigo, true); this.render(); }, 900);
    this.render();
  }

  setOverlay(id: string, on: boolean, alpha = 0.7, data?: string) {
    const old = this.overlays.get(id);
    if (old) { this.viewer.imageryLayers.remove(old, true); this.overlays.delete(id); }
    if (on) {
      const im = TEMATICAS.find((t) => t.id === id);
      if (im) {
        const l = new this.Cesium.ImageryLayer(this.provider(im, { data }), { alpha });
        this.viewer.imageryLayers.add(l);
        this.overlays.set(id, l);
      }
    }
    this.render();
  }

  setOverlayAlpha(id: string, alpha: number) {
    const l = this.overlays.get(id);
    if (l) { l.alpha = alpha; this.render(); }
  }

  // ————————————————————————————————— camadas vetoriais
  async setLayer(id: string, on: boolean) {
    const def = LAYERS.find((l) => l.id === id);
    if (!def) return;
    if (on && !this.sources.has(id)) {
      if (!this.loading.has(id)) this.loading.set(id, this.load(def).catch((e) => console.warn("camada", id, e)));
      await this.loading.get(id);
    }
    const ds = this.sources.get(id);
    if (ds) ds.show = on;
    this.render();
  }

  private async load(def: LayerDef) {
    const { Cesium, viewer } = this;
    const r = await fetch(DATA(this.facility.id, `${def.id}.geojson`));
    if (!r.ok) throw new Error(`${def.id}: ${r.status}`);
    const fc = (await r.json()) as { features: Feature[] };
    const ds = new Cesium.CustomDataSource(def.id);
    ds.entities.suspendEvents();
    for (const f of fc.features) {
      const p = f.properties ?? {};
      if (def.filtro && !def.filtro(p)) continue;
      const st = { cor: def.cor, alpha: def.alpha, largura: def.largura, tamanho: def.tamanho, ...(def.estilo?.(p) ?? {}) };
      const cor = Cesium.Color.fromCssColorString(st.cor ?? def.cor);
      const nome = def.nome?.(p) ?? String(p.nome ?? p.Nome ?? p.NOME ?? def.titulo);
      const tag = (e: C.Entity, ll?: [number, number]) => {
        Object.assign(e, { _layer: def.id, _titulo: def.titulo, _props: p, _ll: ll });
        return e;
      };
      this.draw(ds, def, f.geometry, cor, st, nome, tag);
    }
    ds.entities.resumeEvents();
    await viewer.dataSources.add(ds);
    this.sources.set(def.id, ds);
    this.applyFilters(def.id);
  }

  private draw(ds: C.CustomDataSource, def: LayerDef, g: Geo, cor: C.Color, st: { alpha?: number; largura?: number; tamanho?: number; altura?: number; raio?: number },
               nome: string, tag: (e: C.Entity, ll?: [number, number]) => C.Entity) {
    const { Cesium } = this;
    const flat = (ring: number[][]) => Cesium.Cartesian3.fromDegreesArray(ring.flatMap((c) => [c[0], c[1]]));
    const line = (coords: number[][], width: number, a = 1) =>
      tag(ds.entities.add({ name: nome, polyline: { positions: flat(coords), width, material: cor.withAlpha(a), clampToGround: true } }));
    const poly = (rings: number[][][]) => {
      if (def.tipo === "contorno") { rings.forEach((r) => line(r, st.largura ?? 1.5, st.alpha ?? 0.9)); return; }
      if (def.tipo === "edificio") {   // volume extrudado a partir do terreno
        const c = rings[0].reduce((a, p) => [a[0] + p[0] / rings[0].length, a[1] + p[1] / rings[0].length], [0, 0]);
        tag(ds.entities.add({ name: nome, polygon: { hierarchy: new Cesium.PolygonHierarchy(flat(rings[0])), material: cor.withAlpha(0.96), height: 0, heightReference: Cesium.HeightReference.RELATIVE_TO_GROUND,
          extrudedHeight: st.altura ?? 6, extrudedHeightReference: Cesium.HeightReference.RELATIVE_TO_GROUND, outline: true, outlineColor: cor.darken(0.35, new Cesium.Color()) } }), [c[1], c[0]]);
        return;
      }
      tag(ds.entities.add({ name: nome, polygon: {
        hierarchy: new Cesium.PolygonHierarchy(flat(rings[0]), rings.slice(1).map((h) => new Cesium.PolygonHierarchy(flat(h)))),
        material: cor.withAlpha(st.alpha ?? 0.4), classificationType: Cesium.ClassificationType.TERRAIN } }));
    };
    const point = (c: number[]) => {
      if (def.tipo === "coluna" || st.altura) { this.column(ds, { id: "", lat: c[1], lon: c[0], altura: st.altura ?? 600, cor: cor.toCssColorString(), nome, props: {}, raio: st.raio, prisma: def.id === "previstos" }, tag); return; }
      tag(ds.entities.add({ name: nome, position: Cesium.Cartesian3.fromDegrees(c[0], c[1]), point: {
        pixelSize: st.tamanho ?? 7, color: cor.withAlpha(0.92), outlineColor: Cesium.Color.fromCssColorString("#0b1220"), outlineWidth: 1.2,
        heightReference: Cesium.HeightReference.CLAMP_TO_GROUND, disableDepthTestDistance: Number.POSITIVE_INFINITY } }), [c[1], c[0]]);
    };
    const c = g.coordinates as never;
    switch (g.type) {
      case "Point": point(c); break;
      case "MultiPoint": (c as number[][]).forEach(point); break;
      case "LineString": line(c, st.largura ?? 1.5, st.alpha ?? 1); break;
      case "MultiLineString": (c as number[][][]).forEach((l) => line(l, st.largura ?? 1.5, st.alpha ?? 1)); break;
      case "Polygon": poly(c); break;
      case "MultiPolygon": (c as number[][][][]).forEach(poly); break;
      case "GeometryCollection": break;
    }
  }

  /** marcador volumétrico: coluna 3D + rótulo no topo */
  private column(ds: C.CustomDataSource, col: Coluna, tag?: (e: C.Entity, ll?: [number, number]) => C.Entity) {
    const { Cesium } = this;
    const cor = Cesium.Color.fromCssColorString(col.cor);
    const r = col.raio ?? 150;
    // colunas simbólicas somem de perto, para não encobrir o modelo de edificações; chaminés (raio pequeno) ficam
    const ddc = r > 20 ? new Cesium.DistanceDisplayCondition(6500, Number.MAX_VALUE) : undefined;
    const comum = { material: cor.withAlpha(0.85), height: 0, heightReference: Cesium.HeightReference.RELATIVE_TO_GROUND, extrudedHeight: col.altura,
      extrudedHeightReference: Cesium.HeightReference.RELATIVE_TO_GROUND, outline: true, outlineColor: cor.brighten(0.4, new Cesium.Color()), distanceDisplayCondition: ddc };
    let e: C.Entity;
    if (col.prisma) {   // prisma quadrado: licenças, processos e projetos (distingue das usinas, que são cilindros)
      const dLat = r / 110574, dLon = r / (111320 * Math.cos((col.lat * Math.PI) / 180));
      e = ds.entities.add({ name: col.nome, position: Cesium.Cartesian3.fromDegrees(col.lon, col.lat), polygon: { ...comum,
        hierarchy: Cesium.Cartesian3.fromDegreesArray([col.lon - dLon, col.lat - dLat, col.lon + dLon, col.lat - dLat, col.lon + dLon, col.lat + dLat, col.lon - dLon, col.lat + dLat]) } });
    } else {
      e = ds.entities.add({ name: col.nome, position: Cesium.Cartesian3.fromDegrees(col.lon, col.lat), ellipse: { ...comum, semiMajorAxis: r, semiMinorAxis: r, numberOfVerticalLines: 0 } });
    }
    if (tag) tag(e, [col.lat, col.lon]);
    else Object.assign(e, { _layer: "cenario", _titulo: "Cenário", _props: col.props, _ll: [col.lat, col.lon] });
    return e;
  }

  setColumns(layerId: string, titulo: string, cols: Coluna[]) {
    const { Cesium, viewer } = this;
    let ds = this.sources.get(layerId);
    if (!ds) { ds = new Cesium.CustomDataSource(layerId); viewer.dataSources.add(ds); this.sources.set(layerId, ds); }
    ds.entities.removeAll();
    for (const c of cols) {
      const e = this.column(ds, c);
      Object.assign(e, { _layer: layerId, _titulo: titulo, _props: c.props });
      e.label = new Cesium.LabelGraphics({ text: c.nome.length > 34 ? c.nome.slice(0, 33) + "…" : c.nome, font: "600 12px Figtree, sans-serif", fillColor: Cesium.Color.WHITE,
        showBackground: true, backgroundColor: Cesium.Color.fromCssColorString("#0b1220").withAlpha(0.8), backgroundPadding: new Cesium.Cartesian2(6, 4),
        pixelOffset: new Cesium.Cartesian2(0, -14), eyeOffset: new Cesium.Cartesian3(0, c.altura * 2.2, 0), verticalOrigin: Cesium.VerticalOrigin.BOTTOM,
        heightReference: Cesium.HeightReference.CLAMP_TO_GROUND, disableDepthTestDistance: Number.POSITIVE_INFINITY,
        distanceDisplayCondition: new Cesium.DistanceDisplayCondition(0, 90000) });
    }
    this.render();
  }

  /** recolore os polígonos de uma camada (ex.: sub-bacias conforme o cenário) */
  recolor(layerId: string, fn: (p: Props) => string | null, alpha = 0.45) {
    const ds = this.sources.get(layerId);
    if (!ds) return;
    for (const e of ds.entities.values) {
      const c = fn((e as C.Entity & { _props?: Props })._props ?? {});
      if (c && e.polygon) e.polygon.material = new this.Cesium.ColorMaterialProperty(this.Cesium.Color.fromCssColorString(c).withAlpha(alpha));
    }
    this.render();
  }

  /** coroplético municipal: pinta os municípios conforme um indicador escolhido no painel */
  setChoropleth(features: Feature[] | null, corDe: (codigo: string) => string | null, titulo = "Indicador municipal") {
    const { Cesium, viewer } = this;
    let ds = this.sources.get("coropletico");
    if (!ds) { ds = new Cesium.CustomDataSource("coropletico"); viewer.dataSources.add(ds); this.sources.set("coropletico", ds); }
    ds.entities.removeAll();
    for (const f of features ?? []) {
      const cor = corDe(String(f.properties.codigo_ibge));
      if (!cor) continue;
      const polys = (f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates) as number[][][][];
      for (const rings of polys) {
        const e = ds.entities.add({ name: String(f.properties.nome), polygon: { hierarchy: Cesium.Cartesian3.fromDegreesArray(rings[0].flatMap((c) => [c[0], c[1]])),
          material: Cesium.Color.fromCssColorString(cor).withAlpha(0.62), classificationType: Cesium.ClassificationType.TERRAIN } });
        Object.assign(e, { _layer: "municipios", _titulo: titulo, _props: f.properties });
      }
    }
    this.render();
  }

  showSource(id: string, on: boolean) { const ds = this.sources.get(id); if (ds) { ds.show = on; this.render(); } }

  // ————————————————————————————————— filtros (ano e raio)
  setYear(y: number) { this.year = y; LAYERS.filter((l) => l.temporal).forEach((l) => this.applyFilters(l.id)); this.render(); }
  setClip(clip: boolean, radius = this.radius) { this.clip = clip; this.radius = radius; this.sources.forEach((_, id) => this.applyFilters(id)); this.render(); }

  private applyFilters(id: string) {
    const def = LAYERS.find((l) => l.id === id);
    const ds = this.sources.get(id);
    if (!def || !ds) return;
    for (const e of ds.entities.values) {
      const p = (e as C.Entity & { _props?: Props })._props ?? {};
      let ok = true;
      if (def.temporal && p.ano !== undefined) ok = Number(p.ano) === this.year;
      if (ok && this.clip && def.tipo !== "contorno" && typeof p.dist_km === "number") ok = p.dist_km <= this.radius;
      e.show = ok;
    }
  }

  // ————————————————————————————————— unidade, raios e rótulos
  async drawFacility(siteRings: number[][][] | null, plano = false) {
    const { Cesium, facility: f } = this;
    const ds = new Cesium.CustomDataSource("unidade");
    const tagF = (e: C.Entity) => Object.assign(e, { _layer: "unidade", _titulo: "Unidade em análise", _ll: [f.lat, f.lon],
      _props: { Empresa: f.empresa, Unidade: f.unidade, Tipo: f.tipo, "Município": `${f.municipio} (${f.uf})`, "Atividade (CNAE)": f.setor_cnae, "Localização": f.fonte_localizacao } });
    if (siteRings && plano) {   // há modelo de edificações: o sítio vira só um contorno no terreno
      const pos = Cesium.Cartesian3.fromDegreesArray(siteRings[0].flatMap((c) => [c[0], c[1]]));
      tagF(ds.entities.add({ name: f.unidade, polygon: { hierarchy: pos, material: Cesium.Color.fromCssColorString("#34d399").withAlpha(0.1), classificationType: Cesium.ClassificationType.TERRAIN } }));
      ds.entities.add({ polyline: { positions: pos, clampToGround: true, width: 2.5, material: Cesium.Color.fromCssColorString("#34d399") } });
    } else if (siteRings) {
      tagF(ds.entities.add({ name: f.unidade, polygon: { hierarchy: Cesium.Cartesian3.fromDegreesArray(siteRings[0].flatMap((c) => [c[0], c[1]])),
        material: Cesium.Color.fromCssColorString("#34d399").withAlpha(0.55), heightReference: Cesium.HeightReference.RELATIVE_TO_GROUND, height: 0,
        extrudedHeight: 55, extrudedHeightReference: Cesium.HeightReference.RELATIVE_TO_GROUND, outline: true, outlineColor: Cesium.Color.fromCssColorString("#a7f3d0") } }));
    }
    tagF(ds.entities.add({ name: f.unidade, position: Cesium.Cartesian3.fromDegrees(f.lon, f.lat),
      label: { text: f.empresa.toUpperCase(), font: "700 15px Figtree, sans-serif", fillColor: Cesium.Color.fromCssColorString("#052e16"), showBackground: true,
        backgroundColor: Cesium.Color.fromCssColorString("#34d399"), backgroundPadding: new Cesium.Cartesian2(10, 6), verticalOrigin: Cesium.VerticalOrigin.BOTTOM,
        pixelOffset: new Cesium.Cartesian2(0, -46), heightReference: Cesium.HeightReference.CLAMP_TO_GROUND, disableDepthTestDistance: Number.POSITIVE_INFINITY },
      polyline: undefined }));
    await this.viewer.dataSources.add(ds);
    this.sources.set("unidade", ds);
  }

  /** Modelo 3D próprio da unidade (glTF binário, ex.: exportado do Blender), em /data/<unidade>/modelo.glb.
      Convenção esperada: metros, origem no centroide da unidade, X = leste, Y = cima, −Z = norte (padrão do exportador do Blender).
      O Cesium trata +X do glTF como norte, daí a rotação de 90°. A posição usa a altitude real do terreno:
      o exagero vertical da cena é aplicado pelo próprio Cesium ao modelo (verificado com exagero 1× e 2×). */
  private modelo: { e: C.Entity; h: number } | null = null;
  async loadModel(): Promise<boolean> {
    const { Cesium, facility: f, viewer } = this;
    const url = DATA(f.id, "modelo.glb");
    const r = await fetch(url, { method: "HEAD" }).catch(() => null);
    if (!r || !r.ok || /html/.test(r.headers.get("content-type") ?? "")) return false;
    const [amostra] = await Cesium.sampleTerrain(viewer.terrainProvider, 12, [Cesium.Cartographic.fromDegrees(f.lon, f.lat)]);
    const h = amostra?.height ?? 0;
    const pos = Cesium.Cartesian3.fromDegrees(f.lon, f.lat, h);
    const e = viewer.entities.add({ name: f.unidade, position: pos,
      orientation: Cesium.Transforms.headingPitchRollQuaternion(pos, new Cesium.HeadingPitchRoll(Cesium.Math.toRadians(90), 0, 0)), model: { uri: url, minimumPixelSize: 48 } });
    Object.assign(e, { _layer: "unidade", _titulo: "Modelo 3D da unidade", _props: { Unidade: f.unidade }, _ll: [f.lat, f.lon] });
    this.modelo = { e, h };
    this.render();
    return true;
  }

  async drawRings(features: Feature[], selected: number) {
    const { Cesium } = this;
    this.radius = selected;
    this.rings.entities.removeAll();
    for (const f of features) {
      const km = Number(f.properties.raio_km);
      const ring = (f.geometry.coordinates as number[][][])[0];
      const sel = km === selected;
      const cor = Cesium.Color.fromCssColorString(sel ? "#34d399" : "#e2e8f0");
      this.rings.entities.add({ polyline: { positions: Cesium.Cartesian3.fromDegreesArray(ring.flatMap((c) => [c[0], c[1]])), clampToGround: true, width: sel ? 3.5 : 1.5,
        material: sel ? cor : new Cesium.PolylineDashMaterialProperty({ color: cor.withAlpha(0.7), dashLength: 14 }) } });
      const top = ring.reduce((a, b) => (b[1] > a[1] ? b : a));
      this.rings.entities.add({ position: Cesium.Cartesian3.fromDegrees(top[0], top[1]), label: { text: `${km} km`, font: `${sel ? 700 : 500} 12px Figtree, sans-serif`,
        fillColor: sel ? Cesium.Color.fromCssColorString("#052e16") : Cesium.Color.WHITE, showBackground: true, backgroundColor: (sel ? cor : Cesium.Color.fromCssColorString("#0b1220")).withAlpha(0.85),
        backgroundPadding: new Cesium.Cartesian2(6, 3), heightReference: Cesium.HeightReference.CLAMP_TO_GROUND, disableDepthTestDistance: Number.POSITIVE_INFINITY } });
      if (sel) this.rings.entities.add({ polygon: { hierarchy: Cesium.Cartesian3.fromDegreesArray(ring.flatMap((c) => [c[0], c[1]])), material: cor.withAlpha(0.06),
        classificationType: Cesium.ClassificationType.TERRAIN } });
    }
    if (this.clip) this.setClip(true, selected);
    this.render();
  }

  drawLabels(items: { nome: string; lat: number; lon: number }[]) {
    const { Cesium } = this;
    const ds = new Cesium.CustomDataSource("rotulos");
    for (const m of items) ds.entities.add({ position: Cesium.Cartesian3.fromDegrees(m.lon, m.lat), label: { text: m.nome, font: "600 13px Figtree, sans-serif",
      fillColor: Cesium.Color.WHITE, outlineColor: Cesium.Color.fromCssColorString("#0b1220"), outlineWidth: 3, style: Cesium.LabelStyle.FILL_AND_OUTLINE,
      heightReference: Cesium.HeightReference.CLAMP_TO_GROUND, disableDepthTestDistance: Number.POSITIVE_INFINITY,
      distanceDisplayCondition: new Cesium.DistanceDisplayCondition(8000, 260000), scaleByDistance: new Cesium.NearFarScalar(20000, 1.05, 240000, 0.7) } });
    this.viewer.dataSources.add(ds);
    this.sources.set("rotulos", ds);
  }

  // ————————————————————————————————— câmera
  flyHome(km = this.radius, duration = 2.2) {
    const { Cesium, facility: f } = this;
    const range = Math.max(4500, km * 1000 * 2.9);
    this.viewer.camera.flyToBoundingSphere(new Cesium.BoundingSphere(Cesium.Cartesian3.fromDegrees(f.lon, f.lat, 500), 1),
      { duration, offset: new Cesium.HeadingPitchRange(Cesium.Math.toRadians(-18), Cesium.Math.toRadians(km <= 5 ? -28 : -38), range) });
  }

  /** aproximação oblíqua sobre a unidade, para ver o modelo de edificações */
  flyToSite(range = 2400) {
    const { Cesium } = this;
    const alvo = this.sources.get("unidade")?.entities.values[0];
    if (!alvo) return;
    this.viewer.flyTo(alvo, { duration: 1.8, offset: new Cesium.HeadingPitchRange(Cesium.Math.toRadians(35), Cesium.Math.toRadians(-27), range) });
  }

  flyTo(lat: number, lon: number, range = 9000) {
    const { Cesium } = this;
    this.viewer.camera.flyToBoundingSphere(new Cesium.BoundingSphere(Cesium.Cartesian3.fromDegrees(lon, lat, 500), 1),
      { duration: 1.6, offset: new Cesium.HeadingPitchRange(this.viewer.camera.heading, Cesium.Math.toRadians(-32), range) });
  }

  topView() {
    const { Cesium, facility: f } = this;
    this.viewer.camera.flyTo({ destination: Cesium.Cartesian3.fromDegrees(f.lon, f.lat, this.radius * 1000 * 3.2), orientation: { heading: 0, pitch: Cesium.Math.toRadians(-90), roll: 0 }, duration: 1.6 });
  }

  orbit(on: boolean) {
    const { Cesium, viewer, facility: f } = this;
    this.stopOrbit?.();
    this.stopOrbit = null;
    if (!on) { viewer.scene.requestRenderMode = true; return; }
    viewer.scene.requestRenderMode = false;
    const center = Cesium.Cartesian3.fromDegrees(f.lon, f.lat, 500);
    const range = Cesium.Cartesian3.distance(viewer.camera.positionWC, center);
    let heading = viewer.camera.heading;
    const pitch = Math.min(viewer.camera.pitch, Cesium.Math.toRadians(-18));
    const remove = viewer.clock.onTick.addEventListener(() => {
      heading += 0.0022;
      viewer.camera.lookAt(center, new Cesium.HeadingPitchRange(heading, pitch, range));
    });
    this.stopOrbit = () => { remove(); viewer.camera.lookAtTransform(Cesium.Matrix4.IDENTITY); };
  }

  setExaggeration(x: number) {
    const { Cesium, viewer } = this;
    viewer.scene.verticalExaggeration = x;
    // volumes ancorados no terreno não se reposicionam sozinhos quando o exagero muda: força a reconstrução
    const eps = (this.exagTick = this.exagTick ? 0 : 0.01);
    for (let i = 0; i < viewer.dataSources.length; i++) for (const e of viewer.dataSources.get(i).entities.values) {
      if (e.polygon?.extrudedHeight) e.polygon.height = new Cesium.ConstantProperty(eps);
      if (e.ellipse?.extrudedHeight) e.ellipse.height = new Cesium.ConstantProperty(eps);
    }
    this.render();
  }
  private exagTick = 0;
  zoom(f: number) { const c = this.viewer.camera; const h = c.positionCartographic.height; if (f > 0) c.zoomIn(h * 0.35); else c.zoomOut(h * 0.5); this.render(); }
  north() { const c = this.viewer.camera; c.flyTo({ destination: c.positionWC, orientation: { heading: 0, pitch: c.pitch, roll: 0 }, duration: 0.8 }); }
  snapshot(): string { this.viewer.render(); return this.viewer.scene.canvas.toDataURL("image/png"); }
  render() { this.viewer.scene.requestRender(); }
  /** Suspende o desenho do globo enquanto outra vista (deck.gl, 3D Tiles) ocupa a tela. */
  pausar(v: boolean) { this.viewer.useDefaultRenderLoop = !v; if (!v) { this.viewer.resize(); this.render(); } }
  private relevo: C.ImageryLayer | null = null;
  /** Relevo sombreado gerado no R com o rayshader (etapa 14), drapeado sobre a imagem de fundo. */
  async setRelevo(alpha: number | null, meta?: { arquivo: string; limites: [number, number, number, number] }) {
    const { Cesium, viewer } = this;
    if (alpha === null) { if (this.relevo) viewer.imageryLayers.remove(this.relevo, true); this.relevo = null; this.render(); return; }
    if (!this.relevo && meta) {
      const p = await Cesium.SingleTileImageryProvider.fromUrl(DATA(this.facility.id, meta.arquivo), { rectangle: Cesium.Rectangle.fromDegrees(...meta.limites), credit: "Relevo sombreado: rayshader sobre SRTM (NASA/USGS)" });
      if (!this.relevo) { this.relevo = new Cesium.ImageryLayer(p, { alpha }); viewer.imageryLayers.add(this.relevo, 1); }
    }
    if (this.relevo) this.relevo.alpha = alpha;
    this.render();
  }
  destroy() { this.stopOrbit?.(); if (!this.viewer.isDestroyed()) this.viewer.destroy(); }
}
