"use client";
import type { AppState } from "./Platform";
import { useJson } from "@/lib/hooks";
import { DIMENSOES } from "@/lib/layers";
import { Section } from "./ui";

type Lac = { camada?: string; item?: string; motivo: string; fonte?: string; url?: string; como_obter?: string };

export default function SourcesPanel({ app }: { app: AppState }) {
  const { cat, fac } = app;
  const l1 = useJson<Lac[]>(fac.id, "lacunas_camadas.json");
  const l2 = useJson<Lac[]>(fac.id, "lacunas_agua.json");
  const lac = [...(l1 ?? []), ...(l2 ?? [])];
  const itens = Object.entries(cat);
  return (
    <div>
      <div className="border-b border-white/[0.07] p-3.5">
        <h2 className="text-[15px] font-bold text-white">Fontes e proveniência</h2>
        <p className="mt-1 text-[12px] leading-snug text-slate-300">Cada camada guarda fonte, data de acesso, escala, método e limitações. {itens.length} conjuntos de dados carregados para esta unidade.</p>
      </div>
      {[...DIMENSOES.map((d) => ({ id: d.id as string, titulo: d.titulo, cor: d.cor })), { id: "", titulo: "Base territorial", cor: "#94a3b8" }].map((d) => {
        const xs = itens.filter(([, m]) => (m.dimensao ?? "") === d.id);
        if (!xs.length) return null;
        return (
          <Section key={d.id} title={d.titulo} cor={d.cor} hint={`${xs.length} conjuntos`} defaultOpen={false}>
            {xs.map(([id, m]) => (
              <div key={id} className="mb-2.5 rounded-xl bg-white/[0.045] p-2.5 text-[11.5px] leading-snug">
                <div className="font-semibold text-white">{m.titulo ?? id}</div>
                <div className="text-slate-300">{m.fonte}</div>
                <div className="mt-1 grid grid-cols-2 gap-x-2 text-slate-400">
                  {m.n_feicoes !== undefined && <span>Feições: <b className="text-slate-200">{m.n_feicoes}</b></span>}
                  {m.data_acesso && <span>Acesso: <b className="text-slate-200">{m.data_acesso}</b></span>}
                  {m.escala && <span>Escala: <b className="text-slate-200">{m.escala}</b></span>}
                  {m.ano_referencia && <span>Ano: <b className="text-slate-200">{m.ano_referencia}</b></span>}
                  {m.cobertura && <span className="col-span-2">Cobertura: <b className="text-slate-200">{m.cobertura}</b></span>}
                </div>
                {m.metodo && <div className="mt-1 text-slate-400"><b className="text-slate-300">Método:</b> {m.metodo}</div>}
                {m.limitacoes && <div className="mt-0.5 text-slate-400"><b className="text-slate-300">Limitações:</b> {m.limitacoes}</div>}
                {m.url && <a href={m.url} target="_blank" rel="noreferrer" className="mt-1 inline-block break-all text-emerald-300 hover:underline">{m.url}</a>}
              </div>
            ))}
          </Section>
        );
      })}
      {lac.length > 0 && (
        <Section title="Lacunas registradas" hint={`${lac.length} itens sem dado`} defaultOpen={false} cor="#f87171">
          {lac.map((l, i) => <div key={i} className="mb-1.5 text-[11.5px] leading-snug text-slate-300"><b className="text-white">{l.camada ?? l.item}</b>: {l.motivo}{l.como_obter && <> — {l.como_obter}</>}</div>)}
        </Section>
      )}
    </div>
  );
}
