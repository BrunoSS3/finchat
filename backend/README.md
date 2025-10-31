# Finchat Backend - Servidor de Autenticação

Backend Node.js + Express + MongoDB para o sistema Finchat.

## 🚀 Como Iniciar

### Opção 1: Usando o script PowerShell (Recomendado)
```powershell
powershell -ExecutionPolicy Bypass -File start.ps1
```

### Opção 2: Manualmente
```powershell
cd backend
node server.js
```

## 📋 Pré-requisitos

- Node.js 18+ instalado
- MongoDB Atlas configurado
- Arquivo `.env` configurado (veja abaixo)

## ⚙️ Configuração

Crie um arquivo `.env` na pasta `backend` com:

```env
MONGO_URI=mongodb+srv://usuario:senha@cluster.mongodb.net/?appName=Cluster0
PORT=5000
```

## 📦 Instalação de Dependências

```powershell
npm install
```

## 🔍 Endpoints Disponíveis

### Autenticação
- `POST /cadastro` - Criar nova conta
- `POST /login` - Fazer login
- `POST /logout` - Fazer logout
- `GET /me` - Obter dados do usuário autenticado

### Lançamentos
- `GET /lancamentos` - Obter lançamentos do usuário

### Páginas
- `GET /` - Página de login
- `GET /login.html` - Página de login
- `GET /cadastro.html` - Página de cadastro

### Utilitários
- `GET /health` - Health check do servidor

## 🔐 Segurança

- Senhas são hasheadas com bcrypt
- Tokens de sessão (UUID v4) com expiração de 7 dias
- CORS habilitado
- Trust proxy configurado para uso com load balancers

## 📝 Status

✅ Servidor rodando em: http://localhost:5000
✅ Conectado ao MongoDB Atlas
