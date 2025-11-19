import os
from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import timedelta
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.engine import create_engine

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-key")

# ---- SQL Server ----
MSSQL_USER = os.getenv("MSSQL_USER", "SA")
MSSQL_PASSWORD = os.getenv("MSSQL_PASSWORD", "")
MSSQL_HOST = os.getenv("MSSQL_HOST", "localhost")
MSSQL_PORT = os.getenv("MSSQL_PORT", "1433")
MSSQL_DB = os.getenv("MSSQL_DB", "harmonic_db")
ODBC_DRIVER = os.getenv("ODBC_DRIVER", "ODBC Driver 17 for SQL Server")  # ou 18

def ensure_mssql_database():
    """Cria o banco se não existir (requer permissão)."""
    # conecta no 'master' para criar o DB
    server_uri = (
        f"mssql+pyodbc://{MSSQL_USER}:{MSSQL_PASSWORD}"
        f"@{MSSQL_HOST},{MSSQL_PORT}/master?driver={ODBC_DRIVER.replace(' ', '+')}"
    )
    engine = create_engine(server_uri, isolation_level="AUTOCOMMIT")
    with engine.connect() as conn:
        conn.execute(text(
            f"IF NOT EXISTS (SELECT name FROM sys.databases WHERE name = '{MSSQL_DB}') "
            f"BEGIN CREATE DATABASE [{MSSQL_DB}] COLLATE Latin1_General_100_CI_AI_SC END"
        ))

# garante DB
ensure_mssql_database()

# aponta SQLAlchemy para o DB
app.config["SQLALCHEMY_DATABASE_URI"] = (
    f"mssql+pyodbc://{MSSQL_USER}:{MSSQL_PASSWORD}"
    f"@{MSSQL_HOST},{MSSQL_PORT}/{MSSQL_DB}?driver={ODBC_DRIVER.replace(' ', '+')}"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# sessão
app.permanent_session_lifetime = timedelta(days=1)

db = SQLAlchemy(app)


# -----------------------------
# Modelos
# -----------------------------
class User(db.Model):
    __tablename__ = "users"
    id          = db.Column(db.Integer, primary_key=True)
    first_name  = db.Column(db.String(80), nullable=False)
    last_name   = db.Column(db.String(80), nullable=False)
    cpf         = db.Column(db.String(14), unique=True, nullable=False)
    email       = db.Column(db.String(180), unique=True, nullable=False)
    nickname    = db.Column(db.String(80), unique=True, nullable=False)
    role        = db.Column(db.Enum("listener", "artist", "admin", name="user_roles"), default="listener", nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)

    musics = db.relationship("Music", backref="artist", lazy=True)

    def set_password(self, raw_password: str):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

class Music(db.Model):
    __tablename__ = "musics"
    id          = db.Column(db.Integer, primary_key=True)
    title       = db.Column(db.String(160), nullable=False)
    genre       = db.Column(db.String(80))
    cover_url   = db.Column(db.String(255))
    artist_name = db.Column(db.String(120))
    artist_id   = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

# -----------------------------
# Rotas de páginas
# -----------------------------
# --- torna user_name e user_role acessíveis em TODOS os templates ---
@app.context_processor
def inject_user():
    return {
        "user_name": session.get("user_name", "Convidado"),
        "user_role": session.get("user_role", "listener")
    }

# --- rota raiz mostra a splash (logo) ---
@app.route("/")
def splash():
    return render_template("logo.html")

# --- rota explícita para a splash (caso queira linkar direto) ---
@app.route("/logo")
def logo():
    return render_template("logo.html")

@app.route("/inicio")
def inicio():
    return render_template("inicio.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email_or_user = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter(
            (User.email == email_or_user) | (User.nickname == email_or_user)
        ).first()

        if not user or not user.check_password(password):
            flash("Credenciais inválidas.", "error")
            return redirect(url_for("login"))

        session.permanent = True
        session["user_id"] = user.id
        session["user_name"] = user.nickname
        session["user_role"] = user.role
        flash("Login efetuado com sucesso!", "success")
        return redirect(url_for("home"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("Você saiu da conta.", "info")
    return redirect(url_for("login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        first_name = request.form.get("firstName","").strip()
        last_name  = request.form.get("lastName","").strip()
        cpf        = request.form.get("cpf","").strip()
        email      = request.form.get("email","").strip().lower()
        user_type  = request.form.get("userType","listener").strip()
        nickname   = request.form.get("nickname","").strip()
        password   = request.form.get("password","")
        password2  = request.form.get("confirmPassword","")

        if not all([first_name,last_name,cpf,email,nickname,password,password2]):
            flash("Preencha todos os campos.", "error")
            return redirect(url_for("register"))

        if password != password2:
            flash("As senhas não conferem.", "error")
            return redirect(url_for("register"))

        if user_type not in ("listener","artist","admin"):
            user_type = "listener"

        # validações simples
        if User.query.filter_by(email=email).first():
            flash("E-mail já cadastrado.", "error")
            return redirect(url_for("register"))
        if User.query.filter_by(cpf=cpf).first():
            flash("CPF já cadastrado.", "error")
            return redirect(url_for("register"))
        if User.query.filter_by(nickname=nickname).first():
            flash("Nickname já em uso.", "error")
            return redirect(url_for("register"))

        u = User(
            first_name=first_name,
            last_name=last_name,
            cpf=cpf,
            email=email,
            nickname=nickname,
            role=user_type
        )
        u.set_password(password)
        db.session.add(u)
        db.session.commit()

        flash("Cadastro realizado! Faça login.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/home")
def home():
    # pega infos da sessão para exibir painéis
    user_role = session.get("user_role", "listener")
    user_name = session.get("user_name", "Convidado")
    # no futuro você pode carregar músicas do banco e passar para o template
    return render_template("home.html", user_role=user_role, user_name=user_name)

@app.route("/crud_msc", methods=["GET", "POST"])
def crud_msc():
    # Verifica se o usuário está logado e é artista ou admin
    user_id = session.get("user_id")
    user_role = session.get("user_role")

    if not user_id:
        flash("Faça login para acessar essa página.", "error")
        return redirect(url_for("login"))

    if user_role not in ("artist", "admin"):
        flash("Acesso restrito a artistas e administradores.", "error")
        return redirect(url_for("home"))

    # Se for POST, salva no banco
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        artist_name = request.form.get("artist_name", "").strip()
        genre = request.form.get("genre", "").strip()
        cover_url = request.form.get("cover_url", "").strip()

        if not title:
            flash("O nome da música é obrigatório.", "error")
            return redirect(url_for("crud_msc"))

        # Cria nova música vinculada ao artista logado
        music = Music(title=title, artist_id=user_id)
        db.session.add(music)
        db.session.commit()

        flash("Música cadastrada com sucesso!", "success")
        return redirect(url_for("home"))

    # Se for GET, apenas renderiza a página
    return render_template("crud_msc.html")


# -----------------------------
# Inicialização do banco
# -----------------------------
@app.cli.command("init-db")
def init_db():
    """Cria as tabelas no banco MySQL."""
    db.create_all()
    print("Banco criado com sucesso!")

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
