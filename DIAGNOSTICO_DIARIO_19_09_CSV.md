# Diagnóstico — Diário de 19/09/2026 em modo CSV

## Conclusão

O erro não é causado pela grade, pelo filtro de sábado, por parsing de data ou pelo comparativo. Os quatro mestres locais de TVs Únicas não possuem linhas para **19/09/2026** (nem para 20/09/2026). Por isso o `CsvRepository` devolve um `df_ref` vazio e o Diário encerra o processamento antes de carregar a grade.

## Backend e fonte efetivamente usados

- `backend/.env`, linha 5: `GLOBOSPOT_DATA_BACKEND=csv`.
- `backend/app/repositories/factory.py`: com `settings.use_synapse == False`, `get_repository()` instancia `CsvRepository`.
- O Diário chama `repo.get_tvs_unicas_period(...)` em `backend/app/services/diario_service.py`, função `_load_spot_periods_for_diario`.

Os mestres de TVs Únicas são definidos por `spot_master_filename()` em `backend/app/core/constants.py`: `Spot Eptv {praça sem prefixo} Diretoria.csv`. Como `GLOBOSPOT_DATA_DIR` não está definido, `Settings.resolved_data_dir` usa `backend/data`.

| Praça | Arquivo efetivamente lido |
|---|---|
| Eptv Campinas | `backend/data/Spot Eptv Campinas Diretoria.csv` |
| Eptv Central | `backend/data/Spot Eptv Central Diretoria.csv` |
| Eptv Ribeirao | `backend/data/Spot Eptv Ribeirao Diretoria.csv` |
| Eptv Sul De Minas | `backend/data/Spot Eptv Sul De Minas Diretoria.csv` |

## Evidência nos CSVs de TVs Únicas

As quatro leituras diretas encontraram a coluna `dt` e a métrica `qt_unique_devices_spot_por_emissora`.

| Praça | Data | Linhas | Menor hora | Maior hora | Métrica não nula | Mínimo | Máximo |
|---|---:|---:|---|---|---:|---:|---:|
| Campinas | 12/09/2026 | 1.440 | 00:00 | 23:59 | 1.440 | 3.823 | 41.706 |
| Campinas | 19/09/2026 | 0 | — | — | 0 | — | — |
| Central | 12/09/2026 | 1.440 | 00:00 | 23:59 | 1.440 | 2.253 | 21.371 |
| Central | 19/09/2026 | 0 | — | — | 0 | — | — |
| Ribeirao | 12/09/2026 | 1.440 | 00:00 | 23:59 | 1.440 | 3.268 | 29.734 |
| Ribeirao | 19/09/2026 | 0 | — | — | 0 | — | — |
| Sul de Minas | 12/09/2026 | 1.440 | 00:00 | 23:59 | 1.440 | 1.140 | 10.438 |
| Sul de Minas | 19/09/2026 | 0 | — | — | 0 | — | — |

Os CSVs têm a mesma lacuna no intervalo recente: **19/09/2026 e 20/09/2026** estão ausentes em todas as quatro praças. Portanto, a última data do arquivo não é uma indicação suficiente de cobertura contínua: há dados posteriores a 19/09, mas não para esse sábado específico.

| Praça | Primeira data/hora | Última data/hora | Dias distintos |
|---|---|---|---:|
| Campinas | 01/01/2024 06:00 | 25/09/2026 05:59 | 994 |
| Central | 01/01/2024 06:00 | 25/09/2026 05:59 | 994 |
| Ribeirao | 01/01/2024 06:00 | 25/09/2026 05:59 | 994 |
| Sul de Minas | 01/01/2024 06:00 | 25/09/2026 05:59 | 994 |

## Parsing de data/hora

`read_master_spot()` em `backend/app/services/masters_service.py` normaliza os nomes das colunas, exige a coluna `dt` e executa `pd.to_datetime(df["dt"], errors="coerce").dt.floor("min")`. Não há `dayfirst=True` nessa leitura dos mestres Spot.

| Verificação | Resultado |
|---|---|
| Nome real da coluna temporal | `dt` |
| Dtype bruto da coluna `dt` | `object` |
| Dtype após parsing | `datetime64[ns]` |
| Formato observado em 12/09 | `2026-09-12 00:00:00` até `2026-09-12 23:59:00` |
| Exemplos de 19/09 | não existem linhas brutas nem linhas parseadas |
| Datas inválidas após parsing | 0 em todos os quatro CSVs |
| `dayfirst` no caminho efetivo de TVs Únicas | não usado; as datas estão em ISO `yyyy-mm-dd HH:MM:SS` |

O helper genérico `parse_datetime_series_robust()` reconhece ISO explicitamente e usa `dayfirst=True` apenas para padrões brasileiros `dd/mm/yyyy`; ele não é o caminho usado por `read_master_spot()` neste endpoint. Não há evidência de inversão dia/mês: 12/09 está presente e 19/09 está ausente no conteúdo bruto.

## Sábado e sequência de filtros do Diário

- `date(2026, 9, 12).weekday() == 5`.
- `date(2026, 9, 19).weekday() == 5`.
- O frontend declara sábado como `{ label: "Sáb", value: 5 }` em `frontend/src/components/GlobalFilters.tsx`; portanto a seleção envia `dow_idx = [5]`.
- O Diário fixa a janela de TVs em 04:00–23:59 (`DIARIO_START_MIN = 240`, `DIARIO_END_MIN = 1439`).

Após a leitura do mestre, a ordem relevante é: filtro de data inclusivo, `dow_idx`, hora mínima, hora máxima. A métrica já foi convertida e linhas sem métrica foram removidas em `read_master_spot()` antes dessa sequência.

| Praça | Data | Após filtro de data | Após `dow_idx=[5]` | Após 04:00–23:59 | Após métrica válida |
|---|---|---:|---:|---:|---:|
| Campinas | 12/09 | 1.440 | 1.440 | 1.200 | 1.200 |
| Campinas | 19/09 | 0 | 0 | 0 | 0 |
| Central | 12/09 | 1.440 | 1.440 | 1.200 | 1.200 |
| Central | 19/09 | 0 | 0 | 0 | 0 |
| Ribeirao | 12/09 | 1.440 | 1.440 | 1.200 | 1.200 |
| Ribeirao | 19/09 | 0 | 0 | 0 | 0 |
| Sul de Minas | 12/09 | 1.440 | 1.440 | 1.200 | 1.200 |
| Sul de Minas | 19/09 | 0 | 0 | 0 | 0 |

Assim, sábado não elimina 19/09: não há nenhuma linha para chegar a esse filtro.

O comparativo informado (`22/08/2026` a `12/09/2026`, `dow_idx=[5]`, 04:00–23:59) foi consultado pelo próprio `CsvRepository` e retorna **4.680 linhas para cada uma das quatro praças**. Ele não é o bloqueio.

## Origem exata da mensagem

- Arquivo: `backend/app/services/diario_service.py`.
- Função: `_load_spot_periods_for_diario()` (linha 305).
- Condição: `if df_ref is None or df_ref.empty:` (linha 335).
- Mensagem: linhas 339–340, `"Sem dados no período de referência para os filtros selecionados."`

`df_ref` é o retorno de `CsvRepository.get_tvs_unicas_period(...)` para a praça, a data de referência, `dow_idx=[5]` e 04:00–23:59. Em 19/09 ele está vazio exclusivamente porque a data não está nos mestres Spot.

## Grade local de 19/09/2026

A grade existe no arquivo `backend/data/grades/Horários Exibição EPTV - 19-09-2026 - Sábado.xlsx`, aba `Horários 01-12`. Ela é lida por `load_all_grades_raw()` em `backend/app/services/grades_service.py`; o nome do arquivo contém dia, mês e ano, portanto a ocorrência resolve para 19/09/2026.

| Programa | Campinas | Central | Ribeirao | Sul de Minas |
|---|---|---|---|---|
| Corujão I | 04:12–05:52 | 04:12–05:52 | 04:12–05:52 | 04:12–05:52 |
| Globo Rural Reprise | 05:53–06:44 | 05:53–06:44 | 05:53–06:44 | 05:53–06:44 |
| Bom Dia Sábado | 06:45–07:44 | 06:45–07:44 | 06:45–07:44 | 06:45–07:44 |
| Pequenas Empresas | 07:45–08:33 | 07:45–08:33 | 07:45–08:33 | 07:45–08:33 |
| EP Agro | 08:34–09:03 | 08:35–09:04 | 08:34–09:04 | 08:34–09:03 |
| É de Casa | 09:04–11:47 | 09:04–11:47 | 09:04–11:47 | 09:04–11:47 |
| Espia Só | — | — | — | 11:47–12:16 |
| EPTV1 (1) | 11:47–12:59 | 11:47–12:59 | 11:47–12:59 | 12:16–12:59 |
| Horário Político (1) | 13:00–13:25 | 13:00–13:25 | 13:00–13:25 | 13:00–13:25 |
| EPTV1 (2) | 13:25–13:33 | 13:25–13:33 | 13:25–13:33 | 13:25–13:33 |
| Globo Esporte | 13:34–13:49 | 13:34–13:49 | 13:34–13:49 | 13:34–13:49 |
| Jornal Hoje | 13:50–14:33 | 13:50–14:33 | 13:50–14:33 | 13:50–14:33 |
| Terra da Gente | 14:33–14:47 | 14:33–14:46 | 14:33–14:46 | 14:33–14:46 |
| Mais Caminhos | 14:47–15:01 | 14:46–14:59 | 14:46–14:59 | 14:46–14:59 |
| Caldeirão com Mion | 15:01–16:23 | 15:00–16:23 | 15:00–16:23 | 15:00–16:23 |
| Futebol | 16:23–18:26 | 16:23–18:26 | 16:23–18:26 | 16:23–18:26 |
| Novela I | 18:26–19:15 | 18:26–19:17 | 18:26–19:17 | 18:26–19:17 |
| EPTV2 | 19:15–19:41 | 19:17–19:40 | 19:17–19:40 | 19:17–19:40 |
| Novela II | 19:41–20:28 | 19:40–20:28 | 19:40–20:28 | 19:40–20:28 |
| Horário Político (2) | 20:30–20:55 | 20:30–20:55 | 20:30–20:55 | 20:30–20:55 |
| Jornal Nacional | 20:55–21:44 | 20:55–21:44 | 20:55–21:44 | 20:55–21:44 |
| Novela III | 21:45–22:54 | 21:45–22:54 | 21:45–22:54 | 21:45–22:54 |
| Estrelas da Casa | 22:54–23:18 | 22:54–23:18 | 22:54–23:18 | 22:54–23:18 |

Presença dos produtos solicitados em 19/09:

| Praça | EP Agro | Mais Caminhos | Terra da Gente | Espia Só |
|---|---|---|---|---|
| Campinas | Sim | Sim | Sim | Não |
| Central | Sim | Sim | Sim | Não |
| Ribeirao | Sim | Sim | Sim | Não |
| Sul de Minas | Sim | Sim | Sim | Sim |

A falta de grade não explica o erro: a grade de 19/09 está disponível para todas as praças e não é alcançada, pois o retorno antecipado ocorre na carga de TVs Únicas.

## Comparação do fluxo do Diário: 12/09 vs. 19/09

| Etapa | 12/09/2026 | 19/09/2026 |
|---|---|---|
| CSV contém a data | Sim, nos quatro mestres | Não, nos quatro mestres |
| Linhas brutas por praça/data | 1.440 | 0 |
| Linhas após seleção da praça | Cada mestre é específico da praça: 1.423.801 linhas | Igual antes do filtro de data |
| Linhas após filtro de data | 1.440 | 0 |
| Linhas após `dow_idx=[5]` | 1.440 | 0 |
| Linhas após 04:00–23:59 | 1.200 | 0 |
| Linhas após métrica válida | 1.200 | 0 |
| Grade possui a data | Sim: XLSX de 12/09 | Sim: XLSX de 19/09 |
| Programas válidos da grade | 22 em Campinas/Central/Ribeirao; 23 em Sul de Minas | 22 em Campinas/Central/Ribeirao; 23 em Sul de Minas |
| Produtos locais | EP Agro, Terra da Gente e Mais Caminhos em todas; Espia Só em Sul de Minas | EP Agro, Terra da Gente e Mais Caminhos em todas; Espia Só em Sul de Minas |
| Endpoint do Diário | Reproduzido em Campinas: `success=true`, 20 programas e 6 gráficos | Reproduzido em Campinas: `success=false`, 0 programas e 0 gráficos; retorna antes da grade |

## Correção necessária

Não é necessária correção de regra no Diário, no filtro de sábado ou na grade. É necessário recompor/importar as observações de TVs Únicas de **19/09/2026** (e, se for parte da mesma lacuna operacional, avaliar também 20/09/2026) nos quatro arquivos mestres Spot, mantendo a coluna `dt` em ISO e a métrica válida.

Depois da reposição, validar por praça 1.440 minutos brutos e 1.200 minutos entre 04:00 e 23:59 para 19/09; só então repetir o Diário.

## Arquivos que precisariam ser alterados

Para correção de dados, não de código:

- `backend/data/Spot Eptv Campinas Diretoria.csv`
- `backend/data/Spot Eptv Central Diretoria.csv`
- `backend/data/Spot Eptv Ribeirao Diretoria.csv`
- `backend/data/Spot Eptv Sul De Minas Diretoria.csv`

Nenhum arquivo Python ou TypeScript precisa ser alterado para corrigir a causa raiz identificada.
