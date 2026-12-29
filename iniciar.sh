#!/usr/bin/env bash
# NEXUS — inicialização rápida
set -e
cd "$(dirname "$0")"

echo "╔══════════════════════════════════════╗"
echo "║           NEXUS — Site + Painel        ║"
echo "╚══════════════════════════════════════╝"
echo ""

if ! python3 -c "import flask, bcrypt, PIL" 2>/dev/null; then
  echo "→ Instalando dependências..."
  pip3 install -q -r requirements.txt
fi

if [ ! -f instance/nexus.db ]; then
  echo "→ Criando banco de dados..."
  python3 -c "
import app as a
with a.app.app_context():
    import db as dbm
    dbm.seed(a.app, 'admin@nexus.com', 'nexus123')
"
  python3 seed_demo.py
  echo "✓ Banco criado com dados de demonstração"
else
  echo "✓ Banco de dados existente encontrado"
fi

echo ""
echo "→ Site público:  http://localhost:8102"
echo "→ Painel admin:  http://localhost:8102/admin"
echo "→ Acesso demo:   admin@nexus.com / nexus123"
echo ""
echo "⚠️  Troque a senha e defina NEXUS_SECRET_KEY antes de publicar."
echo ""

exec python3 app.py
