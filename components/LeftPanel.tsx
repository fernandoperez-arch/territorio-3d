"use client";
import { DIMENSOES, LAYERS } from "@/lib/layers";
import { BASES, TEMATICAS } from "@/lib/imagery";
import type { AppState } from "./Platform";
import { Section, Seg, Switch, Tip } from "./ui";
import { BASE } from "@/lib/base";

type P = {
  app: AppState; toggle: (id: string, on: boolean) => void; base: string; mudarBase: (id: string) => void; anoS2: number;
  dataGibs: string; mudarData: (d: string) => void; overlays: Record<string, number>; mudarOverlay: (id: string, a: number | null) => void;
  mudarRaio: (km: number) => void; clip: boolean; mudarClip: (v: boolean) => void; relevo: number | null; mudarRelevo: (a: number | null) => void; exag: number; mudarExag: (x: number) => void;
};

export default function LeftPanel({ app, toggle, base, mudarBase, anoS2, dataGibs, mudarData, overlays, mudarOverlay, mudarRaio, clip, mudarClip, relevo, mudarRelevo, exag, mudarExag }: P) {
  const { fac, cat, ativos, raio } = app;
  const disponiveis = LAYERS.filter((l) => cat[l.id]);
  const baseDef = BASES.find((b) => b.id === base);
  const usaData = baseDef?.time === "diario" || Object.keys(overlays).length > 0;
  return (
    <aside className="glass rise absolute bottom-3 left-3 top-[76px] z-20 flex w-[330px] flex-col overflow-hidden rounded-2xl">
      <div className="border-b border-white/[0.07] p-3.5">
        <div className="text-[10.5px] font-semibold uppercase tracking-wider text-emerald-300">Unidade em análise</div>
        <div className="mt-0.5 text-[15px] font-bold leading-tight text-white">{fac.empresa}</div>
        <div className="text-[12px] leading-snug text-slate-300">{fac.unidade}</div>
        {cat.edificios && <a href={`${BASE}/data/${fac.id}/modelo_sitio.glb`} download className="mt-1 inline-block text-[11px] font-semibold text-emerald-300 hover:underline">Baixar o modelo 3D da fábrica (.glb, para Blender) ↓</a>}
        <div className="mt-2.5 flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium text-slate-400">Raio de análise</span>
          <Seg value={raio} onChange={mudarRaio} options={fac.raios_km.map((k) => ({ v: k, l: `${k} km` }))} size="sm" />
        </div>
        <label className="mt-2 flex cursor-pointer items-center justify-between gap-2 text-[11.5px] text-slate-300">
          Mostrar só o que está dentro do raio
          <Switch on={clip} onChange={mudarClip} label="Recortar camadas ao raio" />
        </label>
      </div>

      <div className="scroll flex-1 overflow-y-auto">
        <Section title="Imagens de satélite" hint={baseDef ? `${baseDef.grupo} · ${baseDef.titulo}` : ""} defaultOpen={false}>
          {(["Copernicus", "NASA", "Referência"] as const).map((grupo) => (
            <div key={grupo} className="mb-2">
              <div className="mb-1 text-[10px] font-bold uppercase tracking-wider text-slate-500">{grupo}</div>
              {BASES.filter((b) => b.grupo === grupo).map((b) => (
                <Tip key={b.id} label={<>{b.descricao}<br /><span className="text-slate-400">Fonte: {b.credito}</span></>} side="right">
                  <button type="button" onClick={() => mudarBase(b.id)} className={`mb-1 flex w-[300px] items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[12px] transition ${base === b.id ? "bg-emerald-400/15 text-white ring-1 ring-emerald-400/50" : "text-slate-300 hover:bg-white/[0.06]"}`}>
                    <span className={`h-2.5 w-2.5 shrink-0 rounded-full border ${base === b.id ? "border-emerald-300 bg-emerald-400" : "border-slate-500"}`} />
                    <span className="flex-1 truncate">{b.titulo}</span>
                    {b.id === "s2" && base === "s2" && <span className="rounded bg-emerald-400/20 px-1 text-[10px] font-bold text-emerald-300">{anoS2}</span>}
                  </button>
                </Tip>
              ))}
            </div>
          ))}
          <div className="mb-1 mt-3 text-[10px] font-bold uppercase tracking-wider text-slate-500">Camadas temáticas de satélite</div>
          {TEMATICAS.map((t) => {
            const a = overlays[t.id];
            return (
              <div key={t.id} className="mb-1.5">
                <div className="flex items-center gap-2">
                  <Switch on={a !== undefined} onChange={(v) => mudarOverlay(t.id, v ? 0.7 : null)} label={t.titulo} cor={t.grupo === "Copernicus" ? "#60a5fa" : "#f59e0b"} />
                  <Tip label={<>{t.descricao}<br /><span className="text-slate-400">Fonte: {t.credito}</span></>} side="right"><span className="cursor-help text-[12px] text-slate-200">{t.titulo}</span></Tip>
                </div>
                {a !== undefined && (
                  <div className="ml-10 mt-1 flex items-center gap-2">
                    <input type="range" min={0.1} max={1} step={0.05} value={a} onChange={(e) => mudarOverlay(t.id, +e.target.value)} className="h-1 flex-1" aria-label={`Opacidade de ${t.titulo}`} />
                    {t.legenda && <span className="text-[10px] text-slate-500">{t.legenda}</span>}
                  </div>
                )}
              </div>
            );
          })}
          {usaData && (
            <label className="mt-2 flex items-center justify-between gap-2 text-[11.5px] text-slate-300">
              Data das imagens diárias
              <input type="date" value={dataGibs} onChange={(e) => mudarData(e.target.value)} className="rounded-md bg-white/10 px-1.5 py-0.5 text-[11.5px] text-white outline-none [color-scheme:dark]" />
            </label>
          )}
          <p className="mt-1.5 text-[10.5px] leading-snug text-slate-500">Sem data definida, as camadas diárias mostram a passagem mais recente. Imagens diárias cobrem faixas do terreno, não o território inteiro.</p>
        </Section>

        {DIMENSOES.map((d) => {
          const ls = disponiveis.filter((l) => l.dimensao === d.id);
          if (!ls.length) return null;
          const n = ls.filter((l) => ativos.has(l.id)).length;
          return (
            <Section key={d.id} title={d.titulo} cor={d.cor} hint={`${n} de ${ls.length} camadas ativas`} defaultOpen={d.id === "agua"}>
              {ls.map((l) => (
                <div key={l.id} className="mb-1.5">
                  <div className="flex items-center gap-2">
                    <Switch on={ativos.has(l.id)} onChange={(v) => toggle(l.id, v)} cor={d.cor} label={l.titulo} />
                    <Tip side="right" label={<><b>{cat[l.id]?.fonte}</b>{cat[l.id]?.limitacoes && <><br /><span className="text-slate-300">{cat[l.id]?.limitacoes}</span></>}<br /><span className="text-slate-400">{cat[l.id]?.n_feicoes} feições · acesso em {cat[l.id]?.data_acesso}</span></>}>
                      <span className="cursor-help text-[12px] leading-tight text-slate-200">{l.titulo}{l.temporal && <span className="ml-1 rounded bg-white/10 px-1 text-[9.5px] font-semibold text-slate-300">por ano</span>}</span>
                    </Tip>
                  </div>
                  {ativos.has(l.id) && l.legenda && (
                    <div className="ml-10 mt-1 flex flex-wrap gap-x-2.5 gap-y-0.5">
                      {l.legenda.map((g) => <span key={g.rotulo} className="flex items-center gap-1 text-[10.5px] text-slate-400"><i className="h-2 w-2 rounded-full" style={{ background: g.cor }} />{g.rotulo}</span>)}
                    </div>
                  )}
                  {ativos.has(l.id) && l.nota && <div className="ml-10 text-[10.5px] text-slate-500">{l.nota}</div>}
                </div>
              ))}
            </Section>
          );
        })}

        <Section title="Relevo 3D" hint={`Exagero vertical ${exag}×`} defaultOpen={false}>
          <input type="range" min={1} max={8} step={0.5} value={exag} onChange={(e) => mudarExag(+e.target.value)} className="w-full" aria-label="Exagero vertical do relevo" />
          {cat.relevo_rayshader && (
            <div className="mb-2 mt-1.5">
              <div className="flex items-center gap-2"><Switch on={relevo !== null} onChange={(v) => mudarRelevo(v ? 0.75 : null)} label="Relevo sombreado" />
                <Tip side="right" label={<><b>{cat.relevo_rayshader.fonte}</b><br />{cat.relevo_rayshader.limitacoes}</>}><span className="cursor-help text-[12px] text-slate-200">Relevo sombreado (rayshader)</span></Tip></div>
              {relevo !== null && <input type="range" min={0.1} max={1} step={0.05} value={relevo} onChange={(e) => mudarRelevo(+e.target.value)} className="ml-10 mt-1 w-[240px]" aria-label="Opacidade do relevo sombreado" />}
            </div>
          )}
          <p className="text-[10.5px] leading-snug text-slate-500">O relevo da região é suave; o exagero vertical realça vales e divisores de água. Arraste com o botão direito (ou Ctrl + arrastar) para inclinar a cena.</p>
        </Section>
      </div>
    </aside>
  );
}
