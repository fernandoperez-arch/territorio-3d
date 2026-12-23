"use client";
import { useState } from "react";
import type { AppState } from "./Platform";
import { useJson } from "@/lib/hooks";
import { Badge, Fonte, Section } from "./ui";

type Item = { texto: string; valor: string | null; fonte: string | null };
type Cadeia = { id: string; titulo: string; cor: string; nivel: string; cor_nivel: string; regra: string; sintese: string; perigo: Item[]; exposicao: Item[]; sensibilidade: Item[]; capacidade: Item[];
  gatilhos: { indicador: string; gatilho: string; limiar: string }[]; contingencia: { medida: string; responsavel: string; base_legal: string }[]; lacunas: string[] };
type Riscos = { metodo: { norma: string; sistema_em_risco: string; passos: { clausula: string; nome: string; feito: string }[]; nao_feito: string }; cadeias: Cadeia[];
  renovacao_lo: { vencimento: string | null; pendentes: { empreendimento: string; tipo: string | null; fonte: string | null }[]; outorgas_vencem: string[]; outorgas_expiradas_no_cadastro?: string[]; contribuicao: string[] };
  comite: { proposta: string; porque: string; composicao: { quem: string; porque: string }[]; pauta: string[]; base_legal: string }; aviso: string };

const PARTES: [keyof Cadeia, string, string][] = [["perigo", "Perigo", "#f87171"], ["exposicao", "Exposição", "#fbbf24"], ["sensibilidade", "Sensibilidade", "#f472b6"], ["capacidade", "Capacidade de resposta", "#34d399"]];

export default function RiskPanel({ app, irPara }: { app: AppState; irPara: (t: string) => void }) {
  const r = useJson<Riscos>(app.fac.id, "riscos.json");
  const [aberta, setAberta] = useState<string | null>("agua_superficial");
  if (!r) return <div className="p-4 text-xs text-slate-400">Carregando a análise de risco…</div>;
  const ordem = ["crítico", "alto", "médio", "baixo"];
  const cadeias = [...r.cadeias].sort((a, b) => ordem.indexOf(a.nivel) - ordem.indexOf(b.nivel));
  const hoje = new Date().toISOString().slice(0, 10);
  const vencida = r.renovacao_lo.vencimento && r.renovacao_lo.vencimento < hoje;
  return (
    <div>
      <div className="border-b border-white/[0.07] p-3.5">
        <h2 className="text-[15px] font-bold text-white">Pontos de atenção e contingências</h2>
        <p className="mt-1 text-[12px] leading-snug text-slate-300">{r.metodo.sistema_em_risco}</p>
        <div className="mt-2 flex flex-wrap gap-1">{cadeias.map((c) => <button key={c.id} type="button" onClick={() => setAberta(c.id)} className="rounded-full px-2 py-0.5 text-[10.5px] font-bold" style={{ background: c.cor_nivel + "2b", color: c.cor_nivel, outline: aberta === c.id ? `1px solid ${c.cor_nivel}` : undefined }}>{c.titulo.split(",")[0]}: {c.nivel}</button>)}</div>
        <div className="mt-2 rounded-lg bg-amber-300/10 px-2.5 py-1.5 text-[11px] leading-snug text-amber-100">{r.aviso}</div>
      </div>

      {cadeias.map((c) => (
        <section key={c.id} className="border-b border-white/[0.07]">
          <button type="button" onClick={() => setAberta(aberta === c.id ? null : c.id)} aria-expanded={aberta === c.id} className="flex w-full items-start gap-2 px-3.5 py-2.5 text-left">
            <span className="mt-1 h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: c.cor }} />
            <span className="min-w-0 flex-1"><span className="block text-[13px] font-semibold text-white">{c.titulo}</span><span className="block text-[11.5px] leading-snug text-slate-300">{c.sintese}</span></span>
            <Badge cor={c.cor_nivel}>{c.nivel}</Badge>
          </button>
          {aberta === c.id && (
            <div className="px-3.5 pb-3">
              <div className="grid grid-cols-1 gap-1.5">
                {PARTES.map(([k, rot, cor]) => (c[k] as Item[]).length > 0 && (
                  <div key={k} className="rounded-xl bg-white/[0.045] p-2.5">
                    <div className="mb-1 text-[10px] font-bold uppercase tracking-wider" style={{ color: cor }}>{rot}</div>
                    {(c[k] as Item[]).map((i) => <div key={i.texto} className="mb-1 text-[11.5px] leading-snug text-slate-300 last:mb-0">{i.texto}: <b className="text-white">{i.valor}</b>{i.fonte && <span className="text-slate-500"> ({i.fonte})</span>}</div>)}
                  </div>
                ))}
              </div>
              <div className="mt-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">Gatilhos</div>
              <div className="mt-1 overflow-hidden rounded-xl ring-1 ring-white/10">
                {c.gatilhos.map((g) => <div key={g.indicador} className="border-b border-white/[0.06] p-2 text-[11.5px] leading-snug last:border-0"><b className="text-white">{g.indicador}</b><div className="text-amber-200">Aciona: {g.gatilho}</div><div className="text-slate-500">Referência do limiar: {g.limiar}</div></div>)}
              </div>
              <div className="mt-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">Contingência proposta</div>
              <div className="mt-1 space-y-1.5">
                {c.contingencia.map((m) => <div key={m.medida} className="rounded-xl border-l-[3px] border-fuchsia-400 bg-white/[0.045] p-2.5 text-[11.5px] leading-snug"><div className="text-slate-100">{m.medida}</div><div className="mt-1 text-slate-400"><b className="text-slate-300">Quem:</b> {m.responsavel}</div><div className="text-slate-400"><b className="text-slate-300">Base legal:</b> {m.base_legal}</div></div>)}
              </div>
              {c.lacunas.length > 0 && <div className="mt-2 text-[11px] leading-snug text-slate-400"><b className="text-red-300">Falta saber:</b> {c.lacunas.join(" ")}</div>}
              <Fonte>Regra do nível de atenção: {c.regra}</Fonte>
            </div>
          )}
        </section>
      ))}

      <Section title="Renovação da licença de operação" hint="Janela de decisão em que o efeito total pode ser reavaliado" cor="#facc15" defaultOpen={false}>
        <p className="text-[11.5px] leading-snug text-slate-300">
          {r.renovacao_lo.vencimento ? <>No registro levantado, a licença de operação da fábrica {vencida ? "venceu" : "vence"} em <b className="text-white">{r.renovacao_lo.vencimento.split("-").reverse().join("/")}</b>{r.renovacao_lo.pendentes.length ? <> e há <b className="text-white">{r.renovacao_lo.pendentes.length}</b> pedido(s) da empresa em análise na CETESB</> : null}. </> : null}
          {r.renovacao_lo.outorgas_vencem.length > 0 && <>As outorgas de água da unidade vencem em {r.renovacao_lo.outorgas_vencem.join(" e ")}. </>}
          {(r.renovacao_lo.outorgas_expiradas_no_cadastro?.length ?? 0) > 0 && <>O cadastro ainda mostra outorgas com validade expirada ({r.renovacao_lo.outorgas_expiradas_no_cadastro!.join(", ")}): conferir se foram renovadas.</>}
        </p>
        <ul className="mt-2 space-y-1">{r.renovacao_lo.contribuicao.map((t) => <li key={t} className="rounded-lg bg-white/[0.045] px-2.5 py-1.5 text-[11.5px] leading-snug text-slate-200">{t}</li>)}</ul>
        <button type="button" onClick={() => irPara("aic")} className="mt-2 text-[11.5px] font-bold text-emerald-300 hover:underline">Ver licenças e processos →</button>
      </Section>

      <Section title="Fórum entre os grandes usuários" hint="Arranjo de governança proposto" cor="#e879f9" defaultOpen={false}>
        <p className="text-[12px] font-semibold leading-snug text-white">{r.comite.proposta}</p>
        <p className="mt-1 text-[11.5px] leading-snug text-slate-300">{r.comite.porque}</p>
        <div className="mt-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">Quem deveria estar à mesa</div>
        <div className="mt-1 space-y-1">{r.comite.composicao.map((c) => <div key={c.quem} className="flex justify-between gap-2 rounded-lg bg-white/[0.045] px-2.5 py-1.5 text-[11.5px] leading-snug"><span className="text-slate-100">{c.quem}</span><span className="shrink-0 text-right text-slate-400">{c.porque}</span></div>)}</div>
        <div className="mt-2 text-[10px] font-bold uppercase tracking-wider text-slate-400">Pauta inicial</div>
        <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11.5px] leading-snug text-slate-300">{r.comite.pauta.map((p) => <li key={p}>{p}</li>)}</ul>
        <Fonte>Base legal: {r.comite.base_legal}. A lista de usuários vem das outorgas vigentes no cadastro da ANA, por CNPJ; pessoas físicas ficam de fora.</Fonte>
      </Section>

      <Section title="Como a análise foi feita" hint={r.metodo.norma} defaultOpen={false}>
        <div className="space-y-1">{r.metodo.passos.map((p) => <div key={p.clausula} className="flex gap-2 rounded-lg bg-white/[0.045] px-2.5 py-1.5 text-[11.5px] leading-snug"><b className="w-12 shrink-0 text-emerald-300">{p.clausula}</b><span><b className="text-white">{p.nome}.</b> <span className="text-slate-300">{p.feito}</span></span></div>)}</div>
        <Fonte>{r.metodo.nao_feito}</Fonte>
      </Section>
    </div>
  );
}
