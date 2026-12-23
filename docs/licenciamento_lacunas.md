# Lacunas do levantamento e como preenchê-las

Pesquisa feita em 10/11/2026, apenas com consultas públicas anônimas. Nenhum CAPTCHA, login ou bloqueio foi contornado. Abaixo, o que não foi obtido, por quê, e o caminho para obter.

## 1. Sistemas bloqueados ou fora do ar

| Sistema | O que aconteceu | Caminho para o pesquisador |
|---|---|---|
| Consulta pública de processos da CETESB (`licenciamento.cetesb.sp.gov.br/cetesb/processo_consulta.asp`) | HTTP 404 na página de consulta e nas páginas de resultado. O site da CETESB migrou para `www.cetesb.sp.gov.br/cetesb` e o sistema legado saiu do ar. Há cópia de 13/07/2025 no Internet Archive, mas `web.archive.org` não respondeu a partir deste ambiente. | Usar o e-CETESB (https://e.cetesb.sp.gov.br/portal-servicos-frontend/), não testado aqui por ser aplicação dinâmica. Para um documento com número conhecido: https://autenticidade.cetesb.sp.gov.br/ (escolher o tipo e digitar o número; devolve o PDF da licença, sem CAPTCHA). |
| Páginas antigas `cetesb.sp.gov.br/eiarima` e `cetesb.sp.gov.br/wp-content/...` | Redirecionam para a página inicial nova ou devolvem HTTP 403. | O conteúdo antigo continua em `www2.cetesb.sp.gov.br` (trocar o domínio no endereço). Página de EIA/RIMA: https://www2.cetesb.sp.gov.br/licenciamentoambiental/eia-rima/ |
| IBAMA, consulta de empreendimentos (`servicos.ibama.gov.br/licenciamento/consulta_empreendimentos.php`) | HTTP 403 para acesso automatizado. Nenhuma licença federal foi identificada. | Abrir a consulta em navegador e buscar por "Malha Paulista", "Rumo", "GASBOL", "Hidrovia Tietê" e pelos municípios. Alternativa: pedido pela Lei de Acesso à Informação no Fala.BR (https://falabr.cgu.gov.br), dirigido ao IBAMA, pedindo a lista de processos de licenciamento federal com área de influência nos municípios de interesse, com número, tipologia, licenças vigentes e validade. |
| Planalto, texto da Lei 15.190/2025 | Acesso direto por linha de comando foi recusado (conexão reiniciada); o texto foi lido por ferramenta de leitura de páginas, que truncou os últimos 10% (parte da promulgação dos vetos derrubados). | Conferir os arts. 6º, 7º, 22, 29, 60 e 67 na versão compilada e no DOU de 08/08/2025 e das promulgações posteriores. |
| Resolução CETESB nº 017/2026/P | Texto integral não localizado; o resumo do escritório Mattos Filho devolveu HTTP 403. | Buscar no Diário Oficial do Estado (https://www.doe.sp.gov.br), edição de 02/04/2026, ou em Institucional > Legislação no site da CETESB. |
| Paper Advance, notícia sobre ampliação de 50% da capacidade de tissue da Bracell | HTTP 403; só o título foi lido. Por isso a ampliação **não** entrou como registro. | Abrir em navegador: https://www.paperadvance.com/news/international-news/bracell-s-ambitious-expansion-in-brazil-boosting-tissue-paper-production-capacity-by-50-in-sao-paulo-factory.html e confirmar em comunicado da empresa. |

## 2. Fontes que substituíram a consulta da CETESB (e seus limites)

1. **Planilhas mensais "Licenças Concedidas e Pendentes"** (https://www.cetesb.sp.gov.br/cetesb/transparencia/publicacoes/documentos_emitidos/licencas_concedidas_e_pendentes). Lidas de agosto/2022 a setembro/2026. Trazem número do documento, tipo, razão social, endereço, município e atividade, mas **não trazem objeto, porte nem validade**. As de janeiro/2019 a julho/2022 estão em PDF dentro dos arquivos anuais e não foram lidas; as de 2013 a 2018 também não.
2. **Sistema de autenticidade.** Usado para cerca de 50 licenças das empresas principais. Só serve para quem já tem o número.
3. **Editais da Diretoria de Avaliação de Impacto Ambiental** (licenças com EIA, RAP ou EAS): 289 editais de 2026 no portal novo e 972 de 2017 a 2025 no site antigo. A cobertura de 2022 é visivelmente incompleta (26 arquivos) e não há editais anteriores a 2017.

Consequência: uma licença emitida entre 2019 e meados de 2022 por agência regional, ou um edital de 2022, pode existir e não constar deste levantamento.

## 3. Informações específicas não obtidas

### Bracell

- **Objeto dos três pedidos em análise** (SD 93252863, de 12/09/2024; SD 93572309, de 06/03/2026; SD 93599227, de 17/04/2026). A planilha só informa tipo e data. Pedido LAI sugerido, pelo Fala.SP (https://fala.sp.gov.br), à CETESB: "Solicito cópia do Memorial de Caracterização do Empreendimento e do requerimento referentes às solicitações nº 93252863, 93572309 e 93599227, de Bracell SP Celulose Ltda, cadastro CETESB 416-50-9, Agência Ambiental de Bauru, com indicação do objeto, da capacidade produtiva pretendida e do número do processo."
- **Licença Ambiental Prévia nº 2155** (EIA/RIMA, processo 129/2011): data de emissão, validade e anexo de exigências. Pedir na mesma LAI, junto com os Pareceres Técnicos 347/12/IE, 010/2018/IEEM, 44/18/IPSR, 072/18/IPSE, 008/2018/IPA, 22/IPRS/18 e 7100852 (27/11/2023), citados nas licenças de operação. São eles que mostram como a CETESB avaliou a passagem de 1,0 para 1,5 a 3,0 milhões de t/ano sem novo EIA publicado. Na página de EIA/RIMA há um "Relatório Complementar" de 2011 que não foi lido.
- **Outorga de captação e lançamento no Rio Tietê**: número, vazão, validade e coordenadas. O Relatório de Situação 2025 cita 10.000 m³/h em Macatuba sem nomear o usuário. Caminho: consulta de outorgas da SP Águas (antigo DAEE), por CNPJ ou município, ou LAI pelo Fala.SP à SP Águas pedindo as portarias de outorga vigentes de Bracell SP Celulose Ltda nos municípios de Macatuba e Lençóis Paulista. Validar também a vazão licenciada no EIA (4.800 m³/h) contra a outorgada.
- **Renovação da LO nº 2631** (terminal rodoferroviário de celulose em Pederneiras, vencida em 03/09/2026): não localizada nos editais.
- **Plantas de peróxido de hidrogênio e de clorato de sódio**: há LI de 2022, mas a LO não foi identificada.
- **Ramal ferroviário Lençóis Paulista–Pederneiras** (19,5 km): só notícia de 2021. Verificar na ANTT (autorizações ferroviárias) se o contrato de adesão foi assinado e se há licenciamento.
- **Base florestal**: área por município, arrendamentos e contratos de fomento não aparecem em nenhum sistema de licenciamento. Fontes possíveis: resumo público do plano de manejo (certificação FSC/CERFLOR), relatório de sustentabilidade da empresa, MapBiomas (classe silvicultura) e Cadastro Ambiental Rural.

### Outros empreendimentos

- **UTGR Lençóis Paulista (Multi Bioenergia)**: resultado da análise do EIA e deliberação do CONSEMA não localizados. Consultar atas e deliberações do CONSEMA no site da SEMIL e o processo e-ambiente CETESB.029579/2023-23.
- **UTE Cidade do Livro**: LI e cronograma da usina não localizados; a ANEEL a registra em construção. Ver despachos da ANEEL pelo CEG UTE.FL.SP.040580-9.1.
- **Zilor**: nenhum projeto de biometano ou etanol de segunda geração foi encontrado em fonte verificável; só as licenças de cogeração.
- **Dexco (Agudos) e Ambev (Agudos)**: sem planos de expansão em fonte verificável além das licenças registradas. A capacidade da fábrica da Dexco não foi extraída da LO.
- **São Manoel Biogás**: a identidade entre a empresa que pediu a licença e o projeto da Usina São Manoel enquadrado no REIDI é inferência; confirmar na portaria do MME publicada no DOU de 03/11/2026.
- **EIA/RIMA de 2008 a 2021**: a página da CETESB lista dezenas de processos só por número, em arquivos compactados sem título. É provável que as ampliações das usinas Barra Grande, São José e da Barra estejam ali. Não foram abertos.

## 4. Temas do pedido sem cobertura em fonte primária

| Tema | Situação | Caminho |
|---|---|---|
| Mineração (ANM) | Não consultado. As planilhas da CETESB mostram extração de areia no leito do Tietê e de basalto em Pederneiras, Borebi, São Manuel e Barra Bonita, com várias renovações em análise. | SIGMINE (https://geo.anm.gov.br) e Cadastro Mineiro, filtrando por município; exportar processos nas fases de requerimento de lavra e concessão. |
| Transmissão (ANEEL/EPE) | Só a SE Estância foi identificada, via CETESB. O SIGET e os relatórios PET/PELP da EPE não foram lidos. | Buscar "Barra Bonita", "Bauru", "Estância" e "Bracell" nos relatórios PET/PELP e no PDE 2035. |
| Geração solar | O SIGA não registra usina fotovoltaica centralizada relevante no núcleo, além das duas da Bracell (6 MW). Geração distribuída não foi consultada. | Painel de geração distribuída da ANEEL, por município. |
| Concessões rodoviárias (ARTESP) | Cronogramas contratuais de duplicação e prazos de concessão da Eixo SP e da ViaPaulista não foram obtidos; o prazo da Rodovias do Tietê (2039) vem da imprensa. | Portal de dados abertos da ARTESP (contratos e termos aditivos) ou LAI pelo Fala.SP. |
| Hidrovia Tietê–Paraná | Nenhum plano de ampliação ou concessão em fonte primária. A imprensa cita derrocamento em Nova Avanhandava (fora do território) e estudos federais sobre corredores hidroviários. | Departamento Hidroviário (SEMIL) e Secretaria de Parcerias em Investimentos do Estado. |
| Ferrovia | A prorrogação da Malha Paulista até 2058 está confirmada (TCU); o caderno de obrigações por trecho não foi lido. | Termo aditivo e anexos no site da ANTT. |
| Planos diretores municipais | Nenhum foi localizado (Lençóis Paulista, Macatuba, Agudos, Pederneiras, Borebi). | Sites das câmaras municipais e leismunicipais.com.br; pedir a lei vigente, o mapa de zoneamento e o perímetro de expansão urbana e industrial. |
| Distritos industriais municipais | Só o de Borebi apareceu (pedido de LO de loteamento). | Prefeituras e planilhas da CETESB (tipos "licença prévia de loteamento" e "licença de instalação de loteamento"). |
| Plano Estadual de Recursos Hídricos | A página existe (https://sigrh.sp.gov.br/planoestadualderecursoshidricos), mas a edição vigente e seu horizonte não foram verificados. | Conferir na própria página. |
| Novo Plano de Bacia da UGRHI 13 | Termo de Referência aprovado em 12/2024; horizonte e cenários de demanda ainda não publicados. | Acompanhar https://sigrh.sp.gov.br/cbhtj e o site https://tietejacare.com.br |
| Planos das UGRHIs 16, 17 e 10 | Não levantados. A UGRHI 17 cobre 33% de Lençóis Paulista e a maior parte da base florestal ao sul. | Páginas dos respectivos comitês no SIGRH. |
| Terra Indígena Araribá (Avaí) | Não levantado. | FUNAI e componente indígena de eventuais licenciamentos; a Lei 15.190/2025 veda LAC em terras indígenas. |
| Entorno ampliado | Cobertura parcial e ilustrativa (loteamentos com EIA, Eucatex, uma PCH). Bauru, Jaú e Botucatu têm centenas de licenças nas planilhas que não foram triadas. | Repetir o filtro por município nas planilhas da CETESB. |

## 5. Cuidados de interpretação

- Números do tipo 93xxxxxx são números de solicitação (SD), não de processo nem de licença.
- Vários endereços de fonte apontam para o PDF do edital do dia, que reúne processos de empresas diferentes; o nome do arquivo pode citar outro empreendimento. O texto citado está dentro do arquivo.
- Datas de validade marcadas como "derivadas" foram calculadas a partir de "validade de N anos a contar da emissão".
- O RIMA da UTGR traz, no rodapé, dados parciais de identificação de uma pessoa física; não foram reproduzidos. Um loteamento em Bauru (LP nº 3055) tem pessoa física como requerente e foi deixado fora do JSON por esse motivo.
- Coordenadas exatas só foram preenchidas quando a própria fonte as fornece (ANEEL/SIGA e o RIMA da UTGR). As coordenadas do SIGA têm qualidade irregular: duas usinas do mesmo sítio da Zilor aparecem a 4,6 km uma da outra.

## 6. Mão de obra na fase de obras (acréscimo de 10/11/2026)

Dos 68 registros, só 9 receberam alguma informação de obra e só 5 têm número (pico, média, duração ou empregos na operação). Os demais ficaram com os campos `obra_*` nulos.

### Sistemas e páginas que não responderam

| Fonte | O que aconteceu | Caminho |
|---|---|---|
| Gazeta SP (matéria de 2019 sobre o investimento de R$ 7,5 bilhões e 7.500 trabalhadores no pico) | Página protegida por verificação anti-robô ("Just a moment..."); não foi contornada. | Abrir em navegador: https://www.gazetasp.com.br/cotidiano/54461-fabricante-de-celulose-investe-r-7-bilhoes-em-fabrica-no/ |
| Página "Covid-19" da Bracell | Lida por ferramenta de leitura; não traz data de publicação. Os números de alojamento são de "abril de 2021". | Salvar cópia datada (PDF ou Internet Archive) antes de citar. |
| Livro institucional "Projeto Star" (Issuu) e Relatórios de Sustentabilidade 2021 e 2022 da Bracell | Não lidos. São as fontes mais prováveis para percentual de mão de obra local, número de alojamentos por município e pico oficial. | https://issuu.com/bracell/docs/livro_bracell_project_star_final ; relatórios em https://www.bracell.com e https://www.rgei.com |
| JCNET, Sampi, g1 Bauru, 94FM | A busca não retornou nenhuma matéria sobre aluguel, hotéis ou serviços públicos ligada à obra. | Pesquisar nos arquivos dos próprios veículos por "Bracell" + "aluguel", "alojamento", "hotel", entre 2019 e 2022. |
| Jornal O ECO | A busca interna do site funciona, mas é lenta e devolve muito ruído; só parte dos resultados foi lida. | Repetir em https://jornaloeco.com.br/?s= com termos como "república", "pensão", "imobiliária", "Santa Casa", "UPA". |

### O que falta, por tema

- **Pico oficial do Projeto Star.** O valor de 14.766 vem de imprensa setorial sem indicação de origem. Pedir à empresa, ou buscar no relatório de sustentabilidade de 2021, o histograma de mão de obra realizado.
- **Origem da mão de obra.** Nenhuma fonte dá o percentual local × de fora. Caminhos: microdados do Novo Caged e da RAIS por município e CNAE de construção (comparar Lençóis Paulista, Macatuba, Bauru e Pederneiras); pedido à CETESB, via Fala.SP, dos relatórios de acompanhamento do programa de mão de obra exigidos nas licenças do Projeto Star.
- **Alojamentos por município.** A empresa cita "dez cidades vizinhas" sem nomeá-las. Caminho: vigilâncias sanitárias municipais (Lençóis Paulista, Macatuba, Pederneiras, Agudos, Areiópolis, Bauru), que vistoriaram alojamentos durante a pandemia; pedido via lei de acesso de cada município.
- **Aluguel e mercado imobiliário.** Nenhum dado. Caminhos: pesquisas mensais do Creci-SP para a região de Bauru (https://www.crecisp.gov.br, seção de pesquisas de mercado); arrecadação de ITBI e alvarás de construção das prefeituras; entrevistas com imobiliárias locais.
- **Hotéis.** Só há a declaração de ocupação do Novotel (2021). Caminho: cadastro de meios de hospedagem (Cadastur) e arrecadação de ISS do setor por ano.
- **Saúde, educação e assistência social.** Nenhuma série localizada. Caminhos: DATASUS (produção ambulatorial e internações por município de atendimento, 2018–2023); Censo Escolar/INEP (matrículas em creche e pré-escola); registros do CRAS e da secretaria de assistência social sobre atendimento a migrantes em setembro/2021.
- **Segurança pública.** Só 2019 foi localizado. Caminho: estatísticas trimestrais da Secretaria de Segurança Pública de SP por município (https://www.ssp.sp.gov.br/estatistica), 2018–2023.
- **Trânsito.** Sem contagens. Caminho: volume diário médio das praças de pedágio e sinistros por trecho no Infosiga SP e nos dados abertos da ARTESP para a SP-300 e a SP-225.
- **Pareceres da CETESB sobre o meio socioeconômico.** Os pareceres técnicos de 2018 citados nas licenças não foram obtidos; é neles que estaria a previsão de mão de obra atualizada para o Projeto Star e as condicionantes sociais.
- **Demais obras.** Sem qualquer dado de contingente: SE Estância e linhas de 138 kV, extensões de gás, usinas sucroenergéticas (UTE Barra Grande 2 e São José 2, Projeto Arábia), plantas de clorato e peróxido, terminal de Pederneiras, duplicação da SP-255, SP-261, loteamentos, biometano em São Manuel e os pedidos em análise. Estudos simplificados (EAS, RAP) costumam trazer um quadro de mão de obra; pedir cópia à CETESB pelo número do processo.

### Cuidados de interpretação

- Previsões (EIA de 2011, RAP da termelétrica, RIMA da UTGR, anúncios) e valores realizados estão identificados em `obra_observacao`; não devem ser somados entre si.
- "Empregos diretos e indiretos" e "postos gerados" não são contingente de canteiro. Por isso tissue, Lwart e UTGR ficaram com o campo de pico nulo e o número na observação.
- A média de 3.500 do Projeto Star é previsão de 2020, lançada por ser o único valor com fonte.
- O campo de data de acesso das fontes de obra é o mesmo `data_acesso` do registro (10/11/2026).
