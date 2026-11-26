# Model Gateway

Gateway HTTP para acesso uniforme a dois provedores simulados de modelos. O gateway escolhe o
backend pela ordem configurada, controla timeout e retry e troca de provedor quando necessário.

## Requisitos

- Python 3.11 ou superior
- Ambiente virtual recomendado

## Instalação

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edite o `.env` local. Todos os campos são obrigatórios, a aplicação falha na inicialização se um
campo estiver ausente ou inválido.

```env
BACKENDS=provider_a,provider_b
REQUEST_TIMEOUT_SECONDS=2
REQUEST_DEADLINE_SECONDS=5
MAX_ATTEMPTS=3
PROVIDER_A_LATENCY_MS=100
PROVIDER_A_FAILURE_MODE=none
PROVIDER_B_LATENCY_MS=150
PROVIDER_B_FAILURE_MODE=none
```

`PROVIDER_A_FAILURE_MODE` e `PROVIDER_B_FAILURE_MODE` aceitam `none`, `429`, `5xx` ou `timeout`.

## Execução

```bash
source .venv/bin/activate
uvicorn app.main:app --reload
```

O serviço fica disponível em `http://127.0.0.1:8000`.

### Docker Compose

Com o `.env` preenchido:

```bash
docker compose up --build
```

O serviço fica disponível na mesma porta. Para encerrar e remover o container:

```bash
docker compose down
```

O Compose usa somente o `.env` local para as configurações obrigatórias. Esse arquivo não é
copiado para a imagem nem versionado.

Para execução local, preencha o `.env` a partir de `.env.example`:

```ini
IMAGE_TAG=develop
PORT=8001
BACKENDS=provider_a,provider_b
REQUEST_TIMEOUT_SECONDS=2
REQUEST_DEADLINE_SECONDS=5
MAX_ATTEMPTS=3
PROVIDER_A_LATENCY_MS=100
PROVIDER_A_FAILURE_MODE=none
PROVIDER_B_LATENCY_MS=150
PROVIDER_B_FAILURE_MODE=none
```

No Komodo, essas mesmas variáveis são configuradas na Stack. A Stack de desenvolvimento usa
`IMAGE_TAG=develop` e `PORT=8001`, a Stack de produção usa `IMAGE_TAG=latest` e `PORT=8000`.
Lembrando que são variáveis opcionais para deploy via Komodo.

O CI também executa `ruff check app tests` para verificar problemas de estilo e qualidade do
código.

### Publicação no GitHub Container Registry

O workflow `CI/CD` publica a imagem em `ghcr.io/jonascardoso/problema-mle` quando há push em
`develop` ou `master`. Pull Requests apenas validam o build local da imagem. A branch `master`
recebe a tag `latest`, `develop` recebe a tag `develop`. Em ambos os casos, a imagem também
recebe uma tag com o SHA do commit.

O pacote deve permanecer com visibilidade **Private** nas configurações de Packages do GitHub.
O workflow usa `GITHUB_TOKEN` com permissão `packages: write`, sem armazenar token pessoal no
repositório.

Em pushes para `develop` e `master`, um runner `self-hosted` chama a API local do Komodo para
disparar os Stacks de desenvolvimento e produção, respectivamente. O procedimento de deploy
no Komodo, incluindo a criação das contas GitHub/GHCR e dos secrets, está descrito em
[Documentos/Deploy/Komodo.md](Documentos/Deploy/Komodo.md).

## Documentação da API

FastAPI gera o contrato OpenAPI automaticamente:

- Swagger UI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- ReDoc: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)
- Schema OpenAPI: [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json)

### `POST /v1/generate`

```bash
curl -X POST http://127.0.0.1:8000/v1/generate \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"Explique o que é um model gateway."}'
```

Resposta:

```json
{
  "text": "Resposta gerada por provider_a: ...",
  "metadata": {
    "backend": "provider_a",
    "latency_ms": 101.2,
    "attempts": 1,
    "fallback": false,
    "request_id": "..."
  }
}
```

O campo `model` é opcional e, no MVP, aceita o alias `default`. O gateway não expõe os nomes dos
provedores como parte do request.

Erros usam o formato `{ "error": { "code", "message", "request_id" } }`. Requests inválidos
retornam `400`, quando todos os backends falham, o gateway retorna `503`, quando o prazo total
expira, retorna `504`.

### `GET /health`

```bash
curl http://127.0.0.1:8000/health
```

Verifica se o processo e a configuração foram carregados. Não chama os provedores externos.

### `GET /metrics`

```bash
curl http://127.0.0.1:8000/metrics
```

Expõe formato Prometheus com latência por backend, falhas por tipo, requisições por resultado e
transições de fallback. As métricas ficam em memória no MVP e são reiniciadas quando o processo
reinicia.

## Simulação de falhas

Para testar fallback, altere o `.env`:

```env
PROVIDER_A_FAILURE_MODE=429
PROVIDER_B_FAILURE_MODE=none
```

Reinicie o servidor e repita a chamada. A resposta deverá indicar `provider_b` e
`"fallback": true`.

Para simular erro de servidor ou timeout:

```env
PROVIDER_A_FAILURE_MODE=5xx
# ou
PROVIDER_A_FAILURE_MODE=timeout
```

O executor faz no máximo uma repetição para timeout e `5xx`, respeita o limite global de tentativas
e usa o próximo backend configurado. Para `429`, faz fallback sem repetir imediatamente no mesmo
backend.

## Testes

```bash
source .venv/bin/activate
python3 -m pytest -q
```

Os testes cobrem geração normal, fallback por `429`, falha de todos os backends, validação de
request e métricas.

## Documentos do projeto

- [Ideias iniciais](Documentos/Brainstorming/Ideias-Iniciais.md): comparação das políticas de roteamento e fundamentação da escolha de prioridade com fallback.
- [System Design](Documentos/Brainstorming/System-Design.md): requisitos, contrato da API, fluxo de resiliência, métricas, escalabilidade e plano de testes de carga.
- [Template de System Design](Documentos/Brainstorming/Template-System-Design.md): estrutura usada para organizar as decisões de arquitetura.
- [Arquitetura](ARCHITECTURE.md): fluxo, decisões de resiliência, escalabilidade, deploy e plano de teste de carga.

## Estrutura

```text
app/
  main.py       # aplicação FastAPI e rotas
  config.py     # configuração obrigatória do ambiente
  contracts.py  # modelos de request, response e erros
  backends.py   # interface e provedores simulados
  router.py     # política de prioridade
  errors.py     # classificação e decisão sobre erros
  resilience.py # timeout, retry e fallback
  metrics.py    # métricas Prometheus
tests/
  conftest.py
  test_gateway.py
```

O MVP não implementa autenticação, cache, circuit breaker ou streaming. TTFT ficou como melhoria para
um futuro próximo, a API atual mede a latência total da resposta.
