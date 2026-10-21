# Arquitetura do Model Gateway

## Visão geral

O gateway oferece uma interface HTTP única para aplicações que precisam gerar texto. O cliente não
conhece os provedores: o serviço valida o request, escolhe a cadeia configurada, executa a chamada
com limites de resiliência e devolve a resposta normalizada com metadados.

No MVP, os provedores são simulados para que latência e falhas sejam reproduzíveis sem custo de API.
Os adapters seguem uma interface comum. A criação dos backends passa por uma fábrica única, então
um backend real pode ser adicionado sem alterar router, executor ou rotas; somente o adapter e sua
configuração precisam ser registrados.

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

## Escalabilidade

### Execução local

Uma instância atende a demonstração, com métricas em memória e backends fake. Reiniciar o processo
zera os contadores.

### Aproximadamente 100 RPS

Os primeiros limites serão conexões HTTP, concorrência e cotas dos provedores. A evolução inclui
clientes com pool de conexões, limite de concorrência por backend, rate limiting e métricas
centralizadas. Circuit breaker evita continuar enviando tráfego a um backend claramente degradado.

### Aproximadamente 10k RPS

O gateway deve ser stateless e escalar horizontalmente. Configuração de roteamento deve ser
versionada e distribuída, quotas, circuit breaker e rate limits precisam considerar múltiplas
réplicas. O principal gargalo tende a ser a capacidade/cota dos provedores e o custo de retries,
não o processamento local do JSON. Filas só devem ser usadas em operações que aceitem latência
assíncrona.

## Deploy e operação

Para produção é interessante observar alguns pontos a mais:

1. empacotar a aplicação em imagem imutável,
2. executar lint, testes e build no CI,
3. armazenar segredos em secret manager, fora da configuração versionada,
4. validar e versionar mudanças da cadeia de roteamento,
5. promover por ambientes com canary,
6. acompanhar p95/p99, erros por tipo, fallback, custo e limites de provedor,
7. reverter a configuração ou imagem quando os indicadores excederem os SLOs.

Autenticação seria feita por API key por aplicação, com quotas e identificação do consumidor.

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

