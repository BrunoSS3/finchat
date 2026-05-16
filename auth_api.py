import os
import random
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import jwt
from dotenv import load_dotenv
from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr, Field
from pymongo import MongoClient

load_dotenv()

router = APIRouter(tags=["auth"])

JWT_SECRET = os.getenv("JWT_SECRET", "troque-este-segredo")
JWT_EXPIRATION_MINUTES = int(os.getenv("JWT_EXPIRATION_MINUTES", "1440"))
MONGO_URI = os.getenv("MONGO_URI")

_mongo_client = MongoClient(MONGO_URI) if MONGO_URI else None
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class UsuarioRegistro(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    nome: str | None = Field(default=None, min_length=1)
    email: EmailStr
    senha: str = Field(min_length=6)


class UsuarioLogin(BaseModel):
    email: EmailStr
    senha: str


class EmailPayload(BaseModel):
    email: EmailStr


class ResetPasswordPayload(BaseModel):
    token: str
    nova_senha: str = Field(min_length=6)


def get_db():
    if _mongo_client is None:
        raise HTTPException(status_code=500, detail="MONGO_URI nao configurado.")
    return _mongo_client.Finchat


def normalize_email(email: str) -> str:
    return email.lower().strip()


def create_access_token(email: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRATION_MINUTES)
    payload = {"sub": normalize_email(email), "exp": expires}
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def decode_token(token: str) -> str:
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expirado.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Token invalido.")

    email = payload.get("sub")
    if not email:
        raise HTTPException(status_code=401, detail="Token invalido.")
    return normalize_email(email)


def get_email_from_authorization(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token nao fornecido.")
    return decode_token(authorization.replace("Bearer ", "", 1))


def get_current_user(email: str = Depends(get_email_from_authorization)):
    usuario = get_db().usuarios.find_one({"email": email})
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario nao encontrado.")
    return usuario


def public_user(usuario: dict) -> dict:
    return {
        "id": str(usuario["_id"]),
        "nome": usuario.get("nome") or usuario.get("name") or "Usuario",
        "name": usuario.get("nome") or usuario.get("name") or "Usuario",
        "email": usuario["email"],
        "avatar": usuario.get("avatar_url", "/frontend/app/avatar_do_usuario.jpg"),
        "telegram_vinculado": bool(usuario.get("telegram_id")),
    }


def send_email_background(to_email: str, subject: str, body: str) -> None:
    host = os.getenv("MAIL_SERVER")
    username = os.getenv("MAIL_USERNAME")
    password = os.getenv("MAIL_PASSWORD")
    from_email = os.getenv("MAIL_FROM") or username
    port = int(os.getenv("MAIL_PORT", "587"))

    if not all([host, username, password, from_email]):
        print(f"[email skipped] {subject} -> {to_email}: {body}")
        return

    message = EmailMessage()
    message["From"] = from_email
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)

    with smtplib.SMTP(host, port) as smtp:
        smtp.starttls()
        smtp.login(username, password)
        smtp.send_message(message)


@router.get("/")
def home():
    return {"mensagem": "FinChat API online."}


@router.post("/register", status_code=201)
async def registrar_usuario(dados: UsuarioRegistro, background_tasks: BackgroundTasks):
    db = get_db()
    email = normalize_email(dados.email)
    nome = (dados.name or dados.nome or "Usuario").strip()

    if db.usuarios.find_one({"email": email}):
        raise HTTPException(status_code=400, detail="E-mail ja cadastrado.")

    codigo_verificacao = str(random.randint(100000, 999999))
    db.usuarios.insert_one(
        {
            "nome": nome,
            "email": email,
            "senha_hash": pwd_context.hash(dados.senha.strip()),
            "codigo_verificacao": codigo_verificacao,
            "telegram_id": None,
            "email_verificado": False,
            "criado_em": datetime.now(timezone.utc),
        }
    )

    body = (
        "Bem-vindo ao FinChat!\n\n"
        "Para vincular sua conta ao Telegram, envie este comando para o bot:\n"
        f"/vincular {codigo_verificacao}\n"
    )
    background_tasks.add_task(send_email_background, email, "FinChat - Codigo de vinculacao", body)
    return {"mensagem": "Usuario criado. Verifique seu e-mail para vincular o Telegram."}


@router.post("/login")
def login_usuario(dados: UsuarioLogin):
    usuario = get_db().usuarios.find_one({"email": normalize_email(dados.email)})
    if not usuario or not pwd_context.verify(dados.senha.strip(), usuario.get("senha_hash", "")):
        raise HTTPException(status_code=401, detail="E-mail ou senha incorretos.")

    token = create_access_token(usuario["email"])
    return {
        "mensagem": "Login realizado com sucesso.",
        "token": token,
        "access_token": token,
        "token_type": "bearer",
    }


@router.get("/verify-token")
def verify_token(usuario: dict = Depends(get_current_user)):
    return {"ok": True, "usuario": public_user(usuario)}


@router.get("/me")
def me(usuario: dict = Depends(get_current_user)):
    return public_user(usuario)


@router.post("/logout")
def logout():
    return {"mensagem": "Logout realizado."}


@router.post("/gerar-codigo-telegram")
def gerar_codigo_telegram(background_tasks: BackgroundTasks, usuario: dict = Depends(get_current_user)):
    db = get_db()
    codigo = str(random.randint(100000, 999999))
    db.usuarios.update_one(
        {"_id": usuario["_id"]},
        {"$set": {"codigo_verificacao": codigo, "email_verificado": False}},
    )

    body = f"Seu novo codigo para vincular o Telegram e: /vincular {codigo}"
    background_tasks.add_task(send_email_background, usuario["email"], "FinChat - Novo codigo Telegram", body)
    return {"mensagem": "Novo codigo gerado."}


@router.post("/forgot-password")
def forgot_password(payload: EmailPayload, background_tasks: BackgroundTasks):
    db = get_db()
    email = normalize_email(payload.email)
    usuario = db.usuarios.find_one({"email": email})
    if usuario:
        token = secrets.token_urlsafe(32)
        expires = datetime.now(timezone.utc) + timedelta(hours=1)
        db.usuarios.update_one(
            {"_id": usuario["_id"]},
            {"$set": {"reset_token": token, "reset_token_expira_em": expires}},
        )
        base_url = os.getenv("FRONTEND_BASE_URL", "http://127.0.0.1:5500/frontend/login")
        body = f"Use este link para redefinir sua senha: {base_url}/resetar-senha.html?token={token}"
        background_tasks.add_task(send_email_background, email, "FinChat - Redefinir senha", body)

    return {"mensagem": "Se o e-mail existir, enviaremos as instrucoes de redefinicao."}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordPayload):
    db = get_db()
    usuario = db.usuarios.find_one({"reset_token": payload.token})
    if not usuario:
        raise HTTPException(status_code=400, detail="Token invalido.")

    expires = usuario.get("reset_token_expira_em")
    if expires and expires.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="Token expirado.")

    db.usuarios.update_one(
        {"_id": usuario["_id"]},
        {
            "$set": {"senha_hash": pwd_context.hash(payload.nova_senha.strip())},
            "$unset": {"reset_token": "", "reset_token_expira_em": ""},
        },
    )
    return {"mensagem": "Senha redefinida com sucesso."}
