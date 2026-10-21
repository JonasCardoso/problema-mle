# Model Gateway

Gateway HTTP para acesso uniforme a múltiplos provedores de modelos.

## Estrutura

```text
app/
  __init__.py
  main.py       # ponto de entrada da aplicação
  backends.py   # interface e provedores simulados
  config.py     # configuração do processo
  contracts.py  # modelos e erros do gateway
  router.py     # política de prioridade
  resilience.py # timeout, retry e fallback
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

As configurações listadas no `.env.example` são obrigatórias. A aplicação deve falhar ao iniciar
quando alguma delas estiver ausente ou inválida. O comando de execução e o contrato da API serão
documentados junto com a implementação das rotas.

