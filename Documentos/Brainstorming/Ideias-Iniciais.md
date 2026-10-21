## 1. Pontos para o brainstorming

### A. Políticas de roteamento para resiliência

**Problema considerado:** ter o endpoint de geração disponível quando um provedor apresentar algum tipo de problema, seja ele o timeout, rate limit (`429`) ou erro de servidor (`5xx`). Neste contexto, roteamento significa escolher ou trocar o provedor para atender à mesma requisição, importante que isso é diferente de selecionar um modelo por consulta para otimizar qualidade ou custo,a prioridade é manter funcional.

#### 1. Prioridade configurável com fallback

- **Como funciona:** tenta os provedores em uma ordem configurada. Se o provedor atual falhar com um erro considerado recuperável, tenta o próximo, respeitando o limite total de tentativas e o prazo da requisição.
- **Quando ajuda:** quando existe um provedor padrão preferido e o objetivo principal é manter o serviço funcionando durante falhas transitórias ou indisponibilidade desse provedor.
- **Como pode falhar:** todo o tráfego saudável se concentra no primário, uma falha lenta pode atrasar o fallback até o timeout, os provedores podem ter limites de taxa ou capacidades diferentes.
- **Complexidade:** baixa, pois é determinística e fácil de explicar, observar e testar com provedores simulados.
- **Trade-off:** simples e previsivel, não distribuição uniforme nem latência mínima em condições normais.

#### 2. Weighted round-robin com fallback

- **Como funciona:** distribui as requisições entre provedores saudáveis segundo pesos configurados (por exemplo, 70/30). Fallback continua necessário se o provedor sorteado falhar.
- **Quando ajuda:** quando se quer repartir carga, respeitar capacidades ou controlar a proporção de uso entre provedores.
- **Como pode falhar:** pesos estáticos não detectam degradação, uma requisição ainda pode ser enviada a um provedor com problemas. Mudanças de capacidade ou cotas tornam os pesos inadequados até serem atualizados.
- **Complexidade:** média, pois necessita de configuração e contagem/distribuição coerente, além de critérios de saúde e fallback.
- **Trade-off:** distribui tráfego previsivelmente, mas não é por si só um mecanismo de resiliência nem responde ao estado em tempo real.

#### 3. Menor latência recente com fallback

- **Como funciona:** escolhe entre provedores elegíveis usando medições recentes de latência, pode combinar latência com taxa de erro e um mecanismo para testar novamente provedores degradados.
- **Quando ajuda:** quando latência é um objetivo importante, há volume de chamadas suficiente para estimativas úteis e o estado dos provedores varia ao longo do tempo.
- **Como pode falhar:** amostras pequenas ou picos transitórios podem causar decisões ruidosas, o roteador pode evitar indefinidamente um provedor recuperado se não houver sondagem, medições locais podem divergir entre réplicas do gateway.
- **Complexidade:** alta, pois requer janela ou decaimento das métricas, política de elegibilidade, tratamento de cold start e exploração/sondagem, em múltiplas réplicas, requer aceitar ou coordenar estado local.
- **Trade-off:** pode reagir à degradação, mas aumenta a complexidade e não substitui timeout, fallback nem limites de tentativas.

#### Comparação resumida

| Política | Objetivo principal | Falha característica | Complexidade |
| --- | --- | --- | --- |
| Prioridade + fallback | Continuidade simples e previsível | Concentração no primário e espera pelo timeout | Baixa |
| Weighted round-robin + fallback | Distribuição conforme capacidades/pesos | Pesos não reagem à degradação | Média |
| Menor latência recente + fallback | Adaptar a escolha ao desempenho observado | Ruído, estado e recuperação mal detectada | Alta |

**Nota:** round-robin e escolha por latência são estratégias de seleção/distribuição, então nenhuma garante recuperação sem uma ação explícita de fallback. Fallback trata falha de uma tentativa ao mudar de provedor. Retry repete a tentativa, normalmente no mesmo provedor. São mecanismos distintos e podem ser combinados, mas suas tentativas precisam compartilhar um limite global por requisição.

### B. Retry, timeout e prevenção de amplificação

- Configurar timeout para cada chamada remota e um prazo total para a requisição do cliente, para que tentativas sucessivas não excedam o orçamento de latência.
- Limitar retries e evitar que mais de uma camada (por exemplo, SDK e gateway) faça retries independentes sem coordenação. Retries ilimitados ou sincronizados podem aumentar a carga justamente quando o provedor está degradado.
- Quando retry for apropriado, usar backoff exponencial com jitter e limite máximo de tentativas/tempo. Não repetir indiscriminadamente erros permanentes, distinguir a política para timeout, `429` e `5xx` ao definir o fluxo de implementação.
- Requisições de geração podem ter custo e efeitos não determinísticos, um timeout não prova que o provedor não processou a chamada. Considerar esse custo e a possibilidade de resposta duplicada ao decidir repetir em outro provedor.
- Ainda a decidir no System Design: timeout por tentativa, prazo total, número de tentativas, classificação de erros recuperáveis e comportamento perante `Retry-After`. Os valores devem ser configuráveis e validados com o orçamento de latência do endpoint.

### C. Protótipo

**Escolha inicial: prioridade configurável com fallback limitado.** O problema pede ao menos dois backends, timeout, retry com backoff, fallback e teste automatizado de fallback. A prioridade configurável fornece um caminho determinístico para demonstrar esse requisito dentro de 3–4 horas. Limitar tentativas e respeitar um prazo total reduz o risco de uma falha lenta consumir indefinidamente os recursos do gateway.

A hipótese a validar no protótipo é que o fallback recupera as falhas simuladas sem ultrapassar o prazo escolhido, métricas relevantes incluem latência por backend, erros, tentativas e frequência de fallback.

## 2. Fundamentação e limites da evidência

As referências abaixo foram mantidas por sua relevância para esta etapa. A Builders’ Library fundamenta princípios operacionais de resiliência; os trabalhos de roteamento contextualizam avaliação e seleção de modelos, mas não comparam diretamente estratégias de failover entre APIs de provedores. Essa distinção evita atribuir à literatura uma conclusão que ela não avaliou.

### Confiabilidade: timeout, retry e backoff

1. **Amazon Builders’ Library — “Timeouts, retries, and backoff with jitter”.** Orientação de engenharia operacional da AWS sobre definição de timeouts, retries, backoff e jitter. Explica como retries podem aumentar a carga durante uma sobrecarga e como tentativas sincronizadas podem criar picos. Fundamenta os princípios da seção B, mas não fornece valores universais para este problema nem compara as três políticas de roteamento. [Artigo](https://aws.amazon.com/pt/builders-library/timeouts-retries-and-backoff-with-jitter/).

### Roteamento de LLMs: contexto e avaliação, não evidência de failover

2. **RouterBench — Hu et al. (2024), preprint arXiv.** Apresenta benchmark e análise de sistemas de roteamento multi-LLM, com foco em seleção de modelos e trade-offs de desempenho/custo. Reforça a importância de avaliação comparável; não determina uma ordem ótima de failover entre APIs de provedores. [Artigo](https://arxiv.org/abs/2403.12031).
3. **LLMRouterBench — Li et al. (Findings of ACL 2026), artigo revisado por pares.** Avalia métodos de roteamento sob benchmarks unificados; o resumo relata que vários métodos têm desempenho semelhante a baselines simples e que ainda há uma lacuna para o oráculo. Isso recomenda medir ganhos antes de adotar um roteador sofisticado. O escopo é seleção de modelos por consulta, não failover entre provedores. [Artigo e resumo](https://aclanthology.org/2026.findings-acl.1881/).

### Método para tomar e validar a decisão

- **Achado da literatura:** registrar somente o que a fonte efetivamente avalia ou recomenda, respeitando população, sistema, métricas e limitações do estudo.
- **Inferência para o problema:** explicar por que o princípio é relevante ao gateway, sem ampliar o resultado para um contexto que a fonte não mediu.
- **Escolha de engenharia:** marcar explicitamente decisões ditadas pelo escopo (como prioridade com fallback), em vez de atribuí-las à literatura.
- **Validação empírica:** simular sucesso, timeout, `429` e `5xx` nos provedores, observar latência, erros, tentativas e fallbacks, comparar políticas apenas se houver tempo e carga representativa. Resultados do fake provider demonstram o comportamento implementado, não desempenho de produção nem superioridade universal.

## 3. Próxima etapa

Levar as pré decisões e os pontos ainda em aberto para o documento de System Design. Definir ali contrato de erro, orçamento de timeout, limite global de tentativas, classificação de erros, métricas e cenários de teste. Circuit breaker e distribuição adaptativa ficam como opções futuras.
