/* Cenários de pressão hídrica cumulativa por sub-bacia.
   Triagem aritmética — NÃO é modelo hidrológico: não propaga vazões de montante para jusante,
   não distingue sazonalidade e trata a Q95 como constante. Serve para graduar a proximidade
   a um limiar de aceitabilidade de mudança (LAM), nos termos da Etapa 2 da MSC. */
export type SubBacia = {
  num: string; nome: string; dist_km: number; pct_outorgado_q95_2024: number; area_km2: number; n_captacoes: number;
  vol_superficial_m3ano: number; vol_subterraneo_m3ano: number; demanda_outorgada_m3s: number;
  q95_implicita_m3s: number | null; q95_oficial_m3s: number | null; lat: number; lon: number;
};
export type NovoUso = {
  id: string; nome: string; setor: string; lat: number; lon: number; sub: string | null;
  vazao_m3h: number; horas_dia: number; fonte: "superficial" | "subterranea"; ano: number; retorno_pct: number;
  origem: "simulado" | "registro"; ativo: boolean;
};
export type Limiares = { atencao: number; critico: number; limite: number };
export const LIMIARES_PADRAO: Limiares = { atencao: 30, critico: 50, limite: 100 };
export const HORIZONTE = { inicio: 2026, fim: 2046 };

export const q95 = (s: SubBacia) => s.q95_oficial_m3s ?? s.q95_implicita_m3s ?? null;
/** vazão média contínua equivalente (m³/s) de um uso */
export const vazaoMedia = (u: NovoUso) => (u.vazao_m3h * (u.horas_dia / 24)) / 3600;

export type Ponto = { ano: number; base: number; crescimento: number; novos: number; total: number; porUso: Record<string, number> };

export function projetar(s: SubBacia, usos: NovoUso[], crescimentoPctAa: number, consuntivo: boolean): Ponto[] {
  const Q = q95(s);
  const out: Ponto[] = [];
  for (let ano = HORIZONTE.inicio; ano <= HORIZONTE.fim; ano++) {
    const base = s.pct_outorgado_q95_2024;
    const crescimento = base * (Math.pow(1 + crescimentoPctAa / 100, ano - 2024) - 1);
    const porUso: Record<string, number> = {};
    let novos = 0;
    if (Q) for (const u of usos) {
      if (!u.ativo || u.sub !== s.num || u.ano > ano) continue;
      const liquido = consuntivo && u.fonte === "superficial" ? 1 - u.retorno_pct / 100 : 1;
      const pp = ((vazaoMedia(u) * liquido) / Q) * 100;
      porUso[u.id] = pp; novos += pp;
    }
    out.push({ ano, base, crescimento, novos, total: base + crescimento + novos, porUso });
  }
  return out;
}

export function nivel(pct: number, l: Limiares): { rotulo: "baixo" | "médio" | "alto" | "crítico"; cor: string } {
  if (pct > l.limite) return { rotulo: "crítico", cor: "#dc2626" };
  if (pct > l.critico) return { rotulo: "alto", cor: "#f97316" };
  if (pct > l.atencao) return { rotulo: "médio", cor: "#facc15" };
  return { rotulo: "baixo", cor: "#22c55e" };
}

export const anoDeCruzamento = (serie: Ponto[], limiar: number) => serie.find((p) => p.total > limiar)?.ano ?? null;

/** Premissas de demanda por tipo de empreendimento — ordens de grandeza EDITÁVEIS, sem fonte normativa.
    Devem ser substituídas pela vazão do EIA/RIMA ou da outorga de cada projeto. */
export const PRESETS: { setor: string; vazao_m3h: number; horas_dia: number; retorno_pct: number; fonte: "superficial" | "subterranea" }[] = [
  { setor: "Nova linha de celulose", vazao_m3h: 4500, horas_dia: 24, retorno_pct: 85, fonte: "superficial" },
  { setor: "Fábrica de papel tissue", vazao_m3h: 150, horas_dia: 24, retorno_pct: 80, fonte: "subterranea" },
  { setor: "Usina sucroenergética", vazao_m3h: 900, horas_dia: 24, retorno_pct: 40, fonte: "superficial" },
  { setor: "Usina de etanol de milho / biorrefinaria", vazao_m3h: 300, horas_dia: 24, retorno_pct: 50, fonte: "subterranea" },
  { setor: "Frigorífico / alimentos", vazao_m3h: 120, horas_dia: 20, retorno_pct: 80, fonte: "subterranea" },
  { setor: "Irrigação por pivô central (500 ha)", vazao_m3h: 450, horas_dia: 18, retorno_pct: 15, fonte: "superficial" },
  { setor: "Expansão urbana (10 mil habitantes)", vazao_m3h: 85, horas_dia: 24, retorno_pct: 80, fonte: "subterranea" },
  { setor: "Outro empreendimento", vazao_m3h: 100, horas_dia: 24, retorno_pct: 50, fonte: "superficial" },
];
