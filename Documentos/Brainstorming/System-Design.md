# System Design — Model Gateway

## 1. Requisitos

### Funcionais

- Expor uma API HTTP única para geração de texto, independente do backend que atende a chamada (chatgpt, gemini, etc).
- Usar pelo menos dois backends simulados configuráveis, capazes de devolver sucesso, atraso, `429` e `5xx` de forma reproduzível.
- Rotear por prioridade configurável e fazer fallback para o próximo backend elegível.
- Aplicar timeout, retry com backoff e jitter e retornar um erro consistente quando todos os caminhos falharem.
- Expor `GET /health` e métricas por backend para latência total, falhas e fallbacks.
- Retornar ao cliente o backend que respondeu, latência total, total de tentativas e se houve fallback.

### Não funcionais e premissas do MVP

| Tema | Decisão |
| --- | --- |
| Escopo | Demonstração local, sem autenticação e sem deploy real. |
| Volume | O enunciado não informa RPS, o MVP não declara SLO ou capacidade de produção. |
| Contrato | Resposta JSON completa, streaming não faz parte do MVP. |
| Disponibilidade | Uma falha de um backend não deve impedir a resposta se outro backend elegível puder atendê-la dentro do prazo total. |
| Configuração | Ordem dos backends e comportamento dos simuladores vêm do ambiente, segredos não são versionados. |
| Estado | Métricas ficam em memória no MVP, não há garantia de agregação entre réplicas. |

## 2. Entidades

| Entidade | Atributos principais | Estado no MVP |
| --- | --- | --- |
| `GenerationRequest` | `prompt`, `model` opcional, `request_id` gerado pelo gateway | Efêmera, por chamada. |
| `BackendConfig` | `name`, `priority`, timeout, comportamento do simulador | Configuração por ambiente. |
| `ProviderAttempt` | backend, número da tentativa, início/fim, resultado, classe de erro | Efêmera, alimenta métricas. |
| `GenerationResult` | texto, backend vencedor, latência total, tentativas, fallback | Retornada ao cliente. |
| `GatewayMetrics` | contadores e histogramas por backend | Memória do processo. |

## 3. API HTTP

### `POST /v1/generate`

**Request**

```json
{
  "prompt": "Explique circuit breaker em uma frase.",
  "model": "default"
}
```

- `prompt` é obrigatório, texto não vazio.
- `model` é opcional, no MVP aceita apenas o alias `default`, que usa a cadeia de prioridade configurada. O campo prepara o contrato para aliases futuros sem expor nomes de provedores.
- Campos desconhecidos e valores inválidos retornam `400` com erro estruturado.

**Resposta de sucesso — `200`**

```json
{
  "text": "...",
  "metadata": {
    "backend": "provider_b",
    "latency_ms": 734,
    "attempts": 2,
    "fallback": true,
    "request_id": "..."
  }
}
```

`latency_ms` mede do recebimento da requisição pelo gateway até a resposta completa estar pronta. `attempts` conta chamadas externas iniciadas, incluindo retries. `fallback` é `true` quando houve tentativa em mais de um backend, mesmo que o primeiro tenha falhado rapidamente.

**Resposta de erro**

```json
{
  "error": {
    "code": "all_backends_unavailable",
    "message": "Nenhum backend conseguiu atender a requisição dentro do prazo.",
    "request_id": "..."
  }
}
```

| Situação | Status | `error.code` |
| --- | --- | --- |
| Corpo inválido ou alias não suportado | `400` | `invalid_request` |
| Todos os backends esgotados, indisponíveis ou fora do prazo | `503` | `all_backends_unavailable` |
| Prazo total do gateway esgotado | `504` | `gateway_timeout` |
| Erro interno inesperado | `500` | `internal_error` |

O gateway não repassa o corpo bruto de erro do provedor ao cliente, registra a classe de falha internamente e preserva o contrato único.

### `GET /health`

Retorna `200` e `{ "status": "ok" }` quando o processo e sua configuração foram carregados. É um health check de processo, não chama provedores externos, a saúde operacional deles aparece nas métricas e nas tentativas reais.

### `GET /metrics`

Expõe métricas Prometheus. No MVP, as métricas refletem somente o processo atual.

| Métrica | Tipo | Labels | Definição |
| --- | --- | --- | --- |
| `gateway_backend_latency_seconds` | Histograma | `backend` | Duração de cada tentativa externa, concluída ou falha. |
| `gateway_backend_failures_total` | Contador | `backend`, `error_type` | Falhas classificadas como `timeout`, `rate_limit`, `server_error` ou `other`. |
| `gateway_requests_total` | Contador | `outcome` | Requisições concluídas como `success`, `failed` ou `timeout`. |
| `gateway_fallbacks_total` | Contador | `from_backend`, `to_backend` | Troca de backend iniciada após uma falha elegível. |

A taxa de fallback é calculada por `sum(rate(gateway_fallbacks_total[5m])) / sum(rate(gateway_requests_total[5m]))`. A métrica é acompanhada junto à contagem absoluta, pois uma taxa pode ocultar pouco tráfego. Não usar `prompt` ou `request_id` como label para evitar alta cardinalidade.

**TTFT:** não é emitido no MVP porque a API não transmite tokens em streaming. Em uma versão streaming, `gateway_backend_ttft_seconds` mediria do envio ao backend até o primeiro token recebido pelo gateway, p95/p99 indicariam responsividade e cauda de latência. Ele complementa, mas não substitui, a latência total: uma geração pode iniciar rápido e terminar lentamente.

## 4. Loop de design e escalabilidade

### Foco: geração com roteamento e fallback

#### Caminho feliz

```mermaid
flowchart LR
    C[Cliente] --> G[POST /v1/generate]
    G --> V[Validador]
    V --> R[Router por prioridade]
    R --> E[Executor de resiliência]
    E --> A[Adapter: Backend A]
    E --> B[Adapter: Backend B]
    A --> M[Métricas em memória]
    B --> M
    A --> G
    B --> G
    G --> C
```

1. O gateway valida o request, gera `request_id` e inicia o orçamento total de 5 segundos.
2. O router devolve a cadeia configurada de backends para o alias `default`.
3. O executor chama o primeiro adapter com timeout de 2 segundos por tentativa.
4. Em sucesso, o gateway registra métricas e devolve a resposta normalizada.

#### Falha, retry e fallback

```mermaid
sequenceDiagram
    participant C as Cliente
    participant G as Gateway
    participant A as Backend prioritário
    participant B as Backend secundário

    C->>G: POST /v1/generate
    G->>A: tentativa 1 (timeout 2 s)
    A-->>G: 5xx ou timeout
    G->>G: backoff com jitter
    G->>A: tentativa 2
    A-->>G: falha recuperável
    G->>B: fallback, tentativa 3
    B-->>G: sucesso
    G-->>C: 200 + metadata(fallback=true)
```

| Resultado da tentativa | Ação |
| --- | --- |
| Sucesso | Retornar imediatamente. |
| `5xx` ou timeout na primeira tentativa do backend | Fazer um retry no mesmo backend, se houver orçamento total. |
| `429` | Não repetir imediatamente no mesmo backend, fazer fallback. `Retry-After`, quando disponível, é registrado e só seria respeitado se couber no prazo total. |
| `5xx` ou timeout após o retry | Fazer fallback para o próximo backend elegível. |
| `4xx` não relacionado a rate limit, erro de validação/configuração | Não fazer retry nem fallback, retornar erro interno normalizado. |
| Todos os backends falham | Retornar `503`, exceto se o prazo total tiver expirado, quando retorna `504`. |

O orçamento é de no máximo três chamadas externas por requisição: duas no backend inicialmente selecionado e uma no fallback. O retry usa backoff exponencial com jitter, iniciando em 100 ms e limitado pelo prazo total. O SDK do adapter deve ter retries automáticos desabilitados, para que somente o gateway controle o orçamento e não multiplique tentativas em camadas diferentes.

Uma resposta pode ter sido processada pelo provedor mesmo após timeout. Como geração é potencialmente cobrada e não é estritamente idempotente, o gateway não tenta deduplicar respostas no MVP, isso é uma limitação documentada e o cliente recebe somente a primeira resposta concluída pelo gateway.

#### Gargalos e evolução

| Escala | Gargalo esperado | Evolução proposta | Trade-off |
| --- | --- | --- | --- |
| 1 RPS/local | Simuladores, lógica de fallback e configuração local | Métricas em memória e configuração por arquivo/ambiente | Perde métricas ao reiniciar. |
| 100 RPS | Limites de taxa dos provedores, conexões e latência de cauda | Clientes HTTP reutilizáveis, limites de concorrência por backend, métricas centralizadas e circuit breaker | Mais estado operacional e parâmetros para calibrar. |
| 10k RPS | Cotas/custo dos provedores, fan-out de retries, estado divergente entre réplicas e cardinalidade de métricas | Réplicas stateless, configuração versionada/distribuída, rate limiting por cliente e backend, circuit breaker compartilhado, filas apenas onde a semântica permitir | Maior custo e complexidade, filas aumentam a latência. |

### Foco: health check e métricas

#### Caminho feliz

`GET /health` verifica disponibilidade do processo para o orquestrador. Cada chamada de geração atualiza métricas após o término de uma tentativa e, ao encerrar a requisição, atualiza o resultado final e a ocorrência de fallback.

#### Gargalos e evolução

- Métricas em memória desaparecem em reinícios e não agregam entre réplicas. Em produção, cada réplica expõe `/metrics` e Prometheus agrega séries com label de instância.
- Percentis devem ser calculados pelo backend de observabilidade a partir de histogramas, não por média local. Avaliar p50, p95 e p99 de latência total por backend, observar TTFT somente após adicionar streaming.
- Uma taxa de fallback alta é sinal de problema de provedor, configuração ou capacidade. Ela deve ser correlacionada com `429`, `5xx`, timeout e latência, não usada isoladamente.

## 5. Deploy, MLOps e testes de carga

### Plano de produção

- Autenticar aplicações com API keys rotacionáveis e aplicar quotas por cliente antes de chamar um provedor. O MVP não implementa autenticação.
- Versionar a configuração de aliases, prioridades, limites e backends, validar a configuração antes do deploy e incluir a versão nas métricas/logs.
- Executar testes unitários, integração com provedores simulados, análise estática e build de imagem no CI. Publicar imagem imutável e promover por ambientes.
- Fazer canary com uma fração do tráfego e shadow traffic somente para requisições que possam ser enviadas duplicadamente com segurança e privacidade. Reverter ao detectar aumento de falhas, fallback ou latência de cauda.
- Usar logs estruturados com `request_id`, backend, número de tentativas, classe do erro e versão da política, não registrar prompts ou respostas por padrão.

### Plano de teste de carga

Usar k6 ou Locust contra os backends simulados. Não executar esta carga como parte do problema, documentar e preparar os cenários:

| Cenário | Configuração | Observar |
| --- | --- | --- |
| Normal | Ambos os backends saudáveis | Throughput, latência total p50/p95/p99 e distribuição de chamadas. |
| Pico | Aumentar concorrência progressivamente | Saturação, fila, taxa de erro e crescimento de p99. |
| Primário lento/timeout | Atraso acima do timeout no backend prioritário | Prazo total, tentativas, fallback e erros devolvidos. |
| Primário com `429`/`5xx` | Falhas configuráveis no prioritário | Classificação de falhas, backoff, ausência de retry storm e recuperação via secundário. |
| Ambos indisponíveis | Falhas nos dois backends | Resposta consistente, limite de tentativas e proteção contra carga amplificada. |

Não há critério numérico de aprovação porque o problema não define SLO, RPS ou capacidade dos provedores. Para produção, estabelecer limites por cenário antes do teste e aprovar somente se p95/p99, taxa de erro, custo e taxa de fallback ficarem dentro desses limites.

## 6. Recap

- **Visão geral:** gateway HTTP stateless com adapters de backend, router de prioridade configurável e executor central de resiliência. O cliente recebe um contrato único e metadados da decisão de roteamento.
- **O que o MVP garante:** geração por dois backends simulados, timeout, retry limitado com jitter, fallback, health check e métricas essenciais por backend.
- **Limitações e SPOFs:** sem autenticação, cache, streaming, circuit breaker, estado compartilhado ou alta disponibilidade de métricas. Se ambos os provedores falharem, a requisição falha de forma controlada.
- **Próximas evoluções:** circuit breaker, rate limit por cliente/backend, métricas centralizadas, streaming com TTFT, aliases por caso de uso, cache com política explícita e roteamento adaptativo baseado em dados suficientes.

## Referências de decisão

- [Amazon Builders’ Library — Timeouts, retries, and backoff with jitter](https://aws.amazon.com/pt/builders-library/timeouts-retries-and-backoff-with-jitter/): fundamento para timeout, tentativas limitadas, backoff, jitter e prevenção de amplificação de carga.
- [RouterBench (2024)](https://arxiv.org/abs/2403.12031) e [LLMRouterBench (ACL 2026)](https://aclanthology.org/2026.findings-acl.1881/): contexto para avaliar roteadores contra baselines. Esses trabalhos tratam sobretudo seleção de modelos por qualidade/custo, não demonstram uma política ótima de failover entre APIs de provedores.
