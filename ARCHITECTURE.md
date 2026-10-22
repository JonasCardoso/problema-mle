# Arquitetura do Model Gateway

## Visão geral

O gateway oferece uma interface HTTP única para aplicações que precisam gerar texto. O cliente não
conhece os provedores: o serviço valida o request, escolhe a cadeia configurada, executa a chamada
com limites de resiliência e devolve a resposta normalizada com metadados.

No MVP, os provedores são simulados para que latência e falhas sejam reproduzíveis sem custo de API.
Os adapters seguem uma interface comum. A criação dos backends passa por uma fábrica única, então
um backend real pode ser adicionado sem alterar router, executor ou rotas, somente o adapter e sua
configuração precisam ser registrados.

O escopo do MVP é uma resposta não streaming. A configuração é obrigatória no ambiente e não há
valores padrão para timeouts, tentativas ou backends, isso evita iniciar uma instância com uma
política de resiliência implícita.

## Fluxo de uma requisição

```mermaid
flowchart LR
    C[Aplicação cliente] --> API[FastAPI /v1/generate]
    API --> V[Validação do contrato]
    V --> R[PriorityRouter]
    R --> X[ResilienceExecutor]
    X --> A[Backend A adapter]
    X --> B[Backend B adapter]
    X --> M[Métricas Prometheus]
    A --> X
    B --> X
    X --> API
    API --> C
```

1. O request é validado e recebe um `request_id`.
2. O router retorna os backends na ordem configurada em `BACKENDS`.
3. O executor chama um backend com timeout por tentativa e prazo total.
4. Em uma falha elegível, faz retry ou passa ao próximo backend conforme a classe do erro.
5. O gateway registra a tentativa e devolve texto, backend, latência, tentativas e fallback.

## Política de roteamento

O MVP usa prioridade configurável:

```env
BACKENDS=provider_a,provider_b
```

Essa política foi escolhida porque é determinística, simples de observar e cobre diretamente o
requisito de fallback do problema dentro do timebox. Ela concentra tráfego no backend primário em
condições normais, weighted round-robin ou seleção por latência são evoluções possíveis caso carga
ou métricas demonstrem essa necessidade.

O router não executa chamadas e não conhece retry. Ele apenas valida a cadeia e devolve os adapters
na ordem correta. Essa separação permite trocar a política sem reescrever a camada de resiliência.

## Retry, timeout e fallback

O executor usa os seguintes limites configurados:

- timeout por chamada: `REQUEST_TIMEOUT_SECONDS`,
- prazo total da requisição: `REQUEST_DEADLINE_SECONDS`,
- limite de chamadas externas: `MAX_ATTEMPTS`,
- no máximo um retry no mesmo backend para timeout e `5xx`,
- `429` faz fallback direto, sem retry imediato no mesmo backend,
- backoff exponencial com jitter antes do retry.

O SDK de um provedor real deve ter retry automático desabilitado ou coordenado com o gateway. Assim,
o limite de tentativas permanece visível em uma única camada e não se multiplica entre cliente,
gateway e SDK.

```mermaid
sequenceDiagram
    participant C as Cliente
    participant G as Gateway
    participant A as Backend primário
    participant B as Backend secundário

    C->>G: POST /v1/generate
    G->>A: tentativa 1
    A-->>G: timeout ou 5xx
    G->>G: backoff + jitter
    G->>A: retry
    A-->>G: falha
    G->>B: fallback
    B-->>G: sucesso
    G-->>C: resposta + fallback=true
```

Um timeout não prova que o provedor não processou a requisição. O gateway aceita essa possibilidade
no MVP, deduplicação e idempotency keys ficam para uma integração de produção.

## Contrato e observabilidade

Endpoints:

- `POST /v1/generate`: geração de texto e metadados da execução,
- `GET /health`: verifica processo e configuração carregada,
- `GET /metrics`: formato Prometheus.

As métricas usam labels de baixa cardinalidade:

- latência de cada tentativa por backend,
- falhas por backend e tipo (`timeout`, `rate_limit`, `server_error`, `client_error`, `other`),
- requisições por resultado,
- transições de fallback entre backends.

O MVP não usa streaming, então não mede TTFT. Em uma versão streaming, TTFT p95/p99 deve ser
acompanhado junto da latência total, pois o início rápido da geração não garante conclusão rápida.

Não há cache no MVP. Respostas de geração podem depender do modelo, parâmetros, contexto e
políticas de segurança, um cache exato exigiria uma chave canônica, TTL, limite de tamanho e uma
decisão explícita sobre quais requests podem ser reutilizados. Cache semântico e prompt caching
ficam como evoluções depois de medir taxa de repetição, custo e risco de servir conteúdo antigo.

Quando houver prompts repetidos ou consultas determinísticas, um cache pode evitar chamadas
externas, reduzir custo e melhorar a latência. O cache deve considerar o modelo, os parâmetros e
uma versão da configuração na chave, TTL, limite de tamanho e regras para não armazenar dados
sensíveis precisam ser definidos antes de dar suporte.

Uma primeira versão usaria cache exato: a chave seria um hash de `model`, prompt, parâmetros de
geração e versão da configuração. O TTL seria definido por tipo de request. Não cachearia requests
com dados pessoais ou confidenciais, streaming parcial, ferramentas externas, parâmetros aleatórios
ou respostas dependentes de estado que possa mudar rapidamente. Também não reutilizaria uma resposta
quando a versão do modelo ou da política de segurança mudou.

Como evolução, um cache semântico poderia comparar embeddings do prompt com entradas recentes e
reutilizar uma resposta somente acima de um limiar inicialmente conservador, por exemplo
similaridade de cosseno `>= 0,95`. Esse valor reduziria falsos positivos, mas precisaria ser
calibrado com prompts reais: um limiar menor aumenta o hit rate e o risco de resposta inadequada,
um limiar maior preserva precisão e economiza menos chamadas. O cache semântico também exigiria
validar modelo, parâmetros e permissões antes de aceitar a resposta.

## Escalabilidade

### Execução local

Uma instância atende a demonstração, com métricas em memória e backends fake. Reiniciar o processo
zera os contadores.

### De 1 para aproximadamente 100 RPS

Os primeiros limites serão conexões HTTP, concorrência e cotas dos provedores. A evolução inclui
clientes com pool de conexões, limite de concorrência por backend, rate limiting e métricas
centralizadas. Circuit breaker evita continuar enviando tráfego a um backend claramente degradado.

### De 100 para aproximadamente 10k RPS

O gateway deve ser stateless e escalar horizontalmente. Configuração de roteamento deve ser
versionada e distribuída, quotas, circuit breaker e rate limits precisam considerar múltiplas
réplicas. O principal gargalo tende a ser a capacidade/cota dos provedores e o custo de retries,
não o processamento local do JSON. Filas só devem ser usadas em operações que aceitem latência
assíncrona.

## Deploy e operação

O fluxo implementado usa GitHub Actions, GHCR privado e Komodo:

```mermaid
flowchart LR
    F[Push em develop ou master] --> T[Testes Python 3.11/3.12]
    T --> B[Build da imagem Docker]
    B --> R{Branch}
    R -->|develop| ID[GHCR :develop]
    R -->|master| IP[GHCR :latest]
    ID --> KD[Komodo Stack problema-mle-dev\nporta 8001]
    IP --> KP[Komodo Stack problema-mle-prod\nporta 8000]
    KD --> HD[Health check /health]
    KP --> HP[Health check /health]
```

- Pull Requests executam testes, compilação e build, sem publicar ou fazer deploy.
- Push em `develop` publica `:develop` e dispara `problema-mle-dev` via `DeployStack`.
- Push em `master` publica `:latest` e dispara `problema-mle-prod` via `DeployStack`.
- O deploy roda em runner `self-hosted`, `KOMODO_URL`, `KOMODO_API_KEY` e
  `KOMODO_API_SECRET` ficam nos secrets do GitHub.
- O Komodo usa as contas privadas do GitHub e GHCR e injeta as variáveis do Stack no Compose.
- `destroy_before_deploy = true` recria o container, o health check e os logs devem ser
  verificados após a troca.

Para produção real, a promoção de `master` deve incluir aprovação, canary ou blue/green quando o
risco e o volume justificarem. O rollback disponível neste projeto é selecionar uma tag de SHA
anterior no Stack e fazer redeploy. Mudanças em `BACKENDS`, timeouts e tentativas devem ser feitas
no ambiente do Komodo e registradas junto da versão do repositório.

Melhorias futuras de deploy incluem aprovação manual antes de produção, canary com percentual
reduzido de tráfego, migração gradual entre versões, rollback automático baseado no health check
e nas métricas, e separação de secrets por ambiente. Também seria possível adicionar uma etapa de
smoke test após o deploy e um registro de auditoria relacionando imagem, configuração e resultado
da promoção.

## Autenticação e quotas

A autenticação não foi implementada neste problema, conforme o escopo solicitado. Em produção, cada
aplicação consumidora receberia uma API key própria, armazenada em um secret manager e enviada em
um header como `Authorization: Bearer <token>`. O gateway validaria a chave, identificaria o
cliente e aplicaria quotas por aplicação, como requisições por minuto, concorrência máxima e limite
de tokens. As chaves poderiam ser revogadas e rotacionadas sem alterar o contrato dos provedores.

As quotas protegeriam os limites dos provedores e evitariam que um único consumidor saturasse o
gateway. A implementação exigiria armazenamento seguro das chaves e um contador compartilhado
entre réplicas, por exemplo Redis, esses componentes ficam fora do MVP.

## Plano de teste de carga

Usar k6 ou Locust contra os backends simulados:

| Cenário | Objetivo | Métricas |
| --- | --- | --- |
| Tráfego normal | Estabelecer baseline | throughput, p50/p95/p99, distribuição por backend |
| Pico de concorrência | Encontrar saturação | erros, fila, p99 e uso de conexões |
| Primário lento | Validar timeout e fallback | tentativas, prazo total, fallback e erros |
| Primário em `429` | Validar troca sem retry storm | falhas por tipo, fallback e carga no primário |
| Primário em `5xx` | Validar retry limitado | tentativas, backoff e recuperação |
| Ambos indisponíveis | Validar falha controlada | status final, limite de chamadas e latência |

Como o enunciado não tem RPS ou SLO para definir números de aprovação. Antes de um ambiente real,
é interessante fixar metas de latência, erro, custo e taxa de fallback por cenário, para então comparar 
p95/p99 e não apenas a média.

## Limitações e próximos passos

- autenticação e quotas,
- circuit breaker e estado compartilhado,
- métricas persistentes/agregadas entre réplicas,
- streaming e TTFT,
- cache exato com TTL e política de não cachear,
- roteamento adaptativo por latência após coletar dados representativos,
- adapters para provedores reais e tratamento específico de `Retry-After`.

