"use client";
/* Vista 3D Tiles (three.js + 3DTilesRendererJS, NASA-AMMOS): relevo, sítio industrial e levantamentos por drone (OpenDroneMap)
   no padrão aberto OGC 3D Tiles, com medição de distância, desnível e perfil do terreno. */
import { useCallback, useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { EnvironmentControls, TilesRenderer } from "3d-tiles-renderer/three";
import { DebugTilesPlugin, ImageOverlayPlugin, ReorientationPlugin, XYZTilesOverlay } from "3d-tiles-renderer/three/plugins";
import type { AppState } from "./Platform";
import { dataUrl, fmt } from "@/lib/data";
import { s2Url } from "@/lib/imagery";
import { useJson } from "@/lib/hooks";
import { Fonte, Section, Seg, Stat, Switch } from "./ui";

type Modelo = { id: string; titulo: string; tipo: "modelo" | "drone"; url: string; fonte: string; gerado_em: string; data_voo?: string; limitacoes?: string; desloc_vertical_m?: number; n_edificacoes?: number; n_alturas_medidas?: number };
type Manifesto = { terreno: { url: string; altura_solo_m: number; fonte: string }; modelos: Modelo[] };
type Ficha = { id: string; nome: string; categoria: string; altura_m?: number; altura_origem?: string; area_m2?: number; fonte: string };
type Ponto = { lat: number; lon: number; h: number };
type Medida = { a: Ponto; b: Ponto; dist: number; perfil: { d: number; h: number }[] };
type Imagem = "esri" | "s2" | "relevo";

const rad = THREE.MathUtils.degToRad;
const URL_IMG: Record<Exclude<Imagem, "relevo">, { url: string; levels: number; credito: string }> = {
  esri: { url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", levels: 19, credito: "Esri, Maxar, Earthstar Geographics" },
  s2: { url: s2Url(2024), levels: 15, credito: "Sentinel-2 cloudless 2024 (EOX, dados Copernicus modificados)" },
};

class Cena {
  renderer: THREE.WebGLRenderer; scene = new THREE.Scene(); camera: THREE.PerspectiveCamera; controls: EnvironmentControls;
  terreno: TilesRenderer; modelos = new Map<string, TilesRenderer>(); overlay: ImageOverlayPlugin; img: XYZTilesOverlay | null = null; debug: DebugTilesPlugin;
  marcas = new THREE.Group(); sel: { m: THREE.Mesh; mat: THREE.Material | THREE.Material[] } | null = null; raf = 0; ro: ResizeObserver;
  onStats: (s: { visiveis: number; cacheMB: number; carregando: boolean }) => void = () => {}; onErro: (m: string) => void = () => {};
  private t0 = 0;
  constructor(private el: HTMLElement, private lat: number, private lon: number, private solo: number, urlTerreno: string) {
    const r = (this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true }));
    r.setPixelRatio(Math.min(2, window.devicePixelRatio)); r.setSize(el.clientWidth, el.clientHeight); el.appendChild(r.domElement);
    this.scene.background = new THREE.Color("#8fb0d0"); this.scene.fog = new THREE.Fog("#a9c0d6", 9000, 26000);
    this.scene.add(new THREE.HemisphereLight("#ffffff", "#8a8f86", 2.4));
    const sol = new THREE.DirectionalLight("#fff4e0", 2.2); sol.position.set(0.6, 0.9, 0.5); this.scene.add(sol, this.marcas);   // sol a nordeste: sul do trópico, manhã
    this.camera = new THREE.PerspectiveCamera(45, el.clientWidth / el.clientHeight, 4, 45000);
    // enableTileSplitting abria buracos no relevo perto da câmera (3d-tiles-renderer 0.5.5): manter desligado
    this.overlay = new ImageOverlayPlugin({ overlays: [], renderer: r, resolution: 1024, enableTileSplitting: false });
    this.debug = new DebugTilesPlugin({ displayBoxBounds: false, enabled: false });
    this.terreno = this.tiles(urlTerreno, 0); this.terreno.registerPlugin(this.overlay); this.terreno.registerPlugin(this.debug);
    this.controls = new EnvironmentControls(this.scene, this.camera, r.domElement);
    Object.assign(this.controls, { enableDamping: true, minDistance: 30, maxDistance: 16000, cameraRadius: 12, maxAltitude: 0.49 * Math.PI });
    this.inicio();
    this.ro = new ResizeObserver(() => { const w = el.clientWidth, h = el.clientHeight; if (!w || !h) return; r.setSize(w, h); this.camera.aspect = w / h; this.camera.updateProjectionMatrix(); });
    this.ro.observe(el);
    const passo = (t: number) => { this.raf = requestAnimationFrame(passo); this.quadro(t); }; this.raf = requestAnimationFrame(passo);
  }
  private tiles(url: string, dz: number) {
    const t = new TilesRenderer(url);
    t.registerPlugin(new ReorientationPlugin({ lat: rad(this.lat), lon: rad(this.lon), height: this.solo - dz }));   // +X oeste, +Y cima, +Z norte
    t.setCamera(this.camera); t.addEventListener("load-error", (e: { url?: string | URL; error?: Error }) => { if (String(e.url ?? "").includes("/tiles3d/")) this.onErro(`Falha ao carregar ${String(e.url)}`); });
    this.scene.add(t.group); return t;
  }
  private quadro(t: number) {
    this.controls.update(); this.camera.updateMatrixWorld();
    for (const x of [this.terreno, ...this.modelos.values()]) { x.setResolutionFromRenderer(this.camera, this.renderer); x.update(); }
    this.renderer.render(this.scene, this.camera);
    if (t - this.t0 > 500) { this.t0 = t; const xs = [this.terreno, ...this.modelos.values()];
      this.onStats({ visiveis: xs.reduce((a, x) => a + x.visibleTiles.size, 0), cacheMB: xs.reduce((a, x) => a + ((x.lruCache as unknown as { cachedBytes?: number }).cachedBytes ?? 0), 0) / 1e6, carregando: xs.some((x) => x.loadProgress < 1) }); }
  }
  inicio() { this.vai([1300, 950, -1900], [0, 20, 100]); }
  topo() { this.vai([0, 3600, -10], [0, 0, 0]); }
  regiao() { this.vai([2500, 5200, -11500], [0, 0, 0]); }
  private vai(p: number[], alvo: number[]) { this.camera.position.set(p[0], p[1], p[2]); this.camera.lookAt(alvo[0], alvo[1], alvo[2]); this.controls.resetState(); }
  imagem(i: Imagem) {
    if (this.img) { this.overlay.deleteOverlay(this.img); this.img = null; }
    if (i !== "relevo") { this.img = new XYZTilesOverlay({ url: URL_IMG[i].url, levels: URL_IMG[i].levels }); this.overlay.addOverlay(this.img); }
  }
  modelo(m: Modelo, base: string, on: boolean) {
    const t = this.modelos.get(m.id);
    if (on && !t) this.modelos.set(m.id, this.tiles(`${base}/${m.url}`, m.desloc_vertical_m ?? 0));
    if (!on && t) { this.selecionar(null); this.scene.remove(t.group); t.dispose(); this.modelos.delete(m.id); }
  }
  detalhe(e: number) { for (const x of [this.terreno, ...this.modelos.values()]) x.errorTarget = e; }
  limites(on: boolean) { this.debug.enabled = on; this.debug.displayBoxBounds = on; }
  private raio(x: number, y: number) {
    const b = this.renderer.domElement.getBoundingClientRect(); const rc = new THREE.Raycaster();
    rc.setFromCamera(new THREE.Vector2(((x - b.left) / b.width) * 2 - 1, -((y - b.top) / b.height) * 2 + 1), this.camera); return rc;
  }
  toca(x: number, y: number) {
    const hits = this.raio(x, y).intersectObjects([this.terreno.group, ...[...this.modelos.values()].map((t) => t.group)], true).filter((h) => (h.object as THREE.Mesh).isMesh && !(h.object as THREE.LineSegments).isLineSegments);
    return hits[0] ?? null;
  }
  ficha(o: THREE.Object3D): Ficha | null { const u = o.userData as Partial<Ficha>; return u.categoria ? (u as Ficha) : null; }
  selecionar(m: THREE.Mesh | null) {
    if (this.sel) { const novo = this.sel.m.material as THREE.Material; this.sel.m.material = this.sel.mat; novo.dispose(); this.sel = null; }
    if (m) { this.sel = { m, mat: m.material }; m.material = new THREE.MeshStandardMaterial({ color: "#fde047", emissive: "#a16207", emissiveIntensity: 0.55, side: THREE.DoubleSide }); }
  }
  geo(p: THREE.Vector3): Ponto {
    const v = this.terreno.group.worldToLocal(p.clone()); const o = { lat: 0, lon: 0, height: 0 }; this.terreno.ellipsoid.getPositionToCartographic(v, o as never);
    return { lat: THREE.MathUtils.radToDeg(o.lat), lon: THREE.MathUtils.radToDeg(o.lon), h: o.height };
  }
  marca(ps: THREE.Vector3[]) {
    this.marcas.clear(); const s = Math.max(4, this.camera.position.distanceTo(ps[0] ?? this.camera.position) * 0.006);
    for (const p of ps) { const e = new THREE.Mesh(new THREE.SphereGeometry(s, 16, 12), new THREE.MeshBasicMaterial({ color: "#f43f5e", depthTest: false })); e.renderOrder = 10; e.position.copy(p); this.marcas.add(e); }
  }
  /** perfil do relevo entre dois pontos: 90 raios verticais sobre os azulejos já carregados */
  perfil(a: THREE.Vector3, b: THREE.Vector3): Medida {
    const n = 90, rc = new THREE.Raycaster(), L = Math.hypot(b.x - a.x, b.z - a.z); const perfil: Medida["perfil"] = [], linha: THREE.Vector3[] = [];
    for (let i = 0; i <= n; i++) {
      const p = a.clone().lerp(b, i / n); rc.set(new THREE.Vector3(p.x, 6000, p.z), new THREE.Vector3(0, -1, 0));
      const h = rc.intersectObject(this.terreno.group, true).find((k) => (k.object as THREE.Mesh).isMesh);
      if (h) { perfil.push({ d: (i / n) * L, h: this.geo(h.point).h }); linha.push(h.point.clone().add(new THREE.Vector3(0, 6, 0))); }
    }
    if (linha.length > 1) { const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints(linha), new THREE.LineBasicMaterial({ color: "#f43f5e", depthTest: false })); l.renderOrder = 9; this.marcas.add(l); }
    return { a: this.geo(a), b: this.geo(b), dist: L, perfil };
  }
  foto() { this.renderer.render(this.scene, this.camera); return this.renderer.domElement.toDataURL("image/png"); }
  destroy() { cancelAnimationFrame(this.raf); this.ro.disconnect(); this.controls.dispose(); this.terreno.dispose(); this.modelos.forEach((t) => t.dispose()); this.renderer.dispose(); this.renderer.domElement.remove(); }
}

function Perfil({ m }: { m: Medida }) {
  if (m.perfil.length < 2) return <p className="text-[11px] text-slate-400">Sem relevo carregado neste trecho para traçar o perfil.</p>;
  const hs = m.perfil.map((p) => p.h), lo = Math.min(...hs), hi = Math.max(...hs), W = 296, H = 92, k = Math.max(1, hi - lo);
  const X = (d: number) => (d / Math.max(1, m.dist)) * W, Y = (h: number) => 8 + (1 - (h - lo) / k) * (H - 24);
  const d = m.perfil.map((p, i) => `${i ? "L" : "M"}${X(p.d).toFixed(1)},${Y(p.h).toFixed(1)}`).join("");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="mt-2 w-full" role="img" aria-label={`Perfil do terreno: de ${fmt(lo)} a ${fmt(hi)} metros`}>
      <path d={`${d}L${W},${H - 14}L0,${H - 14}Z`} fill="rgba(52,211,153,.22)" /><path d={d} fill="none" stroke="#34d399" strokeWidth="1.8" />
      <text x="0" y={H - 3} fontSize="9.5" fill="#94a3b8">A · mín. {fmt(lo)} m</text><text x={W} y={H - 3} fontSize="9.5" fill="#94a3b8" textAnchor="end">máx. {fmt(hi)} m · B</text>
    </svg>
  );
}

export default function Vista3DTiles({ app }: { app: AppState }) {
  const { fac } = app;
  const base = dataUrl(fac.id, "tiles3d");
  const man = useJson<Manifesto>(fac.id, "tiles3d/manifesto.json");
  const el = useRef<HTMLDivElement>(null); const cena = useRef<Cena | null>(null); const pts = useRef<THREE.Vector3[]>([]);
  const [img, setImg] = useState<Imagem>("esri"); const [ativos, setAtivos] = useState<Set<string>>(new Set(["sitio"]));
  const [detalhe, setDetalhe] = useState(8); const [limites, setLimites] = useState(false); const [medir, setMedir] = useState(false);
  const [ficha, setFicha] = useState<Ficha | null>(null); const [ponto, setPonto] = useState<Ponto | null>(null); const [medida, setMedida] = useState<Medida | null>(null);
  const [st, setSt] = useState({ visiveis: 0, cacheMB: 0, carregando: true }); const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    if (!man || !el.current) return;
    let c: Cena;
    try { c = new Cena(el.current, fac.lat, fac.lon, man.terreno.altura_solo_m, `${base}/${man.terreno.url}`); } catch (e) { setErro(e instanceof Error ? e.message : String(e)); return; }
    cena.current = c; c.onStats = setSt; c.onErro = setErro; (window as unknown as { __cena?: Cena }).__cena = c;   // inspeção em desenvolvimento
    return () => { c.destroy(); cena.current = null; };
  }, [man, base, fac.lat, fac.lon]);
  useEffect(() => { cena.current?.imagem(img); }, [img, man]);
  useEffect(() => { man?.modelos.forEach((m) => cena.current?.modelo(m, base, ativos.has(m.id))); }, [ativos, man, base]);
  useEffect(() => { cena.current?.detalhe(detalhe); }, [detalhe, man, ativos]);
  useEffect(() => { cena.current?.limites(limites); }, [limites, man]);

  const limpar = useCallback(() => { pts.current = []; cena.current?.marca([]); cena.current?.selecionar(null); setMedida(null); setPonto(null); setFicha(null); }, []);
  const clique = useCallback((x: number, y: number) => {
    const c = cena.current; const h = c?.toca(x, y); if (!c) return;
    if (!h) { if (!medir) limpar(); return; }
    if (medir) {
      if (pts.current.length >= 2) pts.current = [];
      pts.current.push(h.point.clone()); c.selecionar(null); setFicha(null); c.marca(pts.current); setPonto(c.geo(h.point));
      setMedida(pts.current.length === 2 ? c.perfil(pts.current[0], pts.current[1]) : null); return;
    }
    const f = c.ficha(h.object); c.selecionar(f ? (h.object as THREE.Mesh) : null); setFicha(f); setPonto(c.geo(h.point)); c.marca([]);
  }, [medir, limpar]);
  const aperto = useRef<[number, number]>([0, 0]);
  const drones = man?.modelos.filter((m) => m.tipo === "drone") ?? [];

  return (
    <div className="absolute inset-0 z-10 bg-ink">
      <div ref={el} className={`absolute inset-0 ${medir ? "cursor-crosshair" : ""}`} onPointerDown={(e) => { aperto.current = [e.clientX, e.clientY]; }}
        onPointerUp={(e) => { if (e.button === 0 && Math.hypot(e.clientX - aperto.current[0], e.clientY - aperto.current[1]) < 5) clique(e.clientX, e.clientY); }} />
      {erro && <div className="absolute left-1/2 top-24 z-20 -translate-x-1/2 rounded-xl bg-red-500/80 px-4 py-2 text-xs text-white">{erro}</div>}
      <aside className="glass rise absolute bottom-3 left-3 top-[76px] z-20 flex w-[330px] flex-col overflow-hidden rounded-2xl">
        <div className="border-b border-white/[0.07] p-3.5">
          <h2 className="text-[15px] font-bold leading-tight text-white">Sítio e relevo em 3D Tiles</h2>
          <p className="mt-1 text-[12px] leading-snug text-slate-300">Clique numa construção para ver a ficha. Arraste para mover, botão direito para girar, roda para aproximar.</p>
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {([["Sítio", () => cena.current?.inicio()], ["De cima", () => cena.current?.topo()], ["Região (20 km)", () => cena.current?.regiao()]] as [string, () => void][]).map(([l, f]) => <button key={l} type="button" onClick={f} className="rounded-lg bg-white/10 px-2.5 py-1 text-[11.5px] font-semibold text-slate-100 hover:bg-white/15">{l}</button>)}
          </div>
        </div>
        <div className="scroll flex-1 overflow-y-auto">
          <Section title="Modelos na cena" hint={`${man?.modelos.length ?? 0} na lista`}>
            {man?.modelos.map((m) => (
              <div key={m.id} className="mb-2">
                <div className="flex items-center gap-2"><Switch on={ativos.has(m.id)} label={m.titulo} onChange={(v) => { setFicha(null); setAtivos((s) => { const n = new Set(s); if (v) n.add(m.id); else n.delete(m.id); return n; }); }} /><span className="text-[12px] leading-tight text-slate-200">{m.titulo}</span></div>
                <div className="ml-10 mt-0.5 text-[10.5px] leading-snug text-slate-500">{m.data_voo ? `Voo de ${m.data_voo}. ` : ""}{m.n_edificacoes ? `${m.n_edificacoes} edificações, ${m.n_alturas_medidas ?? 0} com altura medida. ` : ""}{m.limitacoes}</div>
              </div>
            ))}
            {!drones.length && <div className="rounded-xl bg-white/[0.045] p-2.5 text-[11.5px] leading-snug text-slate-300"><b className="text-white">Levantamento por drone: nenhum importado.</b> Com fotos de um voo autorizado, o OpenDroneMap gera a malha real do sítio e ela aparece aqui. O passo a passo está em <span className="font-semibold text-emerald-300">docs/drone_odm.md</span>.</div>}
          </Section>
          <Section title="Medir no terreno" hint={medir ? "Clique em dois pontos" : "Distância, desnível e perfil"} right={<Switch on={medir} onChange={(v) => { setMedir(v); limpar(); }} label="Medir no terreno" />}>
            {medida ? (<><div className="grid grid-cols-2 gap-2"><Stat label="Distância" value={medida.dist >= 1000 ? fmt(medida.dist / 1000, 2) : fmt(medida.dist)} unit={medida.dist >= 1000 ? "km" : "m"} /><Stat label="Desnível A→B" value={Math.round(medida.b.h - medida.a.h) === 0 ? "0" : `${medida.b.h > medida.a.h ? "+" : "−"}${fmt(Math.abs(medida.b.h - medida.a.h))}`} unit="m" /></div><Perfil m={medida} /></>)
              : <p className="text-[11.5px] leading-snug text-slate-400">{medir ? (ponto ? "Agora clique no segundo ponto." : "Clique no primeiro ponto.") : "Ligue para medir entre dois pontos do terreno ou das construções."}</p>}
            <p className="mt-1.5 text-[10.5px] leading-snug text-slate-500">Relevo SRTM de ~30 m: serve para leitura de vertentes, não para projeto.</p>
          </Section>
          <Section title="Imagem sobre o relevo" defaultOpen>
            <Seg value={img} onChange={setImg} options={[{ v: "esri", l: "Alta resolução" }, { v: "s2", l: "Sentinel-2" }, { v: "relevo", l: "Só relevo" }]} size="sm" />
            {img !== "relevo" && <Fonte>Imagem: {URL_IMG[img].credito}.</Fonte>}
          </Section>
          <Section title="Nível de detalhe" hint={`${st.visiveis} blocos na tela${st.carregando ? " · carregando" : ""}`} defaultOpen={false}>
            <input type="range" min={2} max={32} step={1} value={34 - detalhe} onChange={(e) => setDetalhe(34 - +e.target.value)} className="w-full" aria-label="Nível de detalhe" />
            <div className="flex justify-between text-[10.5px] text-slate-500"><span>mais leve</span><span>mais detalhe</span></div>
            <label className="mt-2 flex cursor-pointer items-center justify-between text-[11.5px] text-slate-300">Mostrar os limites dos blocos<Switch on={limites} onChange={setLimites} label="Mostrar os limites dos blocos" /></label>
          </Section>
          <div className="p-3.5 pt-1"><Fonte>Relevo: {man?.terreno.fonte}. Construções: Microsoft Building Footprints e OpenStreetMap. Leitura em OGC 3D Tiles pelo 3DTilesRendererJS (NASA-AMMOS).</Fonte>
            <button type="button" onClick={() => { const c = cena.current; if (!c) return; const a = document.createElement("a"); a.href = c.foto(); a.download = `${fac.id}_3dtiles.png`; a.click(); }} className="mt-2.5 w-full rounded-lg bg-white/10 py-2 text-[12px] font-semibold text-white hover:bg-white/15">Baixar imagem da cena</button></div>
        </div>
      </aside>
      {(ficha || (ponto && !medir)) && (
        <div className="glass rise absolute left-[354px] top-[76px] z-30 w-[320px] rounded-2xl p-3.5">
          <div className="flex items-start gap-2"><div className="min-w-0 flex-1"><div className="text-[10.5px] font-semibold uppercase tracking-wider text-emerald-300">{ficha?.categoria ?? "Ponto no terreno"}</div><div className="text-[14px] font-bold leading-snug text-white">{ficha?.nome ?? `${fmt(ponto?.h ?? 0)} m de altitude`}</div></div>
            <button type="button" onClick={limpar} aria-label="Fechar" className="grid h-7 w-7 place-items-center rounded-lg text-slate-400 hover:bg-white/10 hover:text-white">✕</button></div>
          <dl className="mt-1.5 text-[12px]">
            {([["Altura", ficha?.altura_m !== undefined ? `${fmt(ficha.altura_m, 1)} m` : null], ["Origem da altura", ficha?.altura_origem], ["Área da pegada", ficha?.area_m2 ? `${fmt(ficha.area_m2)} m²` : null], ["Coordenadas", ponto ? `${ponto.lat.toFixed(5)}, ${ponto.lon.toFixed(5)}` : null], ["Fonte", ficha?.fonte]] as [string, string | null | undefined][]).filter(([, v]) => v).map(([k, v]) => (
              <div key={k} className="flex justify-between gap-3 border-b border-white/[0.05] py-1.5 last:border-0"><dt className="shrink-0 text-slate-400">{k}</dt><dd className="text-right font-medium text-slate-100">{v}</dd></div>))}
          </dl>
        </div>
      )}
    </div>
  );
}
