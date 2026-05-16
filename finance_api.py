from datetime import datetime, timedelta, timezone
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from auth_api import get_current_user, get_db

router = APIRouter(prefix="/finance", tags=["finance"])

FIXED_CATEGORIES = {
    "MORADIA": {"cor": "#C084FC", "icone": "home", "tipo": "GASTO"},
    "ALIMENTACAO": {"cor": "#FB923C", "icone": "utensils", "tipo": "GASTO"},
    "TRANSPORTE": {"cor": "#06B6D4", "icone": "bus", "tipo": "GASTO"},
    "LAZER": {"cor": "#FACC15", "icone": "gamepad-2", "tipo": "GASTO"},
    "SAUDE": {"cor": "#D94040", "icone": "heart-pulse", "tipo": "GASTO"},
    "OUTROS": {"cor": "#959494", "icone": "more-horizontal", "tipo": "GASTO"},
}


class LancamentoIn(BaseModel):
    descricao: str = Field(min_length=1)
    valor: float
    tipo: str
    categoria: Optional[str] = None
    data: Optional[str] = None
    data_lancamento: Optional[str] = None


class MetaIn(BaseModel):
    nome: str = Field(min_length=1)
    valor_alvo: float = Field(gt=0)
    valor_atual: float = 0
    data_limite: Optional[str] = None


class CategoriaIn(BaseModel):
    nome: str = Field(min_length=1)
    icone: str = "wallet"
    cor: str = "#34D399"
    tipo: str = "RECEITA"


def parse_date(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)

    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%Y %H:%M"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        raise HTTPException(status_code=400, detail="Data invalida.")


def serialize_date(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def normalize_category(nome: str | None, fallback: str = "OUTROS") -> str:
    nome = (nome or fallback).strip().upper()
    return nome or fallback


def serialize_lancamento(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "descricao": doc.get("descricao", ""),
        "valor": float(doc.get("valor", 0)),
        "tipo": doc.get("tipo", "GASTO"),
        "categoria": doc.get("categoria", "OUTROS"),
        "data_lancamento": serialize_date(doc.get("data_lancamento")),
        "data": serialize_date(doc.get("data_lancamento")),
    }


def serialize_meta(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "nome": doc.get("nome", ""),
        "valor_alvo": float(doc.get("valor_alvo", 0)),
        "valor_atual": float(doc.get("valor_atual", 0)),
        "data_limite": doc.get("data_limite"),
        "criado_em": serialize_date(doc.get("criado_em")),
    }


def period_match(periodo: str) -> dict:
    now = datetime.now(timezone.utc)
    if periodo in {"mes", "month"}:
        start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    elif periodo in {"semana", "week"}:
        start = now - timedelta(days=7)
    elif periodo in {"ano", "year"}:
        start = datetime(now.year, 1, 1, tzinfo=timezone.utc)
    else:
        return {}
    return {"data_lancamento": {"$gte": start}}


@router.get("/resumo")
def resumo(usuario: dict = Depends(get_current_user)):
    db = get_db()
    pipeline = [
        {"$match": {"id_usuario": usuario["_id"]}},
        {
            "$group": {
                "_id": None,
                "saldo": {"$sum": "$valor"},
                "receitas": {"$sum": {"$cond": [{"$gt": ["$valor", 0]}, "$valor", 0]}},
                "despesas": {"$sum": {"$cond": [{"$lt": ["$valor", 0]}, {"$abs": "$valor"}, 0]}},
            }
        },
    ]
    row = next(iter(db.lancamentos.aggregate(pipeline)), {})
    return {
        "saldo": float(row.get("saldo", 0)),
        "receitas": float(row.get("receitas", 0)),
        "despesas": float(row.get("despesas", 0)),
    }


@router.get("/lancamentos")
def listar_lancamentos(usuario: dict = Depends(get_current_user)):
    docs = get_db().lancamentos.find({"id_usuario": usuario["_id"]}).sort("data_lancamento", -1)
    return [serialize_lancamento(doc) for doc in docs]


@router.post("/lancamentos", status_code=201)
def criar_lancamento(payload: LancamentoIn, usuario: dict = Depends(get_current_user)):
    db = get_db()
    tipo = payload.tipo.upper()
    if tipo not in {"GASTO", "RECEITA"}:
        raise HTTPException(status_code=400, detail="Tipo deve ser GASTO ou RECEITA.")

    valor = abs(float(payload.valor))
    if tipo == "GASTO":
        valor = -valor

    categoria = normalize_category(payload.categoria)
    if tipo == "GASTO" and categoria not in FIXED_CATEGORIES:
        categoria = "OUTROS"

    doc = {
        "id_usuario": usuario["_id"],
        "descricao": payload.descricao.strip(),
        "valor": valor,
        "tipo": tipo,
        "categoria": categoria,
        "data_lancamento": parse_date(payload.data_lancamento or payload.data),
        "criado_em": datetime.now(timezone.utc),
    }
    res = db.lancamentos.insert_one(doc)
    return {"id": str(res.inserted_id), **serialize_lancamento({"_id": res.inserted_id, **doc})}


@router.delete("/lancamentos/{lancamento_id}")
def deletar_lancamento(lancamento_id: str, usuario: dict = Depends(get_current_user)):
    if not ObjectId.is_valid(lancamento_id):
        raise HTTPException(status_code=400, detail="ID invalido.")
    res = get_db().lancamentos.delete_one({"_id": ObjectId(lancamento_id), "id_usuario": usuario["_id"]})
    if not res.deleted_count:
        raise HTTPException(status_code=404, detail="Lancamento nao encontrado.")
    return {"mensagem": "Lancamento apagado."}


@router.get("/categorias/resumo")
def resumo_categorias(periodo: str = Query("all"), usuario: dict = Depends(get_current_user)):
    db = get_db()
    match = {"id_usuario": usuario["_id"], **period_match(periodo)}
    pipeline = [
        {"$match": match},
        {
            "$group": {
                "_id": {"categoria": "$categoria", "tipo": "$tipo"},
                "total": {"$sum": {"$abs": "$valor"}},
            }
        },
        {"$sort": {"total": -1}},
    ]

    custom = {
        cat["nome"]: cat
        for cat in db.categorias_personalizadas.find({"id_usuario": usuario["_id"]})
    }

    result = []
    for item in db.lancamentos.aggregate(pipeline):
        nome = normalize_category(item["_id"].get("categoria"))
        tipo = item["_id"].get("tipo", "GASTO")
        meta = custom.get(nome) or FIXED_CATEGORIES.get(nome) or {}
        result.append(
            {
                "nome": nome,
                "tipo": tipo,
                "total": float(item["total"]),
                "cor": meta.get("cor", "#34D399" if tipo == "RECEITA" else "#959494"),
                "icone": meta.get("icone", "wallet" if tipo == "RECEITA" else "more-horizontal"),
            }
        )
    return result


@router.get("/categorias")
def listar_categorias(usuario: dict = Depends(get_current_user)):
    db = get_db()
    fixed = [{"nome": nome, **data, "fixa": True} for nome, data in FIXED_CATEGORIES.items()]
    custom = [
        {
            "id": str(doc["_id"]),
            "nome": doc.get("nome"),
            "icone": doc.get("icone", "wallet"),
            "cor": doc.get("cor", "#34D399"),
            "tipo": doc.get("tipo", "RECEITA"),
            "fixa": False,
        }
        for doc in db.categorias_personalizadas.find({"id_usuario": usuario["_id"]}).sort("nome", 1)
    ]
    return fixed + custom


@router.post("/categorias", status_code=201)
def criar_categoria(payload: CategoriaIn, usuario: dict = Depends(get_current_user)):
    db = get_db()
    nome = normalize_category(payload.nome)
    if nome in FIXED_CATEGORIES:
        raise HTTPException(status_code=400, detail="Categoria padrao ja existe.")
    if db.categorias_personalizadas.find_one({"id_usuario": usuario["_id"], "nome": nome}):
        raise HTTPException(status_code=400, detail="Categoria ja existe.")

    doc = {
        "id_usuario": usuario["_id"],
        "nome": nome,
        "icone": payload.icone,
        "cor": payload.cor,
        "tipo": payload.tipo.upper(),
        "criado_em": datetime.now(timezone.utc),
    }
    res = db.categorias_personalizadas.insert_one(doc)
    return {"id": str(res.inserted_id), **{k: v for k, v in doc.items() if k != "id_usuario"}}


@router.delete("/categorias/{nome}")
def deletar_categoria(nome: str, usuario: dict = Depends(get_current_user)):
    db = get_db()
    nome = normalize_category(nome)
    if nome in FIXED_CATEGORIES:
        raise HTTPException(status_code=400, detail="Categorias padrao nao podem ser apagadas.")

    res = db.categorias_personalizadas.delete_one({"id_usuario": usuario["_id"], "nome": nome})
    if not res.deleted_count:
        raise HTTPException(status_code=404, detail="Categoria nao encontrada.")

    db.lancamentos.update_many(
        {"id_usuario": usuario["_id"], "categoria": nome},
        {"$set": {"categoria": "OUTROS"}},
    )
    return {"mensagem": "Categoria apagada."}


@router.get("/metas")
def listar_metas(usuario: dict = Depends(get_current_user)):
    docs = get_db().metas.find({"id_usuario": usuario["_id"]}).sort("criado_em", -1)
    return [serialize_meta(doc) for doc in docs]


@router.post("/metas", status_code=201)
def criar_meta(payload: MetaIn, usuario: dict = Depends(get_current_user)):
    doc = {
        "id_usuario": usuario["_id"],
        "nome": payload.nome.strip(),
        "valor_alvo": float(payload.valor_alvo),
        "valor_atual": float(payload.valor_atual),
        "data_limite": payload.data_limite,
        "criado_em": datetime.now(timezone.utc),
    }
    res = get_db().metas.insert_one(doc)
    return {"id": str(res.inserted_id), **serialize_meta({"_id": res.inserted_id, **doc})}


@router.delete("/metas/{meta_id}")
def deletar_meta(meta_id: str, usuario: dict = Depends(get_current_user)):
    if not ObjectId.is_valid(meta_id):
        raise HTTPException(status_code=400, detail="ID invalido.")
    res = get_db().metas.delete_one({"_id": ObjectId(meta_id), "id_usuario": usuario["_id"]})
    if not res.deleted_count:
        raise HTTPException(status_code=404, detail="Meta nao encontrada.")
    return {"mensagem": "Meta apagada."}
