# Finchat Backend - Node.js

Backend de autenticação para o projeto Finchat usando Node.js, Express e MongoDB.

## Instalação

```powershell
cd backend
npm install
```

## Configuração

Crie um arquivo `.env` na pasta `backend` com:

```
MONGO_URI=sua_connection_string_mongodb
PORT=5000
```

## Executar

```powershell
# Modo desenvolvimento (com auto-reload)
npm run dev

# Modo produção
npm start
```

O servidor estará disponível em `http://localhost:5000`

## Endpoints

### POST /cadastro
Criar nova conta de usuário

**Body:**
```json
{
  "nome": "Nome Completo",
  "email": "email@example.com",
  "senha": "senha123",
  "confirma_senha": "senha123"
}
```

### POST /login
Fazer login

**Body:**
```json
{
  "email": "email@example.com",
  "senha": "senha123"
}
```

**Response:**
```json
{
  "token": "uuid-token",
  "usuario": { ... },
  "lancamentos": [ ... ]
}
```

### GET /me
Obter dados do usuário autenticado

**Headers:**
```
Authorization: Bearer {token}
```

### GET /lancamentos
Obter lançamentos do usuário

**Headers:**
```
Authorization: Bearer {token}
```

### POST /logout
Fazer logout

**Headers:**
```
Authorization: Bearer {token}
```

## Páginas HTML

- `/` ou `/login.html` - Página de login
- `/cadastro.html` - Página de cadastro
- `/esqueceu-senha.html` - Página de recuperação de senha
