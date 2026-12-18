from flask import Flask, render_template, request, redirect, url_for, session, flash, Response
import sqlite3, os, secrets, csv, io, datetime, re
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "testinaja-local-demo-change-this")
DB = os.path.join(os.path.dirname(__file__), "database.db")

WA_ADMIN = "6287798080602"
WA_DISPLAY = "0877-9808-0602"

PACKAGES = {
    "Basic": {
        "name": "Paket Basic",
        "tagline": "Cocok untuk kuis & ujian PG praktis",
        "account_mode": "Akun Mandiri (Siswa register + Kode Ujian)",
        "max_participants": 50,
        "price_sekolah": 100000,
        "price_testinaja": 175000,
        "popular": False,
        "features": [
            "Maksimal 50 peserta per ujian",
            "Siswa daftar akun mandiri & masuk pakai Kode Ujian",
            "Soal Pilihan Ganda dengan koreksi otomatis",
            "Rekap nilai lengkap (Excel, CSV, & PDF)",
            "Konsultasi kebutuhan ujian gratis",
        ],
    },
    "Standard": {
        "name": "Paket Standard",
        "tagline": "Paling diminati sekolah — terima beres!",
        "account_mode": "Akun Dibuatkan Admin (Terima Beres + PDF Akun)",
        "max_participants": 50,
        "price_sekolah": 200000,
        "price_testinaja": 300000,
        "popular": True,
        "features": [
            "Maksimal 50 peserta per ujian",
            "Akun siswa dibuatkan massal oleh Admin (PDF siap bagikan)",
            "Mendukung soal Pilihan Ganda & Esai",
            "Pengelolaan jadwal, durasi, & data peserta",
            "Rekap nilai lengkap (Excel, CSV, & PDF)",
        ],
    },
    "Premium": {
        "name": "Paket Premium",
        "tagline": "Pengawasan ekstra & pendampingan penuh",
        "account_mode": "Akun Dibuatkan Admin (Terima Beres + PDF Akun)",
        "max_participants": 50,
        "price_sekolah": 350000,
        "price_testinaja": 475000,
        "popular": False,
        "features": [
            "Semua fasilitas Paket Standard",
            "Pemantauan Anti-Cheat (deteksi pindah tab otomatis)",
            "Penandaan indikasi kecurangan di Rekap Nilai (Excel & PDF)",
            "Pendampingan teknis penuh selama ujian berlangsung",
            "Laporan hasil & evaluasi lengkap siap serah terima",
        ],
    },
}


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def now_str():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def expire_unpaid_orders(c):
    c.execute(
        """UPDATE orders
           SET status = 'Dibatalkan Otomatis'
           WHERE status = 'Menunggu Pembayaran' AND expires_at <= ?""",
        (now_str(),),
    )


def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL, username TEXT UNIQUE NOT NULL,
          password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','participant'))
        );
        CREATE TABLE IF NOT EXISTS exams (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL, exam_code TEXT UNIQUE NOT NULL,
          duration INTEGER NOT NULL DEFAULT 30, description TEXT DEFAULT '',
          created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS questions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
          question_text TEXT NOT NULL, question_type TEXT NOT NULL,
          option_a TEXT, option_b TEXT, option_c TEXT, option_d TEXT,
          correct_answer TEXT, score INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS attempts (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          exam_id INTEGER NOT NULL REFERENCES exams(id),
          user_id INTEGER NOT NULL REFERENCES users(id),
          started_at TEXT DEFAULT CURRENT_TIMESTAMP,
          submitted_at TEXT, status TEXT DEFAULT 'in_progress',
          UNIQUE(exam_id,user_id)
        );
        CREATE TABLE IF NOT EXISTS answers (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
          question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
          answer_text TEXT DEFAULT '', score REAL DEFAULT 0,
          UNIQUE(attempt_id,question_id)
        );
        CREATE TABLE IF NOT EXISTS orders (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          invoice_code TEXT UNIQUE NOT NULL,
          school_name TEXT NOT NULL,
          pic_name TEXT NOT NULL,
          whatsapp TEXT NOT NULL,
          package_name TEXT NOT NULL,
          question_source TEXT NOT NULL,
          exam_date TEXT NOT NULL,
          total_price INTEGER NOT NULL,
          notes TEXT DEFAULT '',
          status TEXT DEFAULT 'Menunggu Pembayaran',
          created_at TEXT NOT NULL,
          expires_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS exam_assignments (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE,
          user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          assigned_at TEXT DEFAULT CURRENT_TIMESTAMP,
          UNIQUE(exam_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS generated_accounts (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          batch_code TEXT NOT NULL,
          exam_id INTEGER REFERENCES exams(id) ON DELETE SET NULL,
          school_label TEXT DEFAULT '',
          name TEXT NOT NULL,
          username TEXT NOT NULL,
          plain_password TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        """)
        # Safe schema upgrades for existing installations.
        exam_cols = {r[1] for r in c.execute("PRAGMA table_info(exams)").fetchall()}
        for col, definition in [
            ("start_date", "TEXT"), ("end_date", "TEXT"), ("start_time", "TEXT"), ("end_time", "TEXT"),
            ("max_participants", "INTEGER DEFAULT 0"), ("question_mode", "TEXT DEFAULT 'pg'"),
            ("pg_weight", "REAL DEFAULT 100"), ("essay_weight", "REAL DEFAULT 0"), ("is_active", "INTEGER DEFAULT 1")]:
            if col not in exam_cols:
                c.execute(f"ALTER TABLE exams ADD COLUMN {col} {definition}")
        answer_cols = {r[1] for r in c.execute("PRAGMA table_info(answers)").fetchall()}
        if "graded" not in answer_cols:
            c.execute("ALTER TABLE answers ADD COLUMN graded INTEGER DEFAULT 0")
        c.execute("CREATE TABLE IF NOT EXISTS exam_results (id INTEGER PRIMARY KEY AUTOINCREMENT, participant_id INTEGER NOT NULL REFERENCES attempts(id), total_score REAL DEFAULT 0, status TEXT DEFAULT 'pending')")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_exam_results_participant ON exam_results(participant_id)")
        c.execute("CREATE TABLE IF NOT EXISTS focus_events (id INTEGER PRIMARY KEY AUTOINCREMENT, attempt_id INTEGER NOT NULL REFERENCES attempts(id), event_time TEXT DEFAULT CURRENT_TIMESTAMP, event_type TEXT NOT NULL)")
        if not c.execute("SELECT id FROM users WHERE username='admin'").fetchone():
            c.execute("INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)",
                      ("Administrator", "admin", generate_password_hash("admin123"), "admin"))
        if not c.execute("SELECT id FROM users WHERE username='peserta'").fetchone():
            c.execute("INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)",
                      ("Peserta Demo", "peserta", generate_password_hash("peserta123"), "participant"))


@app.context_processor
def inject_globals():
    return {
        "WA_ADMIN": WA_ADMIN,
        "WA_DISPLAY": WA_DISPLAY,
    }


def current_user():
    if "user_id" not in session:
        return None
    with db() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()


def admin_required():
    u = current_user()
    return u and u["role"] == "admin"


def slugify_username(name):
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", "", name.lower()).strip()
    parts = cleaned.split()
    if not parts:
        return "siswa"
    if len(parts) == 1:
        return parts[0][:16]
    return f"{parts[0]}.{parts[1]}"[:20]


@app.route("/")
def index():
    with db() as c:
        exams = c.execute("SELECT title,description,duration FROM exams ORDER BY id DESC LIMIT 4").fetchall()
    return render_template("index.html", exams=exams, user=current_user(), packages=PACKAGES)


@app.route("/order", methods=["GET", "POST"])
def order_package():
    selected_pkg = request.args.get("paket", "Standard")
    if selected_pkg not in PACKAGES:
        selected_pkg = "Standard"
    selected_src = request.args.get("sumber", "sekolah")
    if selected_src not in ("sekolah", "testinaja"):
        selected_src = "sekolah"

    if request.method == "POST":
        school_name = request.form.get("school_name", "").strip()
        pic_name = request.form.get("pic_name", "").strip()
        whatsapp = request.form.get("whatsapp", "").strip()
        package_name = request.form.get("package_name", "Standard")
        question_source = request.form.get("question_source", "sekolah")
        exam_date = request.form.get("exam_date", "").strip()
        notes = request.form.get("notes", "").strip()

        if package_name not in PACKAGES or question_source not in ("sekolah", "testinaja"):
            flash("Pilihan paket atau sumber soal tidak valid.")
        elif not school_name or not pic_name or not whatsapp or not exam_date:
            flash("Mohon lengkapi seluruh data pemesanan yang wajib diisi.")
        else:
            pkg = PACKAGES[package_name]
            total_price = pkg["price_sekolah"] if question_source == "sekolah" else pkg["price_testinaja"]
            now = datetime.datetime.now()
            expires = now + datetime.timedelta(hours=24)
            invoice_code = f"INV-{now.strftime('%y%m%d')}-{secrets.token_hex(2).upper()}"
            with db() as c:
                c.execute(
                    """INSERT INTO orders
                       (invoice_code, school_name, pic_name, whatsapp, package_name, question_source, exam_date, total_price, notes, status, created_at, expires_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Menunggu Pembayaran', ?, ?)""",
                    (
                        invoice_code,
                        school_name,
                        pic_name,
                        whatsapp,
                        package_name,
                        question_source,
                        exam_date,
                        total_price,
                        notes,
                        now.strftime("%Y-%m-%d %H:%M:%S"),
                        expires.strftime("%Y-%m-%d %H:%M:%S"),
                    ),
                )
            return redirect(url_for("invoice", invoice_code=invoice_code))

    return render_template(
        "order.html",
        packages=PACKAGES,
        selected_pkg=selected_pkg,
        selected_src=selected_src,
    )


@app.route("/invoice/<invoice_code>")
def invoice(invoice_code):
    with db() as c:
        expire_unpaid_orders(c)
        order = c.execute("SELECT * FROM orders WHERE invoice_code=?", (invoice_code,)).fetchone()
    if not order:
        flash("Invoice tidak ditemukan.")
        return redirect(url_for("index"))
    expires_dt = datetime.datetime.strptime(order["expires_at"], "%Y-%m-%d %H:%M:%S")
    remaining_seconds = max(0, int((expires_dt - datetime.datetime.now()).total_seconds()))
    pkg_info = PACKAGES.get(order["package_name"], {})
    return render_template(
        "invoice.html",
        order=order,
        pkg_info=pkg_info,
        remaining_seconds=remaining_seconds,
    )


@app.route("/admin/orders")
def admin_orders():
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        expire_unpaid_orders(c)
        orders = c.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
    return render_template("admin_orders.html", orders=orders)


@app.route("/admin/orders/<int:order_id>/status", methods=["POST"])
def update_order_status(order_id):
    if not admin_required():
        return redirect(url_for("login"))
    new_status = request.form.get("status", "Menunggu Pembayaran")
    allowed = ("Menunggu Pembayaran", "Lunas", "Selesai", "Dibatalkan Otomatis")
    if new_status in allowed:
        with db() as c:
            c.execute("UPDATE orders SET status=? WHERE id=?", (new_status, order_id))
        flash("Status pesanan diperbarui.")
    return redirect(url_for("admin_orders"))


@app.route("/admin/accounts", methods=["GET", "POST"])
def admin_accounts():
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        exams = c.execute("SELECT id, title, exam_code FROM exams ORDER BY id DESC").fetchall()
        created_batch = None
        if request.method == "POST":
            names_raw = request.form.get("names", "")
            default_password = request.form.get("default_password", "testinaja123").strip()
            school_label = request.form.get("school_label", "").strip()
            exam_id = request.form.get("exam_id", type=int)

            names = [line.strip() for line in names_raw.splitlines() if line.strip()]
            if not names:
                flash("Masukkan minimal satu nama peserta.")
            elif len(default_password) < 4:
                flash("Password default minimal 4 karakter.")
            else:
                batch_code = f"AKUN-{datetime.datetime.now().strftime('%y%m%d')}-{secrets.token_hex(2).upper()}"
                pw_hash = generate_password_hash(default_password)
                ts = now_str()
                for name in names:
                    base_usn = slugify_username(name)
                    usn = base_usn
                    suffix = 1
                    while c.execute("SELECT id FROM users WHERE username=?", (usn,)).fetchone():
                        suffix += 1
                        usn = f"{base_usn}{suffix}"
                    cur = c.execute(
                        "INSERT INTO users(name, username, password_hash, role) VALUES(?,?,?,'participant')",
                        (name, usn, pw_hash),
                    )
                    uid = cur.lastrowid
                    if exam_id:
                        c.execute(
                            "INSERT OR IGNORE INTO exam_assignments(exam_id, user_id) VALUES(?,?)",
                            (exam_id, uid),
                        )
                    c.execute(
                        """INSERT INTO generated_accounts
                           (batch_code, exam_id, school_label, name, username, plain_password, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (batch_code, exam_id, school_label, name, usn, default_password, ts),
                    )
                flash(f"Berhasil membuat {len(names)} akun peserta otomatis (Batch {batch_code}).")
                created_batch = batch_code

        batches = c.execute(
            """SELECT g.batch_code, g.school_label, g.created_at, COUNT(*) total_accounts,
                      e.title exam_title, e.exam_code
               FROM generated_accounts g
               LEFT JOIN exams e ON e.id = g.exam_id
               GROUP BY g.batch_code
               ORDER BY MAX(g.id) DESC LIMIT 20"""
        ).fetchall()
        latest_accounts = []
        if created_batch:
            latest_accounts = c.execute(
                "SELECT * FROM generated_accounts WHERE batch_code=? ORDER BY id",
                (created_batch,),
            ).fetchall()

    return render_template(
        "admin_accounts.html",
        exams=exams,
        batches=batches,
        created_batch=created_batch,
        latest_accounts=latest_accounts,
    )


@app.route("/admin/accounts/pdf/<batch_code>")
def export_accounts_pdf(batch_code):
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        accounts = c.execute(
            "SELECT * FROM generated_accounts WHERE batch_code=? ORDER BY id",
            (batch_code,),
        ).fetchall()
        if not accounts:
            flash("Data batch akun tidak ditemukan.")
            return redirect(url_for("admin_accounts"))
        exam = None
        if accounts[0]["exam_id"]:
            exam = c.execute("SELECT * FROM exams WHERE id=?", (accounts[0]["exam_id"],)).fetchone()
    return render_template(
        "print_accounts.html",
        batch_code=batch_code,
        accounts=accounts,
        exam=exam,
        school_label=accounts[0]["school_label"],
        created_at=accounts[0]["created_at"],
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with db() as c:
            u = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if u and check_password_hash(u["password_hash"], password):
            session.clear()
            session["user_id"] = u["id"]
            session["role"] = u["role"]
            return redirect(url_for("admin") if u["role"] == "admin" else url_for("participant"))
        flash("Username atau password salah.")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if not name or not username or not password:
            flash("Semua data wajib diisi.")
        elif len(password) < 6:
            flash("Password minimal 6 karakter.")
        elif password != confirm:
            flash("Konfirmasi password tidak cocok.")
        else:
            try:
                with db() as c:
                    c.execute(
                        "INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)",
                        (name, username, generate_password_hash(password), "participant"),
                    )
                flash("Registrasi berhasil. Silakan login.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("Username sudah digunakan. Silakan pilih username lain.")
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/admin")
def admin():
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        expire_unpaid_orders(c)
        exams = c.execute(
            """SELECT e.*, (SELECT COUNT(*) FROM questions q WHERE q.exam_id=e.id) qcount,
                      (SELECT COUNT(*) FROM attempts a WHERE a.exam_id=e.id) participants
               FROM exams e ORDER BY e.id DESC"""
        ).fetchall()
        total_participants = c.execute("SELECT COUNT(*) FROM users WHERE role='participant'").fetchone()[0]
        total_attempts = c.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
        completed_attempts = c.execute("SELECT COUNT(*) FROM attempts WHERE status='submitted'").fetchone()[0]
        pending_orders = c.execute("SELECT COUNT(*) FROM orders WHERE status='Menunggu Pembayaran'").fetchone()[0]
        total_orders = c.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    return render_template(
        "admin.html",
        exams=exams,
        total_participants=total_participants,
        total_attempts=total_attempts,
        completed_attempts=completed_attempts,
        pending_orders=pending_orders,
        total_orders=total_orders,
    )


@app.route("/exam/create", methods=["GET", "POST"])
def create_exam():
    if not admin_required():
        return redirect(url_for("login"))
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        duration = request.form.get("duration", "30")
        description = request.form.get("description", "").strip()
        start_date = request.form.get("start_date") or None
        end_date = request.form.get("end_date") or None
        start_time = request.form.get("start_time") or None
        end_time = request.form.get("end_time") or None
        max_participants = max(0, int(request.form.get("max_participants", 0) or 0))
        question_mode = request.form.get("question_mode", "pg")
        pg_weight = float(request.form.get("pg_weight", 100) or 0)
        essay_weight = float(request.form.get("essay_weight", 0) or 0)
        if question_mode == "essay" and pg_weight == 100 and essay_weight == 0:
            pg_weight, essay_weight = 0, 100
        elif question_mode == "mixed" and pg_weight == 100 and essay_weight == 0:
            pg_weight, essay_weight = 70, 30
        code = request.form.get("exam_code", "").strip().upper() or secrets.token_hex(3).upper()
        try:
            duration = max(1, int(duration))
        except Exception:
            duration = 30
        if not title:
            flash("Judul ujian wajib diisi.")
        elif round(pg_weight + essay_weight, 2) != 100:
            flash("Total bobot PG dan essay harus 100%.")
        else:
            try:
                with db() as c:
                    c.execute(
                        "INSERT INTO exams(title,exam_code,duration,description,start_date,end_date,start_time,end_time,max_participants,question_mode,pg_weight,essay_weight) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (title, code, duration, description, start_date, end_date, start_time, end_time, max_participants, question_mode, pg_weight, essay_weight),
                    )
                flash(f"Ujian dibuat. Kode ujian: {code}")
                return redirect(url_for("admin"))
            except sqlite3.IntegrityError:
                flash("Kode ujian sudah digunakan. Coba kode lain.")
    return render_template("create_exam.html")


@app.route("/exam/<int:exam_id>/edit", methods=["GET", "POST"])
def edit_exam(exam_id):
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        exam = c.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
        if not exam:
            return redirect(url_for("admin"))
        if request.method == "POST":
            title = request.form.get("title", "").strip()
            code = request.form.get("exam_code", "").strip().upper()
            try:
                duration = max(1, int(request.form.get("duration", 30)))
                cap = max(0, int(request.form.get("max_participants", 0) or 0))
                pg = float(request.form.get("pg_weight", 100))
                essay = float(request.form.get("essay_weight", 0))
            except ValueError:
                flash("Periksa angka durasi, kapasitas, dan bobot.")
                return render_template("edit_exam.html", exam=exam)
            if not title or round(pg + essay, 2) != 100:
                flash("Judul wajib diisi dan total bobot nilai harus 100%.")
            else:
                try:
                    c.execute(
                        "UPDATE exams SET title=?,exam_code=?,duration=?,description=?,start_date=?,end_date=?,start_time=?,end_time=?,max_participants=?,question_mode=?,pg_weight=?,essay_weight=? WHERE id=?",
                        (title, code, duration, request.form.get("description", ""), request.form.get("start_date") or None, request.form.get("end_date") or None, request.form.get("start_time") or None, request.form.get("end_time") or None, cap, request.form.get("question_mode", "pg"), pg, essay, exam_id),
                    )
                    flash("Pengaturan ujian diperbarui.")
                    return redirect(url_for("admin"))
                except sqlite3.IntegrityError:
                    flash("Kode ujian sudah digunakan.")
    return render_template("edit_exam.html", exam=exam)


def fetch_grade_rows(c, exam_id):
    return c.execute(
        """SELECT a.id attempt_id, u.name, u.username, e.title, a.status attempt_status,
                  r.total_score, r.status,
                  (SELECT SUM(an.score) FROM answers an JOIN questions q ON q.id=an.question_id WHERE an.attempt_id=a.id AND q.question_type='pg') pg_score,
                  (SELECT SUM(an.score) FROM answers an JOIN questions q ON q.id=an.question_id WHERE an.attempt_id=a.id AND q.question_type='essay') essay_score,
                  (SELECT COUNT(*) FROM answers an JOIN questions q ON q.id=an.question_id WHERE an.attempt_id=a.id AND q.question_type='essay') essay_count,
                  (SELECT COUNT(*) FROM answers an JOIN questions q ON q.id=an.question_id WHERE an.attempt_id=a.id AND q.question_type='essay' AND an.graded=1) graded_count,
                  (SELECT COUNT(*) FROM focus_events f WHERE f.attempt_id=a.id) focus_count
           FROM attempts a
           JOIN users u ON u.id=a.user_id
           JOIN exams e ON e.id=a.exam_id
           LEFT JOIN exam_results r ON r.participant_id=a.id
           WHERE a.exam_id=?
           ORDER BY u.name""",
        (exam_id,),
    ).fetchall()


@app.route("/admin/grades")
def grade_center():
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        exams = c.execute("SELECT id,title FROM exams ORDER BY id DESC").fetchall()
        selected = request.args.get("exam_id", type=int)
        rows = fetch_grade_rows(c, selected) if selected else []
    return render_template("grade_center.html", exams=exams, selected=selected, rows=rows)


@app.route("/admin/grades/<int:attempt_id>", methods=["GET", "POST"])
def manual_grade(attempt_id):
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        attempt = c.execute("SELECT a.*,u.name,e.title FROM attempts a JOIN users u ON u.id=a.user_id JOIN exams e ON e.id=a.exam_id WHERE a.id=?", (attempt_id,)).fetchone()
        if not attempt:
            return redirect(url_for("grade_center"))
        essays = c.execute("SELECT an.id answer_id,an.answer_text,an.score,q.question_text,q.score maxscore FROM answers an JOIN questions q ON q.id=an.question_id WHERE an.attempt_id=? AND q.question_type='essay'", (attempt_id,)).fetchall()
        if request.method == "POST":
            for essay in essays:
                try:
                    value = max(0, min(float(request.form.get(f"score_{essay['answer_id']}", 0)), float(essay["maxscore"])))
                except ValueError:
                    value = 0
                c.execute("UPDATE answers SET score=?,graded=1 WHERE id=?", (value, essay["answer_id"]))
            pg_total = c.execute("SELECT SUM(an.score) FROM answers an JOIN questions q ON q.id=an.question_id WHERE an.attempt_id=? AND q.question_type='pg'", (attempt_id,)).fetchone()[0] or 0
            essay_total = c.execute("SELECT SUM(an.score) FROM answers an JOIN questions q ON q.id=an.question_id WHERE an.attempt_id=? AND q.question_type='essay'", (attempt_id,)).fetchone()[0] or 0
            exam = c.execute("SELECT pg_weight,essay_weight FROM exams WHERE id=?", (attempt["exam_id"],)).fetchone()
            pg_max = c.execute("SELECT SUM(score) FROM questions WHERE exam_id=? AND question_type='pg'", (attempt["exam_id"],)).fetchone()[0] or 0
            essay_max = c.execute("SELECT SUM(score) FROM questions WHERE exam_id=? AND question_type='essay'", (attempt["exam_id"],)).fetchone()[0] or 0
            pg_percent = (pg_total / pg_max * exam["pg_weight"]) if pg_max else 0
            essay_percent = (essay_total / essay_max * exam["essay_weight"]) if essay_max else 0
            final = round(pg_percent + essay_percent, 2)
            c.execute("INSERT INTO exam_results(participant_id,total_score,status) VALUES(?,?,?) ON CONFLICT(participant_id) DO UPDATE SET total_score=excluded.total_score,status='final'", (attempt_id, final, "final"))
            flash("Nilai essay tersimpan; rekap diperbarui.")
            return redirect(url_for("grade_center", exam_id=attempt["exam_id"]))
    return render_template("manual_grade.html", attempt=attempt, essays=essays)


@app.route("/admin/export/<int:exam_id>")
def export_grades(exam_id):
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        exam = c.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
        if not exam:
            return redirect(url_for("grade_center"))
        rows = fetch_grade_rows(c, exam_id)
        if any(r["essay_count"] and r["graded_count"] < r["essay_count"] for r in rows):
            flash("Rekap belum dapat diunduh. Lengkapi penilaian essay seluruh peserta terlebih dahulu.")
            return redirect(url_for("grade_center", exam_id=exam_id))
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Ujian", exam["title"]])
        writer.writerow(["Nama", "Username", "Nilai PG", "Nilai Essay", "Nilai Akhir", "Status", "Pindah Tab (x)", "Status Kejujuran"])
        for r in rows:
            fc = r["focus_count"] or 0
            cheat_note = f"TERINDIKASI ({fc}x pindah tab)" if fc > 0 else "Aman"
            writer.writerow([
                r["name"],
                r["username"],
                r["pg_score"] or 0,
                r["essay_score"] or 0,
                r["total_score"] if r["total_score"] is not None else "Belum lengkap",
                r["status"] or r["attempt_status"],
                fc,
                cheat_note,
            ])
    return Response(output.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename=rekap_testinaja_{exam_id}.csv"})


@app.route("/admin/export-excel/<int:exam_id>")
def export_excel(exam_id):
    if not admin_required():
        return redirect(url_for("login"))
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        flash("Paket openpyxl belum terpasang. Unduh CSV atau PDF sebagai alternatif.")
        return redirect(url_for("grade_center", exam_id=exam_id))
    with db() as c:
        exam = c.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
        if not exam:
            return redirect(url_for("grade_center"))
        rows = fetch_grade_rows(c, exam_id)
        if any(r["essay_count"] and r["graded_count"] < r["essay_count"] for r in rows):
            flash("Rekap belum dapat diunduh. Lengkapi penilaian essay seluruh peserta terlebih dahulu.")
            return redirect(url_for("grade_center", exam_id=exam_id))
    wb = Workbook()
    ws = wb.active
    ws.title = "Rekap Nilai"
    ws.append(["Rekap Nilai TestinAja", exam["title"], f"Kode: {exam['exam_code']}"])
    ws.append(["Nama Peserta", "Username", "Nilai PG", "Nilai Essay", "Nilai Akhir", "Status", "Pindah Tab (x)", "Status Kejujuran"])
    warn_fill = PatternFill("solid", fgColor="FFE5E5")
    warn_font = Font(bold=True, color="B42318")
    ok_font = Font(color="166534")
    for idx, r in enumerate(rows, start=3):
        fc = r["focus_count"] or 0
        cheat_note = f"TERINDIKASI ({fc}x pindah tab)" if fc > 0 else "Aman"
        ws.append([
            r["name"],
            r["username"],
            r["pg_score"] or 0,
            r["essay_score"] or 0,
            r["total_score"] if r["total_score"] is not None else "Belum lengkap",
            r["status"] or r["attempt_status"],
            fc,
            cheat_note,
        ])
        if fc > 0:
            for col_i in range(1, 9):
                cell = ws.cell(row=idx, column=col_i)
                cell.fill = warn_fill
                if col_i in (7, 8):
                    cell.font = warn_font
        else:
            ws.cell(row=idx, column=8).font = ok_font
    for cell in ws[2]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="17395F")
    ws.freeze_panes = "A3"
    ws.auto_filter.ref = ws.dimensions
    for col in ws.columns:
        letter = col[0].column_letter
        ws.column_dimensions[letter].width = min(34, max(14, max(len(str(cell.value or "")) for cell in col) + 2))
    data = io.BytesIO()
    wb.save(data)
    data.seek(0)
    return Response(
        data.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=rekap_testinaja_{exam_id}.xlsx"},
    )


@app.route("/admin/export-pdf/<int:exam_id>")
def export_pdf_grades(exam_id):
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        exam = c.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
        if not exam:
            return redirect(url_for("grade_center"))
        rows = fetch_grade_rows(c, exam_id)
        if any(r["essay_count"] and r["graded_count"] < r["essay_count"] for r in rows):
            flash("Rekap belum dapat diunduh. Lengkapi penilaian essay seluruh peserta terlebih dahulu.")
            return redirect(url_for("grade_center", exam_id=exam_id))
    scores = [r["total_score"] for r in rows if r["total_score"] is not None]
    avg_score = round(sum(scores) / len(scores), 2) if scores else 0
    flagged_count = sum(1 for r in rows if (r["focus_count"] or 0) > 0)
    return render_template(
        "print_grades.html",
        exam=exam,
        rows=rows,
        avg_score=avg_score,
        flagged_count=flagged_count,
        printed_at=datetime.datetime.now().strftime("%d %B %Y, %H:%M WIB"),
    )


@app.route("/focus-event/<int:attempt_id>", methods=["POST"])
def focus_event(attempt_id):
    u = current_user()
    if not u or u["role"] != "participant":
        return ("", 403)
    kind = request.form.get("event_type", "page_inactive")[:40]
    with db() as c:
        own = c.execute("SELECT id FROM attempts WHERE id=? AND user_id=? AND status='in_progress'", (attempt_id, u["id"])).fetchone()
        if own:
            c.execute("INSERT INTO focus_events(attempt_id,event_type) VALUES(?,?)", (attempt_id, kind))
    return ("", 204)


@app.route("/admin/focus-events/latest")
def focus_events_latest():
    if not admin_required():
        return ("", 403)
    with db() as c:
        rows = c.execute("SELECT f.id,f.event_time,f.event_type,u.name,e.title FROM focus_events f JOIN attempts a ON a.id=f.attempt_id JOIN users u ON u.id=a.user_id JOIN exams e ON e.id=a.exam_id ORDER BY f.id DESC LIMIT 8").fetchall()
    return {"events": [dict(r) for r in rows]}


@app.route("/admin/focus-events")
def focus_events():
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        rows = c.execute("SELECT f.*,u.name,e.title FROM focus_events f JOIN attempts a ON a.id=f.attempt_id JOIN users u ON u.id=a.user_id JOIN exams e ON e.id=a.exam_id ORDER BY f.id DESC LIMIT 100").fetchall()
    return render_template("focus_events.html", rows=rows)


@app.route("/exam/<int:exam_id>/questions", methods=["GET", "POST"])
def manage_questions(exam_id):
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        exam = c.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
        if not exam:
            return redirect(url_for("admin"))
        if request.method == "POST":
            qtext = request.form.get("question_text", "").strip()
            qtype = request.form.get("question_type", "pg")
            score = max(0, int(request.form.get("score", 1) or 1))
            if qtext:
                if qtype == "pg":
                    opts = [request.form.get("option_" + x, "").strip() for x in "abcd"]
                    correct = request.form.get("correct_answer", "A")
                    c.execute(
                        """INSERT INTO questions(exam_id,question_text,question_type,option_a,option_b,option_c,option_d,correct_answer,score)
                        VALUES(?,?,?,?,?,?,?,?,?)""",
                        (exam_id, qtext, qtype, *opts, correct, score),
                    )
                else:
                    c.execute(
                        """INSERT INTO questions(exam_id,question_text,question_type,score)
                        VALUES(?,?,?,?)""",
                        (exam_id, qtext, "essay", score),
                    )
                flash("Soal berhasil ditambahkan.")
            else:
                flash("Isi teks soal terlebih dahulu.")
        questions = c.execute("SELECT * FROM questions WHERE exam_id=? ORDER BY id", (exam_id,)).fetchall()
    return render_template("manage_questions.html", exam=exam, questions=questions)


@app.route("/question/delete/<int:question_id>", methods=["POST"])
def delete_question(question_id):
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        q = c.execute("SELECT exam_id FROM questions WHERE id=?", (question_id,)).fetchone()
        if q:
            c.execute("DELETE FROM questions WHERE id=?", (question_id,))
    return redirect(url_for("manage_questions", exam_id=q["exam_id"]) if q else url_for("admin"))


def start_or_resume_exam(c, exam, user_id):
    qcount = c.execute("SELECT COUNT(*) FROM questions WHERE exam_id=?", (exam["id"],)).fetchone()[0]
    attempt = c.execute("SELECT * FROM attempts WHERE exam_id=? AND user_id=?", (exam["id"], user_id)).fetchone()
    if not qcount:
        flash("Ujian belum memiliki soal.")
        return None
    if attempt and attempt["status"] == "in_progress":
        return attempt["id"]
    if attempt and attempt["status"] == "submitted":
        flash("Kamu sudah menyelesaikan ujian ini.")
        return None
    now = datetime.datetime.now()
    allowed = True
    if exam["start_date"] and now.date() < datetime.date.fromisoformat(exam["start_date"]):
        allowed = False
    if exam["end_date"] and now.date() > datetime.date.fromisoformat(exam["end_date"]):
        allowed = False
    if exam["start_time"] and now.strftime("%H:%M") < exam["start_time"]:
        allowed = False
    if exam["end_time"] and now.strftime("%H:%M") > exam["end_time"]:
        allowed = False
    if not allowed:
        flash("Ujian belum dibuka atau jadwal akses sudah berakhir.")
        return None
    total = c.execute("SELECT COUNT(*) FROM attempts WHERE exam_id=?", (exam["id"],)).fetchone()[0]
    if exam["max_participants"] and total >= exam["max_participants"]:
        flash("Kapasitas peserta ujian sudah penuh.")
        return None
    c.execute("INSERT OR IGNORE INTO exam_assignments(exam_id, user_id) VALUES(?,?)", (exam["id"], user_id))
    c.execute("INSERT INTO attempts(exam_id,user_id) VALUES(?,?)", (exam["id"], user_id))
    new_attempt = c.execute("SELECT id FROM attempts WHERE exam_id=? AND user_id=?", (exam["id"], user_id)).fetchone()
    return new_attempt["id"]


@app.route("/participant", methods=["GET", "POST"])
def participant():
    u = current_user()
    if not u or u["role"] != "participant":
        return redirect(url_for("login"))
    if request.method == "POST":
        code = request.form.get("exam_code", "").strip().upper()
        with db() as c:
            exam = c.execute("SELECT * FROM exams WHERE exam_code=?", (code,)).fetchone()
            if not exam:
                flash("Kode ujian tidak ditemukan.")
            else:
                attempt_id = start_or_resume_exam(c, exam, u["id"])
                if attempt_id:
                    return redirect(url_for("take_exam", attempt_id=attempt_id))
    with db() as c:
        available_exams = c.execute(
            """SELECT e.id, e.title, e.exam_code, e.duration, e.description,
                      (SELECT COUNT(*) FROM questions q WHERE q.exam_id=e.id) qcount,
                      a.id attempt_id, a.status attempt_status
               FROM exams e
               LEFT JOIN exam_assignments ea ON ea.exam_id=e.id AND ea.user_id=?
               LEFT JOIN attempts a ON a.exam_id=e.id AND a.user_id=?
               WHERE (ea.id IS NOT NULL OR a.id IS NOT NULL)
                 AND (a.status IS NULL OR a.status != 'submitted')
               ORDER BY e.id DESC""",
            (u["id"], u["id"]),
        ).fetchall()
        completed_exams = c.execute(
            """SELECT e.title, a.status, a.id attempt_id, a.submitted_at, r.total_score, r.status result_status
               FROM attempts a
               JOIN exams e ON e.id=a.exam_id
               LEFT JOIN exam_results r ON r.participant_id=a.id
               WHERE a.user_id=? AND a.status='submitted'
               ORDER BY a.id DESC""",
            (u["id"],),
        ).fetchall()
    final_scores = [x["total_score"] for x in completed_exams if x["total_score"] is not None]
    avg_score = round(sum(final_scores) / len(final_scores), 1) if final_scores else "-"
    return render_template(
        "participant.html",
        user=u,
        available_exams=available_exams,
        completed_exams=completed_exams,
        avg_score=avg_score,
    )


@app.route("/participant/start/<int:exam_id>", methods=["POST"])
def participant_start_exam(exam_id):
    u = current_user()
    if not u or u["role"] != "participant":
        return redirect(url_for("login"))
    with db() as c:
        exam = c.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()
        if not exam:
            flash("Ujian tidak ditemukan.")
            return redirect(url_for("participant"))
        attempt_id = start_or_resume_exam(c, exam, u["id"])
        if attempt_id:
            return redirect(url_for("take_exam", attempt_id=attempt_id))
    return redirect(url_for("participant"))


@app.route("/participant/change-password", methods=["POST"])
def change_password():
    u = current_user()
    if not u or u["role"] != "participant":
        return redirect(url_for("login"))
    new_pw = request.form.get("new_password", "").strip()
    confirm_pw = request.form.get("confirm_password", "").strip()
    if len(new_pw) < 6:
        flash("Password baru minimal 6 karakter.")
    elif new_pw != confirm_pw:
        flash("Konfirmasi password tidak cocok.")
    else:
        with db() as c:
            c.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new_pw), u["id"]))
        flash("Password berhasil diperbarui.")
    return redirect(url_for("participant"))


@app.route("/take/<int:attempt_id>", methods=["GET", "POST"])
def take_exam(attempt_id):
    u = current_user()
    if not u or u["role"] != "participant":
        return redirect(url_for("login"))
    with db() as c:
        attempt = c.execute(
            """SELECT a.*,e.title,e.duration,e.id examid FROM attempts a
            JOIN exams e ON e.id=a.exam_id WHERE a.id=? AND a.user_id=?""",
            (attempt_id, u["id"]),
        ).fetchone()
        if not attempt or attempt["status"] != "in_progress":
            return redirect(url_for("participant"))
        questions = c.execute("SELECT * FROM questions WHERE exam_id=? ORDER BY id", (attempt["examid"],)).fetchall()
        started = datetime.datetime.fromisoformat(attempt["started_at"])
        elapsed = max(0, int((datetime.datetime.utcnow() - started).total_seconds()))
        remaining_seconds = max(0, int(attempt["duration"]) * 60 - elapsed)
        if request.method == "POST" or remaining_seconds <= 0:
            total = 0
            for q in questions:
                val = request.form.get(f"q_{q['id']}", "").strip() if request.method == "POST" and remaining_seconds > 0 else ""
                score = 0
                if q["question_type"] == "pg" and val.upper() == (q["correct_answer"] or "").upper():
                    score = q["score"]
                c.execute(
                    """INSERT INTO answers(attempt_id,question_id,answer_text,score) VALUES(?,?,?,?)
                    ON CONFLICT(attempt_id,question_id) DO UPDATE SET answer_text=excluded.answer_text,score=excluded.score""",
                    (attempt_id, q["id"], val, score),
                )
                total += score
            c.execute("UPDATE attempts SET status='submitted',submitted_at=CURRENT_TIMESTAMP WHERE id=?", (attempt_id,))
            has_essay = any(q["question_type"] == "essay" for q in questions)
            pg_max = sum(q["score"] for q in questions if q["question_type"] == "pg")
            pg_weight = c.execute("SELECT pg_weight FROM exams WHERE id=?", (attempt["examid"],)).fetchone()[0] or 100
            final_score = round((total / pg_max * pg_weight), 2) if pg_max else 0
            status = "pending_essay" if has_essay else "final"
            c.execute("INSERT INTO exam_results(participant_id,total_score,status) VALUES(?,?,?) ON CONFLICT(participant_id) DO UPDATE SET total_score=excluded.total_score,status=excluded.status", (attempt_id, final_score, status))
            return redirect(url_for("results", attempt_id=attempt_id))
        existing = c.execute("SELECT question_id,answer_text FROM answers WHERE attempt_id=?", (attempt_id,)).fetchall()
        answers = {r["question_id"]: r["answer_text"] for r in existing}
    return render_template("exam.html", attempt=attempt, questions=questions, answers=answers, remaining_seconds=remaining_seconds, hide_wa=True)


@app.route("/results/<int:attempt_id>")
def results(attempt_id):
    u = current_user()
    if not u:
        return redirect(url_for("login"))
    with db() as c:
        res = c.execute(
            """SELECT a.id attempt_id,a.user_id,e.title,r.total_score,r.status
            FROM attempts a JOIN exams e ON e.id=a.exam_id JOIN exam_results r ON r.participant_id=a.id
            WHERE a.id=?""",
            (attempt_id,),
        ).fetchone()
        if not res or (u["role"] != "admin" and res["user_id"] != u["id"]):
            return redirect(url_for("index"))
        answers = c.execute(
            """SELECT an.id answer_id,q.question_text,q.question_type,q.score maxscore,an.answer_text,an.score,
            q.correct_answer FROM answers an JOIN questions q ON q.id=an.question_id WHERE an.attempt_id=?""",
            (attempt_id,),
        ).fetchall()
    return render_template("results.html", res=res, answers=answers, admin=(u["role"] == "admin"))


@app.route("/admin/results")
def all_results():
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        rows = c.execute(
            """SELECT a.id attempt_id,u.name,e.title,r.total_score,r.status,
                      (SELECT COUNT(*) FROM focus_events f WHERE f.attempt_id=a.id) focus_count
               FROM attempts a JOIN users u ON u.id=a.user_id JOIN exams e ON e.id=a.exam_id
               JOIN exam_results r ON r.participant_id=a.id ORDER BY a.id DESC"""
        ).fetchall()
    return render_template("all_results.html", rows=rows)


@app.route("/admin/grade/<int:attempt_id>", methods=["POST"])
def grade_essay(attempt_id):
    if not admin_required():
        return redirect(url_for("login"))
    with db() as c:
        essay_answers = c.execute(
            """SELECT an.id answer_id,q.score maxscore FROM answers an
            JOIN questions q ON q.id=an.question_id WHERE an.attempt_id=? AND q.question_type='essay'""",
            (attempt_id,),
        ).fetchall()
        essay_total = 0
        for a in essay_answers:
            val = max(0, min(float(request.form.get(f"score_{a['answer_id']}", 0) or 0), a["maxscore"]))
            c.execute("UPDATE answers SET score=?, graded=1 WHERE id=?", (val, a["answer_id"]))
            essay_total += val
        pg_total = c.execute(
            """SELECT SUM(an.score) FROM answers an JOIN questions q ON q.id=an.question_id
            WHERE an.attempt_id=? AND q.question_type='pg'""",
            (attempt_id,),
        ).fetchone()[0] or 0
        total = pg_total + essay_total
        c.execute("UPDATE exam_results SET total_score=?,status='final' WHERE participant_id=?", (total, attempt_id))
    flash("Nilai esai tersimpan dan nilai akhir diperbarui.")
    return redirect(url_for("results", attempt_id=attempt_id))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
