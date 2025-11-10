# auth_api.py
from fastapi import FastAPI, HTTPException
from pymongo import MongoClient
from passlib.context import CryptContext
from dotenv import load_dotenv
from pydantic import BaseModel
import os
import random
from fastapi import BackgroundTasks
from fastapi_mail import FastMail, MessageSchema, ConnectionConfig, MessageType
from fastapi.middleware.cors import CORSMiddleware
import jwt
from datetime import datetime, timedelta


JWT_SECRET = os.getenv("JWT_SECRET", "segredo-temporario")
JWT_EXPIRATION_MINUTES = 60

# 🔹 1. Carrega variáveis do .env (como MONGO_URI)
load_dotenv()

print("🔍 MONGO_URI carregado:", os.getenv("MONGO_URI"))



#1.5 CONFIGURACAO EMAIL

conf = ConnectionConfig(
    MAIL_USERNAME = os.getenv("MAIL_USERNAME"),
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD"),
    MAIL_FROM = os.getenv("MAIL_FROM"),
    MAIL_PORT = int(os.getenv("MAIL_PORT", 587)),
    MAIL_SERVER = os.getenv("MAIL_SERVER"),
    MAIL_STARTTLS = True,
    MAIL_SSL_TLS = False,
    USE_CREDENTIALS = True,
    VALIDATE_CERTS = True
)

# 🔹 2. Cria a aplicação FastAPI
app = FastAPI(title="FinChat Auth API", version="1.0")

app = FastAPI()

# Configuração do CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # libera para qualquer frontend (teste local)
    allow_credentials=True,
    allow_methods=["*"],  # permite GET, POST, PUT, DELETE, OPTIONS
    allow_headers=["*"],  # permite headers como Content-Type, Authorization
)


# 🔹 3. Conecta ao MongoDB
MONGO_URI = os.getenv("MONGO_URI")
if not MONGO_URI:
    print("❌ ERRO: variável MONGO_URI não encontrada no arquivo .env")

client = MongoClient(MONGO_URI)

try:
    client.admin.command("ping")
    print("✅ Conectado ao MongoDB com sucesso!")
except Exception as e:
    print("❌ Erro ao conectar ao MongoDB:", e)

# 🔹 4. Define o banco e a coleção
db = client.Finchat
usuarios_collection = db.usuarios

# 🔹 5. Configura o sistema de hash para senhas (bcrypt)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# 🔹 6. Modelo de dados para o corpo da requisição
class UsuarioRegistro(BaseModel):
    email: str
    senha: str


# 🔹 7. Rota inicial de teste
@app.get("/")
def home():
    """
    Teste rápido: verifica se a API está no ar.
    """
    return {"mensagem": "🚀 API de autenticação FinChat funcionando!"}


# 🔹 8. Registro de novo usuário
@app.post("/register")
async def registrar_usuario(dados: UsuarioRegistro, background_tasks: BackgroundTasks):
    email = dados.email.lower().strip()
    senha = dados.senha.strip()

    if usuarios_collection.find_one({"email": email}):
        raise HTTPException(status_code=400, detail="E-mail já cadastrado.")

    senha_hash = pwd_context.hash(senha)
    
    # GERA UM CÓDIGO DE 6 DÍGITOS
    codigo_verificacao = str(random.randint(100000, 999999))

    usuarios_collection.insert_one({
        "email": email,
        "senha_hash": senha_hash,
        "codigo_verificacao": codigo_verificacao, # Salva o código temporário
        "telegram_id": None, # Ainda não vinculado
        "email_verificado": False
    })

    # PREPARA O EMAIL
    message = MessageSchema(
        subject="FinChat - Seu Código de Vinculação",
        recipients=[email],
        body=f"""
        <h3>Bem-vindo ao FinChat!</h3>
        <p>Para conectar sua conta ao Telegram, envie o seguinte comando para o nosso bot:</p>
        <h2>/vincular {codigo_verificacao}</h2>
        <p>Este código é pessoal e serve para unir suas transações do Telegram com seu painel web.</p>
        """,
        subtype=MessageType.html
    )

    fm = FastMail(conf)
    background_tasks.add_task(fm.send_message, message)

    return {"mensagem": f"Usuário criado! Verifique seu email {email} para o código de vinculação."}

# 🔹 9. Login de usuário
class UsuarioLogin(BaseModel):
    email: str
    senha: str


@app.post("/login")
def login_usuario(dados: UsuarioLogin):
    email = dados.email.lower().strip()
    senha = dados.senha.strip()

    usuario = usuarios_collection.find_one({"email": email})
    if not usuario:
        raise HTTPException(status_code=401, detail="E-mail não encontrado.")

    if not pwd_context.verify(senha, usuario["senha_hash"]):
        raise HTTPException(status_code=401, detail="Senha incorreta.")
    
    if not usuario.get("email_verificado", False):
        raise HTTPException(status_code=403, detail="Conta ainda não verificada via Telegram.")

    # 🔐 Gerar token JWT
    payload = {
        "sub": email,
        "exp": datetime.utcnow() + timedelta(minutes=JWT_EXPIRATION_MINUTES)
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm="HS256")

    return {"mensagem": f"Login bem-sucedido! Bem-vindo, {email}.", "token": token}


# 🔹 10. (Opcional) Endpoint para listar usuários - apenas para debug
@app.get("/usuarios")
def listar_usuarios():
    """
    Lista todos os usuários cadastrados (sem senhas).
    ⚠️ Apenas para depuração — remova em produção!
    """
    usuarios = []
    for u in usuarios_collection.find({}, {"_id": 0, "email": 1}):
        usuarios.append(u)
    return {"usuarios": usuarios}


from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from datetime import datetime

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

@app.get("/me")
async def get_user_me(token: str = Depends(oauth2_scheme)):
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        email = payload.get("sub")

        if not email:
            raise HTTPException(status_code=401, detail="Token inválido")

        usuario = usuarios_collection.find_one({"email": email})
        if not usuario:
            raise HTTPException(status_code=404, detail="Usuário não encontrado")

        return {
            "nome": usuario.get("nome", "Usuário"),
            "email": usuario["email"],
            "avatar": usuario.get("avatar_url", "/app/avatar_do_usuario.jpg")
        }

    except JWTError:
        raise HTTPException(status_code=401, detail="Token expirado ou inválido")

