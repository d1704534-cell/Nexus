"""Conexao e schema do banco de dados SQLite da NEXUS."""
import sqlite3
from datetime import datetime
from pathlib import Path

import bcrypt
from flask import current_app, g

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT 'Administrador',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    client TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    url TEXT NOT NULL DEFAULT '',
    cover_image TEXT NOT NULL DEFAULT '',
    gallery TEXT NOT NULL DEFAULT '[]',
    featured INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    published INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    icon TEXT NOT NULL DEFAULT 'globe',
    price TEXT NOT NULL DEFAULT '',
    highlight INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    tagline TEXT NOT NULL DEFAULT '',
    price TEXT NOT NULL DEFAULT '',
    features TEXT NOT NULL DEFAULT '[]',
    cta_text TEXT NOT NULL DEFAULT 'Solicitar orçamento',
    highlight INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    published INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS testimonials (    id INTEGER PRIMARY KEY AUTOINCREMENT,
    author TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    rating INTEGER NOT NULL DEFAULT 5,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    position INTEGER NOT NULL DEFAULT 0,
    published INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    site_type TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'formulario',
    status TEXT NOT NULL DEFAULT 'novo',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    original_name TEXT NOT NULL DEFAULT '',
    alt TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


def get_db():
    if "db" not in g:
        db_path = current_app.config["DATABASE"]
        g.db = sqlite3.connect(db_path)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_app(app):
    app.teardown_appcontext(close_db)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def check_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def now() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def slugify(text: str) -> str:
    import re
    import unicodedata

    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "categoria"


def get_setting(key: str, default: str = "") -> str:
    db = get_db()
    row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    db = get_db()
    db.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


DEFAULT_SETTINGS = {
    # Marca e contato
    "brand_name": "NEXUS",
    "brand_tagline": "Criação e desenvolvimento de sites",
    "whatsapp_number": "5511999999999",
    "whatsapp_message": "Olá! Vim pelo site da NEXUS e gostaria de solicitar um orçamento para um site.",
    "email": "contato@nexusweb.com.br",
    "phone_display": "(11) 99999-9999",
    "location": "Atendimento 100% online — Brasil",
    "instagram": "https://instagram.com/",
    "hours": "Seg a Sex, 9h às 18h",
    # Home — hero
    "hero_eyebrow": "Agência de criação de sites",
    "hero_title": "Sua empresa merece uma presença digital de verdade.",
    "hero_text": "Criamos sites profissionais, rápidos e feitos para vender. Design moderno, navegação fluida e tecnologia pensada para transformar visitantes em clientes — sem complicação e com acompanhamento próximo do início ao fim.",
    "hero_cta_primary": "Solicitar meu site",
    "hero_cta_secondary": "Conhecer nossos projetos",
    "hero_image": "/static/img/hero-mockup.svg",
    "hero_stat_1_value": "+48",
    "hero_stat_1_label": "Projetos entregues",
    "hero_stat_2_value": "100%",
    "hero_stat_2_label": "Sites responsivos",
    "hero_stat_3_value": "7 dias",
    "hero_stat_3_label": "Prazo médio de entrega",
    # Seções
    "portfolio_title": "Nossos Projetos",
    "portfolio_subtitle": "Sites que já desenvolvemos para negócios reais. Clique para visitar e ver de perto.",
    "services_title": "Criação de sites e desenvolvimento web",
    "services_subtitle": "Cada projeto é único. Por isso desenvolvemos sites personalizados, focados em performance, credibilidade e conversão.",
    "why_title": "Por que escolher a NEXUS?",
    "why_subtitle": "Tecnologia, design e estratégia trabalhando juntos pelo crescimento do seu negócio.",
    "process_title": "Processo de criação",
    "process_subtitle": "Do primeiro contato ao site no ar, com transparência em cada etapa.",
    "testimonials_title": "O que nossos clientes dizem",
    "testimonials_subtitle": "A confiança de quem já tem um site trabalhando pela própria marca.",
    "pricing_title": "Planos e investimento",
    "pricing_subtitle": "Opções claras para diferentes momentos do seu negócio. Todos os projetos são sob medida.",
    "contact_title": "Vamos criar seu site?",
    "contact_subtitle": "Conte o que você precisa. Respondemos rápido pelo WhatsApp com uma proposta personalizada.",
    "footer_text": "Agência especializada na criação de sites profissionais para pequenas empresas, comércios e empreendedores.",
    # CTA final
    "cta_title": "Seu próximo site pode começar hoje.",
    "cta_text": "Vamos transformar sua ideia em uma presença digital que realmente trabalha pelo seu negócio.",
    "cta_button": "Fazer orçamento",
    # Analytics
    "google_analytics_id": "",
    "meta_pixel_id": "",
}

DEFAULT_CATEGORIES = [
    "Lojas virtuais",
    "Sites institucionais",
    "Restaurantes e lanchonetes",
    "Barbearias e salões",
    "Landing pages",
    "Sites para prestadores de serviços",
]

DEFAULT_SERVICES = [
    ("Criação de sites profissionais", "Sites sob medida que apresentam sua empresa com credibilidade e transformam visitantes em clientes.", "sparkles", "A partir de R$ 1.490", 0),
    ("Desenvolvimento de lojas virtuais", "E-commerce completo, com catálogo, carrinho e pagamento, pronto para vender todos os dias.", "cart", "A partir de R$ 3.490", 1),
    ("Landing pages para vendas", "Páginas únicas, rápidas e persuasivas, focadas em uma oferta e em gerar leads.", "target", "A partir de R$ 890", 0),
    ("Sites institucionais", "Presença digital sólida para empresas que querem fortalecer a marca e a confiança.", "building", "A partir de R$ 1.890", 0),
    ("Reformulação de sites antigos", "Seu site atual repensado: novo visual, mais velocidade, melhor experiência e SEO.", "refresh", "A partir de R$ 1.190", 0),
    ("Otimização para dispositivos móveis", "Sites que funcionam perfeitamente em celulares, tablets e computadores — sem perder conversão.", "mobile", "A partir de R$ 690", 0),
]

DEFAULT_TESTIMONIALS = [
    ("Mariana Alves", "Lojista — Moda feminina", "Antes meu site era só uma vitrine parada. Hoje recebo pedidos todos os dias pelo site e pelo WhatsApp. A NEXUS entendeu exatamente o que eu precisava.", 5),
    ("Carlos Eduardo", "Dono de barbearia", "Fiquei impressionado com o acabamento. O site ficou melhor do que eu imaginei e meus clientes agendam direto por ele.", 5),
    ("Fernanda Rocha", "Restaurante", "Cardápio digital, fotos bonitas e um site rápido no celular. As reservas aumentaram depois da entrega.", 5),
]

DEFAULT_LEADS = [
    ("Exemplo — João Pereira", "(11) 98888-7777", "Site institucional", "Preciso de um site para minha empresa de instalações elétricas, com portfólio de serviços e contato pelo WhatsApp.", "formulario", "novo"),
    ("Exemplo — Ana Lima", "(11) 97777-6666", "Loja virtual", "Tenho uma loja de roupas e quero começar a vender online.", "whatsapp", "em contato"),
]


DEFAULT_PLANS = [
    ("Site Essencial", "Para quem está começando", "R$ 1.490",
     ["Até 5 páginas", "Design responsivo", "Formulário de contato", "Botão de WhatsApp", "Entrega em 7 dias"], 0),
    ("Site Profissional", "O mais escolhido", "R$ 2.490",
     ["Até 12 páginas", "Identidade visual própria", "Galeria de fotos", "SEO básico", "Blog integrado", "Entrega em 12 dias"], 1),
    ("Loja Virtual", "Para vender online", "R$ 3.490",
     ["Catálogo completo", "Carrinho e pagamento", "Cupom de desconto", "Gestão de pedidos", "Treinamento em vídeo", "Entrega em 21 dias"], 0),
]


def ensure_schema(db_path: str):
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()


def seed(app, admin_email: str, admin_password: str):
    """Cria os dados iniciais apenas quando o banco está vazio."""
    db = get_db()
    has_settings = db.execute("SELECT 1 FROM settings LIMIT 1").fetchone()
    if not has_settings:
        for key, value in DEFAULT_SETTINGS.items():
            db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))

    has_user = db.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    if not has_user:
        db.execute(
            "INSERT INTO users (email, password_hash, name, created_at) VALUES (?, ?, ?, ?)",
            (admin_email.lower().strip(), hash_password(admin_password), "Administrador NEXUS", now()),
        )

    has_cat = db.execute("SELECT 1 FROM categories LIMIT 1").fetchone()
    if not has_cat:
        for i, name in enumerate(DEFAULT_CATEGORIES):
            db.execute(
                "INSERT OR IGNORE INTO categories (name, slug, position, created_at) VALUES (?, ?, ?, ?)",
                (name, slugify(name), i, now()),
            )

    has_svc = db.execute("SELECT 1 FROM services LIMIT 1").fetchone()
    if not has_svc:
        for i, (title, desc, icon, price, highlight) in enumerate(DEFAULT_SERVICES):
            db.execute(
                "INSERT INTO services (title, description, icon, price, highlight, position) VALUES (?, ?, ?, ?, ?, ?)",
                (title, desc, icon, price, highlight, i),
            )

    has_test = db.execute("SELECT 1 FROM testimonials LIMIT 1").fetchone()
    if not has_test:
        for i, (author, role, content, rating) in enumerate(DEFAULT_TESTIMONIALS):
            db.execute(
                "INSERT INTO testimonials (author, role, content, rating, position, published) VALUES (?, ?, ?, ?, ?, 1)",
                (author, role, content, rating, i),
            )

    has_plan = db.execute("SELECT 1 FROM plans LIMIT 1").fetchone()
    if not has_plan:
        import json as _json
        for i, (name, tag, price, feats, hl) in enumerate(DEFAULT_PLANS):
            db.execute(
                "INSERT INTO plans (name, tagline, price, features, highlight, position, published) "
                "VALUES (?, ?, ?, ?, ?, ?, 1)",
                (name, tag, price, _json.dumps(feats, ensure_ascii=False), hl, i),
            )

    has_lead = db.execute("SELECT 1 FROM leads LIMIT 1").fetchone()
    if not has_lead:
        for name, phone, site_type, message, source, status in DEFAULT_LEADS:
            db.execute(
                "INSERT INTO leads (name, phone, site_type, message, source, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, phone, site_type, message, source, status, now()),
            )

    db.commit()
