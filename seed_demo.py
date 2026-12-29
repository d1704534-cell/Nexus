"""Popula o banco da NEXUS com projetos demonstrativos (exemplos) e cria o admin."""
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import db as dbm  # noqa: E402

DB = Path(__file__).resolve().parent / "instance" / "nexus.db"
IMG = "/static/img/projetos"

DEMO = [
    {
        "title": "Aroma & Brasa",
        "client": "Aroma & Brasa Restaurante",
        "description": "Site completo para restaurante com cardápio digital interativo, sistema de reservas e integração com delivery. O cardápio é carregado por categorias com fotos e permite pedido direto pelo WhatsApp. O layout prioriza o mobile, onde concentra 78% das visitas do segmento.",
        "category": "restaurantes-e-lanchonetes",
        "url": "https://exemplo.aromaebrasa.com.br",
        "cover": f"{IMG}/p1.png",
        "gallery": [f"{IMG}/p1.png"],
        "featured": 1,
    },
    {
        "title": "Barbearia Gepetto",
        "client": "Gepetto Barbershop",
        "description": "Landing page de captação com página de serviços, preços visíveis e agenda online. Identidade visual clássica com tipografia serifada e paleta de Couro e ouro, transmitindo o posicionamento premium do salão.",
        "category": "barbearias-e-saloes",
        "url": "https://exemplo.gepettobarber.com.br",
        "cover": f"{IMG}/p2.png",
        "gallery": [f"{IMG}/p2.png"],
        "featured": 1,
    },
    {
        "title": "SP Fitness Pro",
        "client": "SP Fitness Equipamentos",
        "description": "Site institucional com catálogo de equipamentos, galeria de projetos instalados e formulário de orçamento segmentado por tipo de projeto. Otimizado para busca em SEO e para carregar rápido em conexões móveis.",
        "category": "sites-institucionais",
        "url": "https://exemplo.spfitnesspro.com.br",
        "cover": f"{IMG}/p3.png",
        "gallery": [f"{IMG}/p3.png"],
        "featured": 0,
    },
    {
        "title": "Net Plus",
        "client": "Net Plus Operadora",
        "description": "Landing page de vendas para planos de internet fibra. Teste de cobertura por CEP, tabela de planos comparativa e formulário inteligente que qualifica o lead antes do contato comercial.",
        "category": "landing-pages",
        "url": "https://exemplo.netplus.com.br",
        "cover": f"{IMG}/p4.png",
        "gallery": [f"{IMG}/p4.png"],
        "featured": 0,
    },
    {
        "title": "Fitness Pro Assistência",
        "client": "Fitness Pro Assistência Técnica",
        "description": "Site de prestador de serviços com agenda de visitas, área de cobertura por bairro e artigos com dicas de manutenção. Cada página de serviço foi otimizada para busca local.",
        "category": "sites-para-prestadores-de-servicos",
        "url": "https://exemplo.fitnessproassistencia.com.br",
        "cover": f"{IMG}/p5.png",
        "gallery": [f"{IMG}/p5.png"],
        "featured": 0,
    },
    {
        "title": "Ateliê Bela Moda",
        "client": "Ateliê Bela Moda",
        "description": "Loja virtual de moda feminina com catálogo por categoria, carrinho persistente, cupom de desconto e integração com gateway de pagamento. Página de produto otimizada para conversão em celular.",
        "category": "lojas-virtuais",
        "url": "https://exemplo.ateliebela.com.br",
        "cover": f"{IMG}/p6.png",
        "gallery": [f"{IMG}/p6.png"],
        "featured": 1,
    },
]


def main():
    admin_email = os.environ.get("NEXUS_ADMIN_EMAIL", "admin@nexus.com")
    admin_password = os.environ.get("NEXUS_ADMIN_PASSWORD", "nexus123")

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.executescript(dbm.SCHEMA)
    conn.commit()

    # Usuário admin
    if not conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        conn.execute(
            "INSERT INTO users (email, password_hash, name, created_at) VALUES (?, ?, ?, ?)",
            (admin_email.lower(), dbm.hash_password(admin_password), "Administrador NEXUS", dbm.now()),
        )
        print("Admin criado:", admin_email)

    # Settings
    for k, v in dbm.DEFAULT_SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    # Categorias
    cats = {}
    for i, name in enumerate(dbm.DEFAULT_CATEGORIES):
        slug = dbm.slugify(name)
        conn.execute(
            "INSERT OR IGNORE INTO categories (name, slug, position, created_at) VALUES (?, ?, ?, ?)",
            (name, slug, i, dbm.now()),
        )
        row = conn.execute("SELECT id FROM categories WHERE slug = ?", (slug,)).fetchone()
        cats[slug] = row["id"]

    # Serviços
    if not conn.execute("SELECT 1 FROM services LIMIT 1").fetchone():
        for i, (t, d, ic, pr, hl) in enumerate(dbm.DEFAULT_SERVICES):
            conn.execute(
                "INSERT INTO services (title, description, icon, price, highlight, position) VALUES (?, ?, ?, ?, ?, ?)",
                (t, d, ic, pr, hl, i),
            )

    # Depoimentos
    if not conn.execute("SELECT 1 FROM testimonials LIMIT 1").fetchone():
        for i, (a, r, c, rt) in enumerate(dbm.DEFAULT_TESTIMONIALS):
            conn.execute(
                "INSERT INTO testimonials (author, role, content, rating, position, published) VALUES (?, ?, ?, ?, ?, 1)",
                (a, r, c, rt, i),
            )

    # Projetos demonstrativos
    import json
    for i, p in enumerate(DEMO):
        exists = conn.execute("SELECT id FROM projects WHERE title = ?", (p["title"],)).fetchone()
        if exists:
            continue
        conn.execute(
            "INSERT INTO projects (title, client, description, category_id, url, cover_image, "
            "gallery, featured, published, position, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
            (p["title"], p["client"], p["description"], cats.get(p["category"]),
             p["url"], p["cover"], json.dumps(p["gallery"]), p["featured"], i,
             dbm.now(), dbm.now()),
        )
        print("Projeto:", p["title"])

    # Leads de exemplo
    if not conn.execute("SELECT 1 FROM leads LIMIT 1").fetchone():
        for name, ph, st, msg, src, status in dbm.DEFAULT_LEADS:
            conn.execute(
                "INSERT INTO leads (name, phone, site_type, message, source, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (name, ph, st, msg, src, status, dbm.now()),
            )

    conn.commit()
    conn.close()
    print("Seed concluído.")


if __name__ == "__main__":
    main()
