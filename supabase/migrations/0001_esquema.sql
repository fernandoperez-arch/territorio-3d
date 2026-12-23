-- Esquema PostGIS da plataforma (Supabase). A versão atual lê arquivos estáticos em /public/data;
-- este esquema é o destino quando o cadastro passar a ser multiusuário e multiunidade.
create extension if not exists postgis;

create table companies (
  id uuid primary key default gen_random_uuid(),
  corporate_name text not null,
  sector text,
  cnpj text unique,
  headquarters text
);

create table facilities (
  id text primary key,                         -- slug, ex.: bracell-lencois-paulista
  company_id uuid references companies(id),
  facility_name text not null,
  facility_type text,
  cnae text,
  municipality_code char(7),
  operational_status text default 'em_operacao',
  geom geometry(Point, 4674) not null,         -- SIRGAS 2000
  site geometry(MultiPolygon, 4674),
  location_source text
);

create table analysis_areas (
  id bigserial primary key,
  facility_id text references facilities(id) on delete cascade,
  analysis_type text not null,                 -- raio | bacia | sub_bacia | municipio
  radius_km numeric,
  geom geometry(MultiPolygon, 4674) not null
);

-- proveniência obrigatória de todo conjunto de dados
create table datasets (
  id text primary key,
  title text not null,
  dimension text,                              -- agua | biodiversidade | social | clima | infraestrutura | economico | conformidade | cumulativo
  source text not null,
  source_url text,
  accessed_on date not null,
  reference_year int,
  scale text,
  spatial_resolution text,
  method text,
  limitations text,
  coverage text
);

create table features (
  id bigserial primary key,
  dataset_id text references datasets(id) on delete cascade,
  facility_id text references facilities(id) on delete cascade,
  properties jsonb not null default '{}',
  reference_year int,
  dist_km numeric,
  geom geometry(Geometry, 4674) not null
);
create index on features using gist (geom);
create index on features (dataset_id, facility_id);

create table territorial_indicators (
  id bigserial primary key,
  facility_id text references facilities(id) on delete cascade,
  municipality_code char(7),
  indicator_code text not null,
  vec text,                                    -- componente ambiental ou social selecionado
  reference_year int not null,
  scenario text,                               -- nulo = observado
  value numeric,
  unit text,
  dataset_id text references datasets(id)
);
create index on territorial_indicators (facility_id, indicator_code, reference_year);

-- outras ações passadas, presentes e razoavelmente previsíveis (Sánchez, 2023, seção 4.3)
create table other_actions (
  id text primary key,
  facility_id text references facilities(id) on delete cascade,
  project_name text not null,
  company text,
  sector text,
  record_type text,                            -- licenca_emitida | processo_em_andamento | projeto_anunciado | instrumento_planejamento
  license_type text,
  agency text,
  process_number text,
  license_number text,
  issued_on date,
  valid_until date,
  horizon_start int,
  horizon_end int,
  predictability_class text not null,          -- existente_em_operacao | aprovado | em_analise | anunciado | em_plano_aprovado | conceitual | conjectura
  case_association text,                       -- direta | nao_direta
  pressured_vecs text[],
  evidence_level text not null,                -- fonte_primaria | documento_empresa | imprensa
  source_title text,
  source_url text not null,
  accessed_on date,
  location_precision text,
  geom geometry(Point, 4674)
);

-- limiares de aceitabilidade de mudança (LAM): explícitos, datados e com autoria
create table thresholds (
  id bigserial primary key,
  vec text not null,
  unit_of_analysis text not null,              -- ex.: sub-UGRHI 13.7
  indicator_code text not null,
  attention numeric, critical numeric, maximum numeric,
  basis text not null,                         -- norma, plano de bacia, deliberação de comitê, oficina participativa
  decided_by text,
  decided_on date
);
