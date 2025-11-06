# Arquivo: api_central.py

import os
from flask import Flask, request, jsonify
from dotenv import load_dotenv


load_dotenv() 
app = Flask(__name__)

# 🚨🚨 CHAVES SECRETAS (Para evitar 'NoneType' no Flask) 🚨🚨
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "SEU_TOKEN_PADRAO")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "SUA_CHAVE_PADRAO")

# --- ROTA DE GUERRA: O WEBHOOK ---

# O Telegram envia a mensagem do usuário para este endereço
@app.route('/webhook', methods=['POST'])
def webhook():
    # 1. Pega os dados que o Telegram enviou (DESCOMENTADO!)
    data = request.get_json() 

    print(data)

    # 2. Extrai o Essencial com segurança
    
    # Verifica se a mensagem existe (evita erro de 'Service Message')
    if not 'message' in data:
        return jsonify({'status': 'ignorado'}), 200

    message = data['message']
    chat_id = message['chat']['id'] # CHAVE MESTRA: ID do canal do Mané
    text_input = message.get('text', '') # O texto que o cuzão digitou, ou vazio
    
    # 3. PROVA DE VIDA NO TERMINAL (Verificando a extração)
    print(f"--- MENSAGEM RECEBIDA ---")
    print(f"ID do Usuário: {chat_id}")
    print(f"Texto: {text_input}")
    print("--------------------------")
    
    # 4. Responde imediatamente ao Telegram com 200 OK
    return jsonify({'status': 'recebido', 'chat_id': chat_id}), 200

# ... resto do código ...