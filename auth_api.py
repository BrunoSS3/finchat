# auth_api.py
from fastapi import FastAPI, HTTPException
from pymongo import MongoClient
from passlib.context import CryptContext
from dotenv import load_dotenv
import os
from pydantic import BaseModel

load_dotenv()

print("🔍 MONGO_URI carregado:", os.getenv("MONGO_URI"))


app = FastAPI()

# Conectar ao Mongo
MONGO_URI = os.getenv("MONGO_URI")
if  not MONGO_URI:
    print('Sem mongo URI definida nas variáveis de ambiente. (.env)')

client = MongoClient(MONGO_URI)

try:
    client.admin.command('ping')
    print("✅ Conectado ao MongoDB com sucesso!")
except Exception as e:
    print("❌ Erro ao conectar ao MongoDB:", e)


db = client.Finchat
usuarios_collection = db.usuarios

# Configurar criptografia da senha
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

@app.get("/")
def home():
    return {"mensagem": "API de autenticação FinChat funcionando!"}



# Modelo de dados que o usuário envia
class UsuarioRegistro(BaseModel):
    email: str
    senha: str

@app.post("/register")
def registrar_usuario(dados: UsuarioRegistro):
    email = dados.email.lower().strip()
    senha = dados.senha.strip()

    # Verifica se o email já está cadastrado
    if usuarios_collection.find_one({"email": email}):
        raise HTTPException(status_code=400, detail="E-mail já cadastrado.")

    # Criptografa a senha
    senha_hash = pwd_context.hash(senha)

    # Insere no banco
    usuarios_collection.insert_one({
        "email": email,
        "senha_hash": senha_hash
    })

    return {"mensagem": f"Usuário {email} cadastrado com sucesso!"}
