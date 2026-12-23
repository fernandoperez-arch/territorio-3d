"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Globe, type Facility, type Hover, type Picked } from "@/lib/globe";
import { LAYERS } from "@/lib/layers";
import { BASES, S2_ANOS } from "@/lib/imagery";
import { getJson, dataUrl, type Catalogo, type Municipio, type FC } from "@/lib/data";
import { CursorTip, Seg, Tip } from "./ui";
import LeftPanel from "./LeftPanel";
import RightPanel from "./RightPanel";
import Timeline from "./Timeline";
import FeatureCard from "./FeatureCard";
import Legend from "./Legend";
import { montarLegenda, comporFigura } from "@/lib/legend";
import { BASE } from "@/lib/base";

const espera = () => <div className="absolute inset-0 z-10 grid place-items-center bg-ink text-sm text-slate-400">Carregando a vista…</div>;
const VistaAnalitica = dynamic(() => import("./VistaAnalitica"), { ssr: false, loading: espera });
const Vista3DTiles = dynamic(() => import("./Vista3DTiles"), { ssr: false, loading: espera });
type Visao = "globo" | "analise" | "tiles";
const VISOES: { v: Visao; l: string; tip: string }[] = [
  { v: "globo", l: "Globo", tip: "Território em 3D com todas as camadas (CesiumJS)" },
  { v: "analise", l: "Análise", tip: "Água, resíduos, população e queimadas agregados (deck.gl)" },
  { v: "tiles", l: "Sítio 3D", tip: "Relevo, fábrica e levantamentos por drone em 3D Tiles (3DTilesRendererJS)" },
];

export const ANOS = Array.from({ length: 13 }, (_, i) => 2014 + i);

export type AppState = {
  fac: Facility; cat: Catalogo; muns: Municipio[]; globe: Globe;
  raio: number; ano: number; ativos: Set<string>;
};

export default function Platform() {
  const el = useRef<HTMLDivElement>(null);
  const globeRef = useRef<Globe | null>(null);
  const [globe, setGlobe] = useState<Globe | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [facs, setFacs] = useState<Facility[]>([]);
  const [fac, setFac] = useState<Facility | null>(null);
  const [cat, setCat] = useState<Catalogo>({});
  const [muns, setMuns] = useState<Municipio[]>([]);
  const [ativos, setAtivos] = useState<Set<string>>(new Set());
  const [base, setBase] = useState("s2");
  const [dataGibs, setDataGibs] = useState("");
  const [overlays, setOverlays] = useState<Record<string, number>>({});
  const [raio, setRaio] = useState(() => { const r = typeof window !== "undefined" ? Number(new URLSearchParams(window.location.search).get("raio")) : 0; return [1, 5, 10, 25, 50].includes(r) ? r : 10; });
  const [clip, setClip] = useState(false);
  const [ano, setAno] = useState(2024);
  const [exag, setExag] = useState(2);
  const [orbit, setOrbit] = useState(false);
  const [hover, setHover] = useState<Hover>(null);
  const [picked, setPicked] = useState<Picked | null>(null);
  const [esq, setEsq] = useState(true);
  const [dir, setDir] = useState(true);
  const [visao, setVisao] = useState<Visao>(() => { const v = typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("visao") : null; return VISOES.some((x) => x.v === v) ? (v as Visao) : "globo"; });
  const [relevo, setRelevo] = useState<number | null>(null);
  const raios = useRef<FC | null>(null);

  // ——— inicialização da cena
  useEffect(() => {
    let vivo = true;
    (async () => {
      try {
        const lista = (await getJson<Facility[]>(`${BASE}/data/facilities.json`)) ?? [];
        if (!lista.length || !el.current) throw new Error("Nenhuma unidade cadastrada em /data/facilities.json");
        const f = lista[0];
        const g = await Globe.create(el.current, f);
        if (!vivo) { g.destroy(); return; }
        globeRef.current = g;
        (window as unknown as { __globe?: Globe }).__globe = g; // inspeção em desenvolvimento
        g.onHover = setHover;
        g.onPick = setPicked;
        const [c, m, r, u] = await Promise.all([
          getJson<Catalogo>(dataUrl(f.id, "catalogo.json")), getJson<Municipio[]>(dataUrl(f.id, "municipios.json")),
          getJson<FC>(dataUrl(f.id, "raios.geojson")), getJson<FC>(dataUrl(f.id, "unidade.geojson")),
        ]);
        if (!vivo) return;
        raios.current = r;
        g.setBase("s2", { ano: 2024 });
        const site = u?.features?.[0]?.geometry;
        await g.drawFacility(site ? ((site.type === "Polygon" ? site.coordinates : (site.coordinates as never[])[0]) as number[][][]) : null, !!c?.edificios);
        if (r) await g.drawRings(r.features as never, raio);
        if (c?.modelo) g.loadModel(); // modelo.glb registrado no catálogo da unidade
        if (m) g.drawLabels(m.filter((x) => x.menor_raio_km <= 50).map((x) => ({ nome: x.nome, lat: x.lat_ref, lon: x.lon_ref })));
        const catalogo = c ?? {};
        const iniciais = new Set(LAYERS.filter((l) => l.ativo && catalogo[l.id]).map((l) => l.id));
        setFacs(lista); setFac(f); setCat(catalogo); setMuns(m ?? []); setAtivos(iniciais); setGlobe(g);
        g.setYear(2024);
        iniciais.forEach((id) => g.setLayer(id, true));
        if (new URLSearchParams(window.location.search).get("vista") === "fabrica") { g.flyHome(raio, 0); g.setBase("esri"); setBase("esri"); setTimeout(() => g.flyToSite(), 2500); } else g.flyHome(raio, 0);
      } catch (e) { setErro(e instanceof Error ? e.message : String(e)); }
    })();
    return () => { vivo = false; globeRef.current?.destroy(); globeRef.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const anoS2 = useMemo(() => Math.min(Math.max(ano, S2_ANOS[0]), S2_ANOS[S2_ANOS.length - 1]), [ano]);
  const baseDef = BASES.find((b) => b.id === base) ?? BASES[0];

  const toggle = useCallback((id: string, on: boolean) => {
    setAtivos((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });
    globeRef.current?.setLayer(id, on);
  }, []);
  const mudarBase = useCallback((id: string) => { setBase(id); globeRef.current?.setBase(id, { ano: anoS2, data: dataGibs || undefined }); }, [anoS2, dataGibs]);
  const mudarAno = useCallback((y: number) => {
    setAno(y);
    const g = globeRef.current; if (!g) return;
    g.setYear(y);
    if (base === "s2") { const a = Math.min(Math.max(y, S2_ANOS[0]), S2_ANOS[S2_ANOS.length - 1]); if (a !== anoS2) g.setBase("s2", { ano: a }); }
  }, [base, anoS2]);
  const mudarData = useCallback((d: string) => {
    setDataGibs(d);
    const g = globeRef.current; if (!g) return;
    if (baseDef.time === "diario") g.setBase(base, { data: d || undefined });
    Object.entries(overlays).forEach(([id, a]) => g.setOverlay(id, true, a, d || undefined));
  }, [base, baseDef, overlays]);
  const mudarOverlay = useCallback((id: string, alpha: number | null) => {
    setOverlays((o) => { const n = { ...o }; if (alpha === null) delete n[id]; else n[id] = alpha; return n; });
    const g = globeRef.current; if (!g) return;
    if (alpha === null) g.setOverlay(id, false);
    else if (overlays[id] === undefined) g.setOverlay(id, true, alpha, dataGibs || undefined);
    else g.setOverlayAlpha(id, alpha);
  }, [overlays, dataGibs]);
  const mudarRaio = useCallback((km: number) => {
    setRaio(km);
    const g = globeRef.current; if (!g || !raios.current) return;
    g.drawRings(raios.current.features as never, km);
    g.flyHome(km, 1.4);
  }, []);
  const mudarClip = useCallback((v: boolean) => { setClip(v); globeRef.current?.setClip(v, raio); }, [raio]);
  useEffect(() => { if (clip) globeRef.current?.setClip(true, raio); }, [raio, clip]);
  const mudarOrbit = useCallback((v: boolean) => { setOrbit(v); globeRef.current?.orbit(v); }, []);
  const legenda = useMemo(() => montarLegenda(ativos, cat, base, overlays, raio, base === "s2" ? anoS2 : null, !!cat.edificios), [ativos, cat, base, overlays, raio, anoS2]);
  const foto = useCallback(async () => {
    const g = globeRef.current; if (!g || !fac) return;
    const a = document.createElement("a");
    a.href = await comporFigura(g.snapshot(), `${fac.empresa} — ${fac.municipio} (${fac.uf})`, `Raio de análise: ${raio} km · ano de referência das camadas temporais: ${ano}`, legenda).catch(() => g.snapshot());
    a.download = `${fac.id}_${raio}km_${ano}.png`; a.click();
  }, [fac, raio, ano, legenda]);

  useEffect(() => { globe?.pausar(visao !== "globo"); if (visao !== "globo") { setHover(null); setPicked(null); } }, [visao, globe]);
  const mudarRelevo = useCallback((a: number | null) => { setRelevo(a); globeRef.current?.setRelevo(a, cat.relevo_rayshader as never); }, [cat]);
  const noGlobo = visao === "globo";

  const app: AppState | null = globe && fac ? { fac, cat, muns, globe, raio, ano, ativos } : null;

  return (
    <div className="relative h-screen w-screen overflow-hidden bg-ink">
      <div ref={el} className="absolute inset-0" />
      {!app && !erro && <div className="absolute inset-0 grid place-items-center text-sm text-slate-400">Carregando relevo, imagens de satélite e camadas…</div>}
      {erro && <div className="absolute inset-0 grid place-items-center p-8 text-center text-sm text-red-300">Não foi possível iniciar a cena 3D: {erro}</div>}

      {/* barra superior */}
      <header className="pointer-events-none absolute inset-x-0 top-0 z-30 flex items-start justify-between gap-3 p-3">
        <div className="glass pointer-events-auto flex items-center gap-3 rounded-2xl py-2 pl-2.5 pr-4">
          <button type="button" onClick={() => setEsq(!esq)} aria-label="Mostrar ou ocultar camadas" className="grid h-9 w-9 place-items-center rounded-xl bg-emerald-400 text-emerald-950">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinejoin="round"><path d="M12 3l9 5-9 5-9-5 9-5z" /><path d="M3 13l9 5 9-5" /></svg>
          </button>
          <div className="leading-tight">
            <div className="text-[15px] font-extrabold tracking-tight text-white">Território 3D</div>
            <div className="text-[11px] text-slate-400">Inteligência territorial · impactos cumulativos · Brasil</div>
          </div>
          {fac && (
            <div className="ml-2 hidden border-l border-white/10 pl-3 md:block">
              <select aria-label="Unidade em análise" value={fac.id} onChange={() => undefined} className="max-w-[300px] truncate bg-transparent text-[13px] font-semibold text-white outline-none">
                {facs.map((f) => <option key={f.id} value={f.id} className="bg-slate-900">{f.empresa} — {f.municipio}/{f.uf}</option>)}
              </select>
              <div className="text-[11px] text-slate-400">{fac.tipo}</div>
            </div>
          )}
        </div>
        {app && <div className="glass pointer-events-auto rounded-2xl p-2" role="group" aria-label="Modo de visualização"><Seg value={visao} onChange={setVisao} options={VISOES} /></div>}
        <div className="glass pointer-events-auto hidden max-w-md items-center gap-2 rounded-2xl px-3 py-2 text-[11px] leading-snug text-slate-300 xl:flex">
          <span className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-amber-400/20 text-[11px] font-bold text-amber-300">!</span>
          Proximidade não é causalidade: os alertas são triagem de risco territorial e exigem validação documental e de campo.
        </div>
        <button type="button" onClick={() => setDir(!dir)} className="glass pointer-events-auto rounded-2xl px-3.5 py-2.5 text-xs font-semibold text-slate-100 hover:bg-white/10">{dir ? "Ocultar análise" : "Abrir análise"}</button>
      </header>

      {app && visao === "analise" && <VistaAnalitica app={app} mudarRaio={mudarRaio} />}
      {app && visao === "tiles" && <Vista3DTiles app={app} />}
      {app && esq && noGlobo && (
        <LeftPanel app={app} toggle={toggle} base={base} mudarBase={mudarBase} anoS2={anoS2} dataGibs={dataGibs} mudarData={mudarData} overlays={overlays} mudarOverlay={mudarOverlay}
          mudarRaio={mudarRaio} clip={clip} mudarClip={mudarClip} relevo={relevo} mudarRelevo={mudarRelevo} exag={exag} mudarExag={(x) => { setExag(x); app.globe.setExaggeration(x); }} />
      )}
      {app && dir && <RightPanel app={app} mudarRaio={mudarRaio} toggle={toggle} />}
      {app && noGlobo && <Timeline ano={ano} anos={ANOS} onChange={mudarAno} base={baseDef.titulo} anoS2={base === "s2" ? anoS2 : null} esq={esq} dir={dir} />}

      {/* controles da câmera */}
      {app && noGlobo && (
        <div className={`absolute bottom-28 z-30 flex flex-col gap-1.5 transition-all ${dir ? "right-[432px]" : "right-3"}`}>
          {[
            { t: "Aproximar", f: () => app.globe.zoom(1), i: <path d="M12 5v14M5 12h14" /> },
            { t: "Afastar", f: () => app.globe.zoom(-1), i: <path d="M5 12h14" /> },
            { t: "Voltar à unidade em vista 3D", f: () => app.globe.flyHome(raio), i: <><path d="M3 11l9-8 9 8" /><path d="M5 10v10h14V10" /></> },
            ...(cat.edificios ? [{ t: "Ver a fábrica de perto (modelo 3D, imagem de alta resolução)", f: () => { if (base === "s2") mudarBase("esri"); app.globe.flyToSite(); }, i: <><path d="M3 21V9l6 3V9l6 3V5h4v16z" /><path d="M7 17h2M12 17h2" /></> }] : []),
            { t: "Vista de topo", f: () => app.globe.topView(), i: <><rect x="4" y="4" width="16" height="16" rx="2" /><circle cx="12" cy="12" r="2.5" /></> },
            { t: "Apontar para o norte", f: () => app.globe.north(), i: <><path d="M12 3l5 16-5-4-5 4z" /></> },
            { t: orbit ? "Parar de girar" : "Girar em torno da unidade", f: () => mudarOrbit(!orbit), i: <><path d="M21 12a9 9 0 1 1-3-6.7" /><path d="M21 4v5h-5" /></>, on: orbit },
            { t: "Exportar figura com título, legenda e fontes (PNG)", f: foto, i: <><rect x="3" y="6" width="18" height="14" rx="2" /><circle cx="12" cy="13" r="3.5" /><path d="M8 6l1.5-2h5L16 6" /></> },
          ].map((b) => (
            <Tip key={b.t} label={b.t} side="left">
              <button type="button" aria-label={b.t} onClick={b.f} className={`glass grid h-9 w-9 place-items-center rounded-xl transition hover:bg-white/15 ${b.on ? "!bg-emerald-400 text-emerald-950" : "text-slate-100"}`}>
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">{b.i}</svg>
              </button>
            </Tip>
          ))}
        </div>
      )}

      {app && noGlobo && <Legend grupos={legenda} esq={esq} dir={dir} />}
      {noGlobo && hover && !picked && <CursorTip x={hover.x} y={hover.y} title={hover.nome} subtitle={hover.camada} />}
      {app && noGlobo && picked && <FeatureCard picked={picked} app={app} onClose={() => setPicked(null)} esq={esq} />}
    </div>
  );
}
