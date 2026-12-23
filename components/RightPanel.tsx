"use client";
import { useState } from "react";
import type { AppState } from "./Platform";
import SummaryPanel from "./SummaryPanel";
import WaterPanel from "./WaterPanel";
import SourcesPanel from "./SourcesPanel";
import AicPanel from "./AicPanel";
import TerritoryPanel from "./TerritoryPanel";
import LawsPanel from "./LawsPanel";
import CompaniesPanel from "./CompaniesPanel";
import RiskPanel from "./RiskPanel";

const TABS = [
  { id: "sintese", l: "Síntese" },
  { id: "agua", l: "Água e cenários" },
  { id: "riscos", l: "Riscos e contingência" },
  { id: "aic", l: "Impactos cumulativos" },
  { id: "territorio", l: "Trajetória" },
  { id: "empresas", l: "Empresas" },
  { id: "leis", l: "Leis" },
  { id: "fontes", l: "Fontes" },
] as const;
type Tab = (typeof TABS)[number]["id"];

export default function RightPanel({ app, mudarRaio, toggle }: { app: AppState; mudarRaio: (km: number) => void; toggle: (id: string, on: boolean) => void }) {
  const [tab, setTab] = useState<Tab>(() => { const a = typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("aba") : null; return TABS.some((t) => t.id === a) ? (a as Tab) : "sintese"; });
  return (
    <aside className="glass rise absolute bottom-3 right-3 top-[76px] z-20 flex w-[408px] flex-col overflow-hidden rounded-2xl">
      <nav className="scroll flex gap-1 overflow-x-auto border-b border-white/[0.07] p-2" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} type="button" onClick={() => setTab(t.id)}
            className={`shrink-0 rounded-lg px-2.5 py-1.5 text-[12px] font-semibold transition ${tab === t.id ? "bg-emerald-400 text-emerald-950" : "text-slate-300 hover:bg-white/10"}`}>{t.l}</button>
        ))}
      </nav>
      <div className="scroll flex-1 overflow-y-auto">
        {tab === "sintese" && <SummaryPanel app={app} mudarRaio={mudarRaio} irPara={(t) => setTab(t as Tab)} />}
        {tab === "agua" && <WaterPanel app={app} toggle={toggle} />}
        {tab === "riscos" && <RiskPanel app={app} irPara={(t) => setTab(t as Tab)} />}
        {tab === "aic" && <AicPanel app={app} toggle={toggle} />}
        {tab === "territorio" && <TerritoryPanel app={app} />}
        {tab === "empresas" && <CompaniesPanel app={app} toggle={toggle} />}
        {tab === "leis" && <LawsPanel app={app} />}
        {tab === "fontes" && <SourcesPanel app={app} />}
      </div>
    </aside>
  );
}
