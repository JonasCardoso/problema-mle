# Template: Framework de System Design

## 1 Requisitos
*A regra de ouro: nunca comece a desenhar antes de definir as regras e limites do sistema. Isso garante que você está resolvendo o problema certo.*

* **Funcionais:** 
  *(O que o sistema PRECISA fazer. Pense na perspectiva do usuário ou de quem consome a aplicação. Qual é a funcionalidade fim?)*
  * [ ] Funcionalidade 1: `[Descreva a ação, ex: O usuário pode favoritar um produto]`
  * [ ] Funcionalidade 2: `[Descreva a ação]`

* **Não Funcionais:** 
  *(As restrições técnicas, métricas de qualidade e comportamento do sistema sob pressão.)*
  * [ ] **Escala/Volume:** `[Ex: Quantos DAU (Daily Active Users)? Quantos GB/TB de dados por dia?]`
  * [ ] **Latência:** `[Ex: O sistema precisa responder em tempo real (< 100ms) ou pode ser processamento em lote?]`
  * [ ] **Disponibilidade:** `[Ex: O sistema aceita ficar fora do ar? Pode ter consistência eventual ou precisa ser fortemente consistente?]`

---

## 2 Entidades
*Não tente desenhar um diagrama de banco de dados perfeito. Foque nos "atores" e "objetos" principais que o sistema vai guardar e transacionar, e entenda o peso deles.*

* **[Nome da Entidade 1]** (Ex: `Usuário`): 
  * *Atributos principais:* `[id, nome, email]`
  * *Volume estimado:* `[Ex: 10 milhões de registros]`
* **[Nome da Entidade 2]** (Ex: `Transação`): 
  * *Atributos principais:* `[id, valor, timestamp, status]`
  * *Volume estimado:* `[Ex: 5000 inserções por segundo]`

---

## 3️ API ou Interface
*Como o mundo externo fala com o seu sistema? Defina os contratos de comunicação para alinhar as expectativas de entrada e saída.*

* **[REST / gRPC / GraphQL / Evento]** `[Nome do Endpoint ou Tópico]`
  * *Request/Payload:* `[O que o cliente envia]`
  * *Response:* `[O que o sistema devolve]`
  * *Objetivo:* `[Para que serve essa rota/evento?]`

---

## O Loop (Design e Escalabilidade)
*ATENÇÃO: Não desenhe tudo de uma vez! Pegue UM requisito funcional do Passo 1, passe pelo Passo 4 (Caminho Feliz) e Passo 5 (Escala) para ele. Depois, feche e vá para o próximo requisito.*

###  Foco Atual: [Nome do Requisito / Funcionalidade]

* **4 High-level design (O Caminho Feliz):**
  *(Como os componentes se conectam para fazer o básico funcionar? Pense no fluxo de caixinhas: Cliente ➔ Gateway ➔ Serviço ➔ Banco de Dados.)*
  * **Fluxo:** `[Descreva o caminho do dado na arquitetura inicial]`

* **5 Deep Dive (Gargalos e Escala):**
  *(Olhe para os Requisitos Não Funcionais. Onde essa arquitetura básica vai quebrar se receber o tráfego máximo? É aqui que você mostra senioridade.)*
  * **Problema Identificado:** `[Ex: O banco de dados vai travar com tantas leituras]`
  * **Solução Adicionada:** `[Ex: Inserir um Redis entre o Serviço e o Banco]`
  * **Trade-offs:** `[Ex: Ganhamos velocidade, mas teremos que lidar com a invalidação do cache e consistência eventual]`

*(Copie e cole a seção do Loop acima para cada funcionalidade principal do seu sistema)*

---

## 6 Recap
*Hora de amarrar as pontas, revisar a arquitetura final e, principalmente, apontar as dívidas técnicas assumidas.*

* **Visão Geral:** `[Resumo de 2 linhas sobre a arquitetura que foi construída]`
* **O que foi garantido:** `[Quais requisitos do passo 1 foram totalmente atendidos?]`
* **Gargalos Remanescentes (SPOFs):** `[Tem algum Ponto Único de Falha que ficou sem tratamento? Ex: "Se o Kafka cair, a ingestão para"]`
* **O que ficou de fora (Futuro):** `[O que você faria se tivesse mais tempo/orçamento? Ex: Monitoramento, CI/CD, particionamento global de dados]`