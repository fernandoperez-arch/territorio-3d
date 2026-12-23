"use client";
import { useEffect, useMemo, useState } from "react";
import type { AppState } from "./Platform";
import { useJson } from "@/lib/hooks";
import { getJson, dataUrl, fmt, type FC } from "@/lib/data";
import { Badge, Bars, Fonte, LineChart, Section } from "./ui";

type Indicador = { id: string; nome: string; vec: string; dimensao: string; unidade: string; fonte: string; url?: string; tabela?: string; metodo?: string; limitacoes?: string;
  series: Record<string, [number, number][]>; cenarios?: Record<string, Record<string, number>> };
type Arq = { indicadores: Indicador[]; lacunas: { item: string; motivo: string; como_obter?: string }[] };

const GRUPOS: { id: string; rotulo: string; cor: string; filtro: (i: Indicador) => boolean }[] = [
  { id: "solo", rotulo: "Uso do solo", cor: "#a3e635", filtro: (i) => ["uso_do_solo", "biodiversidade"].includes(i.vec) && !/^(res_|san_)/.test(i.id) },
  { id: "agua", rotulo: "Água", cor: "#38bdf8", filtro: (i) => ["agua_superficial", "agua_subterranea"].includes(i.vec) && !/^san_/.test(i.id) },
  { id: "saneamento", rotulo: "Saneamento", cor: "#22d3ee", filtro: (i) => /^(san_|snis_)/.test(i.id) || /esgoto|agua_rede/.test(i.id) },
  { id: "residuos", rotulo: "Resíduos e aterros", cor: "#d6a15c", filtro: (i) => /^res_/.test(i.id) || /lixo/.test(i.id) },
  { id: "populacao", rotulo: "População", cor: "#c4b5fd", filtro: (i) => i.vec === "demografia" || /^popproj_/.test(i.id) },
  { id: "saude", rotulo: "Saúde e leitos", cor: "#f87171", filtro: (i) => i.vec === "saude" || /^sau_/.test(i.id) },
  { id: "educacao", rotulo: "Creches e escolas", cor: "#fbbf24", filtro: (i) => /^edu_/.test(i.id) || /alfabet/.test(i.id) },
  { id: "habitacao", rotulo: "Habitação e imóveis", cor: "#f472b6", filtro: (i) => i.vec === "habitacao" || /^imo_/.test(i.id) },
  { id: "emprego", rotulo: "Emprego e economia", cor: "#facc15", filtro: (i) => ["economia", "emprego_renda"].includes(i.vec) || /^emp_/.test(i.id) },
  { id: "social", rotulo: "Vulnerabilidade e segurança", cor: "#fb7185", filtro: (i) => /^soc_/.test(i.id) || (i.vec === "comunidades" && !/^ab_/.test(i.id)) || i.vec === "malha_viaria" },
  { id: "clima", rotulo: "Clima", cor: "#fb923c", filtro: (i) => ["clima", "qualidade_ar"].includes(i.vec) },
  { id: "adapta", rotulo: "AdaptaBrasil", cor: "#94a3b8", filtro: (i) => /^ab_/.test(i.id) },
];
const CORES = ["#34d399", "#38bdf8", "#facc15", "#f472b6", "#c4b5fd", "#fb923c"];
const ESCALA = ["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"];
const USO = [["mb_vegetacao_nativa_pct", "Vegetação nativa", "#22c55e"], ["mb_silvicultura_pct", "Silvicultura (eucalipto)", "#14b8a6"], ["mb_cana_pct", "Cana-de-açúcar", "#facc15"],
  ["mb_pastagem_pct", "Pastagem", "#d4a373"], ["mb_area_urbanizada_pct", "Área urbanizada", "#f472b6"]] as const;

export default function TerritoryPanel({ app }: { app: AppState }) {
  const { fac, muns, globe } = app;
  const a1 = useJson<Arq>(fac.id, "indicadores.json");
  const a2 = useJson<Arq>(fac.id, "indicadores_saneamento.json");
  const a3 = useJson<Arq>(fac.id, "indicadores_social.json");
  const arq = useMemo<Arq | null>(() => (a1 ? { indicadores: [...a1.indicadores, ...(a2?.indicadores ?? []), ...(a3?.indicadores ?? [])], lacunas: [...(a1.lacunas ?? []), ...(a2?.lacunas ?? []), ...(a3?.lacunas ?? [])] } : null), [a1, a2, a3]);
  const [sel, setSel] = useState<string[]>([]);
  const [grupo, setGrupo] = useState("solo");
  const [busca, setBusca] = useState("");
  const [indId, setIndId] = useState<string | null>(null);
  const [pintado, setPintado] = useState<string | null>(null);
  const [malha, setMalha] = useState<FC | null>(null);

  useEffect(() => { const base = muns.filter((m) => m.dist_km <= 10).sort((a, b) => Number(b.sede_do_caso) - Number(a.sede_do_caso) || a.dist_km - b.dist_km).slice(0, 4).map((m) => m.codigo_ibge); setSel(base); }, [muns]);
  useEffect(() => { getJson<FC>(dataUrl(fac.id, "municipios.geojson")).then(setMalha); }, [fac.id]);
  useEffect(() => () => globe.setChoropleth(null, () => null), [globe]);

  const nome = (c: string) => muns.find((m) => m.codigo_ibge === c)?.nome ?? c;
  const porId = useMemo(() => new Map((arq?.indicadores ?? []).map((i) => [i.id, i])), [arq]);
  const g = GRUPOS.find((x) => x.id === grupo)!;
  const candidatos = useMemo(() => (arq?.indicadores ?? []).filter((i) => g.filtro(i) && (!busca || i.nome.toLowerCase().includes(busca.toLowerCase()))), [arq, g, busca]);
  const ind = (indId && porId.get(indId)) || candidatos[0] || null;
  const principal = sel[0] ?? fac.codigo_ibge;

  const pintar = (i: Indicador) => {
    if (pintado === i.id) { setPintado(null); globe.setChoropleth(null, () => null); return; }
    const ult = (c: string) => { const s = i.series[c]; return s?.length ? s[s.length - 1][1] : NaN; };
    const vals = muns.map((m) => ult(m.codigo_ibge)).filter(Number.isFinite).sort((a, b) => a - b);
    if (!vals.length || !malha) return;
    const q = (p: number) => vals[Math.min(vals.length - 1, Math.floor(p * vals.length))];
    const cortes = [q(0.2), q(0.4), q(0.6), q(0.8)];
    globe.setChoropleth(malha.features as never, (c) => { const v = ult(c); return Number.isFinite(v) ? ESCALA[cortes.filter((x) => v > x).length] : null; }, i.nome);
    setPintado(i.id);
  };

  if (!arq) return <div className="p-4 text-xs text-slate-400">Carregando indicadores municipais…</div>;
  const serieLonga = ind ? Math.max(0, ...sel.map((c) => ind.series[c]?.length ?? 0)) > 2 : false;

  return (
    <div>
      <div className="border-b border-white/[0.07] p-3.5">
        <h2 className="text-[15px] font-bold text-white">Trajetória do território</h2>
        <p className="mt-1 text-[12px] leading-snug text-slate-300">{arq.indicadores.length} séries municipais para os {muns.length} municípios do raio de 50 km — o diagnóstico como filme, não como fotografia. Escolha até quatro municípios para comparar.</p>
        <div className="mt-2 flex flex-wrap gap-1">
          {muns.filter((m) => m.dist_km <= 35).map((m) => { const i = sel.indexOf(m.codigo_ibge); return (
            <button key={m.codigo_ibge} type="button" onClick={() => setSel((s) => (s.includes(m.codigo_ibge) ? s.filter((x) => x !== m.codigo_ibge) : [...s, m.codigo_ibge].slice(-4)))}
              className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold transition ${i >= 0 ? "text-slate-950" : "bg-white/[0.06] text-slate-300 hover:bg-white/10"}`} style={i >= 0 ? { background: CORES[i] } : undefined}>{m.nome}</button>
          ); })}
        </div>
      </div>

      <Section title={`Uso e cobertura da terra — ${nome(principal)}`} hint="MapBiomas Coleção 11, 1985–2025 · % da área municipal" cor="#a3e635">
        <LineChart height={170} fmtY={(v) => `${fmt(v)}%`} series={USO.filter(([id]) => porId.get(id)?.series[principal]?.length).map(([id, n, cor]) => ({ nome: n, cor, pontos: porId.get(id)!.series[principal] }))} />
        <div className="mt-2 grid grid-cols-2 gap-1.5">
          {USO.map(([id, n, cor]) => { const s = porId.get(id)?.series[principal]; if (!s?.length) return null; const a = s[0], b = s[s.length - 1]; const d = b[1] - a[1];
            return <div key={id} className="rounded-lg bg-white/[0.045] p-2"><div className="flex items-center gap-1 text-[10.5px] text-slate-400"><i className="h-2 w-2 rounded-full" style={{ background: cor }} />{n}</div>
              <div className="text-[13px] font-bold text-white">{fmt(b[1], 1)} % <span className={`text-[10.5px] font-semibold ${d > 0 ? "text-amber-300" : "text-sky-300"}`}>{d > 0 ? "+" : ""}{fmt(d, 1)} p.p. desde {a[0]}</span></div></div>; })}
        </div>
        <Fonte>MapBiomas, Coleção 11 — estatística oficial por município. Resolução de 30 m; classes agregadas em macroclasses pela plataforma.</Fonte>
      </Section>

      <Section title="Explorar indicadores" hint="População, saneamento, resíduos, saúde, escolas, imóveis, emprego, clima">
        <div className="mb-2 flex flex-wrap gap-1">
          {GRUPOS.map((x) => <button key={x.id} type="button" onClick={() => { setGrupo(x.id); setIndId(null); }} className={`rounded-lg px-2 py-1 text-[11px] font-semibold ring-1 transition ${grupo === x.id ? "text-slate-950 ring-transparent" : "text-slate-300 ring-white/10 hover:bg-white/[0.06]"}`} style={grupo === x.id ? { background: x.cor } : undefined}>{x.rotulo}</button>)}
        </div>
        <input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder={`Buscar entre ${candidatos.length} indicadores…`} className="mb-2 w-full rounded-lg bg-white/[0.07] px-2.5 py-1.5 text-[12px] text-white outline-none placeholder:text-slate-500 focus:ring-1 focus:ring-emerald-400/60" />
        <div className="scroll mb-2 max-h-40 overflow-y-auto rounded-lg ring-1 ring-white/10">
          {candidatos.map((i) => <button key={i.id} type="button" onClick={() => setIndId(i.id)} className={`block w-full border-b border-white/[0.05] px-2.5 py-1.5 text-left text-[11.5px] leading-snug last:border-0 ${ind?.id === i.id ? "bg-emerald-400/15 text-white" : "text-slate-300 hover:bg-white/[0.06]"}`}>{i.nome}<span className="ml-1 text-slate-500">{i.unidade}</span></button>)}
          {!candidatos.length && <div className="p-3 text-center text-[11.5px] text-slate-500">Nenhum indicador encontrado.</div>}
        </div>
        {ind && (
          <div className="rounded-xl bg-white/[0.045] p-2.5">
            <div className="flex items-start justify-between gap-2">
              <div className="text-[12.5px] font-bold leading-snug text-white">{ind.nome}</div>
              <button type="button" onClick={() => pintar(ind)} className={`shrink-0 rounded-lg px-2 py-1 text-[10.5px] font-bold ${pintado === ind.id ? "bg-amber-300 text-amber-950" : "bg-emerald-400 text-emerald-950"}`}>{pintado === ind.id ? "Limpar mapa" : "Pintar no mapa"}</button>
            </div>
            <div className="mb-2 text-[10.5px] text-slate-400">{ind.unidade}</div>
            {serieLonga
              ? <LineChart height={150} fmtY={(v) => fmt(v, Math.abs(v) < 10 ? 2 : 0)} series={sel.filter((c) => ind.series[c]?.length).map((c) => ({ nome: nome(c), cor: CORES[sel.indexOf(c)], pontos: ind.series[c] }))} />
              : <Bars unit={(v) => fmt(v, 2)} items={muns.filter((m) => ind.series[m.codigo_ibge]?.length).map((m) => ({ label: m.nome, value: ind.series[m.codigo_ibge].slice(-1)[0][1], sub: String(ind.series[m.codigo_ibge].slice(-1)[0][0]), cor: sel.includes(m.codigo_ibge) ? CORES[sel.indexOf(m.codigo_ibge)] : "#64748b" })).sort((a, b) => b.value - a.value).slice(0, 14)} />}
            {ind.cenarios?.[principal] && (
              <div className="mt-2">
                <div className="mb-1 text-[10.5px] font-semibold uppercase tracking-wide text-slate-400">Cenários futuros — {nome(principal)}</div>
                <div className="flex flex-wrap gap-1">{Object.entries(ind.cenarios[principal]).map(([k, v]) => <Badge key={k} cor={v > 0.6 ? "#f87171" : v > 0.4 ? "#facc15" : "#34d399"}>{k.replace(/_/g, " ")}: {fmt(v, 2)}</Badge>)}</div>
              </div>
            )}
            {pintado === ind.id && <div className="mt-2 flex items-center gap-1 text-[10.5px] text-slate-400">menor {ESCALA.map((c) => <i key={c} className="h-2.5 w-6" style={{ background: c }} />)} maior · quintis do último ano</div>}
            <Fonte><b className="text-slate-400">{ind.fonte}</b>{ind.tabela && ` · ${ind.tabela}`}. {ind.metodo} {ind.limitacoes && <>Limitação: {ind.limitacoes}</>}</Fonte>
          </div>
        )}
      </Section>

      {arq.lacunas?.length > 0 && (
        <Section title="Lacunas de dados" hint={`${arq.lacunas.length} itens`} defaultOpen={false} cor="#f87171">
          {arq.lacunas.map((l, i) => <div key={i} className="mb-1.5 text-[11.5px] leading-snug text-slate-300"><b className="text-white">{l.item}</b>: {l.motivo}{l.como_obter && <span className="text-slate-400"> — {l.como_obter}</span>}</div>)}
        </Section>
      )}
    </div>
  );
}
