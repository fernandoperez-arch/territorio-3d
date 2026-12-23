"use client";
import { useEffect, useMemo, useState } from "react";
import { booleanPointInPolygon, point } from "@turf/turf";
import type { AppState } from "./Platform";
import { useJson } from "@/lib/hooks";
import { COR_FINALIDADE } from "@/lib/layers";
import { getJson, dataUrl, fmt, fmtVol, type AguaResumo, type FC } from "@/lib/data";
import { HORIZONTE, LIMIARES_PADRAO, PRESETS, anoDeCruzamento, nivel, projetar, q95, vazaoMedia, type Limiares, type NovoUso, type SubBacia } from "@/lib/scenario";
import { Badge, Bars, Fonte, LineChart, Section, Stat, Switch, Tip } from "./ui";

type AnaCen = { id: string; rotulo: string; sitio?: { cobacia: string; rio: string | null; q95_m3s: number; demanda_m3s: number; bal_perc: number; classe: string };
  tronco?: { rio: string | null; dist_km: number; q95_m3s: number; demanda_acumulada_m3s: number; bal_perc: number; classe: string } };
type AnaResumo = { cenarios: AnaCen[]; fonte: string; nota: string };
const COR_CLASSE: Record<string, string> = { baixo: "#22c55e", mediano: "#facc15", alto: "#f97316", "muito alto": "#ef4444", "crítico": "#dc2626" };
type SubFile = { subbacias: SubBacia[]; metodo: string; limitacoes: string };
const CORES_USO = ["#e879f9", "#22d3ee", "#fbbf24", "#a3e635", "#fb7185", "#818cf8", "#f97316", "#2dd4bf"];

export default function WaterPanel({ app, toggle }: { app: AppState; toggle: (id: string, on: boolean) => void }) {
  const { fac, globe, raio, ativos } = app;
  const resumo = useJson<AguaResumo>(fac.id, "agua_resumo.json");
  const subs = useJson<SubFile>(fac.id, "subbacias.json");
  const ana = useJson<AnaResumo>(fac.id, "balanco_ana_resumo.json");
  const [polys, setPolys] = useState<FC | null>(null);
  const [usos, setUsos] = useState<NovoUso[]>([]);
  const [lim, setLim] = useState<Limiares>(LIMIARES_PADRAO);
  const [cresc, setCresc] = useState(1);
  const [consuntivo, setConsuntivo] = useState(false);
  const [anoCen, setAnoCen] = useState(HORIZONTE.fim);
  const [selSub, setSelSub] = useState<string | null>(null);
  const [posicionando, setPosicionando] = useState(false);
  const [preset, setPreset] = useState(0);

  useEffect(() => { getJson<FC>(dataUrl(fac.id, "balanco_hidrico.geojson")).then(setPolys); }, [fac.id]);
  const lista = useMemo(() => (subs?.subbacias ?? []).slice().sort((a, b) => a.dist_km - b.dist_km), [subs]);
  const atual = lista.find((s) => s.num === selSub) ?? lista[0] ?? null;
  useEffect(() => { if (!selSub && lista[0]) setSelSub(lista[0].num); }, [lista, selSub]);

  const subDe = (lat: number, lon: number): string | null => {
    const p = point([lon, lat]);
    const f = polys?.features.find((x) => booleanPointInPolygon(p, x as never));
    return f ? String((f.properties as Record<string, unknown>).Num_SUBUGRHI).trim() : null;
  };

  const adicionar = () => {
    setPosicionando(true);
    globe.pickPoint((lat, lon) => {
      setPosicionando(false);
      const pr = PRESETS[preset];
      const sub = subDe(lat, lon);
      setUsos((u) => [...u, { id: `u${Date.now()}`, nome: `${pr.setor} ${u.length + 1}`, setor: pr.setor, lat, lon, sub, vazao_m3h: pr.vazao_m3h, horas_dia: pr.horas_dia,
        fonte: pr.fonte, ano: 2030, retorno_pct: pr.retorno_pct, origem: "simulado", ativo: true }]);
      if (sub) setSelSub(sub);
    });
  };
  const editar = (id: string, patch: Partial<NovoUso>) => setUsos((u) => u.map((x) => (x.id === id ? { ...x, ...patch } : x)));

  const proj = useMemo(() => new Map(lista.map((s) => [s.num, projetar(s, usos, cresc, consuntivo)])), [lista, usos, cresc, consuntivo]);

  // reflete o cenário na cena 3D: colunas dos novos usos e cor das sub-bacias no ano escolhido
  useEffect(() => {
    globe.setColumns("cenario", "Novo uso simulado", usos.filter((u) => u.ativo && u.ano <= anoCen).map((u, i) => ({
      id: u.id, lat: u.lat, lon: u.lon, cor: CORES_USO[i % CORES_USO.length], altura: 500 + Math.sqrt(u.vazao_m3h) * 45, raio: 320, nome: u.nome,
      props: { Empreendimento: u.nome, Setor: u.setor, "Vazão (m³/h)": u.vazao_m3h, "Horas por dia": u.horas_dia, Fonte: u.fonte, "Início da operação": u.ano, "Sub-bacia": u.sub ?? "fora das sub-bacias mapeadas" } })));
    if (ativos.has("balanco_hidrico")) globe.recolor("balanco_hidrico", (p) => {
      const serie = proj.get(String(p.Num_SUBUGRHI).trim());
      const v = serie?.find((x) => x.ano === anoCen)?.total ?? Number(p.Porcentagem_Balanco_Q95);
      return nivel(v, lim).cor;
    }, 0.22);
  }, [globe, usos, anoCen, proj, lim, ativos]);

  const serie = atual ? proj.get(atual.num) ?? [] : [];
  const fim = serie.find((p) => p.ano === anoCen);
  const nv = fim ? nivel(fim.total, lim) : null;
  const Q = atual ? q95(atual) : null;

  const finalidades = useMemo(() => {
    const m = new Map<string, number>();
    (resumo?.por_finalidade ?? []).forEach((r) => m.set(r.finalidade, (m.get(r.finalidade) ?? 0) + r.volume_anual_m3));
    return [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 7).map(([label, value]) => ({ label, value, cor: COR_FINALIDADE[label] ?? "#94a3b8" }));
  }, [resumo]);
  const validade = useMemo(() => {
    const m = new Map<number, number>();
    (resumo?.por_ano_validade ?? []).forEach((r) => { const a = +r.ano_validade; if (a >= 2026 && a <= 2046) m.set(a, (m.get(a) ?? 0) + r.volume_anual_m3 / 1e6); });
    return [...m.entries()].sort((a, b) => a[0] - b[0]) as [number, number][];
  }, [resumo]);
  const noRaio = resumo?.por_raio.find((r) => r.raio_km === raio);

  return (
    <div>
      <div className="border-b border-white/[0.07] p-3.5">
        <h2 className="text-[15px] font-bold text-white">Água: uso atual e cenários</h2>
        <p className="mt-1 text-[12px] leading-snug text-slate-300">Pontos de captação outorgados, volume autorizado por finalidade e simulação da pressão cumulativa à medida que novos empreendimentos se instalam, até {HORIZONTE.fim}.</p>
        {!ativos.has("captacoes") && <button type="button" onClick={() => toggle("captacoes", true)} className="mt-2 text-[11.5px] font-bold text-emerald-300 hover:underline">Mostrar os pontos de captação no mapa →</button>}
      </div>

      <div className="grid grid-cols-2 gap-2 p-3.5">
        <Stat label={`Captações vigentes em ${raio} km`} value={fmt(noRaio?.n ?? NaN)} />
        <Stat label="Volume outorgado" value={noRaio ? fmt(noRaio.volume_anual_m3 / 1e6, 1) : "—"} unit="milhões m³/ano" />
        <Stat label="Vazão outorgada somada" value={noRaio ? fmt(noRaio.vazao_m3h) : "—"} unit="m³/h" />
        <Stat label="Interferências cadastradas (50 km)" value={fmt(resumo?.n_interferencias ?? NaN)} hint="Captações, lançamentos, barragens e pontos de referência" />
      </div>

      <Section title="Quem usa a água" hint="Volume anual outorgado por finalidade, raio de 50 km">
        <Bars items={finalidades} unit={(v) => fmtVol(v)} />
        <Fonte>ANA/CNARH — outorgas emitidas pela SP Águas (DAEE). Vazão outorgada é o teto autorizado, não o consumo medido.</Fonte>
      </Section>

      <Section title="Maiores usuários (pessoa jurídica)" hint="Soma das captações vigentes por CNPJ" defaultOpen={false}>
        <Bars items={(resumo?.maiores_usuarios_pj ?? []).slice(0, 12).map((u) => ({ label: u.usuario, sub: `${fmt(u.dist_km, 1)} km`, value: u.volume_anual_m3, cor: /bracell|lwarcel/i.test(u.usuario) ? "#34d399" : "#38bdf8" }))} unit={(v) => fmtVol(v)} />
        <Fonte>Usuários pessoa física foram omitidos. Em verde, a unidade em análise.</Fonte>
      </Section>

      {validade.length > 1 && (
        <Section title="Calendário de renovação das outorgas" hint="Volume cujo ato vence em cada ano" defaultOpen={false}>
          <LineChart series={[{ nome: "Volume a renovar (milhões m³/ano)", cor: "#c4b5fd", pontos: validade }]} height={130} fmtY={(v) => fmt(v, 0)} />
          <Fonte>Cada renovação é uma janela de decisão do órgão gestor em que o efeito cumulativo pode ser reavaliado.</Fonte>
        </Section>
      )}

      {ana && ana.cenarios.length > 0 && (
        <Section title="Duas escalas, duas leituras" hint="Balanço oficial da ANA: 2020, 2040 e 2040 com mudança do clima" cor="#38bdf8">
          <div className="overflow-hidden rounded-xl ring-1 ring-white/10">
            <table className="w-full text-[11.5px]">
              <thead className="bg-white/[0.06] text-left text-[10.5px] uppercase tracking-wide text-slate-400"><tr><th className="px-2 py-1.5 font-semibold">Cenário</th><th className="px-2 py-1.5 font-semibold">Microbacia do sítio</th><th className="px-2 py-1.5 font-semibold">Tronco do {ana.cenarios[0].tronco?.rio ?? "rio principal"}</th></tr></thead>
              <tbody>
                {ana.cenarios.map((c) => (
                  <tr key={c.id} className="border-t border-white/[0.06]">
                    <td className="px-2 py-1.5 text-slate-200">{c.rotulo}</td>
                    <td className="px-2 py-1.5">{c.sitio ? <><b className="tabular-nums" style={{ color: COR_CLASSE[c.sitio.classe] }}>{fmt(c.sitio.bal_perc, 0)} %</b> <span className="text-slate-400">{c.sitio.classe}</span></> : "—"}</td>
                    <td className="px-2 py-1.5">{c.tronco ? <><b className="tabular-nums" style={{ color: COR_CLASSE[c.tronco.classe] }}>{fmt(c.tronco.bal_perc, 1)} %</b> <span className="text-slate-400">{c.tronco.classe}</span></> : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {ana.cenarios[0].sitio && ana.cenarios[0].tronco && (
            <p className="mt-2 text-[11.5px] leading-snug text-slate-300">
              Na microbacia local a disponibilidade Q95 é de <b className="text-white">{fmt(ana.cenarios[0].sitio.q95_m3s * 1000, 0)} L/s</b>; no tronco do {ana.cenarios[0].tronco.rio}, a {fmt(ana.cenarios[0].tronco.dist_km, 0)} km, é de <b className="text-white">{fmt(ana.cenarios[0].tronco.q95_m3s, 0)} m³/s</b>.
              O mesmo território aparece como <b className="text-red-300">crítico</b> ou de <b className="text-emerald-300">baixo comprometimento</b> conforme a fronteira adotada — é o efeito de escala que a delimitação do sistema (Etapa 0) precisa declarar.
            </p>
          )}
          <div className="mt-2 flex flex-wrap gap-1.5">
            {[["balanco_ana_2020", "2020"], ["balanco_ana_2040", "2040"], ["balanco_ana_2040_mc", "2040 + clima"]].map(([id, r]) => (
              <button key={id} type="button" onClick={() => { ["balanco_ana_2020", "balanco_ana_2040", "balanco_ana_2040_mc"].forEach((x) => toggle(x, x === id && !ativos.has(id))); }}
                className={`rounded-lg px-2 py-1 text-[11px] font-semibold ring-1 ${ativos.has(id) ? "bg-sky-400 text-sky-950 ring-sky-300" : "text-slate-200 ring-white/15 hover:bg-white/10"}`}>Ver microbacias {r}</button>
            ))}
          </div>
          <Fonte>{ana.fonte}. {ana.nota}</Fonte>
        </Section>
      )}

      <Section title="Cenários de pressão cumulativa" hint={`Sub-bacias a até 30 km · horizonte ${HORIZONTE.inicio}–${HORIZONTE.fim}`} cor="#e879f9">
        {!lista.length ? <p className="text-xs text-slate-400">A base de sub-bacias ainda está sendo calculada.</p> : (
          <>
            <div className="mb-2 flex flex-wrap gap-1">
              {lista.map((s) => { const v = proj.get(s.num)?.find((p) => p.ano === anoCen)?.total ?? s.pct_outorgado_q95_2024; const n = nivel(v, lim);
                return <button key={s.num} type="button" onClick={() => { setSelSub(s.num); globe.flyTo(s.lat, s.lon, 60000); }} className={`rounded-lg px-2 py-1 text-left text-[11px] leading-tight ring-1 transition ${atual?.num === s.num ? "bg-white/10 ring-white/40" : "ring-white/10 hover:bg-white/[0.06]"}`}>
                  <span className="block font-semibold text-white">{s.num} · {s.nome.length > 22 ? s.nome.slice(0, 21) + "…" : s.nome}</span>
                  <span className="font-bold tabular-nums" style={{ color: n.cor }}>{fmt(v, 0)} % · {n.rotulo}</span>
                </button>; })}
            </div>

            {atual && (
              <>
                <LineChart height={170} yMax={Math.max(lim.limite * 1.15, ...serie.map((p) => p.total))} marcador={anoCen} fmtY={(v) => `${fmt(v)}%`}
                  series={[{ nome: "Com novos empreendimentos", cor: "#e879f9", pontos: serie.map((p) => [p.ano, p.total]) },
                    { nome: "Só crescimento vegetativo", cor: "#94a3b8", tracejada: true, pontos: serie.map((p) => [p.ano, p.base + p.crescimento]) }]}
                  faixas={[{ y: lim.atencao, cor: "#facc15", rotulo: `atenção ${lim.atencao}%` }, { y: lim.critico, cor: "#f97316", rotulo: `crítico ${lim.critico}%` }, { y: lim.limite, cor: "#dc2626", rotulo: `Q95 ${lim.limite}%` }]} />
                <label className="mt-2 flex items-center gap-2 text-[11.5px] text-slate-300">Ano do cenário <b className="w-9 tabular-nums text-white">{anoCen}</b>
                  <input type="range" min={HORIZONTE.inicio} max={HORIZONTE.fim} value={anoCen} onChange={(e) => setAnoCen(+e.target.value)} className="flex-1" /></label>

                {fim && nv && (
                  <div className="mt-2 rounded-xl bg-white/[0.045] p-2.5">
                    <div className="flex items-center justify-between"><span className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">Proximidade ao limiar em {anoCen}</span><Badge cor={nv.cor}>{nv.rotulo}</Badge></div>
                    <div className="mt-1 text-xl font-extrabold tabular-nums" style={{ color: nv.cor }}>{fmt(fim.total, 1)} % <span className="text-[11px] font-medium text-slate-400">da Q95 outorgada</span></div>
                    <div className="mt-2 flex h-2.5 overflow-hidden rounded-full bg-white/10" title="Contribuição incremental">
                      <div style={{ width: `${(fim.base / fim.total) * 100}%`, background: "#64748b" }} />
                      <div style={{ width: `${(fim.crescimento / fim.total) * 100}%`, background: "#94a3b8" }} />
                      {usos.filter((u) => fim.porUso[u.id]).map((u) => <div key={u.id} style={{ width: `${(fim.porUso[u.id] / fim.total) * 100}%`, background: CORES_USO[usos.indexOf(u) % CORES_USO.length] }} />)}
                    </div>
                    <div className="mt-1.5 space-y-0.5 text-[11px] text-slate-300">
                      <div className="flex justify-between"><span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-slate-500" />Usos já outorgados (2024)</span><b className="tabular-nums">{fmt(fim.base, 1)} p.p.</b></div>
                      <div className="flex justify-between"><span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-slate-400" />Crescimento vegetativo</span><b className="tabular-nums">{fmt(fim.crescimento, 1)} p.p.</b></div>
                      {usos.filter((u) => fim.porUso[u.id]).map((u) => <div key={u.id} className="flex justify-between"><span className="truncate"><i className="mr-1 inline-block h-2 w-2 rounded-sm" style={{ background: CORES_USO[usos.indexOf(u) % CORES_USO.length] }} />{u.nome}</span><b className="tabular-nums">+{fmt(fim.porUso[u.id], 2)} p.p.</b></div>)}
                    </div>
                    <div className="mt-2 grid grid-cols-3 gap-1 text-center text-[10.5px] text-slate-400">
                      {([["atenção", lim.atencao], ["crítico", lim.critico], ["Q95", lim.limite]] as const).map(([r, v]) => { const a = serie[0]?.total > v ? "já superado" : anoDeCruzamento(serie, v) ?? "não cruza";
                        return <div key={r} className="rounded-lg bg-white/[0.05] py-1">cruza {r}<br /><b className="text-slate-100">{a}</b></div>; })}
                    </div>
                  </div>
                )}
                <p className="mt-1.5 text-[10.5px] leading-snug text-slate-500">Disponibilidade de referência: Q95 {atual.q95_oficial_m3s ? "do Plano de Bacia" : "implícita"} = <b className="text-slate-300">{Q ? fmt(Q, 2) : "—"} m³/s</b>; demanda outorgada no cadastro = {fmt(atual.demanda_outorgada_m3s, 2)} m³/s em {fmt(atual.n_captacoes)} captações.</p>
              </>
            )}

            <div className="mt-3 rounded-xl border border-fuchsia-400/30 bg-fuchsia-400/[0.06] p-2.5">
              <div className="text-[12px] font-bold text-white">Instalar um novo empreendimento</div>
              <div className="mt-1.5 flex gap-1.5">
                <select value={preset} onChange={(e) => setPreset(+e.target.value)} aria-label="Tipo de empreendimento" className="min-w-0 flex-1 rounded-lg bg-white/10 px-2 py-1.5 text-[11.5px] text-white outline-none">
                  {PRESETS.map((p, i) => <option key={p.setor} value={i} className="bg-slate-900">{p.setor} · {fmt(p.vazao_m3h)} m³/h</option>)}
                </select>
                <button type="button" onClick={adicionar} className={`shrink-0 rounded-lg px-2.5 py-1.5 text-[11.5px] font-bold ${posicionando ? "animate-pulse bg-amber-300 text-amber-950" : "bg-fuchsia-400 text-fuchsia-950"}`}>{posicionando ? "Clique no mapa…" : "Posicionar no mapa"}</button>
              </div>
              {usos.map((u, i) => (
                <div key={u.id} className="mt-2 rounded-lg bg-black/25 p-2">
                  <div className="flex items-center gap-1.5">
                    <i className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: CORES_USO[i % CORES_USO.length] }} />
                    <input value={u.nome} onChange={(e) => editar(u.id, { nome: e.target.value })} aria-label="Nome do empreendimento" className="min-w-0 flex-1 bg-transparent text-[12px] font-semibold text-white outline-none" />
                    <Switch on={u.ativo} onChange={(v) => editar(u.id, { ativo: v })} label="Incluir no cenário" cor="#e879f9" />
                    <button type="button" onClick={() => setUsos((x) => x.filter((y) => y.id !== u.id))} aria-label="Remover" className="text-slate-400 hover:text-red-300">✕</button>
                  </div>
                  <div className="mt-1.5 grid grid-cols-4 gap-1.5 text-[10.5px] text-slate-400">
                    <label>m³/h<input type="number" min={0} value={u.vazao_m3h} onChange={(e) => editar(u.id, { vazao_m3h: +e.target.value })} className="mt-0.5 w-full rounded bg-white/10 px-1 py-0.5 text-[11.5px] text-white outline-none" /></label>
                    <label>h/dia<input type="number" min={1} max={24} value={u.horas_dia} onChange={(e) => editar(u.id, { horas_dia: +e.target.value })} className="mt-0.5 w-full rounded bg-white/10 px-1 py-0.5 text-[11.5px] text-white outline-none" /></label>
                    <label>início<input type="number" min={HORIZONTE.inicio} max={HORIZONTE.fim} value={u.ano} onChange={(e) => editar(u.id, { ano: +e.target.value })} className="mt-0.5 w-full rounded bg-white/10 px-1 py-0.5 text-[11.5px] text-white outline-none" /></label>
                    <label>retorno %<input type="number" min={0} max={100} value={u.retorno_pct} onChange={(e) => editar(u.id, { retorno_pct: +e.target.value })} className="mt-0.5 w-full rounded bg-white/10 px-1 py-0.5 text-[11.5px] text-white outline-none" /></label>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-[10.5px] text-slate-400">
                    <span>{u.sub ? `Sub-bacia ${u.sub}` : "Fora das sub-bacias mapeadas"} · {fmt(vazaoMedia(u) * 1000, 0)} L/s contínuos</span>
                    <button type="button" onClick={() => editar(u.id, { fonte: u.fonte === "superficial" ? "subterranea" : "superficial" })} className="rounded bg-white/10 px-1.5 py-0.5 font-semibold text-slate-200">{u.fonte === "superficial" ? "rio" : "poço"}</button>
                  </div>
                </div>
              ))}
              <p className="mt-2 text-[10.5px] leading-snug text-slate-400">As vazões sugeridas são ordens de grandeza editáveis, sem valor normativo. Substitua pelo valor do EIA/RIMA ou da outorga do projeto.</p>
            </div>

            <div className="mt-3 space-y-1.5 rounded-xl bg-white/[0.045] p-2.5">
              <div className="text-[12px] font-bold text-white">Premissas e limiares (LAM)</div>
              <label className="flex items-center gap-2 text-[11.5px] text-slate-300">Crescimento vegetativo da demanda <b className="w-12 text-right tabular-nums text-white">{fmt(cresc, 1)} %/ano</b>
                <input type="range" min={0} max={4} step={0.1} value={cresc} onChange={(e) => setCresc(+e.target.value)} className="flex-1" /></label>
              {(["atencao", "critico", "limite"] as const).map((k) => (
                <label key={k} className="flex items-center gap-2 text-[11.5px] text-slate-300">Limiar {k === "atencao" ? "de atenção" : k === "critico" ? "crítico" : "máximo"} <b className="w-10 text-right tabular-nums text-white">{lim[k]} %</b>
                  <input type="range" min={10} max={150} step={5} value={lim[k]} onChange={(e) => setLim({ ...lim, [k]: +e.target.value })} className="flex-1" /></label>
              ))}
              <label className="flex items-center justify-between gap-2 text-[11.5px] text-slate-300">
                <Tip label="Ligado: desconta a parcela devolvida ao rio (uso consuntivo). Desligado: conta a vazão captada inteira, como faz o indicador oficial de vazão outorgada."><span className="cursor-help underline decoration-dotted">Considerar apenas o uso consuntivo</span></Tip>
                <Switch on={consuntivo} onChange={setConsuntivo} label="Uso consuntivo" /></label>
            </div>
            <Fonte>
              Triagem aritmética, não modelo hidrológico: não propaga vazões de montante para jusante nem considera sazonalidade ou regularização por reservatórios.
              O limiar não elimina o juízo de significância: torna-o explícito e ajustável. Padrão 30 % / 50 % segue as faixas de criticidade usadas nos Relatórios de Situação dos Recursos Hídricos de SP — confirme na edição vigente.
              {subs?.limitacoes && <> {subs.limitacoes}</>}
            </Fonte>
          </>
        )}
      </Section>
    </div>
  );
}
