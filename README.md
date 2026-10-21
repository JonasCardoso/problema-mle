# Model Gateway

Gateway HTTP para acesso uniforme a múltiplos provedores de modelos.

## Estrutura

```text
app/
  __init__.py
  main.py       # ponto de entrada da aplicação
tests/
  __init__.py
requirements.txt
.env.example
```

## Ambiente local

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

O comando de execução e o contrato da API serão documentados junto com a implementação das rotas.

