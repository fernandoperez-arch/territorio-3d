/* Registro de camadas analíticas. Cada camada aponta para um GeoJSON em /data/<unidade>/
   e só aparece se constar do catálogo de proveniência daquela unidade. */
export type Props = Record<string, unknown>;
export type Dim = "agua" | "biodiversidade" | "social" | "clima" | "infraestrutura" | "economico" | "conformidade" | "cumulativo";

export const DIMENSOES: { id: Dim; titulo: string; cor: string; vec: string }[] = [
  { id: "agua", titulo: "Recursos hídricos", cor: "#38bdf8", vec: "Água superficial e subterrânea" },
  { id: "biodiversidade", titulo: "Biodiversidade e áreas protegidas", cor: "#4ade80", vec: "Biodiversidade e uso do solo" },
  { id: "social", titulo: "Social e território", cor: "#f472b6", vec: "Comunidades, habitação e serviços" },
  { id: "clima", titulo: "Clima e queimadas", cor: "#fb923c", vec: "Clima e qualidade do ar" },
  { id: "infraestrutura", titulo: "Infraestrutura e logística", cor: "#c4b5fd", vec: "Malha viária" },
  { id: "economico", titulo: "Atividades econômicas", cor: "#facc15", vec: "Outras ações no território" },
  { id: "conformidade", titulo: "Conformidade e passivos", cor: "#f87171", vec: "Solo e água subterrânea" },
  { id: "cumulativo", titulo: "Ações futuras previsíveis", cor: "#e879f9", vec: "Cenários cumulativos" },
];

export type Estilo = { cor?: string; alpha?: number; tamanho?: number; largura?: number; altura?: number; raio?: number };
export type LayerDef = {
  id: string;
  titulo: string;
  dimensao: Dim;
  tipo: "ponto" | "linha" | "poligono" | "contorno" | "coluna" | "edificio";
  cor: string;
  alpha?: number;
  largura?: number;
  tamanho?: number;
  ativo?: boolean;
  temporal?: boolean; // filtra pelo campo `ano` conforme a linha do tempo
  nome?: (p: Props) => string;
  estilo?: (p: Props) => Estilo;
  filtro?: (p: Props) => boolean;
  campos?: [string, string][]; // [rótulo, chave]
  legenda?: { cor: string; rotulo: string }[];
  nota?: string;
};

const s = (v: unknown) => (v === null || v === undefined || v === "None" ? "" : String(v).trim());
const n = (v: unknown) => {
  const x = typeof v === "number" ? v : parseFloat(String(v));
  return Number.isFinite(x) ? x : NaN;
};

export const CLASSES_BALANCO = [
  { max: 30, cor: "#22c55e", rotulo: "Boa (≤ 30 %)", nivel: "baixo" },
  { max: 50, cor: "#facc15", rotulo: "Atenção (30–50 %)", nivel: "médio" },
  { max: 100, cor: "#f97316", rotulo: "Crítica (50–100 %)", nivel: "alto" },
  { max: Infinity, cor: "#dc2626", rotulo: "Acima da disponibilidade (> 100 %)", nivel: "crítico" },
];
export const classeBalanco = (pct: number) => CLASSES_BALANCO.find((c) => pct <= c.max) ?? CLASSES_BALANCO[3];

const COR_IQA: Record<string, string> = { "Ótima": "#3b82f6", Boa: "#22c55e", Regular: "#facc15", Ruim: "#f97316", "Péssima": "#dc2626" };
const COR_ANA: Record<string, string> = { baixo: "#22c55e", mediano: "#facc15", alto: "#f97316", "muito alto": "#ef4444", "crítico": "#991b1b" };
export const COR_IPVS: Record<number, string> = { 1: "#1d4ed8", 2: "#38bdf8", 3: "#86efac", 4: "#fde047", 5: "#fb923c", 6: "#dc2626", 7: "#7f1d1d" };
const COR_ISH: Record<string, string> = { "Máximo": "#1d4ed8", Alto: "#38bdf8", "Médio": "#facc15", Baixo: "#f97316", "Mínimo": "#dc2626" };
export const COR_FINALIDADE: Record<string, string> = {
  "Indústria": "#f97316", "Irrigação": "#22c55e", "Abastecimento Público": "#38bdf8", "Consumo Humano": "#7dd3fc",
  "Criação Animal": "#a3e635", "Mineração - Outros Processos Extrativos": "#a8a29e", Outras: "#c4b5fd",
};
const COR_COMB: [RegExp, string][] = [[/licor/i, "#22d3ee"], [/baga|cana/i, "#facc15"], [/biog|res[ií]duo/i, "#a3e635"], [/solar|radia/i, "#fde68a"], [/h[ií]dr|potencial/i, "#38bdf8"], [/diesel|g[aá]s|[oó]leo/i, "#f87171"]];

/** Escala de previsibilidade de outras ações (World Bank, 2012, apud Sánchez, 2023, Fig. 4.5) */
export const COR_PREVIS: Record<string, { cor: string; rotulo: string; ordem: number }> = {
  existente_em_operacao: { cor: "#94a3b8", rotulo: "Existente, em operação", ordem: 0 },
  aprovado: { cor: "#22d3ee", rotulo: "Aprovado (licença emitida)", ordem: 1 },
  em_analise: { cor: "#facc15", rotulo: "Em análise no órgão", ordem: 2 },
  anunciado: { cor: "#fb923c", rotulo: "Anunciado", ordem: 3 },
  em_plano_aprovado: { cor: "#e879f9", rotulo: "Consta de plano aprovado", ordem: 4 },
  conceitual: { cor: "#c4b5fd", rotulo: "Considerado conceitualmente", ordem: 5 },
  conjectura: { cor: "#64748b", rotulo: "Conjectura", ordem: 6 },
};

export const LAYERS: LayerDef[] = [
  // ——— Recursos hídricos
  { id: "hidrografia", titulo: "Rios e córregos", dimensao: "agua", tipo: "linha", cor: "#38bdf8", largura: 1.6, ativo: true,
    nome: (p) => s(p.nome) || "Curso d'água sem nome", estilo: (p) => (/tiet[eê]/i.test(s(p.nome)) ? { largura: 4, cor: "#0ea5e9" } : s(p.nome) ? { largura: 2.2 } : { largura: 1, alpha: 0.6 }) },
  { id: "massas_dagua", titulo: "Reservatórios e massas d'água", dimensao: "agua", tipo: "poligono", cor: "#0ea5e9", alpha: 0.55, ativo: true, nome: (p) => s(p.nome) || "Massa d'água" },
  { id: "captacoes", titulo: "Captações e lançamentos outorgados", dimensao: "agua", tipo: "ponto", cor: "#38bdf8", ativo: true,
    filtro: (p) => p.vigente_cadastro !== false,
    nome: (p) => `${s(p.tipo)} — ${s(p.usuario)}`,
    estilo: (p) => {
      const q = n(p.vazao_m3h);
      const tam = Number.isFinite(q) ? Math.min(22, 5 + Math.sqrt(q) * 0.7) : 5;
      if (s(p.tipo) === "Lançamento") return { cor: "#a16207", tamanho: tam };
      if (s(p.tipo) === "Barragem") return { cor: "#94a3b8", tamanho: 5 };
      if (s(p.tipo) !== "Captação") return { cor: "#64748b", tamanho: 4 };
      return { cor: s(p.fonte) === "subterranea" ? "#818cf8" : "#22d3ee", tamanho: tam };
    },
    campos: [["Tipo", "tipo"], ["Fonte", "fonte"], ["Usuário", "usuario"], ["CNPJ", "cnpj"], ["Finalidade", "finalidade"], ["Corpo hídrico", "corpo_hidrico"], ["Aquífero", "aquifero"],
      ["Vazão outorgada (m³/h)", "vazao_m3h"], ["Volume anual (m³)", "volume_anual_m3"], ["Profundidade (m)", "profundidade_m"], ["Situação", "situacao"], ["Fase", "fase"],
      ["Ato", "ato"], ["Início", "inicio"], ["Validade", "validade"], ["Sub-UGRHI", "sub_ugrhi_nome"], ["Município", "municipio"], ["Órgão", "orgao"]],
    legenda: [{ cor: "#22d3ee", rotulo: "Captação superficial" }, { cor: "#818cf8", rotulo: "Captação subterrânea (poço)" }, { cor: "#a16207", rotulo: "Lançamento de efluente" }, { cor: "#94a3b8", rotulo: "Barragem / referência" }],
    nota: "Tamanho proporcional à vazão outorgada." },
  { id: "balanco_hidrico", titulo: "Vazão outorgada × Q95 por sub-bacia (2024)", dimensao: "agua", tipo: "poligono", cor: "#f97316", alpha: 0.2, ativo: true,
    nome: (p) => `Sub-UGRHI ${s(p.Num_SUBUGRHI)} — ${s(p.Nome_SUBUGRHI)}`,
    estilo: (p) => ({ cor: classeBalanco(n(p.Porcentagem_Balanco_Q95)).cor }),
    campos: [["Sub-UGRHI", "Num_SUBUGRHI"], ["Nome", "Nome_SUBUGRHI"], ["Outorgado / Q95 (%)", "Porcentagem_Balanco_Q95"]],
    legenda: CLASSES_BALANCO.map((c) => ({ cor: c.cor, rotulo: c.rotulo })) },
  ...([["balanco_ana_2020", "Balanço hídrico ANA por microbacia — 2020"], ["balanco_ana_2040", "Balanço hídrico ANA — projeção 2040"], ["balanco_ana_2040_mc", "Balanço hídrico ANA — 2040 com mudança do clima"]] as const).map(([id, titulo]): LayerDef => ({
    id, titulo, dimensao: "agua", tipo: "poligono", cor: "#64748b", alpha: 0.5,
    nome: (p) => `Microbacia ${s(p.COBACIA)}${s(p.NORIOCOMP) ? " — " + s(p.NORIOCOMP) : ""}: ${s(p.CLASSE)}`,
    estilo: (p) => ({ cor: COR_ANA[s(p.CLASSE)] ?? "#64748b", alpha: s(p.CLASSE) === "baixo" ? 0.18 : 0.55 }),
    campos: [["Ottobacia", "COBACIA"], ["Rio", "NORIOCOMP"], ["Disponibilidade Q95 (m³/s)", "DISP_Q95"], ["Demanda de retirada (m³/s)", id === "balanco_ana_2020" ? "DEM_RET20" : id === "balanco_ana_2040" ? "DEM_RET40" : "DEM_RET40MC"],
      ["Demanda acumulada (m³/s)", "DEM_ACM"], ["Demanda ÷ Q95 (%)", "BAL_PERC"], ["Classe", "CLASSE"]],
    legenda: Object.entries(COR_ANA).map(([rotulo, cor]) => ({ cor, rotulo })),
  })),
  { id: "ugrhi", titulo: "Limites das UGRHI", dimensao: "agua", tipo: "contorno", cor: "#7dd3fc", largura: 2.5, nome: (p) => `UGRHI ${s(p.Codigo)} — ${s(p.Nome)}` },
  { id: "iqa", titulo: "Qualidade da água — IQA (CETESB)", dimensao: "agua", tipo: "ponto", cor: "#22c55e", tamanho: 13, temporal: true,
    nome: (p) => `IQA ${s(p.Valor)} (${s(p.Classe)}) — ${s(p.Corpo_Dagua)}`, estilo: (p) => ({ cor: COR_IQA[s(p.Classe)] ?? "#94a3b8" }),
    campos: [["Ponto", "Codigo"], ["Corpo d'água", "Corpo_Dagua"], ["Local", "KLOCAL"], ["IQA", "Valor"], ["Classe", "Classe"], ["Ano", "ano"]],
    legenda: Object.entries(COR_IQA).map(([rotulo, cor]) => ({ cor, rotulo })) },
  { id: "ish_ana", titulo: "Índice de Segurança Hídrica (ANA)", dimensao: "agua", tipo: "poligono", cor: "#38bdf8", alpha: 0.45,
    nome: (p) => `ISH ${s(p.ish_bra_gr)}`, estilo: (p) => ({ cor: COR_ISH[s(p.ish_bra_gr)] ?? "#64748b" }),
    campos: [["ISH (classe)", "ish_bra_gr"], ["ISH (valor)", "ire_cs_ish"], ["Dimensão humana", "gr_ish_hum"], ["Dimensão econômica", "gr_ish_eco"], ["Dimensão ecossistêmica", "gr_ish_amb"], ["Resiliência", "gr_ish_res"]],
    legenda: Object.entries(COR_ISH).map(([rotulo, cor]) => ({ cor, rotulo })) },
  { id: "aquiferos", titulo: "Unidades aquíferas", dimensao: "agua", tipo: "poligono", cor: "#818cf8", alpha: 0.3 },
  // ——— Biodiversidade
  { id: "ucs", titulo: "Unidades de conservação (CNUC)", dimensao: "biodiversidade", tipo: "poligono", cor: "#22c55e", alpha: 0.4, ativo: true,
    nome: (p) => s(p.nome_uc).replace(/\S+/g, (w) => (w.length > 2 ? w[0] + w.slice(1).toLowerCase() : w.toLowerCase())),
    estilo: (p) => (/integral/i.test(s(p.grupo)) ? { cor: "#15803d", alpha: 0.55 } : { cor: "#86efac", alpha: 0.28 }),
    campos: [["Unidade", "nome_uc"], ["Grupo", "grupo"], ["Categoria", "categoria"], ["Esfera", "esfera"], ["Órgão gestor", "org_gestor"], ["Municípios", "municipio"], ["Código CNUC", "cd_cnuc"]],
    legenda: [{ cor: "#15803d", rotulo: "Proteção integral" }, { cor: "#86efac", rotulo: "Uso sustentável" }] },
  // ——— Social
  { id: "municipios", titulo: "Limites municipais", dimensao: "social", tipo: "contorno", cor: "#e2e8f0", largura: 1.4, ativo: true, nome: (p) => `${s(p.nome)} (${s(p.uf)})`,
    campos: [["Município", "nome"], ["Código IBGE", "codigo_ibge"], ["Área (km²)", "area_km2"], ["Distância à unidade (km)", "dist_km"]] },
  { id: "areas_urbanas", titulo: "Áreas urbanas", dimensao: "social", tipo: "poligono", cor: "#f472b6", alpha: 0.35, nome: (p) => s(p.nome) || "Área densamente edificada" },
  { id: "localidades", titulo: "Cidades, vilas e aglomerados rurais", dimensao: "social", tipo: "ponto", cor: "#f9a8d4", tamanho: 8, nome: (p) => `${s(p.nome)} (${s(p.tipo)})` },
  { id: "terras_indigenas", titulo: "Terras indígenas (FUNAI)", dimensao: "social", tipo: "poligono", cor: "#fb7185", alpha: 0.5, ativo: true,
    nome: (p) => `Terra Indígena ${s(p.terrai_nom) || s(p.etnia_nome)}`, nota: "Apenas polígonos oficiais; aldeias não são exibidas." },
  // ——— Clima
  { id: "focos_queimadas", titulo: "Focos de queimada (INPE/MODIS)", dimensao: "clima", tipo: "ponto", cor: "#fb923c", tamanho: 6, temporal: true,
    nome: (p) => `Foco de queimada — ${s(p.Data)}`, campos: [["Data", "Data"], ["Hora", "Hora"], ["Dias sem chuva", "Dias_sem_chuva"], ["Bioma", "Bioma"], ["Satélite", "Satelite"]] },
  // ——— Infraestrutura
  { id: "rodovias", titulo: "Rodovias", dimensao: "infraestrutura", tipo: "linha", cor: "#fde68a", largura: 2, ativo: true,
    nome: (p) => [s(p.sigla), s(p.nome)].filter(Boolean).join(" — ") || "Rodovia", estilo: (p) => (/federal|estadual/i.test(s(p.jurisdicao)) ? { largura: 2.6 } : { largura: 1.2, alpha: 0.6 }) },
  { id: "ferrovias", titulo: "Ferrovias", dimensao: "infraestrutura", tipo: "linha", cor: "#e2e8f0", largura: 2.5, ativo: true, nome: (p) => s(p.nome) || "Ferrovia" },
  { id: "hidrovia", titulo: "Hidrovia Tietê-Paraná", dimensao: "infraestrutura", tipo: "linha", cor: "#67e8f9", largura: 4, nome: (p) => s(p.nome) || "Hidrovia" },
  { id: "linhas_transmissao", titulo: "Linhas de transmissão", dimensao: "infraestrutura", tipo: "linha", cor: "#c4b5fd", largura: 1.5 },
  { id: "energia_ibge", titulo: "Subestações", dimensao: "infraestrutura", tipo: "ponto", cor: "#c4b5fd", tamanho: 9 },
  // ——— Econômico
  { id: "usinas_aneel", titulo: "Usinas de energia (ANEEL)", dimensao: "economico", tipo: "coluna", cor: "#facc15", ativo: true,
    nome: (p) => `${s(p.tipo)} ${s(p.NOME)}`,
    estilo: (p) => ({ cor: COR_COMB.find(([re]) => re.test(s(p.COMBUSTIVEL) + s(p.tipo)))?.[1] ?? "#facc15", altura: 120 + Math.sqrt(Math.max(0, n(p.POT_KW) || 0)) * 3.2 }),
    campos: [["Usina", "NOME"], ["Proprietário", "PROPRIETAR"], ["Município", "MUNIC"], ["Tipo", "tipo"], ["Combustível", "COMBUSTIVEL"], ["Potência (kW)", "POT_KW"], ["Fase", "FASE_USINA"], ["CNPJ", "CNPJ"], ["CEG", "CEG"], ["Ato legal", "ATO_LEGAL"]],
    legenda: [{ cor: "#facc15", rotulo: "Bagaço de cana" }, { cor: "#22d3ee", rotulo: "Licor negro (celulose)" }, { cor: "#fde68a", rotulo: "Solar" }, { cor: "#38bdf8", rotulo: "Hídrica" }, { cor: "#f87171", rotulo: "Fóssil" }],
    nota: "Cilindros: a cor indica o combustível e a altura cresce com a potência outorgada." },
  { id: "edificios", titulo: "Edificações da fábrica (modelo 3D)", dimensao: "economico", tipo: "edificio", cor: "#94a3b8", ativo: true,
    nome: (p) => s(p.nome), estilo: (p) => ({ cor: s(p.cor) || "#94a3b8", altura: n(p.altura_m) || 6 }),
    campos: [["Edificação", "nome"], ["Tipologia", "categoria_nome"], ["Altura estimada (m)", "altura_m"], ["Origem da altura", "altura_origem"], ["Área da pegada (m²)", "area_m2"], ["Confiança da detecção", "confianca_deteccao"], ["Fonte da pegada", "fonte"]],
    legenda: [{ cor: "#f97316", rotulo: "Caldeira de recuperação" }, { cor: "#94a3b8", rotulo: "Galpões e processo" }, { cor: "#2dd4bf", rotulo: "Tanques" }, { cor: "#bae6fd", rotulo: "Torres de resfriamento" }, { cor: "#e2d5b8", rotulo: "Apoio" }],
    nota: "Alturas estimadas por tipologia e área; não são medidas." },
  { id: "sitio_elementos", titulo: "Lagoas, chaminés, subestações e vias internas", dimensao: "economico", tipo: "poligono", cor: "#38bdf8", alpha: 0.7, ativo: true,
    nome: (p) => s(p.nome),
    estilo: (p) => (s(p.tipo) === "chaminé" ? { cor: "#ef4444", altura: n(p.altura_m) || 120, raio: 4 } : s(p.tipo) === "lagoa" ? { cor: "#38bdf8", alpha: 0.75 }
      : s(p.tipo) === "via interna" ? { cor: "#e2e8f0", largura: 1.1, alpha: 0.55 } : s(p.tipo) === "ramal ferroviário" ? { cor: "#fde68a", largura: 2 } : { cor: "#c4b5fd", alpha: 0.5 }),
    campos: [["Elemento", "nome"], ["Tipo", "tipo"], ["Altura (m)", "altura_m"], ["Origem da altura", "altura_origem"], ["Fonte", "fonte"]] },
  { id: "empresas", titulo: "Indústrias de médio e grande porte (CNPJ)", dimensao: "economico", tipo: "ponto", cor: "#fb923c", tamanho: 9,
    nome: (p) => s(p.nome_fantasia) || s(p.razao_social),
    estilo: (p) => ({ tamanho: Math.min(20, 7 + Math.log10(Math.max(1, n(p.capital_social) || 1)) * 1.1) }),
    campos: [["Razão social", "razao_social"], ["Nome fantasia", "nome_fantasia"], ["CNPJ", "cnpj"], ["Atividade (CNAE)", "atividade"], ["Seção", "secao_nome"], ["Porte", "porte"], ["Capital social (R$)", "capital_social"],
      ["Início", "inicio"], ["Endereço", "endereco"], ["Município", "municipio"], ["Precisão", "precisao"]],
    nota: "Posição pelo endereço fiscal (aproximada)." },
  { id: "mineracao_anm", titulo: "Processos minerários (ANM)", dimensao: "economico", tipo: "poligono", cor: "#a8a29e", alpha: 0.45,
    nome: (p) => `${s(p.FASE)} — ${s(p.SUBS)}`, campos: [["Processo", "PROCESSO"], ["Fase", "FASE"], ["Titular", "NOME"], ["Substância", "SUBS"], ["Uso", "USO"], ["Área (ha)", "AREA_HA"], ["Ano", "ANO"], ["Último evento", "ULT_EVENTO"]] },
  // ——— Conformidade
  { id: "areas_contaminadas", titulo: "Áreas contaminadas (CETESB)", dimensao: "conformidade", tipo: "ponto", cor: "#f87171", tamanho: 11, ativo: true,
    nome: (p) => `${s(p.Razao_Social)} — ${s(p.Classificacao_Atual)}`,
    campos: [["Razão social", "Razao_Social"], ["Atividade", "Atividade"], ["Classificação", "Classificacao_Atual"], ["Contaminantes", "Grupo_Contaminante"], ["Meios impactados", "Meios_Impactados"], ["Município", "Municipio"], ["Atualização", "Data_Atualizacao"]] },
  { id: "emergencias_quimicas", titulo: "Emergências químicas (CETESB)", dimensao: "conformidade", tipo: "ponto", cor: "#fca5a5", tamanho: 8, temporal: true,
    nome: (p) => `Emergência — ${s(p.Atividade)} (${s(p.Data)})`, campos: [["Data", "Data"], ["Atividade", "Atividade"], ["Causa", "Causa"], ["Produtos", "Prod_quimicos"], ["Meio afetado", "Meio_afetado"], ["Município", "Municipio"]] },
  { id: "aterros_etes", titulo: "Aterros, lixões, transbordos e estações de esgoto", dimensao: "conformidade", tipo: "ponto", cor: "#d6a15c", tamanho: 10, ativo: true,
    nome: (p) => `${s(p.tipo)} — ${s(p.nome) || s(p.municipio)}`,
    estilo: (p) => (s(p.tipo) === "ETE" ? { cor: "#22d3ee", tamanho: 9 } : /lix[aã]o|vazadouro/i.test(s(p.tipo)) ? { cor: "#dc2626", tamanho: 13 } : /transbordo/i.test(s(p.tipo)) ? { cor: "#fbbf24" } : /inertes/i.test(s(p.tipo)) ? { cor: "#a8a29e", tamanho: 8 } : { cor: "#d6a15c", tamanho: 12 }),
    campos: [["Tipo", "tipo"], ["Nome", "nome"], ["Município", "municipio"], ["Em operação", "em_operacao"], ["Resíduos recebidos (t/ano)", "t_ano_recebida"], ["Ano", "ano"], ["Fonte", "fonte"]],
    legenda: [{ cor: "#d6a15c", rotulo: "Aterro sanitário ou controlado" }, { cor: "#dc2626", rotulo: "Lixão ou vazadouro" }, { cor: "#fbbf24", rotulo: "Unidade de transbordo" }, { cor: "#a8a29e", rotulo: "Aterro de inertes" }, { cor: "#22d3ee", rotulo: "Estação de tratamento de esgoto" }] },
  { id: "setores_censitarios", titulo: "Vulnerabilidade social por setor censitário (IPVS)", dimensao: "social", tipo: "poligono", cor: "#f472b6", alpha: 0.5,
    nome: (p) => `${s(p.municipio)}, setor ${s(p.cd_setor).slice(-4)}: ${s(p.ipvs_nome) || "não classificado"}`,
    estilo: (p) => ({ cor: COR_IPVS[Math.round(n(p.ipvs_grupo))] ?? "#64748b", alpha: !Number.isFinite(n(p.ipvs_grupo)) ? 0.1 : /rural/i.test(s(p.situacao)) ? 0.28 : 0.6 }),
    campos: [["Setor censitário", "cd_setor"], ["Município", "municipio"], ["Situação", "situacao"], ["Vulnerabilidade (IPVS 2022)", "ipvs_nome"], ["Vulnerabilidade (IPVS 2010)", "ipvs2010_nome"], ["População (2022)", "pop_2022"],
      ["Domicílios (2022)", "domicilios_2022"], ["Renda média do responsável (R$)", "renda_resp_media"], ["Ano da renda", "renda_ano"], ["Renda em salários mínimos", "renda_resp_sm"], ["Pretos e pardos (%)", "pct_pretos_pardos"],
      ["Sem rede de esgoto (%)", "pct_sem_rede_esgoto"], ["Sem rede de água (%)", "pct_sem_rede_agua"], ["Sem coleta de lixo (%)", "pct_sem_coleta_lixo"], ["Não alfabetizados com 15 anos ou mais (%)", "pct_nao_alfabetizados_15mais"]],
    legenda: [{ cor: "#1d4ed8", rotulo: "Baixíssima" }, { cor: "#38bdf8", rotulo: "Muito baixa" }, { cor: "#86efac", rotulo: "Baixa" }, { cor: "#fde047", rotulo: "Média" }, { cor: "#fb923c", rotulo: "Alta" }, { cor: "#dc2626", rotulo: "Muito alta" }, { cor: "#64748b", rotulo: "Não classificado" }],
    nota: "IPVS 2022 (SEADE), municípios a até 25 km. A renda por setor é do Censo 2010: a de 2022 ainda não foi publicada." },
  { id: "aterros", titulo: "Aterros — IQR (CETESB)", dimensao: "conformidade", tipo: "poligono", cor: "#fdba74", alpha: 0.25,
    nome: (p) => `Aterro de ${s(p.Nome)} — IQR ${s(p.IQR)}`, estilo: (p) => ({ cor: n(p.IQR) >= 7 ? "#22c55e" : "#dc2626" }) },
  // ——— Ações futuras previsíveis (licenciamento e projetos anunciados)
  { id: "previstos", titulo: "Licenças, processos em análise e projetos previstos", dimensao: "cumulativo", tipo: "coluna", cor: "#e879f9", ativo: true,
    nome: (p) => s(p.empreendimento),
    estilo: (p) => ({ cor: COR_PREVIS[s(p.classe_previsibilidade)]?.cor ?? "#e879f9", altura: s(p.classe_previsibilidade) === "existente_em_operacao" ? 180 : 420 }),
    campos: [["Empreendimento", "empreendimento"], ["Empresa", "empresa"], ["Setor", "setor"], ["Município", "municipio"], ["Previsibilidade", "classe_previsibilidade"], ["Associação ao caso", "associacao_ao_caso"],
      ["Tipo de registro", "tipo_registro"], ["Licença", "tipo_licenca"], ["Órgão", "orgao"], ["Nº do processo", "numero_processo"], ["Nº da licença", "numero_licenca"], ["Emissão", "data_emissao"], ["Validade", "validade"],
      ["Pedido de renovação até", "renovacao_prevista"], ["Situação", "status"], ["Mão de obra no pico da obra", "obra_mao_de_obra_pico"], ["Mão de obra média na obra", "obra_mao_de_obra_media"], ["Duração da obra (meses)", "obra_duracao_meses"],
      ["Empregos diretos na operação", "operacao_empregos_diretos"], ["Alojamento", "obra_alojamento"], ["Observação sobre mão de obra", "obra_observacao"], ["Descrição", "descricao"], ["Observações", "observacoes"], ["Evidência", "nivel_evidencia"], ["Fonte", "fonte_titulo"], ["URL", "fonte_url"], ["Precisão da localização", "precisao_mapa"]],
    legenda: Object.values(COR_PREVIS).map((c) => ({ cor: c.cor, rotulo: c.rotulo })),
    nota: "Prismas quadrados: baixos = já em operação; altos = aprovados, em análise ou previstos. Posição aproximada (sede municipal) quando a fonte não informa coordenada." },
];

export const ROTULOS: Record<string, string> = { dist_km: "Distância à unidade (km)", nome: "Nome", ano: "Ano", tipo: "Tipo", regime: "Regime", sigla: "Sigla", jurisdicao: "Jurisdição" };
