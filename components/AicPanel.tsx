"use client";
import { useMemo, useState } from "react";
import type { AppState } from "./Platform";
import { useJson } from "@/lib/hooks";
import { COR_PREVIS } from "@/lib/layers";
import { fmt } from "@/lib/data";
import { Badge, Fonte, LineChart, Section } from "./ui";
import InfographicView from "./InfographicView";

type Tema = { tema: string; material: boolean; territorialmente_mediado: boolean; justificativa_classificacao?: string; gri?: string[]; ods?: number[]; pagina?: number; ano_relatorio?: number };
type Ind = { vec: string; indicador: string; gri?: string; escopo: string; serie: { ano: number; valor: number; unidade: string }[]; citacao?: string; ano_relatorio: number; pagina: number; observacao?: string };
type Relato = { materialidade: { ano_da_matriz: number; consultoria: string; ciclo: string; temas: Tema[]; resumo_contagem?: { temas_relevantes: number; temas_materiais: number; territorialmente_mediados_entre_os_materiais: number } }; indicadores: Ind[]; lacunas_para_aic: string[];
  planos_de_expansao_e_investimentos: { item: string; local: string; horizonte: string; valor: string; pagina: number; ano_relatorio: number }[] };
export type Emp = { id: string; empreendimento: string; empresa: string; setor: string; municipio: string | null; tipo_registro: string; tipo_licenca: string | null; orgao: string | null;
  data_emissao: string | null; validade: string | null; renovacao_prevista: string | null; horizonte_inicio: number | null; horizonte_fim: number | null; status: string; descricao: string;
  vecs_pressionados: string[]; classe_previsibilidade: string; associacao_ao_caso: string; nivel_evidencia: string; fonte_titulo: string; fonte_url: string; observacoes?: string;
  lat_mapa?: number; lon_mapa?: number; dist_km?: number;
  obra_mao_de_obra_pico?: number | null; obra_mao_de_obra_media?: number | null; obra_duracao_meses?: number | null; obra_inicio?: string | null; obra_fim?: string | null;
  operacao_empregos_diretos?: number | null; obra_alojamento?: string | null; obra_nivel_evidencia?: string | null; obra_fonte_url?: string | null; obra_observacao?: string | null };

export const VECS: Record<string, { rotulo: string; cor: string }> = {
  agua_superficial: { rotulo: "Água superficial", cor: "#38bdf8" }, agua_subterranea: { rotulo: "Água subterrânea", cor: "#818cf8" }, qualidade_ar: { rotulo: "Qualidade do ar", cor: "#cbd5e1" },
  biodiversidade: { rotulo: "Biodiversidade", cor: "#4ade80" }, uso_do_solo: { rotulo: "Uso do solo", cor: "#a3e635" }, malha_viaria: { rotulo: "Malha viária", cor: "#fde68a" },
  comunidades: { rotulo: "Comunidades", cor: "#f472b6" }, clima: { rotulo: "Clima", cor: "#fb923c" },
};

const ETAPAS = `infographic sequence-roadmap-vertical-plain-text
data
  title Materialidade sistêmica cumulativa
  items
    - label Etapa 0 · Escopo sistêmico
      desc Sítio, raios, bacia e sub-bacias; seleção dos componentes
    - label Etapa 1 · IROs sistêmicos
      desc Estado e trajetória de cada componente: o filme, não a fotografia
    - label Etapa 2 · Contribuição incremental
      desc Parcela da unidade no efeito total e distância ao limiar
    - label Etapa 3 · Governança de expectativas
      desc Atores do território, conflitos, sinergias e arranjos
    - label Etapa 4 · Operacionalização
      desc Relato, monitoramento e gestão adaptativa`;

export default function AicPanel({ app, toggle }: { app: AppState; toggle: (id: string, on: boolean) => void }) {
  const { fac, globe, raio, ativos } = app;
  const relato = useJson<Relato>(fac.id, "relato_empresa.json");
  const emps = useJson<Emp[]>(fac.id, "empreendimentos.json");
  const [classe, setClasse] = useState<string | null>(null);
  const [vec, setVec] = useState<string | null>(null);
  const [soDireta, setSoDireta] = useState(false);
  const [soObra, setSoObra] = useState(false);

  const lista = useMemo(() => (emps ?? []).filter((e) => (!classe || e.classe_previsibilidade === classe) && (!vec || e.vecs_pressionados?.includes(vec)) && (!soDireta || e.associacao_ao_caso === "direta") && (!soObra || e.obra_mao_de_obra_pico || e.obra_mao_de_obra_media || e.operacao_empregos_diretos))
    .sort((a, b) => (COR_PREVIS[a.classe_previsibilidade]?.ordem ?? 9) - (COR_PREVIS[b.classe_previsibilidade]?.ordem ?? 9) || (a.dist_km ?? 999) - (b.dist_km ?? 999)), [emps, classe, vec, soDireta, soObra]);
  const porClasse = useMemo(() => { const m = new Map<string, number>(); (emps ?? []).forEach((e) => m.set(e.classe_previsibilidade, (m.get(e.classe_previsibilidade) ?? 0) + 1)); return m; }, [emps]);
  const porVec = useMemo(() => { const m = new Map<string, number>(); (emps ?? []).forEach((e) => e.vecs_pressionados?.forEach((v) => m.set(v, (m.get(v) ?? 0) + 1))); return m; }, [emps]);
  // marcos no horizonte de 20 anos: validades de licenças e fins de concessão por ano
  const marcos = useMemo(() => {
    const m = new Map<number, number>();
    (emps ?? []).forEach((e) => { const a = e.validade ? +e.validade.slice(0, 4) : e.horizonte_fim; if (a && a >= 2026 && a <= 2046) m.set(a, (m.get(a) ?? 0) + 1); });
    return Array.from({ length: 21 }, (_, i) => [2026 + i, m.get(2026 + i) ?? 0] as [number, number]);
  }, [emps]);

  const temas = relato?.materialidade.temas ?? [];
  const mat = temas.filter((t) => t.material);
  const nMat = relato?.materialidade.resumo_contagem?.temas_materiais ?? mat.length;
  const nTerr = relato?.materialidade.resumo_contagem?.territorialmente_mediados_entre_os_materiais ?? mat.filter((t) => t.territorialmente_mediado).length;
  const capt = relato?.indicadores.find((i) => i.gri === "303-3" && i.escopo === "lencois_paulista" && i.serie.length > 3);

  return (
    <div>
      <div className="border-b border-white/[0.07] p-3.5">
        <h2 className="text-[15px] font-bold text-white">Avaliação de impactos cumulativos</h2>
        <p className="mt-1 text-[12px] leading-snug text-slate-300">A análise parte do território e só depois retorna à empresa. Avaliam-se os efeitos de ações passadas, presentes e razoavelmente previsíveis sobre componentes selecionados (Sánchez, 2023; IFC, 2013).</p>
      </div>

      <Section title="Método: as cinco etapas" hint="Framework da tese sobre as etapas da AIC" defaultOpen={false}>
        <InfographicView syntax={ETAPAS} height={330} />
        <Fonte>Infográfico gerado com AntV Infographic. Etapas conforme o capítulo 4 da tese; correspondência com as etapas da AIC em Sánchez (2023) e IFC (2013).</Fonte>
      </Section>

      {relato && (
        <Section title="Materialidade da empresa × território" hint={`Matriz ${relato.materialidade.ano_da_matriz}: ${temas.length} temas relevantes, ${nMat} materiais`} cor="#34d399">
          <p className="mb-2 text-[11.5px] leading-snug text-slate-300">
            Dos <b className="text-white">{nMat}</b> temas materiais, <b className="text-emerald-300">{nTerr}</b> são territorialmente mediados — o impacto se realiza sobre um receptor físico compartilhado com outros atores. Só a esses a camada cumulativa se aplica.
          </p>
          <div className="space-y-1">
            {temas.map((t) => (
              <div key={t.tema} className="flex items-start gap-2 rounded-lg bg-white/[0.04] px-2 py-1.5" title={t.justificativa_classificacao}>
                <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ${t.territorialmente_mediado ? "bg-emerald-400" : "bg-slate-600"}`} />
                <span className="min-w-0 flex-1 text-[11.5px] leading-snug text-slate-100">{t.tema}{t.gri?.length ? <span className="ml-1 text-slate-500">GRI {t.gri.filter((g) => g !== "3-3").slice(0, 3).join(", ")}</span> : null}</span>
                {t.material ? <Badge cor="#34d399">material</Badge> : <Badge>relevante</Badge>}
              </div>
            ))}
          </div>
          <Fonte>Relatórios de Sustentabilidade Bracell 2024 e 2025 (matriz elaborada por {relato.materialidade.consultoria.split(" (")[0]}). ● verde = territorialmente mediado: classificação pelo critério da tese, não do relatório. Qualidade do ar, resíduos e direito à terra ficaram fora do corte material, embora sejam territorialmente mediados.</Fonte>
        </Section>
      )}

      {capt && (
        <Section title="Relatado × autorizado: captação de água" hint="Trajetória do sítio industrial, GRI 303-3" defaultOpen={false}>
          <LineChart series={[{ nome: "Captação relatada (milhões m³/ano)", cor: "#34d399", pontos: capt.serie.map((p) => [p.ano, p.valor / 1000]) }]} height={140} fmtY={(v) => fmt(v, 0)} />
          <p className="mt-1.5 text-[11.5px] leading-snug text-slate-300">O relatório soma rio e poços e não informa a vazão outorgada nem a vazão de referência do receptor. O cadastro de outorgas (aba Água) supre essa lacuna e permite situar o consumo relatado dentro do efeito total.</p>
          <Fonte>Relatório de Sustentabilidade Bracell {capt.ano_relatorio}, p. {capt.pagina} do PDF. {capt.observacao}</Fonte>
        </Section>
      )}

      <Section title="Outras ações no território" hint={`${emps?.length ?? 0} registros · passado, presente e futuro previsível`} cor="#e879f9">
        {!ativos.has("previstos") && <button type="button" onClick={() => toggle("previstos", true)} className="mb-2 text-[11.5px] font-bold text-emerald-300 hover:underline">Mostrar as colunas no mapa →</button>}
        <div className="mb-2 flex flex-wrap gap-1">
          {Object.entries(COR_PREVIS).filter(([k]) => porClasse.get(k)).map(([k, c]) => (
            <button key={k} type="button" onClick={() => setClasse(classe === k ? null : k)} className={`rounded-lg px-2 py-1 text-[11px] font-semibold ring-1 transition ${classe === k ? "ring-white/60" : "ring-white/10 hover:bg-white/[0.06]"}`} style={{ color: c.cor, background: classe === k ? c.cor + "26" : undefined }}>
              {c.rotulo} · {porClasse.get(k)}
            </button>
          ))}
        </div>
        <div className="mb-2 flex flex-wrap gap-1">
          {Object.entries(VECS).filter(([k]) => porVec.get(k)).map(([k, v]) => (
            <button key={k} type="button" onClick={() => setVec(vec === k ? null : k)} className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold transition ${vec === k ? "text-slate-950" : "bg-white/[0.06] text-slate-300 hover:bg-white/10"}`} style={vec === k ? { background: v.cor } : undefined}>{v.rotulo} {porVec.get(k)}</button>
          ))}
          <button type="button" onClick={() => setSoObra(!soObra)} className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${soObra ? "bg-amber-300 text-amber-950" : "bg-white/[0.06] text-slate-300"}`}>com dado de mão de obra</button>
          <button type="button" onClick={() => setSoDireta(!soDireta)} className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${soDireta ? "bg-emerald-400 text-emerald-950" : "bg-white/[0.06] text-slate-300"}`}>só associadas à unidade</button>
        </div>
        <LineChart series={[{ nome: "Licenças e concessões que vencem no ano", cor: "#e879f9", pontos: marcos }]} height={110} />
        <div className="mt-2 space-y-1.5">
          {lista.slice(0, 40).map((e) => { const c = COR_PREVIS[e.classe_previsibilidade]; return (
            <button key={e.id} type="button" onClick={() => e.lat_mapa !== undefined && globe.flyTo(e.lat_mapa, e.lon_mapa!, 9000)} className="block w-full rounded-xl border-l-[3px] bg-white/[0.045] p-2.5 text-left transition hover:bg-white/[0.08]" style={{ borderColor: c?.cor }}>
              <div className="flex items-start justify-between gap-2"><span className="text-[12px] font-semibold leading-snug text-white">{e.empreendimento}</span>{e.dist_km !== undefined && <span className="shrink-0 text-[10.5px] tabular-nums text-slate-400">{fmt(e.dist_km, 0)} km</span>}</div>
              <div className="mt-0.5 text-[11px] text-slate-400">{[e.empresa, e.municipio, e.tipo_licenca, e.validade && `validade ${e.validade.slice(0, 10)}`].filter(Boolean).join(" · ")}</div>
              <div className="mt-1 line-clamp-3 text-[11.5px] leading-snug text-slate-300">{e.descricao}</div>
              {(e.obra_mao_de_obra_pico || e.obra_mao_de_obra_media || e.operacao_empregos_diretos) && (
                <div className="mt-1.5 rounded-lg bg-amber-300/10 px-2 py-1 text-[11px] leading-snug text-amber-100">
                  <b>Mão de obra:</b>{e.obra_mao_de_obra_pico ? ` pico de ${fmt(e.obra_mao_de_obra_pico)} na obra` : ""}{e.obra_mao_de_obra_media ? ` · média ${fmt(e.obra_mao_de_obra_media)}` : ""}{e.obra_duracao_meses ? ` · ${e.obra_duracao_meses} meses` : ""}
                  {e.obra_inicio ? ` (${e.obra_inicio}${e.obra_fim ? " a " + e.obra_fim : ""})` : ""}{e.operacao_empregos_diretos ? ` · ${fmt(e.operacao_empregos_diretos)} empregos na operação` : ""}
                  {e.obra_nivel_evidencia && <span className="text-amber-200/70"> — {e.obra_nivel_evidencia === "imprensa" ? "imprensa" : e.obra_nivel_evidencia === "fonte_primaria" ? "fonte primária" : "documento da empresa"}</span>}
                </div>
              )}
              <div className="mt-1.5 flex flex-wrap items-center gap-1">
                <Badge cor={c?.cor}>{c?.rotulo}</Badge>
                {e.vecs_pressionados?.slice(0, 4).map((v) => <Badge key={v} cor={VECS[v]?.cor}>{VECS[v]?.rotulo ?? v}</Badge>)}
                <a href={e.fonte_url} target="_blank" rel="noreferrer" onClick={(ev) => ev.stopPropagation()} className="ml-auto text-[10.5px] font-semibold text-emerald-300 hover:underline">{e.nivel_evidencia === "fonte_primaria" ? "fonte primária" : e.nivel_evidencia === "imprensa" ? "imprensa" : "documento da empresa"} ↗</a>
              </div>
            </button>
          ); })}
          {lista.length > 40 && <div className="text-center text-[11px] text-slate-500">+ {lista.length - 40} registros — refine pelos filtros</div>}
        </div>
        <Fonte>
          Licença de instalação futura não existe como registro: o horizonte de 20 anos é montado com validades e renovações de licenças vigentes, processos em análise, projetos anunciados e planos aprovados, classificados pela escala de previsibilidade de World Bank (2012) citada por Sánchez (2023, Fig. 4.5).
          Raio atual de leitura: {raio} km. Ações induzidas não licenciadas (loteamentos irregulares, abertura de acessos) não entram nesta lista.
        </Fonte>
      </Section>

      {relato && (
        <Section title="O que o relato não informa" hint={`${relato.lacunas_para_aic.length} lacunas para uma AIC`} defaultOpen={false} cor="#f87171">
          <ul className="space-y-1.5">{relato.lacunas_para_aic.map((l, i) => <li key={i} className="rounded-lg bg-white/[0.04] p-2 text-[11.5px] leading-snug text-slate-300">{l}</li>)}</ul>
        </Section>
      )}
    </div>
  );
}
