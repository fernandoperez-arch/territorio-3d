"use client";
import { useEffect, useMemo, useState } from "react";
import type { AppState } from "./Platform";
import { useJson } from "@/lib/hooks";
import { getJson, dataUrl, fmt } from "@/lib/data";
import { Badge, Fonte, LineChart, Section } from "./ui";

type Norma = { esfera: string; local: string; orgao: string; tipo: string; numero: string; data: string; ano: number | null; ementa: string; revogada: boolean; url: string; texto: string;
  vecs: string[]; funcoes: string[]; usuarios: string[]; marco: string | null };
type Resumo = { metodo: string; limitacoes: string; repositorio: string; lidos: Record<string, number>; arquivos: Record<string, { arquivo: string; n: number; revogadas: number; marcos: number }>;
  rotulos_grupo: Record<string, string>; rotulos_funcao: Record<string, string>; rotulos_usuario: Record<string, string>; por_funcao: Record<string, number>; por_usuario: Record<string, number>; marcos: Norma[] };

const V: Record<string, { r: string; c: string }> = { agua: { r: "Água", c: "#38bdf8" }, saneamento: { r: "Saneamento", c: "#22d3ee" }, residuos: { r: "Resíduos", c: "#d6a15c" }, qualidade_ar: { r: "Ar", c: "#cbd5e1" },
  biodiversidade: { r: "Biodiversidade", c: "#4ade80" }, uso_do_solo: { r: "Uso do solo", c: "#a3e635" }, clima: { r: "Clima", c: "#fb923c" }, comunidades: { r: "Comunidades", c: "#f472b6" },
  saude: { r: "Saúde", c: "#f87171" }, educacao: { r: "Educação", c: "#fbbf24" }, habitacao: { r: "Habitação", c: "#c4b5fd" }, trabalho: { r: "Trabalho", c: "#94a3b8" },
  patrimonio_cultural: { r: "Patrimônio", c: "#e879f9" }, malha_viaria: { r: "Malha viária", c: "#fde68a" } };
const COR_U: Record<string, string> = { orgao_ambiental: "#38bdf8", comunidade_mp: "#f472b6", empresa: "#34d399", municipio_comite: "#facc15" };
const ORDEM = ["municipal", "sp", "federal", "reguladores", "tratados", "jurisprudencia"];

export default function LawsPanel({ app }: { app: AppState }) {
  const fid = app.fac.id;
  const res = useJson<Resumo>(fid, "leis_resumo.json");
  const [grupo, setGrupo] = useState("municipal");
  const [normas, setNormas] = useState<Norma[] | null>(null);
  const [local, setLocal] = useState<string | null>(null);
  const [vec, setVec] = useState<string | null>(null);
  const [func, setFunc] = useState<string | null>(null);
  const [usu, setUsu] = useState<string | null>(null);
  const [vig, setVig] = useState(true);
  const [busca, setBusca] = useState("");
  useEffect(() => { setNormas(null); setLocal(null); getJson<Norma[]>(dataUrl(fid, `leis_${grupo}.json`)).then((d) => setNormas(d ?? [])); }, [fid, grupo]);
  const lista = useMemo(() => (normas ?? []).filter((n) => (!local || n.local === local) && (!vec || n.vecs.includes(vec)) && (!func || n.funcoes.includes(func)) && (!usu || n.usuarios.includes(usu)) &&
    (!vig || !n.revogada) && (!busca || (n.ementa + " " + n.tipo + " " + n.numero).toLowerCase().includes(busca.toLowerCase()))), [normas, local, vec, func, usu, vig, busca]);
  const locais = useMemo(() => { const m = new Map<string, number>(); (normas ?? []).forEach((n) => m.set(n.local, (m.get(n.local) ?? 0) + 1)); return [...m.entries()].sort((a, b) => b[1] - a[1]); }, [normas]);
  const serie = useMemo(() => { const m = new Map<number, number>(); lista.forEach((n) => n.ano && n.ano >= 1960 && m.set(n.ano, (m.get(n.ano) ?? 0) + 1)); return [...m.entries()].sort((a, b) => a[0] - b[0]) as [number, number][]; }, [lista]);
  if (!res) return <div className="p-4 text-xs text-slate-400">Carregando o catálogo legal…</div>;
  const total = Object.values(res.arquivos).reduce((a, x) => a + x.n, 0);
  const lidos = Object.values(res.lidos).reduce((a, x) => a + x, 0);
  const chip = (on: boolean, cor?: string) => `rounded-full px-2 py-0.5 text-[10.5px] font-semibold transition ${on ? "text-slate-950" : "bg-white/[0.06] text-slate-300 hover:bg-white/10"}` + (on && !cor ? " bg-emerald-400" : "");
  return (
    <div>
      <div className="border-b border-white/[0.07] p-3.5">
        <h2 className="text-[15px] font-bold text-white">Proteção legal do território</h2>
        <p className="mt-1 text-[12px] leading-snug text-slate-300">{fmt(total)} normas ambientais e sociais selecionadas entre {fmt(lidos)} lidas: Constituição, leis e decretos da União e de São Paulo, atos de órgãos, tratados, jurisprudência e leis de sete municípios. Cada uma indica <b className="text-white">o que exige</b> e <b className="text-white">quem pode usá-la</b>.</p>
      </div>

      <Section title="Marcos que sustentam limiares e deveres" hint={`${res.marcos.length} normas de referência`} cor="#34d399" defaultOpen={false}>
        <div className="space-y-1.5">
          {res.marcos.filter((m) => m.esfera !== "Municipal").map((m, i) => (
            <a key={i} href={m.url} target="_blank" rel="noreferrer" className="block rounded-xl border-l-[3px] border-emerald-400 bg-white/[0.045] p-2.5 hover:bg-white/[0.08]">
              <div className="text-[12px] font-bold text-white">{m.tipo} {m.numero}{m.ano ? `/${m.ano}` : ""} <span className="font-medium text-slate-400">· {m.local}</span></div>
              <div className="text-[11.5px] leading-snug text-slate-300">{m.marco}</div>
            </a>
          ))}
        </div>
        <Fonte>Seleção feita pela plataforma, não pelas fontes. No Decreto estadual 10.755/1977, o Rio Lençóis a jusante da captação de Lençóis Paulista até o Tietê está na Classe 3; os demais corpos d'água não listados são Classe 2. Confira vigência e texto oficial antes de citar.</Fonte>
      </Section>

      <Section title="Explorar o catálogo" hint={`${fmt(lista.length)} normas no filtro`}>
        <div className="mb-2 flex flex-wrap gap-1">
          {ORDEM.filter((g) => res.arquivos[g]).map((g) => <button key={g} type="button" onClick={() => setGrupo(g)} className={`rounded-lg px-2 py-1 text-[11px] font-semibold ring-1 transition ${grupo === g ? "bg-emerald-400 text-emerald-950 ring-transparent" : "text-slate-300 ring-white/10 hover:bg-white/[0.06]"}`}>{res.rotulos_grupo[g]} · {fmt(res.arquivos[g].n)}</button>)}
        </div>
        {locais.length > 1 && locais.length < 40 && <div className="mb-2 flex flex-wrap gap-1">{locais.slice(0, 24).map(([l, n]) => <button key={l} type="button" onClick={() => setLocal(local === l ? null : l)} className={chip(local === l)}>{l} {n}</button>)}</div>}
        <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">O que a norma exige</div>
        <div className="mb-2 flex flex-wrap gap-1">{Object.entries(res.rotulos_funcao).map(([k, r]) => <button key={k} type="button" onClick={() => setFunc(func === k ? null : k)} className={`rounded-lg px-2 py-1 text-[10.5px] font-semibold ring-1 ${func === k ? "bg-fuchsia-400 text-fuchsia-950 ring-transparent" : "text-slate-300 ring-white/10 hover:bg-white/[0.06]"}`}>{r}</button>)}</div>
        <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">Quem pode usá-la</div>
        <div className="mb-2 flex flex-wrap gap-1">{Object.entries(res.rotulos_usuario).map(([k, r]) => <button key={k} type="button" onClick={() => setUsu(usu === k ? null : k)} className={chip(usu === k, COR_U[k])} style={usu === k ? { background: COR_U[k] } : undefined}>{r}</button>)}</div>
        <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">Componente protegido</div>
        <div className="mb-2 flex flex-wrap gap-1">{Object.entries(V).map(([k, v]) => <button key={k} type="button" onClick={() => setVec(vec === k ? null : k)} className={chip(vec === k, v.c)} style={vec === k ? { background: v.c } : undefined}>{v.r}</button>)}</div>
        <div className="flex gap-1.5">
          <input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Buscar na ementa…" className="min-w-0 flex-1 rounded-lg bg-white/[0.07] px-2.5 py-1.5 text-[12px] text-white outline-none placeholder:text-slate-500 focus:ring-1 focus:ring-emerald-400/60" />
          <button type="button" onClick={() => setVig(!vig)} className={`shrink-0 rounded-lg px-2 text-[10.5px] font-semibold ${vig ? "bg-emerald-400 text-emerald-950" : "bg-white/[0.06] text-slate-300"}`}>sem revogadas</button>
        </div>
        {serie.length > 2 && <div className="mt-2"><LineChart series={[{ nome: "Normas por ano", cor: "#34d399", pontos: serie }]} height={100} /></div>}
      </Section>
      <div className="space-y-1.5 p-3.5">
        {normas === null && <div className="text-xs text-slate-400">Carregando…</div>}
        {lista.slice(0, 60).map((n, i) => (
          <a key={i} href={n.url || n.texto} target="_blank" rel="noreferrer" className={`block rounded-xl bg-white/[0.045] p-2.5 transition hover:bg-white/[0.08] ${n.marco ? "border-l-[3px] border-emerald-400" : ""}`}>
            <div className="flex items-baseline justify-between gap-2 text-[11px]"><b className="text-white">{n.tipo} {n.numero}{n.revogada && <span className="ml-1 font-medium text-red-300">(revogada)</span>}</b><span className="shrink-0 text-slate-400">{n.local} · {n.data?.slice(0, 10)}</span></div>
            <div className="mt-0.5 text-[11.5px] leading-snug text-slate-300">{n.ementa}</div>
            <div className="mt-1 flex flex-wrap gap-1">{n.funcoes.map((x) => <Badge key={x} cor="#e879f9">{res.rotulos_funcao[x] ?? x}</Badge>)}{n.vecs.slice(0, 4).map((v) => <Badge key={v} cor={V[v]?.c}>{V[v]?.r ?? v}</Badge>)}{n.usuarios.map((u) => <Badge key={u} cor={COR_U[u]}>{res.rotulos_usuario[u]}</Badge>)}</div>
          </a>
        ))}
        {lista.length > 60 && <div className="text-center text-[11px] text-slate-500">+ {fmt(lista.length - 60)} normas — refine pelos filtros</div>}
        <Fonte>{res.metodo} {res.limitacoes} Fonte dos textos: {res.repositorio}.</Fonte>
      </div>
    </div>
  );
}
