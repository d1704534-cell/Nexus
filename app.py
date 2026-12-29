"""NEXUS — Agência de criação de sites. Aplicação Flask."""
import json
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta
from functools import wraps
from io import BytesIO
from pathlib import Path
from urllib.parse import quote

from flask import (
    Flask, abort, flash, g, jsonify, redirect, render_template,
    request, session, url_for,
)
from PIL import Image, ImageOps
from werkzeug.security import safe_join

import db as dbm

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_EXT = {"png", "jpg", "jpeg", "webp", "gif", "svg"}
MAX_UPLOAD_MB = 8


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    # Atrás de proxy reverso (nginx, Render, Railway, Fly...): confia em X-Forwarded-*
    # para que url_for/redirect/canonical usem https e o host corretos.
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

    app.config["SECRET_KEY"] = os.environ.get("NEXUS_SECRET_KEY") or _load_or_create_secret()
    app.config["DATABASE"] = os.environ.get(
        "NEXUS_DATABASE", str(BASE_DIR / "instance" / "nexus.db")
    )
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    # Em produção (HTTPS) o cookie do admin só trafega por conexão segura.
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("NEXUS_HTTPS", "1") == "1"
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)
    app.config["UPLOAD_DIR"] = BASE_DIR / "static" / "uploads"
    app.config["UPLOAD_DIR"].mkdir(parents=True, exist_ok=True)
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    dbm.init_app(app)
    dbm.ensure_schema(app.config["DATABASE"])

    admin_email = os.environ.get("NEXUS_ADMIN_EMAIL", "admin@nexus.com")
    admin_password = os.environ.get("NEXUS_ADMIN_PASSWORD", "nexus123")

    with app.app_context():
        dbm.seed(app, admin_email, admin_password)
        # Permite trocar a senha do admin só por variável de ambiente em produção.
        if os.environ.get("NEXUS_ADMIN_PASSWORD"):
            db = dbm.get_db()
            row = db.execute("SELECT id, password_hash FROM users WHERE email = ?", (admin_email.lower().strip(),)).fetchone()
            if row and not dbm.check_password(admin_password, row["password_hash"]):
                db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (dbm.hash_password(admin_password), row["id"]))
                db.commit()

    register_routes(app)
    register_filters(app)
    register_errors(app)
    return app


def _load_or_create_secret() -> str:
    path = BASE_DIR / "instance" / "secret.key"
    if path.exists():
        return path.read_text().strip()
    key = secrets.token_hex(32)
    path.write_text(key)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def whatsapp_link(number: str, message: str = "") -> str:
    digits = re.sub(r"\D", "", number or "")
    text = quote(message or "", safe="")
    return f"https://wa.me/{digits}?text={text}" if text else f"https://wa.me/{digits}"


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url


def parse_gallery(raw) -> list:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    try:
        data = json.loads(raw or "[]")
        return [str(x).strip() for x in data if str(x).strip()]
    except (ValueError, TypeError):
        return []


def save_upload(file_storage, alt: str = "") -> str:
    """Valida, redimensiona e grava uma imagem. Retorna o caminho público."""
    if not file_storage or not file_storage.filename:
        return ""
    ext = file_storage.filename.rsplit(".", 1)[-1].lower() if "." in file_storage.filename else ""
    if ext not in ALLOWED_EXT:
        raise ValueError("Formato de imagem não suportado. Use PNG, JPG, WEBP, GIF ou SVG.")
    name = f"{uuid.uuid4().hex[:14]}.{ext}"
    dest = Path(current_upload_dir()) / name
    raw = file_storage.read()
    if len(raw) > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"Imagem maior que {MAX_UPLOAD_MB} MB.")
    if ext == "svg":
        dest.write_bytes(raw)
    else:
        try:
            img = Image.open(BytesIO(raw))
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            img.thumbnail((1600, 1600), Image.LANCZOS)
            if ext in ("jpg", "jpeg"):
                img = img.convert("RGB")
                img.save(dest, "JPEG", quality=84, optimize=True, progressive=True)
            elif ext == "webp":
                img.save(dest, "WEBP", quality=82, method=4)
            elif ext == "gif":
                img.save(dest, "GIF")
            else:
                img.save(dest, "PNG", optimize=True)
        except Exception as exc:  # noqa: BLE001
            raise ValueError("Não foi possível ler a imagem enviada.") from exc
    return f"/static/uploads/{name}"


def current_upload_dir() -> Path:
    from flask import current_app
    return Path(current_app.config["UPLOAD_DIR"])


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("admin_login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def admin_api(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("admin_id"):
            return jsonify({"ok": False, "error": "Não autenticado"}), 401
        return view(*args, **kwargs)
    return wrapper


def get_settings() -> dict:
    db = dbm.get_db()
    return {r["key"]: r["value"] for r in db.execute("SELECT key, value FROM settings")}


def get_categories():
    return dbm.get_db().execute("SELECT * FROM categories ORDER BY position, name").fetchall()


def get_projects(include_unpublished=False, category_slug=None):
    db = dbm.get_db()
    sql = (
        "SELECT p.*, c.name AS category_name, c.slug AS category_slug "
        "FROM projects p LEFT JOIN categories c ON c.id = p.category_id "
    )
    params = []
    where = []
    if not include_unpublished:
        where.append("p.published = 1")
    if category_slug and category_slug != "todos":
        where.append("c.slug = ?")
        params.append(category_slug)
    if where:
        sql += "WHERE " + " AND ".join(where) + " "
    sql += "ORDER BY p.featured DESC, p.position, p.id DESC"
    return db.execute(sql, params).fetchall()


# --------------------------------------------------------------------------
# Filters
# --------------------------------------------------------------------------

def register_filters(app):
    @app.context_processor
    def inject_globals():
        s = get_settings()
        return {
            "settings": s,
            "brand": s.get("brand_name", "NEXUS"),
            "wa_link": whatsapp_link(s.get("whatsapp_number", ""), s.get("whatsapp_message", "")),
            "current_year": datetime.now().year,
        }

    @app.template_filter("wa")
    def wa_filter(text):
        s = get_settings()
        msg = f"Olá! Vim pelo site da NEXUS e gostaria de saber mais sobre: {text}."
        return whatsapp_link(s.get("whatsapp_number", ""), msg)

    @app.template_filter("nl2br")
    def nl2br(text):
        from markupsafe import Markup, escape
        return Markup("<br>".join(str(escape(line)) for line in (text or "").split("\n")))

    @app.template_filter("plan_features")
    def plan_features(raw):
        if isinstance(raw, list):
            return raw
        try:
            data = json.loads(raw or "[]")
            return data if isinstance(data, list) else []
        except (ValueError, TypeError):
            return []


# --------------------------------------------------------------------------
# Routes — Público
# --------------------------------------------------------------------------

def register_routes(app):
    @app.route("/")
    def index():
        s = get_settings()
        db = dbm.get_db()
        cats = get_categories()
        projects = get_projects()
        services = db.execute("SELECT * FROM services ORDER BY position, id").fetchall()
        testimonials = db.execute(
            "SELECT * FROM testimonials WHERE published = 1 ORDER BY position, id"
        ).fetchall()
        plans = db.execute(
            "SELECT * FROM plans WHERE published = 1 ORDER BY position, id"
        ).fetchall()
        return render_template(
            "index.html",
            s=s,
            categories=cats,
            projects=projects,
            services=services,
            testimonials=testimonials,
            plans=plans,
            active_cat=request.args.get("cat", "todos"),
        )

    @app.route("/projetos")
    def projects_page():
        s = get_settings()
        cats = get_categories()
        cat = request.args.get("cat", "todos")
        projects = get_projects(category_slug=cat)
        return render_template(
            "projects.html",
            s=s,
            categories=cats,
            projects=projects,
            active_cat=cat,
        )

    @app.route("/projetos/<int:project_id>")
    def project_detail(project_id):
        db = dbm.get_db()
        row = db.execute(
            "SELECT p.*, c.name AS category_name, c.slug AS category_slug "
            "FROM projects p LEFT JOIN categories c ON c.id = p.category_id "
            "WHERE p.id = ? AND p.published = 1",
            (project_id,),
        ).fetchone()
        if not row:
            abort(404)
        gallery = parse_gallery(row["gallery"])
        related = db.execute(
            "SELECT p.*, c.name AS category_name FROM projects p "
            "LEFT JOIN categories c ON c.id = p.category_id "
            "WHERE p.published = 1 AND p.id != ? AND p.category_id IS ? "
            "ORDER BY p.featured DESC, p.position LIMIT 3",
            (project_id, row["category_id"]),
        ).fetchall()
        return render_template(
            "project.html", project=row, gallery=gallery, related=related,
            s=get_settings(),
        )

    @app.route("/servicos")
    def services_page():
        db = dbm.get_db()
        services = db.execute("SELECT * FROM services ORDER BY position, id").fetchall()
        return render_template("services.html", services=services, s=get_settings())

    @app.route("/contato")
    def contact_page():
        db = dbm.get_db()
        services = db.execute("SELECT title FROM services ORDER BY position, id").fetchall()
        return render_template("contact.html", services=services, s=get_settings())

    @app.route("/orcamento", methods=["POST"])
    def lead_submit():
        name = (request.form.get("name") or "").strip()[:120]
        phone = (request.form.get("phone") or "").strip()[:40]
        site_type = (request.form.get("site_type") or "").strip()[:120]
        message = (request.form.get("message") or "").strip()[:2000]
        source = (request.form.get("source") or "formulario").strip()[:30]
        if not name or len(re.sub(r"\D", "", phone)) < 8:
            return jsonify({"ok": False, "error": "Informe seu nome e um telefone válido."}), 400
        db = dbm.get_db()
        cur = db.execute(
            "INSERT INTO leads (name, phone, site_type, message, source, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'novo', ?)",
            (name, phone, site_type, message, source, dbm.now()),
        )
        db.commit()
        s = get_settings()
        wa_text = (
            f"Olá! Sou {name}. Meu telefone é {phone}. "
            f"Tipo de site: {site_type or 'não informado'}. "
            f"{('Projeto: ' + message) if message else ''}"
        ).strip()
        return jsonify({
            "ok": True,
            "lead_id": cur.lastrowid,
            "whatsapp": whatsapp_link(s.get("whatsapp_number", ""), wa_text),
        })

    @app.route("/sitemap.xml")
    def sitemap():
        db = dbm.get_db()
        base = request.url_root.rstrip("/")
        urls = [("", "1.0"), ("projetos", "0.9"), ("servicos", "0.8"), ("contato", "0.7")]
        out = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for path, prio in urls:
            out.append(f"<url><loc>{base}/{path}</loc><priority>{prio}</priority></url>")
        for p in db.execute("SELECT id, updated_at FROM projects WHERE published = 1").fetchall():
            out.append(f"<url><loc>{base}/projetos/{p['id']}</loc><priority>0.6</priority></url>")
        out.append("</urlset>")
        return app.response_class("\n".join(out), mimetype="application/xml")

    @app.route("/robots.txt")
    def robots():
        return app.response_class(
            f"User-agent: *\nAllow: /\nDisallow: /admin\nSitemap: {request.url_root.rstrip('/')}/sitemap.xml\n",
            mimetype="text/plain",
        )

    # ----------------------------------------------------------------------
    # Admin — autenticação
    # ----------------------------------------------------------------------

    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if session.get("admin_id"):
            return redirect(url_for("admin_dashboard"))
        error = None
        if request.method == "POST":
            email = (request.form.get("email") or "").strip().lower()
            password = request.form.get("password") or ""
            db = dbm.get_db()
            user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if user and dbm.check_password(password, user["password_hash"]):
                session.clear()
                session.permanent = True
                session["admin_id"] = user["id"]
                session["admin_name"] = user["name"]
                nxt = request.args.get("next") or url_for("admin_dashboard")
                if not nxt.startswith("/"):
                    nxt = url_for("admin_dashboard")
                return redirect(nxt)
            error = "E-mail ou senha incorretos."
        return render_template("admin/login.html", error=error)

    @app.route("/admin/logout")
    def admin_logout():
        session.clear()
        return redirect(url_for("admin_login"))

    # ----------------------------------------------------------------------
    # Admin — páginas
    # ----------------------------------------------------------------------

    @app.route("/admin")
    @login_required
    def admin_dashboard():
        db = dbm.get_db()
        stats = {
            "projects": db.execute("SELECT COUNT(*) c FROM projects").fetchone()["c"],
            "published": db.execute("SELECT COUNT(*) c FROM projects WHERE published=1").fetchone()["c"],
            "categories": db.execute("SELECT COUNT(*) c FROM categories").fetchone()["c"],
            "services": db.execute("SELECT COUNT(*) c FROM services").fetchone()["c"],
            "testimonials": db.execute("SELECT COUNT(*) c FROM testimonials").fetchone()["c"],
            "leads": db.execute("SELECT COUNT(*) c FROM leads").fetchone()["c"],
            "leads_new": db.execute("SELECT COUNT(*) c FROM leads WHERE status='novo'").fetchone()["c"],
            "media": db.execute("SELECT COUNT(*) c FROM media").fetchone()["c"],
        }
        recent_projects = db.execute(
            "SELECT p.*, c.name AS category_name FROM projects p "
            "LEFT JOIN categories c ON c.id=p.category_id ORDER BY p.id DESC LIMIT 5"
        ).fetchall()
        recent_leads = db.execute("SELECT * FROM leads ORDER BY id DESC LIMIT 5").fetchall()
        by_cat = db.execute(
            "SELECT c.name, COUNT(p.id) total FROM categories c "
            "LEFT JOIN projects p ON p.category_id = c.id GROUP BY c.id ORDER BY total DESC, c.position"
        ).fetchall()
        return render_template(
            "admin/dashboard.html", stats=stats, recent_projects=recent_projects,
            recent_leads=recent_leads, by_cat=by_cat, active="dashboard",
        )

    @app.route("/admin/projetos")
    @login_required
    def admin_projects():
        db = dbm.get_db()
        rows = db.execute(
            "SELECT p.*, c.name AS category_name FROM projects p "
            "LEFT JOIN categories c ON c.id=p.category_id ORDER BY p.position, p.id DESC"
        ).fetchall()
        return render_template("admin/projects.html", projects=rows, active="projects")

    @app.route("/admin/projetos/novo", methods=["GET", "POST"])
    @login_required
    def admin_project_new():
        if request.method == "POST":
            return _save_project(None)
        return render_template(
            "admin/project_form.html", project=None, gallery=[],
            categories=get_categories(), active="projects",
        )

    @app.route("/admin/projetos/<int:project_id>/editar", methods=["GET", "POST"])
    @login_required
    def admin_project_edit(project_id):
        db = dbm.get_db()
        project = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not project:
            abort(404)
        if request.method == "POST":
            return _save_project(project_id)
        return render_template(
            "admin/project_form.html", project=project, gallery=parse_gallery(project["gallery"]),
            categories=get_categories(), active="projects",
        )

    def _save_project(project_id):
        db = dbm.get_db()
        title = (request.form.get("title") or "").strip()[:160]
        client = (request.form.get("client") or "").strip()[:160]
        description = (request.form.get("description") or "").strip()[:4000]
        url = normalize_url(request.form.get("url") or "")[:400]
        category_id = request.form.get("category_id") or None
        featured = 1 if request.form.get("featured") else 0
        published = 1 if request.form.get("published") else 0
        position = int(request.form.get("position") or 0)
        if not title:
            flash("O nome do projeto é obrigatório.", "error")
            return redirect(request.url)

        existing_cover = ""
        existing_gallery = []
        if project_id:
            row = db.execute("SELECT cover_image, gallery FROM projects WHERE id = ?", (project_id,)).fetchone()
            existing_cover = row["cover_image"] if row else ""
            existing_gallery = parse_gallery(row["gallery"] if row else "[]")

        try:
            cover = existing_cover
            file = request.files.get("cover")
            if file and file.filename:
                cover = save_upload(file)
            gallery = list(existing_gallery)
            for f in request.files.getlist("gallery"):
                if f and f.filename:
                    gallery.append(save_upload(f))
            # remover imagens marcadas
            remove = set(request.form.getlist("remove_gallery"))
            if remove:
                gallery = [g for g in gallery if g not in remove]
            cover_url = request.form.get("cover_url") or ""
            if cover_url.strip():
                cover = cover_url.strip()
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(request.url)

        gallery_json = json.dumps(gallery)
        if project_id:
            db.execute(
                "UPDATE projects SET title=?, client=?, description=?, category_id=?, url=?, "
                "cover_image=?, gallery=?, featured=?, published=?, position=?, updated_at=? WHERE id=?",
                (title, client, description, category_id, url, cover, gallery_json,
                 featured, published, position, dbm.now(), project_id),
            )
            flash("Projeto atualizado com sucesso.", "success")
        else:
            db.execute(
                "INSERT INTO projects (title, client, description, category_id, url, cover_image, "
                "gallery, featured, published, position, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (title, client, description, category_id, url, cover, gallery_json,
                 featured, published, position, dbm.now(), dbm.now()),
            )
            flash("Projeto adicionado ao portfólio.", "success")
        db.commit()
        return redirect(url_for("admin_projects"))

    @app.route("/admin/projetos/<int:project_id>/excluir", methods=["POST"])
    @login_required
    def admin_project_delete(project_id):
        db = dbm.get_db()
        db.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        db.commit()
        flash("Projeto excluído.", "success")
        return redirect(url_for("admin_projects"))

    @app.route("/admin/categorias", methods=["GET", "POST"])
    @login_required
    def admin_categories():
        db = dbm.get_db()
        if request.method == "POST":
            name = (request.form.get("name") or "").strip()[:100]
            if name:
                slug = dbm.slugify(name)
                exists = db.execute("SELECT id FROM categories WHERE slug=? OR name=?", (slug, name)).fetchone()
                if exists:
                    flash("Já existe uma categoria com esse nome.", "error")
                else:
                    pos = db.execute("SELECT COALESCE(MAX(position), -1)+1 p FROM categories").fetchone()["p"]
                    db.execute(
                        "INSERT INTO categories (name, slug, position, created_at) VALUES (?, ?, ?, ?)",
                        (name, slug, pos, dbm.now()),
                    )
                    db.commit()
                    flash("Categoria criada.", "success")
            return redirect(url_for("admin_categories"))
        rows = db.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM projects p WHERE p.category_id=c.id) total "
            "FROM categories c ORDER BY c.position, c.name"
        ).fetchall()
        return render_template("admin/categories.html", categories=rows, active="categories")

    @app.route("/admin/categorias/<int:cat_id>/editar", methods=["POST"])
    @login_required
    def admin_category_edit(cat_id):
        db = dbm.get_db()
        name = (request.form.get("name") or "").strip()[:100]
        if name:
            slug = dbm.slugify(name)
            dup = db.execute("SELECT id FROM categories WHERE (slug=? OR name=?) AND id!=?", (slug, name, cat_id)).fetchone()
            if dup:
                flash("Já existe uma categoria com esse nome.", "error")
            else:
                db.execute("UPDATE categories SET name=?, slug=? WHERE id=?", (name, slug, cat_id))
                db.commit()
                flash("Categoria atualizada.", "success")
        return redirect(url_for("admin_categories"))

    @app.route("/admin/categorias/<int:cat_id>/excluir", methods=["POST"])
    @login_required
    def admin_category_delete(cat_id):
        db = dbm.get_db()
        db.execute("DELETE FROM categories WHERE id = ?", (cat_id,))
        db.commit()
        flash("Categoria excluída. Projetos ficaram sem categoria.", "success")
        return redirect(url_for("admin_categories"))

    @app.route("/admin/servicos", methods=["GET", "POST"])
    @login_required
    def admin_services():
        db = dbm.get_db()
        if request.method == "POST":
            title = (request.form.get("title") or "").strip()[:120]
            if title:
                pos = db.execute("SELECT COALESCE(MAX(position), -1)+1 p FROM services").fetchone()["p"]
                db.execute(
                    "INSERT INTO services (title, description, icon, price, highlight, position) VALUES (?, ?, ?, ?, ?, ?)",
                    (title, (request.form.get("description") or "").strip()[:600],
                     (request.form.get("icon") or "globe")[:30],
                     (request.form.get("price") or "").strip()[:80],
                     1 if request.form.get("highlight") else 0, pos),
                )
                db.commit()
                flash("Serviço adicionado.", "success")
            return redirect(url_for("admin_services"))
        rows = db.execute("SELECT * FROM services ORDER BY position, id").fetchall()
        return render_template("admin/services.html", services=rows, active="services")

    @app.route("/admin/servicos/<int:svc_id>/editar", methods=["POST"])
    @login_required
    def admin_service_edit(svc_id):
        db = dbm.get_db()
        db.execute(
            "UPDATE services SET title=?, description=?, icon=?, price=?, highlight=?, position=? WHERE id=?",
            ((request.form.get("title") or "").strip()[:120],
             (request.form.get("description") or "").strip()[:600],
             (request.form.get("icon") or "globe")[:30],
             (request.form.get("price") or "").strip()[:80],
             1 if request.form.get("highlight") else 0,
             int(request.form.get("position") or 0), svc_id),
        )
        db.commit()
        flash("Serviço atualizado.", "success")
        return redirect(url_for("admin_services"))

    @app.route("/admin/servicos/<int:svc_id>/excluir", methods=["POST"])
    @login_required
    def admin_service_delete(svc_id):
        db = dbm.get_db()
        db.execute("DELETE FROM services WHERE id=?", (svc_id,))
        db.commit()
        flash("Serviço excluído.", "success")
        return redirect(url_for("admin_services"))

    @app.route("/admin/planos", methods=["GET", "POST"])
    @login_required
    def admin_plans():
        db = dbm.get_db()
        if request.method == "POST":
            name = (request.form.get("name") or "").strip()[:120]
            if name:
                features = [
                    f.strip() for f in (request.form.get("features") or "").split("\n") if f.strip()
                ]
                pos = db.execute("SELECT COALESCE(MAX(position), -1)+1 p FROM plans").fetchone()["p"]
                db.execute(
                    "INSERT INTO plans (name, tagline, price, features, cta_text, highlight, position, published) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (name, (request.form.get("tagline") or "").strip()[:160],
                     (request.form.get("price") or "").strip()[:80],
                     json.dumps(features, ensure_ascii=False),
                     (request.form.get("cta_text") or "Solicitar orçamento").strip()[:80],
                     1 if request.form.get("highlight") else 0, pos,
                     1 if request.form.get("published") else 0),
                )
                db.commit()
                flash("Plano adicionado.", "success")
            return redirect(url_for("admin_plans"))
        rows = db.execute("SELECT * FROM plans ORDER BY position, id").fetchall()
        return render_template("admin/plans.html", plans=rows, active="plans")

    @app.route("/admin/planos/<int:plan_id>/editar", methods=["POST"])
    @login_required
    def admin_plan_edit(plan_id):
        db = dbm.get_db()
        features = [
            f.strip() for f in (request.form.get("features") or "").split("\n") if f.strip()
        ]
        db.execute(
            "UPDATE plans SET name=?, tagline=?, price=?, features=?, cta_text=?, "
            "highlight=?, published=?, position=? WHERE id=?",
            ((request.form.get("name") or "").strip()[:120],
             (request.form.get("tagline") or "").strip()[:160],
             (request.form.get("price") or "").strip()[:80],
             json.dumps(features, ensure_ascii=False),
             (request.form.get("cta_text") or "Solicitar orçamento").strip()[:80],
             1 if request.form.get("highlight") else 0,
             1 if request.form.get("published") else 0,
             int(request.form.get("position") or 0), plan_id),
        )
        db.commit()
        flash("Plano atualizado.", "success")
        return redirect(url_for("admin_plans"))

    @app.route("/admin/planos/<int:plan_id>/excluir", methods=["POST"])
    @login_required
    def admin_plan_delete(plan_id):
        db = dbm.get_db()
        db.execute("DELETE FROM plans WHERE id=?", (plan_id,))
        db.commit()
        flash("Plano excluído.", "success")
        return redirect(url_for("admin_plans"))

    @app.route("/admin/depoimentos", methods=["GET", "POST"])
    @login_required
    def admin_testimonials():
        db = dbm.get_db()
        if request.method == "POST":
            author = (request.form.get("author") or "").strip()[:120]
            content = (request.form.get("content") or "").strip()[:1000]
            if author and content:
                pos = db.execute("SELECT COALESCE(MAX(position), -1)+1 p FROM testimonials").fetchone()["p"]
                db.execute(
                    "INSERT INTO testimonials (author, role, content, rating, position, published) VALUES (?, ?, ?, ?, ?, ?)",
                    (author, (request.form.get("role") or "").strip()[:120], content,
                     int(request.form.get("rating") or 5), pos,
                     1 if request.form.get("published") else 0),
                )
                db.commit()
                flash("Depoimento adicionado.", "success")
            return redirect(url_for("admin_testimonials"))
        rows = db.execute("SELECT * FROM testimonials ORDER BY position, id").fetchall()
        return render_template("admin/testimonials.html", testimonials=rows, active="testimonials")

    @app.route("/admin/depoimentos/<int:t_id>/editar", methods=["POST"])
    @login_required
    def admin_testimonial_edit(t_id):
        db = dbm.get_db()
        db.execute(
            "UPDATE testimonials SET author=?, role=?, content=?, rating=?, published=? WHERE id=?",
            ((request.form.get("author") or "").strip()[:120],
             (request.form.get("role") or "").strip()[:120],
             (request.form.get("content") or "").strip()[:1000],
             int(request.form.get("rating") or 5),
             1 if request.form.get("published") else 0, t_id),
        )
        db.commit()
        flash("Depoimento atualizado.", "success")
        return redirect(url_for("admin_testimonials"))

    @app.route("/admin/depoimentos/<int:t_id>/excluir", methods=["POST"])
    @login_required
    def admin_testimonial_delete(t_id):
        db = dbm.get_db()
        db.execute("DELETE FROM testimonials WHERE id=?", (t_id,))
        db.commit()
        flash("Depoimento excluído.", "success")
        return redirect(url_for("admin_testimonials"))

    @app.route("/admin/conteudo", methods=["GET", "POST"])
    @login_required
    def admin_content():
        db = dbm.get_db()
        if request.method == "POST":
            allowed = [k for k in dbm.DEFAULT_SETTINGS if not k.startswith(("whatsapp", "email", "phone", "instagram", "google_", "meta_"))]
            for key in allowed:
                if key in request.form:
                    dbm.set_setting(key, request.form.get(key, "").strip())
            # upload do banner principal
            file = request.files.get("hero_image_file")
            if file and file.filename:
                try:
                    dbm.set_setting("hero_image", save_upload(file))
                except ValueError as exc:
                    flash(str(exc), "error")
            db.commit()
            flash("Textos da página inicial atualizados.", "success")
            return redirect(url_for("admin_content"))
        return render_template("admin/content.html", s=get_settings(), active="content")

    @app.route("/admin/contato", methods=["GET", "POST"])
    @login_required
    def admin_contact():
        if request.method == "POST":
            for key in ("whatsapp_number", "whatsapp_message", "email", "phone_display",
                        "location", "instagram", "hours", "google_analytics_id", "meta_pixel_id"):
                if key in request.form:
                    dbm.set_setting(key, request.form.get(key, "").strip())
            dbm.get_db().commit()
            flash("Informações de contato atualizadas.", "success")
            return redirect(url_for("admin_contact"))
        return render_template("admin/contact.html", s=get_settings(), active="contact")

    @app.route("/admin/leads")
    @login_required
    def admin_leads():
        db = dbm.get_db()
        rows = db.execute("SELECT * FROM leads ORDER BY id DESC").fetchall()
        return render_template("admin/leads.html", leads=rows, active="leads")

    @app.route("/admin/leads/<int:lead_id>/status", methods=["POST"])
    @login_required
    def admin_lead_status(lead_id):
        status = (request.form.get("status") or "novo")[:20]
        db = dbm.get_db()
        db.execute("UPDATE leads SET status=? WHERE id=?", (status, lead_id))
        db.commit()
        return redirect(url_for("admin_leads"))

    @app.route("/admin/leads/<int:lead_id>/excluir", methods=["POST"])
    @login_required
    def admin_lead_delete(lead_id):
        db = dbm.get_db()
        db.execute("DELETE FROM leads WHERE id=?", (lead_id,))
        db.commit()
        flash("Lead excluído.", "success")
        return redirect(url_for("admin_leads"))

    @app.route("/admin/midia")
    @login_required
    def admin_media():
        db = dbm.get_db()
        rows = db.execute("SELECT * FROM media ORDER BY id DESC").fetchall()
        return render_template("admin/media.html", media=rows, active="media")

    @app.route("/admin/midia/upload", methods=["POST"])
    @login_required
    def admin_media_upload():
        files = request.files.getlist("files")
        if not files:
            flash("Selecione ao menos uma imagem.", "error")
            return redirect(url_for("admin_media"))
        db = dbm.get_db()
        count = 0
        for f in files:
            if f and f.filename:
                try:
                    path = save_upload(f)
                except ValueError as exc:
                    flash(f"{f.filename}: {exc}", "error")
                    continue
                db.execute(
                    "INSERT INTO media (filename, original_name, alt, created_at) VALUES (?, ?, ?, ?)",
                    (path, f.filename, (request.form.get("alt") or "").strip()[:160], dbm.now()),
                )
                count += 1
        db.commit()
        flash(f"{count} imagem(ns) enviada(s).", "success")
        return redirect(url_for("admin_media"))

    @app.route("/admin/midia/<int:media_id>/excluir", methods=["POST"])
    @login_required
    def admin_media_delete(media_id):
        db = dbm.get_db()
        row = db.execute("SELECT * FROM media WHERE id=?", (media_id,)).fetchone()
        if row:
            fname = Path(row["filename"]).name
            p = current_upload_dir() / fname
            if p.exists():
                p.unlink()
            db.execute("DELETE FROM media WHERE id=?", (media_id,))
            db.commit()
        flash("Imagem excluída.", "success")
        return redirect(url_for("admin_media"))

    # API auxiliar para upload via AJAX no formulário de projeto
    @app.route("/admin/api/upload", methods=["POST"])
    @admin_api
    def admin_api_upload():
        file = request.files.get("file")
        try:
            path = save_upload(file)
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        if not path:
            return jsonify({"ok": False, "error": "Nenhum arquivo enviado."}), 400
        db = dbm.get_db()
        db.execute(
            "INSERT INTO media (filename, original_name, alt, created_at) VALUES (?, ?, ?, ?)",
            (path, file.filename, "", dbm.now()),
        )
        db.commit()
        return jsonify({"ok": True, "url": path})

    @app.route("/admin/contato/teste")
    @login_required
    def admin_test_whatsapp():
        s = get_settings()
        return redirect(whatsapp_link(s.get("whatsapp_number", ""), s.get("whatsapp_message", "")))

    # ----------------------------------------------------------------------
    # Erros
    # ----------------------------------------------------------------------

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("404.html"), 404

    @app.errorhandler(413)
    def too_large(_e):
        flash(f"Arquivo muito grande (máx. {MAX_UPLOAD_MB} MB).", "error")
        return redirect(request.referrer or url_for("admin_projects")), 413


def register_errors(app):
    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return resp


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8102, debug=False)
