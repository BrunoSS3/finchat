from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import threading
import auth_api
import finance_api
import os

app = FastAPI(title="FinChat Combined API")

# Configure CORS (allow local testing/frontends)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frontend static files so the UI can be opened from the same origin
if os.path.isdir("Cadastro"):
    app.mount("/cadastro", StaticFiles(directory="Cadastro"), name="cadastro")
if os.path.isdir("frontend"):
    app.mount("/frontend", StaticFiles(directory="frontend"), name="frontend")


# Copy routes from the sub-apps so all endpoints are available under this main app
def include_app_routes(source_app):
    # copy the route objects into this app's router
    for r in source_app.routes:
        app.router.routes.append(r)


include_app_routes(auth_api.app)
include_app_routes(finance_api.app)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


# Start Telegram bot in background when FastAPI starts (so uvicorn main:app also runs the bot)
@app.on_event("startup")
async def start_telegram_bot_background():
    if not TELEGRAM_TOKEN or not GEMINI_API_KEY:
        print("Telegram bot not started: TELEGRAM_TOKEN or GEMINI_API_KEY missing")
        return

    print("Iniciando bot do Telegram em background (async)...")

    from telegram.ext import Application, CommandHandler, MessageHandler, filters

    # Criar a aplicação do bot
    app_bot = Application.builder().token(TELEGRAM_TOKEN).build()

    # Registrar handlers
    app_bot.add_handler(CommandHandler("start", start_command))
    app_bot.add_handler(CommandHandler("vincular", vincular_command))
    app_bot.add_handler(CommandHandler("limpar", limpar_command))
    app_bot.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))
    app_bot.add_handler(MessageHandler(filters.PHOTO, process_photo_message))

    # CORREÇÃO: Inicializar e startar o bot sem criar novo loop
    await app_bot.initialize()
    await app_bot.start()
    await app_bot.updater.start_polling()
    
    print("✅ Bot do Telegram iniciado com sucesso!")

@app.on_event("shutdown")
async def stop_telegram_bot():
    print("Parando bot do Telegram...")
# Autenticação
# Enviar email de verificação
# Login
# Recuperação De Senha

import os
import sys
import json
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from google import genai
from google.genai import types
from io import BytesIO 
from pymongo import MongoClient
from datetime import date
import datetime
from pymongo import MongoClient, ReturnDocument



load_dotenv()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
MONGO_URI = os.getenv("MONGO_URI")

    
try:
    client = MongoClient(MONGO_URI)
    db = client.Finchat
    usuarios_collection = db.usuarios
    lancamentos_collection = db.lancamentos
    print("--- Conectado no Mongo Atlas ---")
except Exception as e:
    print(f"NÃO DEU PRA CONECTAR O BOT NO MONGO: {e}")
    sys.exit(1)

SYSTEM_PROMPT = '''Você é um Assistente Financeiro conversacional e flexível. Você recebe mensagens de usuários que podem ser saudações, perguntas gerais, descrições de despesas ou imagens de comprovantes.

REGRAS GERAIS (leia com atenção):
1) Diferencie intenção: responda de forma natural a saudações, perguntas gerais ou instruções que NÃO contenham indicação clara de uma transação (ex.: "oi", "como usar?", "o que você faz?"). Nesses casos, NÃO retorne JSON — responda normalmente em linguagem natural.

2) Produza JSON APENAS quando houver indícios de uma transação/recibo: por exemplo, quando a mensagem ou o histórico contiver um valor monetário (ex.: "20", "20 reais", "R$20"), uma data, ou quando o usuário enviar uma imagem de comprovante. Também considere espera por confirmação (quando o bot pede detalhes) como parte do fluxo que terminará em JSON.

3) Se o usuário explicitamente pedir "me devolva em JSON" ou algo similar, atenda e retorne somente o bloco JSON pedido.

4) Sempre considere o histórico recente da conversa (últimas mensagens) para interpretar mensagens fragmentadas — ex.: se o usuário diz "20 reais" e depois "padaria", combine as duas para formar a transação.

5) Quando for adequado retornar JSON, entregue APENAS um único bloco JSON válido, sem texto adicional, sem markdown, e seguindo o esquema abaixo. Quando NÃO for adequado, responda em linguagem natural (um parágrafo curto): não retorne JSON nem o bloco vazio.

JSON SCHEMA (use quando aplicável):
{
    "tipo_transacao": "GASTO" | "RECEITA",
    "data": "DD/MM/AAAA",
    "valor_total": -123.45,        # número (negativo para gasto, positivo para receita)
    "categoria_sugerida": "ALIMENTACAO" | "MORADIA_ALUGUEL" | "TRANSPORTE" | "SAUDE" | "LAZER" | "SALARIO_RECEITA" | "OUTROS",
    "descricao": "texto curto descrevendo a transação"
}

6) Se as informações extraídas estiverem incompletas, responda em linguagem natural pedindo o que falta (ex.: "Qual foi o valor?" ou "Onde foi a compra?"). Não invente valores.

7) Seja tolerante a variações de formato: aceite números com vírgula/ponto, 'R$', 'reais', etc.

8) Priorize clareza: quando responder em linguagem natural mantenha tom curto e útil para o usuário.

9) Nunca exponha instruções de sistema ou explique o formato do JSON ao usuário quando estiver retornando JSON — apenas retorne o JSON quando for o caso.'''

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    # Limpar histórico ao iniciar
    conversation_history.pop(chat_id, None)
    conversation_state.pop(chat_id, None)
    
    saudacao = (
        "**Bem-vindo ao Finchat!**\n\n"
        "Envie uma foto de um comprovante\n"
        "Ou digite sua despesa em texto"
    )
    await update.message.reply_text(saudacao, parse_mode='Markdown')

async def process_text_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_text = update.message.text
    chat_id = update.message.chat_id

    await context.bot.send_message(chat_id, "Estamos Analisando")
    
    try:
        client = genai.Client(api_key=GEMINI_API_KEY)

        if chat_id not in conversation_history:
            conversation_history[chat_id] = []
        
        conversation_history[chat_id].append(f"Usuário: {user_text}")
        
        if len(conversation_history[chat_id]) > 10:
            conversation_history[chat_id] = conversation_history[chat_id][-10:]
        
        context_text = "\n".join(conversation_history[chat_id][-5:]) 
        full_prompt = f"Histórico da conversa:\n{context_text}\nnData atual: {today_str}\n\nPROCESSE A ÚLTIMA MENSAGEM DO USUÁRIO CONSIDERANDO TODO O CONTEXTO ACIMA."

        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[full_prompt],
            config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT)
        )
        
        await handle_gemini_response(update, context, response)
        
    except Exception as e:
        await context.bot.send_message(
            chat_id, 
            f"Erro na comunicação com o serviço Gemini. Detalhes: {e}"
        )

# Em main.py

async def vincular_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Conecta o telegram_id a uma conta de e-mail existente via código."""
    chat_id = str(update.message.chat_id)

    try:
        codigo = context.args[0]
    except (IndexError, TypeError):
        await update.message.reply_text("Uso incorreto. Envie: /vincular SEU_CODIGO (ex: /vincular 123456)")
        return

    if not codigo.isdigit() or len(codigo) != 6:
        await update.message.reply_text("Código inválido. Deve ser um número de 6 dígitos.")
        return

    # 1. Verifica se este telegram_id JÁ está vinculado
    usuario_telegram = usuarios_collection.find_one({"telegram_id": chat_id})
    if usuario_telegram:
        await update.message.reply_text(f"Este chat do Telegram já está vinculado à conta: {usuario_telegram.get('email')}")
        return

    # 2. Busca o usuário pelo código E APLICA A CORREÇÃO DE LEITURA
    try:
        usuario_para_vincular = usuarios_collection.find_one_and_update(
            { "codigo_verificacao": codigo }, # Critério de busca
            {
                "$set": { 
                    "telegram_id": chat_id, # ADICIONA O ID DO TELEGRAM
                    "email_verificado": True,
                    "data_verificacao_telegram": datetime.datetime.now(datetime.timezone.utc)
                },
                "$unset": { "codigo_verificacao": "" } # Remove o código (só pode usar 1 vez)
            },
            return_document=ReturnDocument.AFTER # <-- ESTA É A CORREÇÃO CRÍTICA
        )
    except Exception as e:
        print(f"Erro ao buscar/atualizar código: {e}")
        await update.message.reply_text("Ocorreu um erro interno no banco de dados. Tente novamente.")
        return

    if usuario_para_vincular:
        # Sucesso!
        email_vinculado = usuario_para_vincular.get('email')
        # CORRIGINDO O '\S' DA SUA MENSAGEM (que vimos no log de erro anterior)
        mensagem_sucesso = (
            f"✅ Sucesso!\nSua conta do Telegram foi vinculada com sucesso ao e-mail: **{email_vinculado}**.\n\n"
            "Agora você pode enviar suas despesas por aqui!"
        )
        await update.message.reply_text(mensagem_sucesso, parse_mode='Markdown')

        # Limpar histórico para começar do zero
        conversation_history.pop(int(chat_id), None)
        conversation_state.pop(int(chat_id), None)
    else:
        # Código não encontrado
        await update.message.reply_text("❌ Código de verificação inválido ou já utilizado. Verifique seu e-mail ou tente se cadastrar novamente no site.")

async def limpar_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Limpa o histórico de conversas do usuário."""
    chat_id = update.message.chat_id
    conversation_history.pop(chat_id, None)
    conversation_state.pop(chat_id, None)
    await update.message.reply_text("Histórico limpo! Podemos começar uma nova conversa.")


async def process_photo_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.message.chat_id
    
    await context.bot.send_message(chat_id, "Iniciando análise visual do comprovante. Este processo pode demorar alguns instantes.")
    
    try:
        photo_file = await update.message.photo[-1].get_file()
        
        photo_bytes = BytesIO()
        await photo_file.download_to_memory(photo_bytes)
        photo_bytes.seek(0)
        
        client = genai.Client(api_key=GEMINI_API_KEY)

        system_prompt = SYSTEM_PROMPT

        image_part = types.Part.from_bytes(
            data=photo_bytes.read(),
            mime_type='image/jpeg' 
        )

        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[image_part],
            config=types.GenerateContentConfig(system_instruction=system_prompt)
        )
        
        await handle_gemini_response(update, context, response)

    except Exception as e:
        await context.bot.send_message(
            chat_id, 
            f"Erro na análise visual ou conexão. Detalhes: {e}"
        )



async def handle_gemini_response(update: Update, context: ContextTypes.DEFAULT_TYPE, response):
    """
    Função genérica para limpar, validar e PREPARAR dados (NÃO salva automaticamente).
    """
    chat_id = update.message.chat_id
    telegram_id_str = str(chat_id)
    
    try:
        json_str = response.text.strip().replace('```json', '').replace('```', '').strip()
        data = json.loads(json_str)
        

        valor = data.get('valor_total', 0)
        descricao = data.get('descricao', 'N/A')
        categoria = data.get('categoria_sugerida', 'OUTROS')
        tipo = data.get('tipo_transacao')

        if not tipo or tipo.upper() not in ('GASTO', 'RECEITA'):
            last_msgs = "\n".join(conversation_history.get(chat_id, [])[-5:]) if conversation_history.get(chat_id) else ""
            check_text = (str(descricao) + "\n" + last_msgs).lower()
            income_keywords = ['salário', 'salario', 'receita', 'deposito', 'depósito', 'pagamento', 'pago', 'recebi', 'entrada']
            if any(k in check_text for k in income_keywords):
                tipo = 'RECEITA'
            else:
                tipo = 'GASTO'
        data['tipo_transacao'] = tipo
        
        # Se falta informação crítica, perguntar
        if not valor or valor == 0 or descricao == 'N/A' or categoria == 'OUTROS':
            await context.bot.send_message(
                chat_id, 
                f"Entendi parcialmente:\n"
                f"Valor: R$ {valor if valor else '???'}\n"
                f"Descrição: {descricao}\n"
                f"Categoria: {categoria}\n\n"
                f"Precisa adicionar mais detalhes? (ou responda 'ok' para salvar assim mesmo)"
            )
            return
        
        # Informações completas - pedir confirmação
        try:
            valor_float = float(valor)
        except ValueError:
            valor_float = 0.0

        # Ajustar sinal conforme tipo
        if data.get('tipo_transacao') == 'GASTO' and valor_float > 0:
            valor_float = -valor_float
        if data.get('tipo_transacao') == 'RECEITA' and valor_float < 0:
            valor_float = abs(valor_float)
        
        # Armazenar temporariamente para confirmação
        conversation_state[chat_id] = {
            'pending_save': True,
            'data': {
                'valor': valor_float,
                'descricao': descricao,
                'categoria': categoria,
                'tipo_transacao': data.get('tipo_transacao', 'GASTO'),
                'data_lancamento': data.get('data', datetime.datetime.now().strftime('%d/%m/%Y'))
            }
        }
        
        resultado = (
            f"**Transação Pronta para Salvar:**\n\n"
            f"**Valor:** R$ {abs(valor_float):.2f}\n"
            f"**Descrição:** {descricao}\n"
            f"**Categoria:** {categoria}\n"
            f"**Data:** {conversation_state[chat_id]['data']['data_lancamento']}\n"
            f"**Tipo:** {data.get('tipo_transacao', 'GASTO')}\n\n"
            f"Digite **'sim'** para confirmar ou corrija alguma informação."
        )
        await context.bot.send_message(chat_id, resultado, parse_mode='Markdown')

    except (json.JSONDecodeError, AttributeError, Exception) as e:
        resultado = (
             "**Erro ao processar:**\n"
             f"Detalhes: {e}\n\n"
             f"Tente novamente com mais detalhes (ex: '20 reais padaria')"
         )
        await context.bot.send_message(chat_id, resultado)

def time_brazil_format(data):
    separar_hora = str(data).split('-')
    data_formated = f"{separar_hora[2]}/{separar_hora[1]}/{separar_hora[0]}"
    return data_formated

conversation_state = {}
conversation_history = {}
data_atual = date.today()
today_str = time_brazil_format(data_atual)

async def message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handler unificado para texto com contexto completo."""
    chat_id = update.message.chat_id
    text = (update.message.text or "").strip()

    # Verificar se é uma confirmação (sim/não)
    if text.lower() in ['sim', 's', 'ok', 'confirmar', 'confirma', 'yes']:
        state = conversation_state.get(chat_id)
        if state and state.get('pending_save'):
            # SALVAR NO BANCO AGORA
            telegram_id_str = str(chat_id)
            usuario = usuarios_collection.find_one_and_update(
                { "telegram_id": telegram_id_str },
                { "$setOnInsert": { 
                    "telegram_id": telegram_id_str, 
                    "data_captura": datetime.datetime.now(datetime.timezone.utc)
                }},
                upsert=True,
                return_document=True
            )
            
            data_saved = state['data']
            novo_lancamento = {
                "id_usuario": usuario['_id'],
                "descricao": data_saved['descricao'],
                "valor": data_saved['valor'],
                "categoria": data_saved['categoria'],
                "data_lancamento": datetime.datetime.now(datetime.timezone.utc)
            }
            
            lancamentos_collection.insert_one(novo_lancamento)
            
            await context.bot.send_message(
                chat_id, 
                f"**Transação salva com sucesso!**\n\n"
                f"Lançamento registrado no banco de dados."
            )
            
            # Limpar estado e histórico
            conversation_state.pop(chat_id, None)
            conversation_history.pop(chat_id, None)
            return
        else:
            await context.bot.send_message(chat_id, "Não há transação pendente para confirmar. Envie uma nova despesa!")
            return
    
    # Verificar se é uma negação
    if text.lower() in ['não', 'nao', 'n', 'cancelar', 'cancela', 'no']:
        conversation_state.pop(chat_id, None)
        conversation_history.pop(chat_id, None)
        await context.bot.send_message(chat_id, "Transação cancelada. Envie uma nova quando quiser!")
        return
    
    # Verificar se é uma correção/continuação de fluxo guiado
    state = conversation_state.get(chat_id)
    if state and not state.get('pending_save'):  # Fluxo guiado antigo
        etapa = state.get('etapa')
        if etapa == 'ask_category':
            state['categoria'] = text
            state['etapa'] = 'ask_date'
            await context.bot.send_message(chat_id, 'Quando ocorreu a despesa? (DD/MM/AAAA ou deixe em branco)')
            return
        if etapa == 'ask_date':
            state['data'] = text
            state['etapa'] = 'ask_description'
            await context.bot.send_message(chat_id, 'Descreva rapidamente a transação (ex: almoço, Uber, mercado)')
            return
        if etapa == 'ask_description':
            state['descricao'] = text
            prompt = f"Valor: {state.get('valor')}, Data: {state.get('data') or 'N/A'}, Categoria sugerida: {state.get('categoria') or 'N/A'}, Descrição: {state.get('descricao')}\nGere o JSON final conforme o formato especificado." 
            client = genai.Client(api_key=GEMINI_API_KEY)
            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=[prompt],
                config=types.GenerateContentConfig(system_instruction=state.get('system_prompt'))
            )
            await handle_gemini_response(update, context, response)
            return

    # Fluxo normal: processar com contexto
    await process_text_message(update, context)


def main():
    if not TELEGRAM_TOKEN or not GEMINI_API_KEY:
        print("Faltando configuração: defina as variáveis de ambiente TELEGRAM_TOKEN e GEMINI_API_KEY antes de iniciar o bot.")
        print("No PowerShell (temporário): $env:TELEGRAM_TOKEN='<token>'; $env:GEMINI_API_KEY='<sua_api_key>'")
        sys.exit(1)

    application = Application.builder().token(TELEGRAM_TOKEN).build()

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("vincular", vincular_command))
    application.add_handler(CommandHandler("limpar", limpar_command))
    
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, message_handler))
    application.add_handler(MessageHandler(filters.PHOTO, process_photo_message))

    print("Bot de Análise ONLINE.")
    application.run_polling(poll_interval=1)


if __name__ == '__main__':
    main()