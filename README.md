# FinChat

FinChat e uma aplicacao de controle financeiro com painel web, API em FastAPI, MongoDB e integracao com bot do Telegram. O projeto permite cadastrar receitas, despesas, metas financeiras e categorias personalizadas.

## Funcionalidades

- Cadastro e login com JWT
- Dashboard com saldo, receitas, despesas e graficos
- Lancamentos financeiros manuais
- Metas financeiras
- Categorias personalizadas de receita
- Integracao com Telegram para registrar gastos/receitas por texto ou foto
- Extracao de dados com Gemini, quando configurado

## Tecnologias

- Python
- FastAPI
- MongoDB
- PyMongo
- JWT
- Telegram Bot API
- Google Gemini API
- HTML, CSS e JavaScript
- Chart.js e Lucide Icons

## Como Rodar

Clone o repositorio e entre na pasta do projeto:

```bash
git clone https://github.com/BrunoSS3/finchat
cd finchat
```

Crie e ative um ambiente virtual:

```bash
python -m venv .venv
```

No Windows:

```bash
.venv\Scripts\activate
```

Instale as dependencias:

```bash
pip install -r requirements.txt
```

Copie o arquivo de exemplo de variaveis de ambiente:

```bash
copy .env.example .env
```

Preencha o `.env` com suas credenciais locais.

Inicie a API:

```bash
uvicorn main:app --reload
```

A API ficara disponivel em:

```text
http://127.0.0.1:8000
```

Para acessar o frontend, abra `frontend/login/login.html` no navegador ou sirva a pasta com um servidor local.

## Variaveis de Ambiente

Crie um arquivo `.env` baseado no `.env.example`.

```env
MONGO_URI=
JWT_SECRET=finchat-dev-secret
JWT_EXPIRATION_MINUTES=1440
TELEGRAM_TOKEN=
GEMINI_API_KEY=
MAIL_SERVER=
MAIL_USERNAME=
MAIL_PASSWORD=
MAIL_FROM=
```

Como preencher:

- `MONGO_URI`: link de conexao do seu banco MongoDB.
- `JWT_SECRET`: ja vem preenchido para desenvolvimento local.
- `JWT_EXPIRATION_MINUTES`: ja vem preenchido com 1 dia.
- `TELEGRAM_TOKEN`: opcional. Preencha apenas se for usar o bot do Telegram.
- `GEMINI_API_KEY`: opcional. Preencha apenas se for usar leitura por IA.
- `MAIL_SERVER`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM`: opcionais. Preencha apenas se for usar envio de e-mail.

Observacao: para o projeto ficar funcional de verdade, preencha pelo menos `MONGO_URI`, `TELEGRAM_TOKEN` e `GEMINI_API_KEY`. Sem o MongoDB a API nao salva dados; sem Telegram e Gemini o bot nao registra transacoes por mensagem ou foto.

## Estrutura

```text
finchat/
  main.py
  auth_api.py
  finance_api.py
  requirements.txt
  .env.example
  frontend/
    app/
    login/
```
