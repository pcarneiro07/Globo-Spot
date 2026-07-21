# Documentacao do Sistema GloboSpot

## Visao geral

O GloboSpot e um painel web para analise de audiencia por praca da EPTV. Ele cruza dados de TVs Unicas/Spot minuto a minuto, TVs Totais, grades de programacao e bases Instar/Ibope por caderno.

O sistema e composto por:

- Backend: API FastAPI em Python.
- Frontend: React + Vite + TypeScript + Tailwind + ECharts.
- Dados: opera com CSV/Excel locais ou Azure Synapse via JDBC.
- Objetivo: visualizar performance por praca, comparacao temporal, programas, diario de audiencia, status das bases, importacao e comparacao Spot x Ibope.

## Estrutura principal

- `backend/main.py`: cria a aplicacao FastAPI, configura CORS e registra rotas.
- `backend/app/core`: configuracoes, constantes e schemas Pydantic.
- `backend/app/repositories`: abstracao de fonte de dados CSV ou Synapse.
- `backend/app/services`: regras de negocio e calculos.
- `backend/app/routers`: endpoints HTTP.
- `backend/data`: mestres CSV, grades XLSX e bases Instar.
- `frontend/src`: aplicacao React, paginas, componentes, servicos API e tipos.

## Stack

Backend:

- FastAPI, Uvicorn
- Pandas, NumPy, OpenPyXL
- Pydantic v2
- Azure Identity, JayDeBeApi, JPype1
- Microsoft JDBC Driver em `backend/drivers`
- Java portatil em `backend/runtime/jdk21`

Frontend:

- React 18
- Vite 6
- TypeScript
- Tailwind CSS
- Axios
- ECharts
- html-to-image
- pptxgenjs
- lucide-react

## Execucao

Backend:

```bash
cd backend
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Frontend:

```bash
cd frontend
npm run dev
```

URLs:

- Frontend: `http://127.0.0.1:5173`
- Backend: `http://127.0.0.1:8000`
- Swagger: `http://127.0.0.1:8000/docs`

## Configuracao

O backend le variaveis de `backend/.env`.

Principais variaveis:

- `GLOBOSPOT_DATA_BACKEND=csv|synapse`
- `GLOBOSPOT_DATA_DIR`
- `SYNAPSE_TENANT_ID`
- `SYNAPSE_CLIENT_ID`
- `SYNAPSE_CLIENT_SECRET`
- `SYNAPSE_SERVER`
- `SYNAPSE_DATABASE`
- `SYNAPSE_STD_SCHEMA`
- `SYNAPSE_RAW_SCHEMA`
- `SYNAPSE_JDBC_JAR`
- `SYNAPSE_JAVA_HOME`

Importante: o arquivo `.env` contem credenciais e nao deve ser enviado a terceiros nem a outra IA sem sanitizacao.

## Pracas fixas

O sistema trabalha com quatro pracas:

- `Eptv Campinas`
- `Eptv Central`
- `Eptv Ribeirao`
- `Eptv Sul De Minas`

Displays usados no painel:

- Campinas
- Central
- Ribeirao Preto
- Sul de Minas

## Fontes de dados

Modo CSV:

- TVs Unicas: `backend/data/Spot Eptv {Praca} Diretoria.csv`
- TVs Totais: `backend/data/TVs Totais {Praca}.csv`
- Grades: `backend/data/grades/*.xlsx`
- Instar/Ibope: `backend/data/instar/**`

Modo Synapse:

- `std.tvs_unicas`
- `std.tvs_unicas_historico`
- `std.tvs_totais`
- `std.tvs_totais_historico`
- `std.grades`

O repositorio ativo e escolhido em `backend/app/repositories/factory.py`, conforme `GLOBOSPOT_DATA_BACKEND`.

## Backend: endpoints

- `GET /api/health`: status da API.
- `GET /api/status/data-availability`: disponibilidade das bases.
- `GET /api/status/masters`: status dos CSVs mestres locais.
- `GET /api/pracas`: lista pracas fixas.
- `POST /api/unicas/comparacao`: comparacao de TVs Unicas.
- `POST /api/totais/mensal`: serie mensal de TVs Totais.
- `POST /api/totais/semanal`: serie semanal de TVs Totais.
- `POST /api/programas/disponiveis`: programas disponiveis na grade.
- `POST /api/programas/analise`: analise de programas.
- `POST /api/diario`: diario de audiencia.
- `GET /api/praca-caderno/disponibilidade`: disponibilidade dos cadernos Instar.
- `POST /api/praca-caderno/comparacao`: comparacao Spot x Instar.
- `POST /api/importacao/preview`: preview de upload CSV.
- `POST /api/importacao/check-duplicates`: checagem de duplicados.
- `POST /api/importacao/commit`: grava upload nos mestres. Existe no backend, mas o frontend atual nao chama commit.

## Filtros globais

Usados em TVs Unicas, Programas e Diario:

- `ref_start`, `ref_end`: periodo de referencia.
- `comp_start`, `comp_end`: periodo comparativo.
- `dow_idx`: dias da semana, 0=segunda ate 6=domingo.
- `min_start`, `min_end`: janela horaria em minutos desde 00:00.

Validacoes:

- fim nao pode ser menor que inicio.
- minutos devem estar no intervalo permitido.
- dias da semana aceitam apenas 0 a 6.

## TVs Unicas

Metrica principal:

- `qt_unique_devices_spot_por_emissora`

Fluxo:

1. API recebe praca e filtros.
2. Repositorio ativo busca dados filtrados.
3. Calcula media do periodo de referencia.
4. Calcula media do periodo comparativo.
5. Agrega curva media por minuto do dia.
6. Retorna KPI e curva.

KPI:

- `ref_value`
- `comp_value`
- `delta_abs = ref - comp`
- `delta_pct = delta_abs / comp * 100`

A curva sempre devolve todos os minutos entre `min_start` e `min_end`, mesmo quando nao ha dado em algum minuto. Minutos sem dado retornam `null`.

## TVs Totais

Dados esperados:

- `Data`
- `Praca`
- `Valor`

Mensal:

- Agrupa por ano e mes.
- Compara ano atual contra ano anterior.
- Retorna 12 pontos, um por mes.

Semanal:

- Usa regra legada customizada:
  - Semana 1 vai de 01/01 ate o primeiro domingo.
  - Depois, semanas de segunda a domingo.
- Retorna semanas 1 a 52.
- Pode comparar:
  - mesma semana do ano anterior;
  - semana anterior do mesmo ano.
- Marca semana selecionada e semana do evento 16QAM.

Eventos 16QAM:

- Campinas: 2025-05-20
- Central: 2025-11-17
- Ribeirao: 2025-12-02
- Sul de Minas: 2025-10-13

## Grades e Programas

Grades sao XLSX locais ou `std.grades` no Synapse.

Coluna obrigatoria:

- `PROGRAMA`

Mapeamento de colunas:

- `CPS` -> Campinas
- `RIB` -> Ribeirao
- `SCA` -> Central
- `VAR` -> Sul de Minas

Cada programa tem:

- data
- praca
- nome
- minuto inicial
- minuto final
- arquivo de origem

A analise de programas:

1. Busca TVs Unicas dos periodos ref/comp.
2. Busca grade dos anos envolvidos.
3. Filtra grade por praca, data, dia da semana e sobreposicao horaria.
4. Lista programas disponiveis pelo periodo de referencia.
5. Para programas selecionados, calcula janela media de exibicao.
6. Calcula media de audiencia por ocorrencia.
7. Retorna curva, KPI da praca, janelas destacadas e cards por programa.

A janela do programa nao e recortada pelo filtro horario; ela representa a media real da grade.

## Diario

Endpoint:

- `POST /api/diario`

Usa janela fixa:

- 04:00 ate 23:59

Programas automaticos:

- Bom Dia Cidade
- EPTV1
- Globo Esporte
- EPTV2

Excecao:

- Sul de Minas nao inclui Globo Esporte nos graficos automaticos.

Regras:

- A lista de programas vem apenas da referencia.
- O comparativo tenta encontrar a mesma chave normalizada.
- Programas de madrugada antes de 04:00 sao removidos.
- Ocorrencias duplicadas ou adjacentes no mesmo dia sao consolidadas.
- Cada grafico automatico mostra 15 minutos antes e 15 minutos depois da janela media do programa.
- Tambem calcula faixas:
  - Matutino: 06:00-12:00
  - Vespertino: 12:00-18:00
  - Noturno: 18:00-23:59
  - Dia operacional: 04:00-23:59

Frontend do Diario tambem exporta PowerPoint:

- captura tabela e graficos com `html-to-image`;
- monta slides com `pptxgenjs`.

## Comparacao Praca x Caderno

Compara Spot minuto a minuto contra Instar/Ibope em blocos de 15 minutos.

Cadernos configurados:

- Varginha -> `Eptv Sul De Minas`
- Ribeirao -> `Eptv Ribeirao`
- Sao Carlos -> `Eptv Central`

Arquivos Instar ficam em:

- `backend/data/instar/varginha`
- `backend/data/instar/ribeirao`
- `backend/data/instar/saocarlos`

Dia de caderno:

- comeca as 06:00
- vai ate 29:45
- horarios 24:00 a 29:45 pertencem ao mesmo dia de caderno, embora sejam dia civil seguinte.

Campos Instar esperados:

- Data
- Hora Inicio
- Rat% / Rat / Audiencia / Rating

Processo:

1. Le arquivos XLSX do caderno.
2. Normaliza data, horario de caderno e Rat%.
3. Filtra referencia e comparativo.
4. Busca Spot:
   - Sao Carlos usa CSV local `Spot_SaoCarlos_*.csv`;
   - demais pracas usam o repositorio ativo.
5. Converte Spot civil para chave de caderno.
6. Agrega Spot em blocos de 15 minutos.
7. Agrega Instar em blocos de 15 minutos.
8. Calcula base combinada de normalizacao.
9. Retorna curva minuto a minuto expandida em degraus e tabela por bloco.

Normalizacao:

- metodo: `indice_base_100_media_combinada`
- base Spot = media combinada dos blocos Spot ref + comp.
- base Instar = media combinada dos blocos Instar ref + comp.
- indice = valor / base * 100.

Correlacao:

- Pearson
- Spearman calculado manualmente pelos ranks, sem SciPy.
- Calculada apenas nos blocos alinhados entre Spot e Instar.

Correcao manual:

- Para Ribeirao em 2026-05-19, corrige em memoria a faixa 19:15-20:00.
- Usa ancoras 19:00 e 20:15.
- Nao altera banco nem arquivos.

## Importacao

A importacao padroniza CSVs e checa duplicados.

Tipos:

- `spot`
- `totais`

Fluxo backend:

1. `/preview`: recebe CSVs, padroniza e salva upload temporario em `data/.runtime_uploads`.
2. Retorna `upload_token` dentro de `message`.
3. `/check-duplicates`: compara upload temporario com mestres locais.
4. `/commit`: grava nos mestres, se permitido.

Regras de commit:

- Se houver duplicados e `allow_replace=false`, nao grava.
- Se `allow_replace=true`, linhas novas substituem antigas.
- Antes de gravar, cria backup quando habilitado.
- Escrita e atomica: grava temporario e substitui o destino no final.
- Gera log JSON em `data/import_logs`.

Frontend atual:

- Faz preview.
- Checa duplicados.
- Mostra token.
- Nao executa commit.

## Status das bases

`/api/status/data-availability` compara disponibilidade por tipo de dado.

Tipos:

- TVs Unicas
- TVs Totais
- Grade

Para cada praca mostra:

- origem
- linhas
- dias distintos
- primeira data
- ultima data
- cobertura horaria no ultimo dia, quando aplicavel
- status

Status:

- `atualizado`: ultima data igual a referencia interna do tipo.
- `defasado`: ultima data menor que a maior data daquele tipo.
- `sem_dados`
- `erro`

Em Synapse, consulta tabelas diretamente. Em CSV, usa mestres locais e grades.

## Frontend

Rotas:

- `/overview`: visao geral/status das bases.
- `/pracas`: TVs Unicas + TVs Totais mensal/semanal.
- `/programas`: analise de programas e cards.
- `/diario`: diario, graficos automaticos e exportacao PowerPoint.
- `/comparacao-praca-caderno`: Spot x Instar.
- `/importacao`: preview e duplicados de CSV.

API base:

- `VITE_API_BASE_URL`, ou `http://127.0.0.1:8000` por padrao.

Filtros padrao:

- praca: `Eptv Campinas`
- referencia: 2026-04-06 a 2026-04-12
- comparativo: 2026-03-30 a 2026-04-05
- dias: todos
- horario: 06:00 a 23:59

## Cuidados importantes

- Nao enviar `.env` com segredos para terceiros.
- `frontend/dist`, `frontend/node_modules`, `backend/__pycache__`, `backend/runtime` e outputs de diagnostico sao artefatos ou dependencias, nao codigo principal.
- O backend cria pastas auxiliares na inicializacao, mas nao altera CSVs mestres ao subir.
- O commit de importacao existe no backend e pode alterar mestres; a UI atual nao chama essa operacao.
- A documentacao foi feita por leitura estatica do codigo e da estrutura do projeto.
