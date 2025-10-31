require('dotenv').config();
const express = require('express');
const { MongoClient } = require('mongodb');
const bcrypt = require('bcryptjs');
const cors = require('cors');
const { v4: uuidv4 } = require('uuid');
const path = require('path');

const app = express();
const PORT = process.env.PORT || 5000;

// Middleware
app.use(cors());
app.use(express.json());
app.use(express.urlencoded({ extended: true }));

// Servir arquivos estáticos do frontend
app.use(express.static(path.join(__dirname, '../frontend')));

// MongoDB Connection
const MONGO_URI = process.env.MONGO_URI;
let db;

MongoClient.connect(MONGO_URI)
  .then(client => {
    console.log('✅ Conectado ao MongoDB Atlas!');
    db = client.db('Finchat');
    
    // Confia no proxy (se usar ALB/Load Balancer)
    app.set('trust proxy', true);
    
    // Iniciar servidor somente após conectar ao MongoDB
    app.listen(PORT, () => {
      console.log(`🚀 Servidor rodando em http://localhost:${PORT}`);
    });
  })
  .catch(error => {
    console.error('❌ Erro ao conectar no MongoDB:', error);
    process.exit(1);
  });

// Helper: Get user from token
const getUserFromToken = async (token) => {
  if (!token) return null;
  
  const usuario = await db.collection('usuarios').findOne({
    'sessions.token': token
  });
  
  if (!usuario) return null;
  
  // Check if token is still valid
  const sessions = usuario.sessions || [];
  for (const session of sessions) {
    if (session.token === token) {
      if (session.expires_at && new Date(session.expires_at) > new Date()) {
        return usuario;
      }
    }
  }
  
  return null;
};

// Health check endpoint
app.get('/health', (req, res) => {
  res.json({ status: 'ok', database: db ? 'connected' : 'disconnected' });
});

// Routes para servir páginas HTML
app.get('/', (req, res) => {
  res.sendFile(path.join(__dirname, '../frontend/login.html'));
});

app.get('/login.html', (req, res) => {
  res.sendFile(path.join(__dirname, '../frontend/login.html'));
});

app.get('/cadastro.html', (req, res) => {
  res.sendFile(path.join(__dirname, '../frontend/cadastro.html'));
});

// POST /cadastro - Criar nova conta
app.post('/cadastro', async (req, res) => {
  try {
    const { nome, email, senha, confirma_senha } = req.body;
    
    // Validações
    if (!email || !senha) {
      return res.status(400).json({ erro: 'Email e senha são obrigatórios' });
    }
    
    if (senha !== confirma_senha) {
      return res.status(400).json({ erro: 'Senhas não conferem' });
    }
    
    if (senha.length < 4) {
      return res.status(400).json({ erro: 'Senha deve ter no mínimo 4 caracteres' });
    }
    
    // Verificar se usuário já existe
    const existingUser = await db.collection('usuarios').findOne({ email });
    if (existingUser) {
      return res.status(400).json({ erro: 'Usuário já existe' });
    }
    
    // Hash da senha
    const senhaHash = await bcrypt.hash(senha, 10);
    
    // Criar usuário
    const usuario = {
      email,
      nome,
      senha_hash: senhaHash,
      created_at: new Date(),
      sessions: []
    };
    
    await db.collection('usuarios').insertOne(usuario);
    
    res.status(201).json({ 
      status: 'usuario criado',
      mensagem: 'Conta criada com sucesso!'
    });
    
  } catch (error) {
    console.error('Erro no cadastro:', error);
    res.status(500).json({ erro: 'Erro ao criar conta' });
  }
});

// POST /login - Fazer login
app.post('/login', async (req, res) => {
  try {
    const { email, senha } = req.body;
    
    // Validações
    if (!email || !senha) {
      return res.status(400).json({ erro: 'Email e senha são obrigatórios' });
    }
    
    // Buscar usuário (email ou telegram_id)
    const usuario = await db.collection('usuarios').findOne({
      $or: [{ email }, { telegram_id: email }]
    });
    
    if (!usuario) {
      return res.status(401).json({ erro: 'Credenciais inválidas' });
    }
    
    // Verificar senha
    const senhaHash = usuario.senha_hash;
    if (!senhaHash) {
      return res.status(401).json({ erro: 'Usuário sem senha cadastrada' });
    }
    
    const senhaValida = await bcrypt.compare(senha, senhaHash);
    if (!senhaValida) {
      return res.status(401).json({ erro: 'Credenciais inválidas' });
    }
    
    // Gerar token de sessão
    const token = uuidv4();
    const expires = new Date();
    expires.setDate(expires.getDate() + 7); // Token válido por 7 dias
    
    await db.collection('usuarios').updateOne(
      { _id: usuario._id },
      {
        $push: {
          sessions: {
            token,
            expires_at: expires,
            created_at: new Date()
          }
        }
      }
    );
    
    // Buscar lançamentos do usuário
    const lancamentos = await db.collection('lancamentos')
      .find({ id_usuario: usuario._id })
      .toArray();
    
    res.json({
      token,
      usuario: {
        email: usuario.email,
        nome: usuario.nome,
        telegram_id: usuario.telegram_id
      },
      lancamentos: lancamentos.map(l => ({
        ...l,
        _id: l._id.toString(),
        id_usuario: l.id_usuario.toString()
      }))
    });
    
  } catch (error) {
    console.error('Erro no login:', error);
    res.status(500).json({ erro: 'Erro ao fazer login' });
  }
});

// GET /me - Obter dados do usuário autenticado
app.get('/me', async (req, res) => {
  try {
    const authHeader = req.headers.authorization;
    const token = authHeader?.startsWith('Bearer ') 
      ? authHeader.substring(7) 
      : req.query.token;
    
    const usuario = await getUserFromToken(token);
    
    if (!usuario) {
      return res.status(401).json({ erro: 'Token inválido ou expirado' });
    }
    
    res.json({
      email: usuario.email,
      nome: usuario.nome,
      telegram_id: usuario.telegram_id,
      created_at: usuario.created_at
    });
    
  } catch (error) {
    console.error('Erro em /me:', error);
    res.status(500).json({ erro: 'Erro ao buscar dados do usuário' });
  }
});

// GET /lancamentos - Obter lançamentos do usuário autenticado
app.get('/lancamentos', async (req, res) => {
  try {
    const authHeader = req.headers.authorization;
    const token = authHeader?.startsWith('Bearer ') 
      ? authHeader.substring(7) 
      : req.query.token;
    
    const usuario = await getUserFromToken(token);
    
    if (!usuario) {
      return res.status(401).json({ erro: 'Token inválido ou expirado' });
    }
    
    const lancamentos = await db.collection('lancamentos')
      .find({ id_usuario: usuario._id })
      .toArray();
    
    res.json({
      lancamentos: lancamentos.map(l => ({
        ...l,
        _id: l._id.toString(),
        id_usuario: l.id_usuario.toString()
      }))
    });
    
  } catch (error) {
    console.error('Erro em /lancamentos:', error);
    res.status(500).json({ erro: 'Erro ao buscar lançamentos' });
  }
});

// POST /logout - Fazer logout (invalidar token)
app.post('/logout', async (req, res) => {
  try {
    const authHeader = req.headers.authorization;
    const token = authHeader?.startsWith('Bearer ') 
      ? authHeader.substring(7) 
      : req.body.token;
    
    if (!token) {
      return res.status(400).json({ erro: 'Token não fornecido' });
    }
    
    // Remover token das sessões
    await db.collection('usuarios').updateMany(
      { 'sessions.token': token },
      { $pull: { sessions: { token } } }
    );
    
    res.json({ mensagem: 'Logout realizado com sucesso' });
    
  } catch (error) {
    console.error('Erro no logout:', error);
    res.status(500).json({ erro: 'Erro ao fazer logout' });
  }
});
