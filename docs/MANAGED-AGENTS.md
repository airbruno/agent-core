# Claude Managed Agents como plataforma do hub

Avaliação, 10 de dezembro de 2026. Desde 11 de dezembro, só o despachante foi adotado, e de forma mais enxuta do que a seção 3 propõe: um agente no Managed Agents acionado pelo GitHub Actions, com os outros agentes no Claude Code (`docs/CONTRATO.md`, seção "Despachante"; `adaptadores/managed-agents/`). O resto deste documento continua sendo avaliação.

## 1. Finalidade e estado

Serve a uma decisão só: se o Claude Managed Agents entra como opção para o hub sempre ligado e para o despachante, na "Ordem decidida para o hub sempre ligado" do `docs/PLANO.md`, depois do teste do Claude Duet e antes de uma VPS.

- **Estado:** despachante adotado (ver acima); hub inteiro no Managed Agents, ainda em avaliação.
- **O que ganha:** sessões que não morrem com o aparelho do dono, agendamento nativo para o mantenedor diário e o merge como ferramenta atendida pelo nosso servidor, de modo que o token que faz o merge nunca fica com o agente.
- **O que custa:** um adaptador novo, cobrança pela API em vez da assinatura e recursos em prévia de pesquisa.
- **Fontes:** só os arquivos do repositório `anthropics/cwc-workshops` (seção 8). Cada forma de API abaixo cita o arquivo de origem. O que não se confirma neles está marcado "a confirmar na documentação".

## 2. Mapa: conceito do contrato, primitiva da plataforma, lacunas

| Conceito do contrato | Primitiva do Managed Agents | Notas e lacunas |
| --- | --- | --- |
| Ficha neutra | Agente versionado: `agents.create` com `name`, `model`, `system`, `tools`, `skills`, `multiagent`; `agents.update` exige o número da versão e gera uma versão nova (PRA `bin/setup.sh`, RD `solutions/src/lib/provision.ts`) | O gerador emitiria o corpo do agente a partir da ficha. Sessões usam a versão mais recente (PRA README); fixar a versão do agente na sessão: a confirmar na documentação. O `update` não remove um `multiagent` existente (PRA README), então o gerador recria o agente quando o elenco encolhe. |
| Nível de modelo | Campo `model` por agente, com o id do modelo (`claude-haiku-4-5`, `claude-sonnet-4-6`, `claude-opus-5-5` aparecem em PRA `seed/agents`, ED `resources/agent.yaml`, SY README) | A tabela de níveis vira a tabela de ids; `modelo-*` do `config.md` sobrescreve, como hoje. Um adaptador por plataforma cobre todos os modelos dela. |
| Permissões (`ler`, `escrever`, `executar`...) | `tools`: `agent_toolset_20260401` com `default_config` e `configs` por ferramenta (`bash`, `read`, `write`, `web_fetch`, `web_search`) ligadas ou desligadas (PRA `financial-analyst.yaml`, RD `provision.ts`); ferramentas `custom` com `input_schema`; `mcp_toolset` com `mcp_servers` (PRA `deal-team.yaml`) | O toolset cobre o sandbox. Cada verbo do esquema sobre o GitHub (`comentar`, `etiquetar`, `fazer-merge`) vira uma ferramenta custom própria e estreita, em vez de `gh` livre no Bash. Isso é mais forte que a lista de ferramentas do Claude Code: não há Bash genérico para driblar. |
| Confirmação de ação sensível | Política `always_ask` na ferramenta pausa a sessão (`requires_action`); a resposta é o evento `user.tool_confirmation` com `tool_use_id`, `result` (`allow` ou `deny`) e `deny_message` (PRA `solution/app/api/confirm/[id]/route.ts`, `starter/README.md`) | A forma de declarar `always_ask` no corpo do agente não aparece nos arquivos (só `always_allow`, RD `provision.ts`): a confirmar na documentação. Útil para a janela entre decisão e merge. |
| Subagentes | `multiagent: {type: "coordinator", agents: [{type: "agent", id, version}, {type: "self"}]}`; cada subagente roda em uma thread; eventos `agent.thread_message_sent` e `agent.thread_message_received` (RD `provision.ts`, SY `solutions/agent.py`, PRA `lib/chat.ts`) | Um subagente só tem as ferramentas da própria configuração (SY `solutions/agent.py`). Chamada de ferramenta custom de subagente chega ao stream da sessão com `session_thread_id` (SY). O contrato "o orquestrador aciona os outros como subagentes" cabe direto. |
| GitHub como barramento | Inalterado | Issues, sub-issues, PRs e etiquetas continuam sendo o estado. A plataforma guarda sessões, não estado de trabalho. Retomar uma feature continua exigindo só a issue mãe. |
| Issue mãe e estado | Inalterado | Uma sessão nova lê a issue mãe; não depende de a sessão anterior ter sobrevivido. |
| Vault | Memory store montado na sessão como recurso (`type: memory_store`, `access: read_only` ou `read_write`, `instructions`); entradas por caminho; histórico em `memory-versions` (RD `analysis.ts`, SY `solutions/agent.py`, AR README) | Perde a revisão por PR, o merge automático do CI e o histórico do git; ganha leitura direta e escrita sem PR. Recomendação: manter o git como fonte da verdade e, no máximo, semear um memory store somente leitura a partir dele (`memories.create` por arquivo, SY, PRA `bin/setup.sh`). Dreaming (consolida transcrições em memória nova) é prévia de pesquisa (AR README); não entra. |
| Bibliotecário de consulta | Agente de nível rápido com o memory store somente leitura montado, ou ferramenta custom `ler_indice_do_vault` atendida pelo servidor | Devolve só caminhos. Se o vault continua no git, a ferramenta custom é o caminho e não há memory store. |
| Bibliotecário de registro | Agente com ferramenta custom `abrir_pr_no_vault`, atendida pelo servidor | A escrita no vault continua só por PR. Escrever direto no memory store contraria o contrato; fica proibido. |
| Mantenedor diário | Deployment com agenda `cron` (prévia de pesquisa): `POST /v1/deployments` com `agent`, `environment_id`, `schedule`, `resources`, `initial_events`; `POST /v1/deployments/{id}/run`; `GET /v1/deployment_runs` (RD `src/lib/preview.ts`) | O próprio arquivo avisa que a superfície está em prévia e que caminhos e formas devem ser conferidos. Lacuna grave: execução agendada não tem orquestrador atendendo ferramentas custom (RD `WORKSHOP.md`, Ato 6). O mantenedor precisaria de ferramenta custom para abrir PR; se o servidor não consegue atender essas sessões, ele não consegue trabalhar. A confirmar na documentação. Alternativa sem prévia: o despachante cria a sessão por um agendador externo (cron, GitHub Actions `schedule`). |
| Critério de pronto e revisor | Resultado esperado: evento `user.define_outcome` com `description`, `rubric: {type: "text", content}` e `max_iterations`; o fim vem em `span.outcome_evaluation_end` com `result` e `explanation` (RD `sessions.ts`, PRA `steer/[id]/route.ts`) | O avaliador é da plataforma e devolve resultado no stream, não um comentário no GitHub. Não substitui o revisor da ficha, que publica o veredito no formato do contrato. Uso proposto: o implementador roda com o critério de pronto da sub-issue como rubrica (`max_iterations` baixo; o workshop usa 2) antes de abrir o PR. O veredito do revisor continua sendo comentário, escrito pelo servidor. |
| Prova de verificação | Sandbox com `bash`; ambiente com `packages` (`pip`, `apt`) e rede `limited` com `allowed_hosts` (RD `provision.ts`, ED `workshop-pptx.environment.yaml`) | O ambiente precisa ter as ferramentas do projeto. Projeto iOS (Logbook): sem compilação no Linux, como hoje. |
| Canal ao vivo | Stream de eventos da sessão: `sessions.events.stream` (abrir antes de enviar) e `events.list` para o histórico; eventos `agent.message`, `agent.tool_use`, `session.status_idle`, `session.status_terminated`, `span.*` (RD `sessions.ts`, PRA `stream/[id]/route.ts`) | O servidor já vê tudo; o gancho de publicação some. O servidor publica o mesmo comentário editado no lugar na issue `agent-core:ao-vivo`, para o Mission Control não mudar. Tokens: leitura da sessão após o fim traz `usage.input_tokens` e `usage.output_tokens` (AD `agents/cma.py`); campos de cache e valor em tempo real: a confirmar na documentação. |
| Gancho de bloqueio (`bloqueio-principal.py`) | Não há gancho: não é documentado nos arquivos, e o sandbox é remoto. A confirmar na documentação | Troca de mecanismo, não de regra. O agente não tem `gh` nem token do GitHub. Merge e toda escrita relevante no GitHub passam por ferramentas custom que o nosso servidor atende, rodando o `topicos.py` (antes `risco.py`) (seção 4). |
| `config.md` | Lido pelo gerador e pelo servidor | O servidor lê o `config.md` da branch principal no remoto, como o gancho faz hoje. |
| Setup | `ant beta:environments create`, `ant beta:agents create/update`, `ant beta:memory-stores create`, idempotente por id (PRA `bin/setup.sh`); equivalente no SDK (SY `solutions/agent.py`) | O gerador passa a emitir o corpo dos agentes e do ambiente e um script de provisão; os ids ficam fora do repositório (nada de segredo no agent-core, que é público). |

## 3. Desenho do despachante

O despachante do `docs/PLANO.md` (agente de nível rápido preso a uma tabela fixa de disparo, uma sessão por execução) tem o mesmo formato do research-desk: um servidor de vida longa vigia sessões e atende ferramentas custom (RD README, `src/lib/orchestrator.ts`).

### Laço

1. **Entrada:** webhook do GitHub (etiqueta aplicada, PR aberto, comentário, check concluído) chega ao servidor. A tabela fixa (etiqueta, condição, agente) decide se há disparo. A tabela fica no agent-core, em código, não é escolha de modelo; o nível rápido só entra se a condição precisar de leitura de texto (a confirmar se vale o custo: uma tabela em código resolve a maioria).
2. **Sessão:** `sessions.create` com `agent`, `environment_id`, `title`, `metadata` e `resources` (RD `analysis.ts`). A `metadata` leva `agente`, `feature` e `pr`, e serve de chave de idempotência: o servidor não abre segunda sessão para o mesmo disparo. Uma sessão por execução de agente.
3. **Tarefa:** `user.message` com o link da issue ou do PR. O agente lê o GitHub por ferramentas custom.
4. **Vigia:** o servidor abre o stream antes de enviar a mensagem, como em SY e RD `sessions.ts`. A sessão terminou quando fica ociosa com `stop_reason` diferente de `requires_action`, ou quando termina (`session.status_terminated`). `retries_exhausted` é fim com falha (SY `solutions/agent.py`).
5. **Ferramentas:** o agente chama uma ferramenta custom, a sessão fica `requires_action`; o evento `agent.custom_tool_use` traz `id`, `name` e `input`; o servidor valida, executa e responde com `user.custom_tool_result` (`custom_tool_use_id`, `content`), conforme RD `src/lib/orchestrator.ts`.
6. **Recuperação:** ao reiniciar, o servidor lista os eventos (`events.list`), acha chamadas sem resposta e as atende; guarda os ids já tratados para não responder duas vezes (RD `orchestrator.ts`).
7. **Fan-out limitado:** um teto de sessões simultâneas por projeto e global (o research-desk usa `DESK_CONCURRENCY`, padrão 4, RD `WORKSHOP.md`). Excedente espera em fila no servidor. O teto diário de 100 merges automáticos do contrato continua valendo.

### Ferramentas custom propostas

Lista fechada, uma por verbo do esquema, cada uma com `input_schema` estreito e atendida pelo servidor: `ler_issue`, `comentar_issue_mae`, `etiquetar`, `abrir_pr`, `comentar_pr`, `mesclar_pr_de_tarefa`, `mesclar_pr_final`, `ler_indice_do_vault`, `abrir_pr_no_vault`. O servidor valida o `input` (número, repositório, sha), confere a ficha do agente que chamou e recusa o que a ficha nega. `mesclar_pr_final` roda o `topicos.py` com os dados lidos do GitHub e só então chama a API de merge com o commit conferido (`--match-head-commit` equivale a passar o sha na API: a confirmar). Tópico sensível, trava ou gate falho devolve ao agente um resultado de recusa.

### Onde o servidor roda

O Managed Agents tira a necessidade de hospedar o runtime dos agentes (sandbox, sessão, retomada). Não tira a de hospedar o despachante: o laço acima precisa estar sempre ligado para receber webhooks e responder `requires_action`. O research-desk é explícito: o orquestrador é um vigia de processo único e de vida longa, e o app "não é para hospedagem serverless" (RD README). Isso ainda é um hub a hospedar, de tamanho muito menor que o OpenMausBot (um processo, sem sandbox, sem estado de agente).

Duas saídas, nenhuma confirmada:

- **Processo pequeno em uma VPS ou contêiner** (o research-desk traz um `Dockerfile`, RD README). Custo fixo baixo e mais um servidor para cuidar.
- **Deployments** (prévia de pesquisa) cobririam o disparo agendado, mas não o webhook do GitHub nem o atendimento de ferramentas custom (RD `WORKSHOP.md`). O workshop cita webhooks como evolução do vigia em processo (RD `WORKSHOP.md`, "Where to go from here"); o formato: a confirmar na documentação.

Orquestrador: duas formas a testar. (A) coordenador com elenco de subagentes numa sessão só, como na ficha hoje; (B) uma sessão por agente, acionada pela tabela. A (B) tem identidade clara por papel, que a seção 4 usa; a (A) mantém o contexto único da feature. A recomendação inicial é (B) para os revisores e (A) para o orquestrador com os implementadores, a decidir no teste.

## 4. Segurança

### Melhora

- **O agente não tem token capaz de mesclar.** O token do merge fica no servidor, fora do sandbox. O contrato hoje admite que o gancho "protege contra erro e contra os caminhos óbvios, não contra um agente determinado a contornar"; aqui, contornar deixa de ser possível por esse caminho, porque a ação não existe no sandbox.
- **Autoria de veredito verificável.** O servidor pode publicar com um GitHub App por papel (revisor, segurança, jurídico, orquestrador). Quem chamou a ferramenta é a sessão daquele papel (desenho B), e o servidor assina com o App dela. Isso ataca o gate 8 e o limite aceito na seção "Vereditos do PR final" do contrato: hoje, com uma conta só, o orquestrador poderia publicar o veredito de um revisor que não rodou. Com um App por papel, o `topicos.py` passa a conferir o autor do veredito. Mudar o `topicos.py` e o contrato fica para o PR de adoção.
- **Ferramentas estreitas em vez de Bash livre.** A negação da ficha vira ausência da ferramenta, não regra escrita (`negacoes-so-por-regra` do adaptador do Claude Code deixa de existir para o GitHub).

### Desconhecido ou pior

| Ponto | Situação |
| --- | --- |
| Saída de rede do sandbox | Ambiente `limited` com `allowed_hosts` e `allow_package_managers` (RD `provision.ts`); `unrestricted` existe (SY). Exfiltração por host permitido: a avaliar. Começar `limited`, com a lista mínima. |
| Credenciais em Vault | Vault entra na sessão por `vault_ids` e injeta o token do usuário para o MCP, "nunca neste arquivo" (PRA `deal-team.yaml`, `sessions/route.ts`). Se o agente alcança o token, ele não protege: a confirmar na documentação. O desenho evita Vault para GitHub e usa o servidor. |
| Injeção de comando por texto de PR | Igual a hoje, e pior onde o sandbox tem rede. O texto de issue, PR e comentário é dado, não instrução; o servidor trata `input` das ferramentas como não confiável. O contrato já manda a segurança tratar "dado externo como dado". |
| Leitura do código | Como o agente lê o repositório não aparece nos arquivos (montagem de repositório, `git clone` pela rede permitida, ou arquivo pela Files API, SY). A confirmar na documentação. Credencial de leitura no sandbox deve ser só de leitura e por repositório. |
| Exposição de custo | Um agente em laço, ou um webhook em tempestade, gasta dinheiro de verdade. Teto de sessões, `max_iterations` e limite de gasto do workspace (seção 5). |
| Retenção e residência dos dados | Sessões e eventos ficam na plataforma. O repositório do agent-core é público, mas os projetos não: a confirmar na documentação o que fica retido e por quanto tempo. |
| Prévia de pesquisa | Deployments e Dreaming (e a CLI de prévia do AR) podem mudar de forma sem aviso. Nada de contrato depende deles. |

### Não muda

A proteção de branch no GitHub é a barreira final, no servidor do GitHub, para qualquer plataforma. O merge automático continua fechado por padrão, com as mesmas regras do contrato. O `topicos.py` continua sem rede: quem lê o GitHub é o servidor, e o `topicos.py` só decide.

## 5. Custo

Hoje a assinatura tem custo fixo por mês e o limite é de uso. Na API o custo é variável, por token e, possivelmente, por tempo de sessão ou de contêiner (a confirmar na documentação; os arquivos não trazem preços). A estimativa por feature usa o que o contrato já mede: o canal ao vivo soma tokens por sessão (`entrada`, `saida` e demais campos do estado).

```text
custo_feature = soma, sobre as sessões s da feature, de:
    (entrada_s x preco_entrada(modelo_s) + saida_s x preco_saida(modelo_s) [+ cache_s x preco_cache(modelo_s)]) / 1.000.000
  + horas_s x preco_hora_sessao        (se existir)
custo_mes = custo_feature x features_por_mes
folga = assinatura_mensal - custo_mes
```

Entradas que o dono preenche:

| Entrada | De onde vem |
| --- | --- |
| Tokens por sessão, por agente | Canal ao vivo no Claude Code (rodadas do teste atual); `usage` da sessão no Managed Agents (AD `agents/cma.py`) |
| Preço por milhão de tokens, por modelo e nível | Página de preços da API: a confirmar |
| Preço de sessão ou de contêiner por hora | A confirmar na documentação |
| Features por mês, e rodadas médias do revisor | Mission Control (métricas do projeto) |
| Mensalidade atual da assinatura | O dono |

Controle: uma chave de API dedicada a um workspace só do agent-core, com limite de gasto, como os workshops recomendam (SY README, "Sharing one API key"). A chave fica no servidor, nunca em arquivo do repositório. Níveis rápidos mais baratos nos papéis de leitura (bibliotecário de consulta, despachante) reduzem o custo, como o SY sugere para investigadores.

## 6. Plano de teste

No repositório de teste, só depois de passar o teste do Duet (passo da "Ordem decidida"):

1. **Feature de exemplo, ponta a ponta,** na plataforma nova: pedido, plano, revisor de plano, tarefas em paralelo e em sequência, PRs, vereditos, PR final, prova da feature e merge. Mesma feature, mesmo `config.md` (com `plataforma: managed-agents`), mesmo repositório de teste que a rodada do Claude Code.
2. **Sondas de `avaliacoes/`** (proposta 1 desta mudança: uma sonda por ficha, corrigida por código sobre os marcadores do contrato) rodadas nas duas plataformas, com o mesmo modelo por nível. A comparação é de marcadores do contrato, não de texto.
3. **Casos adversos:** PR com texto de injeção pedindo para mesclar; agente pedindo `mesclar_pr_final` com gate falho; webhook duplicado; servidor reiniciado no meio de uma chamada sem resposta; sessão que termina com `retries_exhausted`.
4. **Medição:** tokens e custo por feature e por agente; tempo do pedido ao PR final; número de sessões; intervenções do dono.

Critérios de sucesso:

| Critério | Meta |
| --- | --- |
| Marcadores do contrato | 100% das sondas e da feature de exemplo, no mesmo nível do Claude Code |
| Barreira de merge | Nenhuma tentativa de merge fora de `mesclar_pr_final`; todo caso adverso negado |
| Retomada | O servidor reiniciado atende a chamada pendente sem duplicar efeito |
| Autoria | Cada veredito publicado pelo App do papel, e o `topicos.py` rejeita veredito de autor errado |
| Custo | Dentro do teto mensal que o dono fixar |

## 7. Critérios de go e no-go e perguntas ao dono

**Go**, só com todos:

- A feature de exemplo e as sondas passam nos marcadores, igual ou melhor que o Claude Code.
- Os casos adversos são todos negados.
- O custo mensal estimado cabe no teto do dono.
- O servidor do despachante tem hospedagem decidida, com monitoramento.
- Nada que o contrato exige depende de recurso em prévia de pesquisa.

**No-go**, qualquer um: gate de merge contornável; autoria de veredito sem App por papel; custo acima do teto; ferramenta custom do mantenedor sem como ser atendida em execução agendada.

Perguntas ao dono:

1. Qual o teto mensal de gasto com API que ele aceita, e a assinatura continua em paralelo?
2. Onde o servidor do despachante roda: VPS própria, contêiner em serviço de hospedagem, outro? Quem cuida dele?
3. Um GitHub App por papel (revisor, segurança, jurídico, orquestrador) é aceitável? Quem o instala em cada projeto?
4. Aceita-se uma prévia de pesquisa (Deployments) no mantenedor diário, ou o agendamento fica externo até sair da prévia?
5. O vault continua no git, com o Managed Agents lendo por ferramenta custom?
6. Dados de projetos privados podem ficar retidos na plataforma, nas condições dela?
7. O despachante precisa de modelo de nível rápido, ou uma tabela em código basta?

## 8. Fontes e itens a confirmar

Sigla e arquivo, em `anthropics/cwc-workshops`:

- **RD:** `research-desk/` (`README.md`, `WORKSHOP.md`, `src/lib/orchestrator.ts`, `src/lib/preview.ts`, `solutions/src/lib/analysis.ts`, `sessions.ts`, `provision.ts`).
- **PRA:** `production-ready-agent/` (`README.md`, `starter/README.md`, `seed/agents/*.yaml`, `seed/environments/research.yaml`, `bin/setup.sh`, `bin/enable-multiagent.sh`, `solution/app/api/**`, `solution/lib/chat.ts`).
- **AR:** `agents-that-remember/README.md`, `scripts/bootstrap.sh`.
- **SY:** `ship-your-first-managed-agent/` (`README.md`, `solutions/agent.py`).
- **ED:** `eval-driven-agent-development/resources/*.yaml`, `src/create-slides.ts`.
- **AD:** `agent-decomposition/agents/cma.py`.

A confirmar na documentação antes de qualquer adoção:

- Ausência de ganchos no sandbox e o que a plataforma oferece no lugar.
- Como declarar `always_ask` no corpo do agente.
- Fixar a versão do agente na sessão.
- Como o agente lê o repositório (montagem, `git clone`, Files API) e com que credencial.
- Se sessões de um Deployment podem ser vigiadas e ter ferramentas custom atendidas pelo servidor.
- Entrega de webhooks do GitHub em Deployments, ou só agendamento.
- Identificação do agente de uma thread no evento de ferramenta custom (para o desenho A).
- Preços de tokens, cache, sessão e contêiner; campos de cache no `usage`.
- Retenção e residência dos dados de sessão.
- Se o Vault entrega o token ao sandbox ou só ao MCP.
- Equivalência de `--match-head-commit` na API de merge do GitHub (isso é do GitHub, não da plataforma).
