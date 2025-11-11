from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, Field
from typing import Optional, List
from pymongo import MongoClient
from bson import ObjectId
from dotenv import load_dotenv
from jose import jwt, JWTError
import os

load_dotenv()

JWT_SECRET = os.getenv("JWT_SECRET", "segredo-temporario")
MONGO_URI = os.getenv("MONGO_URI")

if not MONGO_URI:
    raise RuntimeError("MONGO_URI não está configurado no .env")

client = MongoClient(MONGO_URI)
db = client.Finchat
usuarios_collection = db.usuarios
lancamentos_collection = db.lancamentos

app = FastAPI(title="FinChat Finance API")

# CORS (mesma configuração do auth_api)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from fastapi import Header

def get_email_from_token(authorization: str = Header(None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token não fornecido")
    
    token = authorization.replace("Bearer ", "")
    
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        email: str = payload.get("sub")
        if email is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token inválido")
        return email
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expirado ou inválido")


class LancamentoIn(BaseModel):
    descricao: str = Field(...)
    valor: float = Field(...)
    tipo: str = Field(..., description="GASTO ou RECEITA")
    categoria: Optional[str] = None
    data: Optional[str] = None  # DD/MM/AAAA ou ISO


class LancamentoOut(BaseModel):
    id: str
    descricao: str
    valor: float
    tipo: str
    categoria: Optional[str]
    data: Optional[str]


@app.get("/lancamentos", response_model=List[LancamentoOut])
def listar_lancamentos(email: str = Depends(get_email_from_token)):
    usuario = usuarios_collection.find_one({"email": email})
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    user_id = usuario.get("_id")
    docs = lancamentos_collection.find({"id_usuario": user_id}).sort("data_lancamento", -1)
    result = []
    for d in docs:
        result.append(LancamentoOut(
            id=str(d.get("_id")),
            descricao=d.get("descricao"),
            valor=float(d.get("valor", 0)),
            tipo=d.get("tipo", d.get("tipo_transacao", "GASTO")),
            categoria=d.get("categoria"),
            data=d.get("data_lancamento") if isinstance(d.get("data_lancamento"), str) else None
        ))
    return result


@app.post("/lancamentos", status_code=201)
def criar_lancamento(payload: LancamentoIn, email: str = Depends(get_email_from_token)):
    usuario = usuarios_collection.find_one({"email": email})
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    tipo = payload.tipo.upper()
    if tipo not in ("GASTO", "RECEITA"):
        raise HTTPException(status_code=400, detail="tipo deve ser 'GASTO' ou 'RECEITA'")

    valor = float(payload.valor)
    # normalize sign: gastos negative, receitas positive
    if tipo == "GASTO" and valor > 0:
        valor = -valor
    if tipo == "RECEITA" and valor < 0:
        valor = abs(valor)

    doc = {
        "id_usuario": usuario.get("_id"),
        "descricao": payload.descricao,
        "valor": valor,
        "tipo": tipo,
        "categoria": payload.categoria or "OUTROS",
        "data_lancamento": payload.data or None
    }

    res = lancamentos_collection.insert_one(doc)
    return {"id": str(res.inserted_id)}


@app.get("/resumo")
def resumo(email: str = Depends(get_email_from_token)):
    usuario = usuarios_collection.find_one({"email": email})
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    user_id = usuario.get("_id")
    pipeline = [
        {"$match": {"id_usuario": user_id}},
        {"$group": {"_id": None, "saldo": {"$sum": "$valor"}, "receitas": {"$sum": {"$cond": [{"$gt": ["$valor", 0]}, "$valor", 0]}}, "despesas": {"$sum": {"$cond": [{"$lt": ["$valor", 0]}, "$valor", 0]}}}}
    ]
    agg = list(lancamentos_collection.aggregate(pipeline))
    if not agg:
        return {"saldo": 0.0, "receitas": 0.0, "despesas": 0.0}
    row = agg[0]
    return {"saldo": float(row.get("saldo", 0)), "receitas": float(row.get("receitas", 0)), "despesas": float(row.get("despesas", 0))}


@app.get("/categorias")
def categorias(email: str = Depends(get_email_from_token)):
    usuario = usuarios_collection.find_one({"email": email})
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    user_id = usuario.get("_id")
    pipeline = [
        {"$match": {"id_usuario": user_id, "valor": {"$lt": 0}}},
        {"$group": {"_id": "$categoria", "total": {"$sum": {"$abs": "$valor"}}}},
        {"$sort": {"total": -1}}
    ]

    agg = list(lancamentos_collection.aggregate(pipeline))
    result = [{"categoria": item["_id"], "total": float(item["total"])} for item in agg]
    return {"por_categoria": result}
