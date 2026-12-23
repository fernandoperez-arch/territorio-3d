"use client";
import { useMemo, useState } from "react";
import type { AppState } from "./Platform";
import { useJson } from "@/lib/hooks";
import { fmt } from "@/lib/data";
import { Badge, Bars, Fonte, LineChart, Section, Stat } from "./ui";

type Empresa = { cnpj: string; razao_social: string; nome_fantasia: string | null; estabelecimento: string; cnae: string; atividade: string; secao: string; secao_nome: string; natureza: string; porte: string;
  capital_social: number; inicio: string | null; endereco: string; municipio: string; codigo_ibge: string; dist_municipio_km: number; lat?: number; lon?: number; dist_km?: number };
type Arq = { referencia: string; total_estabelecimentos_ativos: number; n_lista_nominal: number; n_geocodificadas: number; secoes: Record<string, string>; por_secao: Record<string, number>;
  por_municipio: ({ codigo_ibge: string; nome: string; dist_km: number; total: number } & Record<string, number | string>)[]; aberturas_industria_por_ano: [number, number, number][]; empresas: Empresa[] };
const COR: Record<string, string> = { A: "#84cc16", B: "#a8a29e", C: "#f97316", D: "#facc15", E: "#38bdf8", H: "#c4b5fd", G: "#f472b6" };

export default function CompaniesPanel({ app, toggle }: { app: AppState; toggle: (id: string, on: boolean) => void }) {
  const { fac, globe, raio, ativos } = app;
  const arq = useJson<Arq>(fac.id, "empresas.json");
  const [sec, setSec] = useState<string | null>("C");
  const [busca, setBusca] = useState("");
  const [soGrandes, setSoGrandes] = useState(true);
  const lista = useMemo(() => (arq?.empresas ?? []).filter((e) => e.dist_municipio_km <= raio && (!sec || e.secao === sec) && (!soGrandes || e.porte.startsWith("Demais")) &&
    (!busca || (e.razao_social + " " + (e.nome_fantasia ?? "") + " " + e.atividade).toLowerCase().includes(busca.toLowerCase()))), [arq, raio, sec, soGrandes, busca]);
  if (!arq) return <div className="p-4 text-xs leading-relaxed text-slate-400">O cadastro de empresas ainda está sendo extraído da base de CNPJ da Receita Federal (cerca de 7 GB). Esta aba se preenche quando a extração terminar.</div>;
  const mR = arq.por_municipio.filter((m) => m.dist_km <= raio);
  const tot = (s: string) => mR.reduce((a, m) => a + (Number(m[s]) || 0), 0);
  const cumul: [number, number][] = []; let ac = 0;
  arq.aberturas_industria_por_ano.forEach(([a, n]) => { ac += n; if (a >= 1970) cumul.push([a, ac]); });
  return (
    <div>
      <div className="border-b border-white/[0.07] p-3.5">
        <h2 className="text-[15px] font-bold text-white">Empresas do entorno</h2>
        <p className="mt-1 text-[12px] leading-snug text-slate-300">{fmt(arq.total_estabelecimentos_ativos)} estabelecimentos ativos nos municípios do raio de 50 km (Receita Federal, {arq.referencia}). São os demais atores que pressionam os mesmos componentes.</p>
        {!ativos.has("empresas") && arq.n_geocodificadas > 0 && <button type="button" onClick={() => toggle("empresas", true)} className="mt-2 text-[11.5px] font-bold text-emerald-300 hover:underline">Mostrar no mapa as {arq.n_geocodificadas} indústrias localizadas →</button>}
      </div>
      <div className="grid grid-cols-2 gap-2 p-3.5">
        <Stat label={`Estabelecimentos em ${raio} km`} value={fmt(mR.reduce((a, m) => a + m.total, 0))} hint="Municípios tocados pelo raio" />
        <Stat label="Indústrias de transformação" value={fmt(tot("C"))} />
        <Stat label="Agropecuária e florestal" value={fmt(tot("A"))} />
        <Stat label="Transporte e armazenagem" value={fmt(tot("H"))} />
      </div>
      <Section title="Indústrias por município" hint={`Seções B a E da CNAE · municípios tocados por ${raio} km`}>
        <Bars items={mR.map((m) => ({ label: m.nome, sub: `${fmt(m.dist_km, 0)} km`, value: ["B", "C", "D", "E"].reduce((a, s) => a + (Number(m[s]) || 0), 0), cor: "#f97316" })).sort((a, b) => b.value - a.value).slice(0, 14)} unit={(v) => fmt(v)} />
      </Section>
      {cumul.length > 2 && (
        <Section title="Trajetória: acúmulo de indústrias" hint="Estabelecimentos industriais hoje ativos, por ano de abertura (acumulado)" defaultOpen={false}>
          <LineChart series={[{ nome: "Indústrias ativas abertas até o ano", cor: "#f97316", pontos: cumul }]} height={130} fmtY={(v) => fmt(v)} />
          <Fonte>Só conta estabelecimentos que continuam ativos: não mostra os que fecharam. Seções B, C, D e E, nos 28 municípios.</Fonte>
        </Section>
      )}
      <Section title="Lista nominal" hint={`${lista.length} pessoas jurídicas no filtro`}>
        <div className="mb-2 flex flex-wrap gap-1">
          {["C", "B", "D", "E", "A", "H", "G"].filter((s) => arq.empresas.some((e) => e.secao === s)).map((s) => <button key={s} type="button" onClick={() => setSec(sec === s ? null : s)} className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${sec === s ? "text-slate-950" : "bg-white/[0.06] text-slate-300 hover:bg-white/10"}`} style={sec === s ? { background: COR[s] } : undefined}>{arq.secoes[s]}</button>)}
          <button type="button" onClick={() => setSoGrandes(!soGrandes)} className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${soGrandes ? "bg-emerald-400 text-emerald-950" : "bg-white/[0.06] text-slate-300"}`}>só médio e grande porte</button>
        </div>
        <input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Buscar por nome ou atividade…" className="mb-2 w-full rounded-lg bg-white/[0.07] px-2.5 py-1.5 text-[12px] text-white outline-none placeholder:text-slate-500 focus:ring-1 focus:ring-emerald-400/60" />
        <div className="space-y-1.5">
          {lista.slice(0, 50).map((e) => (
            <button key={e.cnpj} type="button" disabled={e.lat === undefined} onClick={() => e.lat !== undefined && globe.flyTo(e.lat, e.lon!, 5000)} className="block w-full rounded-xl bg-white/[0.045] p-2.5 text-left transition enabled:hover:bg-white/[0.08]">
              <div className="flex items-start justify-between gap-2"><span className="text-[12px] font-semibold leading-snug text-white">{e.nome_fantasia || e.razao_social}</span>{e.lat !== undefined && <Badge cor="#34d399">no mapa</Badge>}</div>
              <div className="text-[11px] text-slate-400">{e.razao_social} · {e.cnpj}</div>
              <div className="mt-0.5 text-[11.5px] leading-snug text-slate-300">{e.atividade}</div>
              <div className="mt-1 flex flex-wrap gap-1"><Badge cor={COR[e.secao]}>{e.secao_nome}</Badge><Badge>{e.municipio}</Badge><Badge>{e.porte}</Badge>{e.inicio && <Badge>desde {e.inicio.slice(0, 4)}</Badge>}{e.capital_social > 0 && <Badge>capital R$ {fmt(e.capital_social / 1e6, 1)} mi</Badge>}</div>
            </button>
          ))}
          {lista.length > 50 && <div className="text-center text-[11px] text-slate-500">+ {lista.length - 50} — refine pelos filtros</div>}
        </div>
        <Fonte>Receita Federal, Dados Abertos do CNPJ ({arq.referencia}). Lista restrita a pessoas jurídicas; empresários individuais entram apenas nas contagens. O endereço fiscal pode diferir do local da operação. Presença no cadastro não indica impacto.</Fonte>
      </Section>
    </div>
  );
}
