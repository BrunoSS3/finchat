import os
import json
import re
import traceback
from io import BytesIO
from datetime import datetime, date, timedelta, timezone

from bson.objectid import ObjectId
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from pymongo import MongoClient, ReturnDocument

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, PicklePersistence

from google import genai
from google.genai import types

import auth_api
import finance_api

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
MONGO_URI = os.getenv("MONGO_URI")

ai_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

try:
    mongo_client = MongoClient(MONGO_URI) if MONGO_URI else None
    db = mongo_client.Finchat if mongo_client is not None else None
    usuarios_collection = db.usuarios if db is not None else None
    lancamentos_collection = db.lancamentos if db is not None else None
    metas_collection = db.metas if db is not None else None
    categorias_collection = db.categorias_personalizadas if db is not None else None
except Exception:
    mongo_client = None
    db = None
    usuarios_collection = None
    lancamentos_collection = None
    metas_collection = None
    categorias_collection = None

app = FastAPI(title="FinChat API", version="3.8.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_api.router)
app.include_router(finance_api.router)

if os.path.isdir("Cadastro"):
    app.mount("/cadastro", StaticFiles(directory="Cadastro"), name="cadastro")
if os.path.isdir("frontend"):
    app.mount("/frontend", StaticFiles(directory="frontend"), name="frontend")

class Prompts:
    TRANSACTION = '''Você é o FinChat Bot. Extraia dados financeiros.
Regras de Categoria:
1. Para GASTOS, tente usar: ALIMENTACAO, MORADIA, TRANSPORTE, SAUDE, LAZER, OUTROS.
2. Para RECEITAS, a categoria DEVE ser a fonte do dinheiro (ex: SALARIO, FREELANCER, VENDA, DIVIDENDOS).
JSON SCHEMA: {"tipo_transacao": "GASTO" | "RECEITA", "data": "DD/MM/AAAA", "valor_total": 10.50, "categoria_sugerida": "Nome da Categoria", "descricao": "Texto curto"}'''

    GOAL = '''Você é o FinChat Bot. Extraia dados de META.
JSON SCHEMA: {"nome": "Nome", "valor_alvo": 1000.00, "data_limite": "DD/MM/AAAA" | null}'''

    UPDATE = '''Você é o FinChat Update. Atualize o JSON.
JSON ATUAL: {json_str}
REGRAS: 1. Atualize apenas os campos mencionados. 2. Mantenha os outros idênticos. 3. Data formato DD/MM/AAAA. 4. Valor float. 5. Retorne APENAS JSON.'''

class Constants:
    FIXED_CATEGORIES = ["MORADIA", "ALIMENTACAO", "TRANSPORTE", "SAUDE", "LAZER", "OUTROS"]
    DEFAULT_INCOME_ICON = "dollar-sign"
    DEFAULT_INCOME_COLOR = "#10B981"
    COLL_TRANSACTIONS = "lancamentos"
    COLL_GOALS = "metas"
    TYPE_EXPENSE = "GASTO"
    TYPE_INCOME = "RECEITA"

def get_current_date_str():
    return date.today().strftime("%d/%m/%Y")

def parse_float(value):
    if not value:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    clean_value = re.sub(r'[^\d,\.]', '', str(value))
    if ',' in clean_value and '.' in clean_value:
        if clean_value.rfind('.') > clean_value.rfind(','):
            clean_value = clean_value.replace(',', '')
        else:
            clean_value = clean_value.replace('.', '').replace(',', '.')
    elif ',' in clean_value:
        clean_value = clean_value.replace(',', '.')
    try:
        return float(clean_value)
    except ValueError:
        return 0.0

def format_date_br(dt):
    if isinstance(dt, datetime):
        return dt.replace(tzinfo=None).strftime("%d/%m/%Y")
    if isinstance(dt, date):
        return dt.strftime("%d/%m/%Y")
    return str(dt) if dt else "Hoje"

def parse_date_to_object(date_str):
    try:
        return datetime.strptime(date_str, "%d/%m/%Y %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            return datetime.strptime(date_str, "%d/%m/%Y").replace(tzinfo=timezone.utc)
        except ValueError:
            return datetime.now(timezone.utc)

def json_serializer(obj):
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, ObjectId):
        return str(obj)
    raise TypeError(f"Type {type(obj)} not serializable")

async def safe_ai_json_extraction(contents, prompt):
    if ai_client is None:
        return None
    try:
        response = ai_client.models.generate_content(
            model='gemini-2.5-flash',
            contents=contents,
            config=types.GenerateContentConfig(system_instruction=prompt)
        )
        match = re.search(r"\{.*\}", response.text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
    except Exception:
        pass
    return None

def auth_required(func):
    async def wrapper(update, context, *args, **kwargs):
        if usuarios_collection is None:
            await update.message.reply_text("Banco de dados nao configurado.")
            return
        chat_id = str(update.message.chat_id)
        user = usuarios_collection.find_one({"telegram_id": chat_id})
        if not user:
            await update.message.reply_text("⛔ Não vinculado. Use /vincular SEU_CODIGO.")
            return
        context.user_data['db_user'] = user
        return await func(update, context, *args, **kwargs)
    return wrapper

async def show_confirmation_message(chat_id, context):
    pending = context.chat_data.get('pending_data')
    if not pending:
        return

    data = pending['data']
    collection_type = pending['collection']
    
    if collection_type == Constants.COLL_GOALS:
        nome_meta = data.get('nome', 'Meta')
        prazo_meta = data.get('data_limite', 'Sem prazo')
        message = f"Meta:\nNome: {nome_meta}\nAlvo: R$ {data.get('valor_alvo', 0):.2f}\nPrazo: {prazo_meta}"
    else:
        date_str = format_date_br(data.get('data_lancamento'))
        desc = data.get('descricao', 'N/A')
        cat = data.get('categoria', 'OUTROS')
        val = data.get('valor', 0)
        message = (
            f"Confirmação de Transação:\n\n"
            f"Tipo: {data.get('tipo')}\n"
            f"Desc: {desc}\n"
            f"Valor: R$ {abs(val):.2f}\n"
            f"Data: {date_str}\n"
            f"Categoria: {cat}\n\n"
            f"Digite 'sim' para salvar ou escreva para corrigir."
        )
    
    await context.bot.send_message(chat_id, message)

async def error_handler(update, context):
    traceback.print_exc()
    if context:
        context.chat_data.clear()
    if isinstance(update, Update) and update.effective_message:
        await update.effective_message.reply_text("Erro Interno. Sua sessão foi resetada.")

async def suggest_category_creation(chat_id, category_name, context):
    await context.bot.send_message(chat_id, f"Categoria {category_name} não existe. É necessário criá-la.")
    
    context.chat_data['pending_new_cat'] = {
        'nome': category_name,
        'icone': Constants.DEFAULT_INCOME_ICON,
        'cor': Constants.DEFAULT_INCOME_COLOR
    }
    
    keyboard = [
        [InlineKeyboardButton(f"✨ Criar '{category_name}'", callback_data="criar_cat")],
        [InlineKeyboardButton("Mudar para OUTROS", callback_data="mudar_outros")],
        [InlineKeyboardButton("Cancelar", callback_data="cancelar")]
    ]
    await context.bot.send_message(
        chat_id, 
        f"Criar categoria {category_name}?", 
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def handle_transaction_result(chat_id, context, data):
    if not data:
        await context.bot.send_message(chat_id, "Não entendi esse gasto/receita.")
        return

    valor = parse_float(data.get('valor_total'))
    tipo = data.get('tipo_transacao', Constants.TYPE_EXPENSE).upper()
    
    if tipo == Constants.TYPE_EXPENSE and valor > 0:
        valor = -valor
    if tipo == Constants.TYPE_INCOME and valor < 0:
        valor = abs(valor)

    cat_sugerida = data.get('categoria_sugerida', 'OUTROS').strip().upper()
    
    if tipo == Constants.TYPE_EXPENSE and cat_sugerida not in Constants.FIXED_CATEGORIES:
        cat_sugerida = "OUTROS"

    data_lancamento = datetime.now(timezone.utc) - timedelta(days=1)
    if data.get('data'):
        try:
            data_lancamento = datetime.strptime(data.get('data'), "%d/%m/%Y").replace(tzinfo=timezone.utc)
        except ValueError:
            pass

    context.chat_data['pending_data'] = {
        'pending_save': True, 
        'collection': Constants.COLL_TRANSACTIONS,
        'data': {
            'valor': valor, 
            'descricao': data.get('descricao', 'N/A'), 
            'categoria': cat_sugerida, 
            'tipo': tipo,
            'data_lancamento': data_lancamento
        }
    }

    user = usuarios_collection.find_one({"telegram_id": str(chat_id)})
    
    if user and tipo == Constants.TYPE_INCOME:
        existe = categorias_collection.find_one({
            "id_usuario": user['_id'], 
            "nome": cat_sugerida
        })
        
        if not existe:
            await suggest_category_creation(chat_id, cat_sugerida, context)
            return 

    await show_confirmation_message(chat_id, context)

async def start_command(update, context):
    context.chat_data.clear()
    await update.message.reply_text("FinChat\nMande foto/texto.\n/metas, /guardar, /apagar")

async def vincular_command(update, context):
    chat_id = str(update.message.chat_id)
    if not context.args or len(context.args[0]) != 6:
        await update.message.reply_text("Use: /vincular 123456")
        return
    
    user = usuarios_collection.find_one_and_update(
        {"codigo_verificacao": context.args[0]},
        {"$set": {"telegram_id": chat_id, "email_verificado": True}, "$unset": {"codigo_verificacao": ""}},
        return_document=ReturnDocument.AFTER
    )
    if user: 
        await update.message.reply_text(f"Vinculado: {user['email']}")
    else: 
        await update.message.reply_text("Código inválido.")

@auth_required
async def metas_command(update, context):
    user = context.user_data['db_user']
    if not context.args:
        metas_list = list(metas_collection.find({"id_usuario": user['_id']}))
        if not metas_list:
            await update.message.reply_text("Sem metas. Crie: /metas Viagem 5000")
            return
        msg = "Metas:\n"
        for meta in metas_list:
            alvo = float(meta.get('valor_alvo', 1))
            atual = float(meta.get('valor_atual', 0))
            pct = (atual / alvo) * 100 if alvo > 0 else 0
            msg += f"{meta['nome']}: R$ {atual:.0f}/{alvo:.0f} ({pct:.0f}%)\n"
        await update.message.reply_text(msg)
        return

    context_text = f"Texto: {' '.join(context.args)}. Hoje: {get_current_date_str()}"
    data_json = await safe_ai_json_extraction([context_text], Prompts.GOAL)
    
    if not data_json:
        await update.message.reply_text("Não entendi.")
        return

    context.chat_data['pending_data'] = {
        'pending_save': True, 
        'collection': Constants.COLL_GOALS,
        'data': {
            'nome': data_json.get('nome'),
            'valor_alvo': parse_float(data_json.get('valor_alvo')),
            'data_limite': data_json.get('data_limite'),
            'valor_atual': 0.0
        }
    }
    await show_confirmation_message(update.message.chat_id, context)

@auth_required
async def guardar_command(update, context):
    user = context.user_data['db_user']
    if not context.args:
        return await update.message.reply_text("Use: /guardar 500")
    
    val = parse_float(context.args[0])
    metas_list = list(metas_collection.find({"id_usuario": user['_id']}))
    
    if not metas_list:
        return await update.message.reply_text("Sem metas.")
    
    keyboard = [[InlineKeyboardButton(f"{m['nome']} (R$ {m.get('valor_atual',0):.0f})", callback_data=f"guardar|{m['_id']}|{val}")] for m in metas_list]
    keyboard.append([InlineKeyboardButton("Cancelar", callback_data="cancelar")])
    await update.message.reply_text(f"Guardar R$ {val:.2f} onde?", reply_markup=InlineKeyboardMarkup(keyboard))

@auth_required
async def apagar_command(update, context):
    user = context.user_data['db_user']
    metas_list = list(metas_collection.find({"id_usuario": user['_id']}))
    if not metas_list:
        return await update.message.reply_text("Nada pra apagar.")
    
    keyboard = [[InlineKeyboardButton(m['nome'], callback_data=f"apagar|{m['_id']}")] for m in metas_list]
    keyboard.append([InlineKeyboardButton("Cancelar", callback_data="cancelar")])
    await update.message.reply_text("Apagar qual?", reply_markup=InlineKeyboardMarkup(keyboard))

@auth_required
async def categorias_command(update, context):
    user = context.user_data['db_user']
    cats = list(categorias_collection.find({"id_usuario": user['_id']}))
    
    if not cats:
        await update.message.reply_text("Você não tem categorias personalizadas. As categorias padrão (Alimentação, Moradia, etc.) não podem ser apagadas.")
        return

    keyboard = []
    for c in cats:
        keyboard.append([InlineKeyboardButton(f"❌ {c['nome']}", callback_data=f"del_cat|{c['_id']}")])
    
    keyboard.append([InlineKeyboardButton("Fechar", callback_data="cancelar")])
    
    await update.message.reply_text(
        "📂 **Gerenciar Categorias**\nClique para apagar permanentemente:", 
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode="Markdown"
    )

async def _handle_create_category(query, context, chat_id, user):
    new_cat = context.chat_data.get('pending_new_cat')
    pending_tx = context.chat_data.get('pending_data')
    
    if new_cat and pending_tx:
        nome_categoria = new_cat['nome']
        existe = categorias_collection.find_one({
            "id_usuario": user['_id'],
            "nome": nome_categoria
        })
        
        if not existe:
            categorias_collection.insert_one({
                "id_usuario": user['_id'],
                "nome": nome_categoria,
                "icone": new_cat['icone'],
                "cor": new_cat['cor'],
                "tipo": Constants.TYPE_INCOME
            })
            msg = f"✅ Categoria {nome_categoria} criada e lançamento salvo!"
        else:
            msg = f"⚠️ Categoria {nome_categoria} já existia. Lançamento salvo!"
        
        lancamento = pending_tx['data']
        lancamento['id_usuario'] = user['_id']
        lancamentos_collection.insert_one(lancamento)
        
        context.chat_data.clear()
        await query.edit_message_text(msg)
    else:
        await query.edit_message_text("Erro ao criar.")

async def _handle_change_to_others(query, context, chat_id, user):
    if 'pending_data' in context.chat_data:
        context.chat_data['pending_data']['data']['categoria'] = "OUTROS"
        lancamento = context.chat_data['pending_data']['data']
        lancamento['id_usuario'] = user['_id']
        lancamentos_collection.insert_one(lancamento)
        context.chat_data.clear()
        await query.edit_message_text("✅ Salvo em OUTROS!")

async def _handle_delete_category(query, item_id, user):
    # 1. Busca a categoria antes de apagar para pegar o NOME
    categoria = categorias_collection.find_one({"_id": ObjectId(item_id), "id_usuario": user['_id']})
    
    if not categoria:
        await query.edit_message_text("❌ Erro: Categoria não encontrada.")
        return

    nome_categoria = categoria['nome']

    # 2. Apaga a categoria
    res = categorias_collection.delete_one({"_id": ObjectId(item_id)})
    
    if res.deleted_count > 0:
        # 3. ATUALIZA OS LANÇAMENTOS (Igual à API: move para OUTROS)
        # Isso impede que a categoria "fantasma" reapareça no frontend
        lancamentos_collection.update_many(
            {"id_usuario": user['_id'], "categoria": nome_categoria},
            {"$set": {"categoria": "OUTROS"}}
        )
        await query.edit_message_text(f"✅ Categoria '{nome_categoria}' apagada e lançamentos atualizados!")
    else:
        await query.edit_message_text("❌ Erro ao apagar categoria.")

async def _handle_meta_action(query, action, item_id, args):
    if action == "apagar":
        res = metas_collection.delete_one({"_id": ObjectId(item_id)})
        await query.edit_message_text("Apagada." if res.deleted_count else "Erro.")
    elif action == "guardar":
        val = float(args[0])
        res = metas_collection.find_one_and_update(
            {"_id": ObjectId(item_id)}, 
            {"$inc": {"valor_atual": val}}, 
            return_document=ReturnDocument.AFTER
        )
        if res:
            pct = (res.get('valor_atual', 0) / res.get('valor_alvo', 1)) * 100
            msg = f"Add R$ {val:.2f} em {res['nome']}.\nTotal: {res['valor_atual']:.2f} ({pct:.0f}%)"
            if res['valor_atual'] >= res['valor_alvo']:
                msg += "\n🎉 META BATIDA!"
            await query.edit_message_text(msg)

async def button_click(update, context):
    query = update.callback_query
    await query.answer()
    data = query.data
    chat_id = str(update.effective_chat.id)
    user = usuarios_collection.find_one({"telegram_id": chat_id})

    if data == "cancelar":
        return await query.edit_message_text("Cancelado.")

    if data == "mudar_outros":
        return await _handle_change_to_others(query, context, chat_id, user)

    if data == "criar_cat":
        return await _handle_create_category(query, context, chat_id, user)

    try:
        action, item_id, *rest = data.split("|")
    except ValueError:
        return

    if action == "del_cat":
        return await _handle_delete_category(query, item_id, user)

    if action in ["apagar", "guardar"]:
        return await _handle_meta_action(query, action, item_id, rest)

async def process_photo(update, context):
    chat_id = update.message.chat_id
    if context.chat_data.get('pending_data'):
        context.chat_data.clear()
    
    await context.bot.send_message(chat_id, "Analisando...")
    photo_file = await update.message.photo[-1].get_file()
    image_stream = BytesIO()
    await photo_file.download_to_memory(image_stream)
    
    extracted_data = await safe_ai_json_extraction(
        [types.Part.from_bytes(data=image_stream.getvalue(), mime_type='image/jpeg')], 
        Prompts.TRANSACTION
    )
    await handle_transaction_result(chat_id, context, extracted_data)

async def process_text(update, context):
    chat_id = str(update.message.chat_id)
    text = update.message.text
    pending = context.chat_data.get('pending_data')

    if pending:
        await context.bot.send_message(chat_id, "Corrigindo...")
        json_str = json.dumps(pending['data'], default=json_serializer, ensure_ascii=False)
        new_data = await safe_ai_json_extraction([text], Prompts.UPDATE.format(json_str=json_str))
        
        if new_data:
            for key in ['valor', 'valor_alvo', 'valor_total']:
                if key in new_data:
                    new_data[key] = parse_float(new_data[key])
            
            if 'data' in new_data or 'data_lancamento' in new_data:
                date_str = new_data.get('data') or new_data.get('data_lancamento')
                new_data['data_lancamento'] = parse_date_to_object(date_str)

            pending['data'].update(new_data)
            await show_confirmation_message(chat_id, context)
        else:
            await context.bot.send_message(chat_id, "Não entendi.")
        return

    extracted_data = await safe_ai_json_extraction(
        [f"Hoje: {get_current_date_str()}\nMsg: {text}"], 
        Prompts.TRANSACTION
    )
    await handle_transaction_result(chat_id, context, extracted_data)

async def message_handler(update, context):
    chat_id = str(update.message.chat_id)
    text = (update.message.text or "").strip().lower()
    pending = context.chat_data.get('pending_data')

    if pending and text in ['cancelar', 'c', 'nao', 'n', 'abortar']:
        context.chat_data.clear()
        return await context.bot.send_message(chat_id, "Operação cancelada.")

    if pending and text in ['sim', 's', 'ok', 'confirmar']:
        user = usuarios_collection.find_one({"telegram_id": chat_id})
        if not user:
            return await context.bot.send_message(chat_id, "⛔ Não vinculado.")
        
        data = pending['data']
        collection_type = pending['collection']
        
        if collection_type == Constants.COLL_TRANSACTIONS:
            data['id_usuario'] = user['_id']
            lancamentos_collection.insert_one(data)
            await context.bot.send_message(chat_id, "✅ Salvo!")
        
        elif collection_type == Constants.COLL_GOALS:
            data['id_usuario'] = user['_id']
            data['criado_em'] = datetime.now()
            metas_collection.insert_one(data)
            await context.bot.send_message(chat_id, "✅ Meta criada!")
        
        context.chat_data.clear()
        return

    await process_text(update, context)

@app.on_event("startup")
async def startup():
    if not all([TELEGRAM_TOKEN, GEMINI_API_KEY, MONGO_URI]) or usuarios_collection is None:
        print("Bot OFF: configure TELEGRAM_TOKEN, GEMINI_API_KEY e MONGO_URI para ativar.")
        return

    print("Bot ON")
    persistence = PicklePersistence(filepath="bot_cache")
    bot = Application.builder().token(TELEGRAM_TOKEN).persistence(persistence).build()
    bot.add_error_handler(error_handler)
    
    commands = [
        ("start", start_command), 
        ("vincular", vincular_command), 
        ("metas", metas_command), 
        ("guardar", guardar_command), 
        ("apagar", apagar_command),
        ("categorias", categorias_command)
    ]

    for command, func in commands:
        bot.add_handler(CommandHandler(command, func))
        
    bot.add_handler(CallbackQueryHandler(button_click))
    bot.add_handler(MessageHandler(filters.PHOTO, process_photo))
    bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))
    
    await bot.initialize()
    await bot.start()
    await bot.updater.start_polling()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
