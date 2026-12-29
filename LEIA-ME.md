# NEXUS — Site Institucional + Painel Administrativo

Site completo de agência de criação de sites, com **painel administrativo funcional** e banco de dados real.

---

## 1. Como rodar

```bash
cd nexus
pip3 install -r requirements.txt
python3 app.py
```

- **Site público:** http://localhost:8102
- **Painel admin:** http://localhost:8102/admin
- **Acesso demo:** `admin@nexus.com` / `nexus123`

---

## 1.1 Como publicar (passo a passo)

### Antes de tudo — troque o acesso

```bash
export NEXUS_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export NEXUS_ADMIN_EMAIL="voce@seudominio.com.br"
export NEXUS_ADMIN_PASSWORD="uma-senha-forte-com-12-caracteres"
```

- `NEXUS_SECRET_KEY`: assina a sessão do painel. Se ficar vazia, o app gera uma em `instance/secret.key` — funciona, mas defina em produção.
- `NEXUS_ADMIN_PASSWORD`: **sobrescreve a senha do admin no próximo start**. Troque a `nexus123` por uma forte antes de publicar.
- `NEXUS_HTTPS=0` só para testar local em http. Em produção deixe o padrão (`1`): o cookie do painel só trafega por HTTPS.

Há um modelo em `.env.example`. Se sua plataforma usa arquivo `.env`:

```bash
cp .env.example .env   # edite os valores
```

### Opção A — VPS com nginx (recomendado, controle total)

1. Suba o código para a VPS (ou `git clone` do repositório):
   ```bash
   sudo apt install python3-venv nginx
   cd /var/www/nexus
   python3 -m venv .venv && . .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Rode com gunicorn como serviço (systemd) — crie `/etc/systemd/system/nexus.service`:
   ```ini
   [Unit]
   Description=NEXUS
   After=network.target

   [Service]
   WorkingDirectory=/var/www/nexus
   Environment=NEXUS_SECRET_KEY=COLOQUE_AQUI
   Environment=NEXUS_ADMIN_EMAIL=voce@seudominio.com.br
   Environment=NEXUS_ADMIN_PASSWORD=SUA_SENHA_FORTE
   ExecStart=/var/www/nexus/.venv/bin/gunicorn --bind 127.0.0.1:8000 --workers 3 --threads 4 app:app
   Restart=always
   User=www-data

   [Install]
   WantedBy=multi-user.target
   ```
   ```bash
   sudo systemctl enable --now nexus
   ```
3. Configure o nginx (`/etc/nginx/sites-available/nexus`):
   ```nginx
   server {
       listen 80;
       server_name seudominio.com.br www.seudominio.com.br;
       client_max_body_size 10M;   # uploads de até 8 MB + folga

       location / {
           proxy_pass http://127.0.0.1:8000;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;
       }

       location /static/ {
           alias /var/www/nexus/static/;
           expires 7d;
       }
   }
   ```
   ```bash
   sudo ln -s /etc/nginx/sites-available/nexus /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   ```
4. HTTPS grátis com Let's Encrypt:
   ```bash
   sudo apt install certbot python3-certbot-nginx
   sudo certbot --nginx -d seudominio.com.br -d www.seudominio.com.br
   ```

O app já confia nos cabeçalhos `X-Forwarded-Proto/Host` (ProxyFix), então links, canonical, sitemap e redirects saem como `https://seudominio.com.br/...` automaticamente.

> **Imagens enviadas pelo painel** ficam em `static/uploads/`. No nginx acima o `/static/` é servido direto pelo disco — mantenha o `alias` apontando para a mesma pasta do projeto, senão os uploads novos não aparecem.

### Opção B — Docker (VPS, Render, Railway, Fly.io…)

```bash
docker build -t nexus .
docker run -d --name nexus -p 8000:8000 \
  -e NEXUS_SECRET_KEY="..." \
  -e NEXUS_ADMIN_EMAIL="voce@seudominio.com.br" \
  -e NEXUS_ADMIN_PASSWORD="senha-forte" \
  -v nexus_dados:/app/instance \
  -v nexus_uploads:/app/static/uploads \
  nexus
```

O `Dockerfile` já usa gunicorn e expõe a porta 8000. Em plataformas que usam `Procfile` (Render, Railway), basta apontar o serviço para o repositório — o `Procfile` sobe o gunicorn na porta `$PORT`.

### Checklist pós-publicação

- [ ] Abrir `https://seudominio.com.br` e `https://seudominio.com.br/admin`
- [ ] Login com o **novo** e-mail/senha (a senha demo não funciona mais)
- [ ] Testar envio do formulário de contato e o botão de WhatsApp
- [ ] Enviar uma imagem pelo painel → **Imagens** e conferir que aparece no site
- [ ] Conferir `/sitemap.xml` e `/robots.txt` com o domínio real
- [ ] Fazer backup de `instance/nexus.db` e `static/uploads/`
- [ ] Opcional: preencher GA4 e Meta Pixel em **Admin → Contato**

### Backup

```bash
cp instance/nexus.db backup-$(date +%F).db
tar czf uploads-$(date +%F).tar.gz static/uploads
```

---

## 1.2 Rodar em produção manualmente (sem systemd)

```bash
pip3 install gunicorn
gunicorn -w 4 -b 0.0.0.0:8000 "app:app"
```

> O `python3 app.py` é apenas para desenvolvimento local. Em produção use gunicorn (ou o Dockerfile).

---

## 2. Estrutura

```
nexus/
├── app.py                 # Rotas (públicas + admin), autenticação, upload
├── db.py                  # Schema SQLite, seed, helpers de settings
├── Dockerfile             # Imagem de produção (gunicorn)
├── Procfile               # Deploy em Render/Railway/Heroku
├── .env.example           # Modelo de variáveis de ambiente
├── seed_demo.py           # Popula projetos/serviços/depoimentos de demonstração
├── instance/
│   ├── nexus.db           # Banco de dados (gerado automaticamente)
│   └── secret.key         # Chave de sessão (gerada automaticamente)
├── static/
│   ├── css/style.css      # Identidade visual do site
│   ├── css/admin.css      # Identidade visual do painel
│   ├── js/main.js         # Menu, filtros, scroll, form, analytics
│   ├── js/admin.js        # Sidebar mobile, preview de upload
│   ├── img/projetos/      # Capturas demonstrativas do portfólio
│   └── uploads/           # Imagens enviadas pelo painel
└── templates/
    ├── base.html          # Layout do site
    ├── index.html         # Página inicial
    ├── projects.html      # Portfólio com filtros
    ├── project.html       # Detalhe do projeto
    ├── services.html      # Serviços
    ├── contact.html       # Contato
    ├── 404.html
    └── admin/             # Login + 9 telas do painel
```

---

## 3. Painel administrativo

Tudo é editável **sem tocar no código**. Cada alteração grava no SQLite e aparece imediatamente no site público.

| Seção | O que controla |
|---|---|
| **Dashboard** | Contadores, projetos recentes, solicitações, projetos por categoria, ações rápidas |
| **Projetos** | Criar, editar, excluir, publicar/despublicar, marcar destaque, ordem de exibição, capa, galeria de screenshots, link do site, cliente, descrição, categoria |
| **Categorias** | Criar, renomear (gera a URL automaticamente), excluir, reorganizar |
| **Imagens** | Banco de imagens com upload múltiplo e exclusão |
| **Textos da home** | Headline, subtítulos, botões, textos de todas as seções, estatísticas do topo, banner |
| **Serviços e preços** | Título, descrição, ícone, preço inicial, destaque |
| **Planos (tabela)** | Tabela de investimento com recursos em lista, destaque e botão |
| **Depoimentos** | Autor, empresa, texto, nota, publicar/ocultar |
| **Contato e WhatsApp** | Número do WhatsApp, mensagem automática, e-mail, endereço, horário, Instagram, **Google Analytics (GA4)** e **Meta Pixel** |
| **Solicitações** | Leads do formulário, mudança de status, WhatsApp direto, exclusão |

### Fluxo do portfólio

1. Admin → **Projetos** → **+ Novo projeto**
2. Preenche nome, cliente, descrição, categoria e link
3. Envia a **imagem de capa** e as capturas de tela (galeria)
4. Marca **Publicar no site** → **Salvar**
5. O projeto aparece imediatamente em `/` e em `/projetos`, filtrável por categoria

---

## 4. Formulário de contato

Funciona de verdade: salva o lead no banco (`leads`) via `POST /orcamento` e devolve um link de WhatsApp já preenchido com nome, telefone, tipo de site e descrição do projeto. O número vem do painel.

---

## 5. Banco de dados

SQLite com 8 tabelas: `users`, `categories`, `projects`, `services`, `plans`, `testimonials`, `settings`, `leads`, `media`.

Backup: basta copiar `instance/nexus.db`.

---

## 6. SEO e performance

- URLs amigáveis (`/projetos`, `/projetos/2`, `/servicos`, `/contato`)
- `sitemap.xml` e `robots.txt` gerados automaticamente
- Meta description, Open Graph e canonical por página
- HTML semântico, hierarquia de headings, `alt` em todas as imagens, skip-link e foco visível
- Imagens redimensionadas e recomprimidas no upload (WEBP/JPEG progressivo)
- Lazy-loading nas imagens do portfólio
- JavaScript sem dependências externas; fontes com `preconnect` e fallback de sistema

---

## 7. Dados de demonstração

Os **6 projetos**, **3 depoimentos**, **2 solicitações** e os planos pré-cadastrados são **exemplos de demonstração** — os links apontam para `exemplo.*.com.br` (domínios fictícios) e as capturas de tela foram geradas como mockups. Substitua pelo seu trabalho real pelo painel.

Para começar do zero:
```bash
rm instance/nexus.db
python3 app.py
```

---

## 8. Responsividade

Layout testado de 360 px a 1920 px: menu hambúrguer no mobile, sidebar retrátil no painel, tabelas com scroll horizontal, grids de 3→2→1 coluna e formulário com botões de largura total no celular.
