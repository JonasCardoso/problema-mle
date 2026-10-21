# Deploy com Komodo

O GitHub Actions constrói e publica a imagem no GHCR. O Komodo executa essa imagem em dois
Stacks, um para desenvolvimento e outro para produção. O workflow dispara o Stack correto
pela API do Komodo depois que os testes e o build da imagem terminam.

## Fluxo

```text
push em develop ──> imagem :develop ──> Stack problema-mle-dev
push em master  ──> imagem :latest  ──> Stack problema-mle-prod
```

Pull Requests executam testes e build, mas não publicam imagem nem fazem deploy.

## Pré-requisitos

1. Um servidor Docker com o Periphery conectado ao Komodo Core.
2. O pacote privado `ghcr.io/jonascardoso/problema-mle`.
3. Uma conta de registry, `JonasCardoso` para meu caso, para `ghcr.io`, com permissão de leitura do pacote.
4. Um runner GitHub Actions `self-hosted` com acesso a `http://localhost:9120` ou servidor de sua preferência.
5. Os secrets `KOMODO_API_KEY` e `KOMODO_API_SECRET` configurados no repositório.

## Repositórios no Komodo

Crie os dois recursos **Repo** abaixo. Eles fornecem o arquivo `compose.komodo.yaml` e o
`.env` usado pelo Stack.

| Recurso | Repositório | Branch | Variáveis de aplicação |
| --- | --- | --- | --- |
| `problema-mle-dev` | `JonasCardoso/problema-mle` | `develop` | `BACKENDS`, timeouts, tentativas e configurações dos providers |
| `problema-mle-prod` | `JonasCardoso/problema-mle` | `master` | `BACKENDS`, timeouts, tentativas e configurações dos providers |

Em cada Repo, configure `server = "Local"`, `builder = "Local"`, `git_https = false` e a
conta GitHub, o meu caso é `JonasCardoso`.

## Variáveis de ambiente nas Stacks

Acesse **Stacks → `problema-mle-dev`** e cole o conteúdo abaixo na aba **Environment
Variables / .env**:

```ini
# Configurações do Komodo / Docker Compose
IMAGE_TAG=develop
PORT=8001

# Configurações obrigatórias da aplicação
BACKENDS=provider_a,provider_b
REQUEST_TIMEOUT_SECONDS=2
REQUEST_DEADLINE_SECONDS=5
MAX_ATTEMPTS=3
PROVIDER_A_LATENCY_MS=100
PROVIDER_A_FAILURE_MODE=none
PROVIDER_B_LATENCY_MS=150
PROVIDER_B_FAILURE_MODE=none
```

### Stack de produção

Faça o mesmo em **Stacks → `problema-mle-prod`**, alterando apenas as duas primeiras
variáveis:

```ini
IMAGE_TAG=latest
PORT=8000

BACKENDS=provider_a,provider_b
REQUEST_TIMEOUT_SECONDS=2
REQUEST_DEADLINE_SECONDS=5
MAX_ATTEMPTS=3
PROVIDER_A_LATENCY_MS=100
PROVIDER_A_FAILURE_MODE=none
PROVIDER_B_LATENCY_MS=150
PROVIDER_B_FAILURE_MODE=none
```

Após salvar, clique em **Deploy**. A aplicação inicia na porta `8001` no
desenvolvimento e `8000` na produção.

## Como o workflow dispara o deploy

Em um push para `develop`, o job `deploy-development` roda no `self-hosted`, verifica
`http://localhost:9120` e chama `POST /execute/DeployStack` com `problema-mle-dev`.

Em um push para `master`, o job `deploy-production` faz a mesma operação para
`problema-mle-prod`.

Os dois jobs usam os secrets `KOMODO_API_KEY` e `KOMODO_API_SECRET` para acesso a plataforma KOMODO, com
`KOMODO_URL` para a URL da plataforma.

## Criar as credenciais

### Conta GitHub no Komodo

Em **Settings → Providers**, crie um provider **GitHub** para `github.com`. Use a sua conta
github adicionada ao repo e um token com acesso de leitura ao repositório privado
`JonasCardoso/problema-mle`. Se o Komodo também precisar puxar o pacote privado, inclua
`read:packages` no token. Selecione essa conta nos dois recursos **Repo**.

Para criar um PAT classic, acesse **GitHub → Settings → Developer settings → Personal access
tokens → Tokens (classic) → Generate new token (classic)**, defina nome e expiração, selecione
os escopos necessários e copie o token na hora.

### Conta do GHCR

Em **Settings → Providers → Registry Accounts**, crie uma conta para `ghcr.io`:

- domínio: `ghcr.io`,
- token/senha: PAT classic com `read:packages`,
- identificador: seu usuário github.

Essa conta permite que os Stacks baixem `ghcr.io/jonascardoso/problema-mle`. O token deve ser
armazenado somente no Komodo.

### API key e secret do Komodo

No Komodo, entre com um usuário que possa executar os dois Stacks, abra **Account / API Keys**
, clique em **Create API Key**, dê um nome como `github-actions-deploy` e copie o **API Key** 
e o **API Secret** exibidos.

No GitHub, abra **Settings → Secrets and variables → Actions → New repository secret** e crie:

| Secret | Valor |
| --- | --- |
| `KOMODO_URL` | URL base acessível pelo runner, por exemplo `http://localhost:1234` |
| `KOMODO_API_KEY` | API Key gerada no Komodo |
| `KOMODO_API_SECRET` | API Secret gerada no Komodo |

O workflow usa esses secrets nos jobs de deploy.

### GITHUB_TOKEN e publicação no GHCR

O job de build usa o `GITHUB_TOKEN` automático do GitHub, com `packages: write` declarado no
workflow. Mantenha o pacote como **Private** e confirme que ele está associado ao repositório.

Para login manual no GHCR ou para uma conta externa, crie um PAT classic no mesmo caminho do
GitHub e use `write:packages` para publicar ou `read:packages` para baixar. Use
`delete:packages` somente quando precisar apagar versões.

## Operação e rollback

O `destroy_before_deploy = true` recria o container durante o deploy. Confirme o health check
e os logs após cada execução. O workflow também publica uma tag com o SHA do commit, para
rollback, altere temporariamente `IMAGE_TAG` no Stack para o SHA desejado e faça o deploy
novamente.

## Referências

- [Komodo: Docker Compose Stacks](https://komo.do/docs/deploy/compose)
- [Komodo: Containers e registry privado](https://komo.do/docs/deploy/containers)
- [Komodo: Webhooks](https://komo.do/docs/automate/webhooks)
- [GitHub: permissões do GitHub Packages](https://docs.github.com/en/packages/learn-github-packages/about-permissions-for-github-packages)
- [GitHub: tokens classic](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)
