"use client";
import { useMemo } from "react";
import type { AppState } from "./Platform";
import { useProps } from "@/lib/hooks";
import { classeBalanco } from "@/lib/layers";
import { fmt, fmtVol } from "@/lib/data";
import { Badge, Fonte, LineChart, Section, Seg, Stat } from "./ui";

type R = Record<string, unknown>;
const num = (v: unknown) => (typeof v === "number" ? v : parseFloat(String(v)));
const dentro = (xs: R[] | null, km: number) => (xs ?? []).filter((p) => num(p.dist_km) <= km);
const maisProximo = (xs: R[] | null) => (xs && xs.length ? xs.reduce((a, b) => (num(b.dist_km) < num(a.dist_km) ? b : a)) : null);

export default function SummaryPanel({ app, mudarRaio, irPara }: { app: AppState; mudarRaio: (km: number) => void; irPara: (tab: string) => void }) {
  const { fac, cat, muns, raio, ano, globe } = app;
  const tem = (id: string) => !!cat[id];
  const bal = useProps<R>(fac.id, "balanco_hidrico", tem("balanco_hidrico"));
  const ugrhi = useProps<R>(fac.id, "ugrhi", tem("ugrhi"));
  const cap = useProps<R>(fac.id, "captacoes", tem("captacoes"));
  const iqa = useProps<R>(fac.id, "iqa", tem("iqa"));
  const focos = useProps<R>(fac.id, "focos_queimadas", tem("focos_queimadas"));
  const ti = useProps<R>(fac.id, "terras_indigenas", tem("terras_indigenas"));
  const ucs = useProps<R>(fac.id, "ucs", tem("ucs"));
  const cont = useProps<R>(fac.id, "areas_contaminadas", tem("areas_contaminadas"));
  const usinas = useProps<R>(fac.id, "usinas_aneel", tem("usinas_aneel"));
  const emerg = useProps<R>(fac.id, "emergencias_quimicas", tem("emergencias_quimicas"));
  const miner = useProps<R>(fac.id, "mineracao_anm", tem("mineracao_anm"));

  const sub = maisProximo(bal);
  const pct = sub ? num(sub.Porcentagem_Balanco_Q95) : NaN;
  const cls = Number.isFinite(pct) ? classeBalanco(pct) : null;
  const bacia = maisProximo(ugrhi);
  const capR = useMemo(() => dentro(cap, raio).filter((p) => p.tipo === "Captação" && p.vigente_cadastro !== false && num(p.volume_anual_m3) > 0), [cap, raio]);
  const volR = capR.reduce((s, p) => s + num(p.volume_anual_m3), 0);
  const volInd = capR.filter((p) => p.finalidade === "Indústria").reduce((s, p) => s + num(p.volume_anual_m3), 0);
  const focosAno = useMemo(() => {
    const m = new Map<number, number>();
    dentro(focos, raio).forEach((p) => m.set(num(p.ano), (m.get(num(p.ano)) ?? 0) + 1));
    return [...m.entries()].sort((a, b) => a[0] - b[0]) as [number, number][];
  }, [focos, raio]);
  const iqaSerie = useMemo(() => {
    const perto = dentro(iqa, Math.max(raio, 10));
    const m = new Map<number, number[]>();
    perto.forEach((p) => { const a = num(p.ano); m.set(a, [...(m.get(a) ?? []), num(p.Valor)]); });
    return [...m.entries()].sort((a, b) => a[0] - b[0]).map(([a, v]) => [a, v.reduce((s, x) => s + x, 0) / v.length] as [number, number]);
  }, [iqa, raio]);
  const tiProx = maisProximo(ti);
  const ucProx = maisProximo(ucs);
  const ucsR = dentro(ucs, raio);
  const munsR = muns.filter((m) => m.dist_km <= raio);
  const contR = dentro(cont, raio);
  const usinasR = dentro(usinas, raio);
  const potR = usinasR.reduce((s, p) => s + (num(p.POT_KW) || 0), 0);

  const alertas: { tom: "bad" | "warn" | "ok"; titulo: string; texto: string; acao?: () => void; rotulo?: string }[] = [];
  if (sub && cls) alertas.push({ tom: pct > 100 ? "bad" : pct > 50 ? "warn" : "ok", titulo: `Sub-bacia ${String(sub.Nome_SUBUGRHI).trim()}: ${fmt(pct, 1)} % da Q95 já outorgada`,
    texto: `Classe "${cls.rotulo}" no balanço oficial de 2024. ${pct > 100 ? "A soma das vazões outorgadas supera a vazão de referência: o componente água já opera além do limiar antes de qualquer novo empreendimento." : ""}`, acao: () => irPara("agua"), rotulo: "Abrir cenários de água" });
  if (capR.length) alertas.push({ tom: "warn", titulo: `${fmt(capR.length)} captações vigentes em ${raio} km`, texto: `Somam ${fmtVol(volR)} por ano autorizados; ${fmt((volInd / Math.max(1, volR)) * 100)} % com finalidade industrial. A unidade compartilha o mesmo receptor com esses usuários.` });
  if (contR.length) alertas.push({ tom: "bad", titulo: `${contR.length} área(s) contaminada(s) cadastrada(s) em ${raio} km`, texto: contR.slice(0, 3).map((p) => String(p.Razao_Social).trim()).join("; ") + (contR.length > 3 ? "…" : "") });
  if (tiProx) alertas.push({ tom: num(tiProx.dist_km) <= 10 ? "bad" : "warn", titulo: `Terra indígena a ${fmt(num(tiProx.dist_km), 1)} km`, texto: `Etnia(s): ${String(tiProx.etnia_nome ?? "—")}. Situação: ${String(tiProx.fase_ti ?? "—")}. Fora do raio de ${raio} km, mas citada no relato da empresa (GRI 411).` });
  if (ucProx) alertas.push({ tom: num(ucProx.dist_km) <= raio ? "warn" : "ok", titulo: ucsR.length ? `${ucsR.length} unidade(s) de conservação tocam o raio de ${raio} km` : `Unidade de conservação mais próxima a ${fmt(num(ucProx.dist_km), 1)} km`,
    texto: (ucsR.length ? ucsR : [ucProx]).slice(0, 4).map((u) => `${String(u.nome_uc).toLowerCase().replace(/(^|\s)\S/g, (c) => c.toUpperCase())} (${fmt(num(u.dist_km), 1)} km)`).join("; ") });
  if (focosAno.length) { const a = focosAno.find((f) => f[0] === ano)?.[1] ?? 0; alertas.push({ tom: a > 20 ? "warn" : "ok", titulo: `${a} focos de queimada em ${raio} km no ano de ${ano}`, texto: `Total de ${fmt(focosAno.reduce((s, f) => s + f[1], 0))} focos entre ${focosAno[0][0]} e ${focosAno[focosAno.length - 1][0]} (satélite de referência).` }); }

  return (
    <div>
      <div className="border-b border-white/[0.07] p-3.5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-[15px] font-bold text-white">Leitura do território</h2>
          <Seg value={raio} onChange={mudarRaio} options={fac.raios_km.map((k) => ({ v: k, l: `${k}` }))} size="sm" />
        </div>
        <p className="mt-1 text-[12px] leading-snug text-slate-300">
          {fac.unidade}, em {fac.municipio} ({fac.uf}). {bacia && <>Bacia: <b className="text-white">UGRHI {String(bacia.Codigo)} — {String(bacia.Nome)}</b>. </>}
          O raio de <b className="text-white">{raio} km</b> intercepta <b className="text-white">{munsR.length}</b> município{munsR.length === 1 ? "" : "s"}.
        </p>
        <div className="mt-2 flex flex-wrap gap-1">{munsR.slice(0, 14).map((m) => <button key={m.codigo_ibge} type="button" onClick={() => globe.flyTo(m.lat_ref, m.lon_ref, 30000)}><Badge cor={m.dist_km === 0 || m.sede_do_caso ? "#34d399" : "#94a3b8"}>{m.nome}</Badge></button>)}{munsR.length > 14 && <Badge>+{munsR.length - 14}</Badge>}</div>
      </div>

      <div className="grid grid-cols-2 gap-2 p-3.5">
        <Stat label="Outorgado ÷ Q95 (sub-bacia)" value={Number.isFinite(pct) ? `${fmt(pct, 1)} %` : "—"} tone={pct > 100 ? "bad" : pct > 50 ? "warn" : "ok"} hint="Balanço oficial 2024 por sub-UGRHI" />
        <Stat label={`Captações em ${raio} km`} value={fmt(capR.length)} unit={volR ? fmtVol(volR) + "/ano" : undefined} />
        <Stat label={`Usinas de energia em ${raio} km`} value={fmt(usinasR.length)} unit={potR ? `${fmt(potR / 1000)} MW` : undefined} />
        <Stat label={`Áreas contaminadas em ${raio} km`} value={fmt(contR.length)} tone={contR.length ? "bad" : "ok"} />
        <Stat label={`Emergências químicas em ${raio} km`} value={fmt(dentro(emerg, raio).length)} unit="2014–2026" />
        <Stat label={`Processos minerários em ${raio} km`} value={fmt(dentro(miner, raio).length)} />
      </div>

      <Section title="Alertas territoriais" hint="Triagem — não comprova causalidade">
        <div className="space-y-2">
          {alertas.map((a) => (
            <div key={a.titulo} className="rounded-xl border-l-[3px] bg-white/[0.045] p-2.5" style={{ borderColor: a.tom === "bad" ? "#f87171" : a.tom === "warn" ? "#fbbf24" : "#34d399" }}>
              <div className="text-[12.5px] font-semibold leading-snug text-white">{a.titulo}</div>
              {a.texto && <div className="mt-0.5 text-[11.5px] leading-snug text-slate-300">{a.texto}</div>}
              {a.acao && <button type="button" onClick={a.acao} className="mt-1.5 text-[11.5px] font-bold text-emerald-300 hover:underline">{a.rotulo} →</button>}
            </div>
          ))}
          {!alertas.length && <div className="text-xs text-slate-500">Carregando camadas…</div>}
        </div>
      </Section>

      {focosAno.length > 1 && (
        <Section title="Trajetória: focos de queimada" hint={`Dentro de ${raio} km, por ano`}>
          <LineChart series={[{ nome: "Focos (AQUA tarde)", cor: "#fb923c", pontos: focosAno }]} marcador={ano} height={130} />
          <Fonte>INPE, Programa Queimadas (MODIS/NASA). 2026 é parcial. Foco não equivale a área queimada.</Fonte>
        </Section>
      )}
      {iqaSerie.length > 1 && (
        <Section title="Trajetória: qualidade da água (IQA)" hint={`Média dos pontos CETESB em ${Math.max(raio, 10)} km`}>
          <LineChart series={[{ nome: "IQA médio", cor: "#38bdf8", pontos: iqaSerie }]} marcador={ano} height={130} yMax={100}
            faixas={[{ y: 51, cor: "#facc15", rotulo: "Boa > 51" }, { y: 36, cor: "#f97316", rotulo: "Regular > 36" }]} />
          <Fonte>CETESB, rede de monitoramento de águas interiores. Faixas do IQA: ótima 79–100, boa 51–79, regular 36–51, ruim 19–36, péssima ≤ 19.</Fonte>
        </Section>
      )}
    </div>
  );
}
