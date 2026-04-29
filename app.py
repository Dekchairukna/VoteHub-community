import os
import uuid
from datetime import datetime
from functools import wraps
from io import BytesIO

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, send_file, abort
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash, check_password_hash
from openpyxl import Workbook
import qrcode

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

def normalize_database_url(url: str | None) -> str:
    if not url:
        os.makedirs(os.path.join(BASE_DIR, "instance"), exist_ok=True)
        return "sqlite:///" + os.path.join(BASE_DIR, "instance", "votehub.db")
    # Railway/Postgres URLs sometimes use postgres:// but SQLAlchemy wants postgresql://
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-me-in-production")
app.config["SQLALCHEMY_DATABASE_URI"] = normalize_database_url(os.environ.get("DATABASE_URL"))
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="admin")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class VoteTopic(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, default="")
    category = db.Column(db.String(100), default="ทั่วไป")
    slug = db.Column(db.String(80), unique=True, nullable=False, default=lambda: uuid.uuid4().hex[:10])
    start_at = db.Column(db.DateTime, nullable=True)
    end_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), default="draft")  # draft/open/closed
    show_results_public = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    candidates = db.relationship("VoteCandidate", backref="topic", cascade="all, delete-orphan", lazy=True)
    votes = db.relationship("Vote", backref="topic", cascade="all, delete-orphan", lazy=True)

    @property
    def is_open_now(self):
        now = datetime.utcnow()
        if self.status != "open":
            return False
        if self.start_at and now < self.start_at:
            return False
        if self.end_at and now > self.end_at:
            return False
        return True

class VoteCandidate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    topic_id = db.Column(db.Integer, db.ForeignKey("vote_topic.id"), nullable=False)
    name = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, default="")
    image_url = db.Column(db.String(500), default="")
    display_order = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default="active")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    votes = db.relationship("Vote", backref="candidate", cascade="all, delete-orphan", lazy=True)

class Vote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    topic_id = db.Column(db.Integer, db.ForeignKey("vote_topic.id"), nullable=False)
    candidate_id = db.Column(db.Integer, db.ForeignKey("vote_candidate.id"), nullable=False)
    full_name = db.Column(db.String(255), nullable=False)
    moo = db.Column(db.String(30), nullable=False)
    house_no = db.Column(db.String(80), nullable=False)
    user_agent = db.Column(db.String(255), default="")
    ip_address = db.Column(db.String(80), default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    __table_args__ = (
        db.UniqueConstraint("topic_id", "moo", "house_no", name="uq_one_house_one_vote_per_topic"),
    )

def parse_dt(value: str | None):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError:
        return None

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("กรุณาเข้าสู่ระบบก่อน", "warning")
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper

def init_db():
    db.create_all()
    admin_username = os.environ.get("ADMIN_USERNAME", "admin")
    admin_password = os.environ.get("ADMIN_PASSWORD", "admin123")
    if not User.query.filter_by(username=admin_username).first():
        db.session.add(User(
            username=admin_username,
            password_hash=generate_password_hash(admin_password),
            role="admin"
        ))
        db.session.commit()

@app.before_request
def ensure_db_ready():
    if not getattr(app, "_db_ready", False):
        init_db()
        app._db_ready = True

@app.route("/")
def public_home():
    topics = VoteTopic.query.order_by(VoteTopic.created_at.desc()).all()
    return render_template("public_home.html", topics=topics)

@app.route("/vote/<slug>")
def public_vote(slug):
    topic = VoteTopic.query.filter_by(slug=slug).first_or_404()
    candidates = VoteCandidate.query.filter_by(topic_id=topic.id, status="active").order_by(VoteCandidate.display_order.asc(), VoteCandidate.id.asc()).all()
    results = []
    if topic.show_results_public:
        for c in candidates:
            results.append((c, Vote.query.filter_by(candidate_id=c.id).count()))
    return render_template("public_vote.html", topic=topic, candidates=candidates, results=results)


@app.route("/vote/<slug>/add-candidate", methods=["GET", "POST"])
def public_candidate_new(slug):
    topic = VoteTopic.query.filter_by(slug=slug).first_or_404()
    if topic.status == "closed":
        flash("หัวข้อนี้ปิดแล้ว ไม่สามารถเพิ่มตัวเลือกได้", "danger")
        return redirect(url_for("public_vote", slug=topic.slug))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        image_url = request.form.get("image_url", "").strip()
        proposer_name = request.form.get("proposer_name", "").strip()
        proposer_contact = request.form.get("proposer_contact", "").strip()
        if not name:
            flash("กรุณากรอกชื่อตัวเลือกโหวต", "warning")
            return render_template("public_candidate_form.html", topic=topic)
        current_max = db.session.query(db.func.max(VoteCandidate.display_order)).filter_by(topic_id=topic.id).scalar() or 0
        note_lines = []
        if description:
            note_lines.append(description)
        if proposer_name or proposer_contact:
            note_lines.append("--- ข้อมูลผู้เพิ่มรายการ ---")
            if proposer_name:
                note_lines.append(f"ผู้เพิ่มรายการ: {proposer_name}")
            if proposer_contact:
                note_lines.append(f"ติดต่อ: {proposer_contact}")
        candidate = VoteCandidate(
            topic_id=topic.id,
            name=name,
            description="\n".join(note_lines),
            image_url=image_url,
            display_order=current_max + 1,
            status="active",
        )
        db.session.add(candidate)
        db.session.commit()
        flash("เพิ่มตัวเลือกโหวตเรียบร้อยแล้ว สามารถโหวตได้ทันที", "success")
        return redirect(url_for("public_vote", slug=topic.slug))
    return render_template("public_candidate_form.html", topic=topic)

@app.route("/vote/<slug>/confirm/<int:candidate_id>", methods=["GET", "POST"])
def public_confirm_vote(slug, candidate_id):
    topic = VoteTopic.query.filter_by(slug=slug).first_or_404()
    candidate = VoteCandidate.query.filter_by(id=candidate_id, topic_id=topic.id, status="active").first_or_404()
    if not topic.is_open_now:
        flash("หัวข้อนี้ยังไม่เปิดโหวต หรือปิดโหวตแล้ว", "danger")
        return redirect(url_for("public_vote", slug=topic.slug))
    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        moo = request.form.get("moo", "").strip()
        house_no = request.form.get("house_no", "").strip()
        if not full_name or not moo or not house_no:
            flash("กรุณากรอก ชื่อ-สกุล หมู่ที่ และบ้านเลขที่ ให้ครบ", "warning")
            return render_template("public_confirm_vote.html", topic=topic, candidate=candidate)
        vote = Vote(
            topic_id=topic.id,
            candidate_id=candidate.id,
            full_name=full_name,
            moo=moo,
            house_no=house_no,
            user_agent=(request.headers.get("User-Agent") or "")[:255],
            ip_address=(request.headers.get("X-Forwarded-For", request.remote_addr or "") or "")[:80],
        )
        db.session.add(vote)
        try:
            db.session.commit()
            return render_template("public_success.html", topic=topic, candidate=candidate)
        except IntegrityError:
            db.session.rollback()
            flash(f"บ้านเลขที่ {house_no} หมู่ที่ {moo} ได้ใช้สิทธิ์โหวตในหัวข้อนี้แล้ว", "danger")
    return render_template("public_confirm_vote.html", topic=topic, candidate=candidate)

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            session["user_id"] = user.id
            session["username"] = user.username
            return redirect(url_for("admin_dashboard"))
        flash("ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง", "danger")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear()
    flash("ออกจากระบบแล้ว", "success")
    return redirect(url_for("admin_login"))

@app.route("/admin")
@login_required
def admin_dashboard():
    topics = VoteTopic.query.order_by(VoteTopic.created_at.desc()).all()
    return render_template("admin_dashboard.html", topics=topics)

@app.route("/admin/topics/new", methods=["GET", "POST"])
@login_required
def admin_topic_new():
    if request.method == "POST":
        topic = VoteTopic(
            title=request.form.get("title", "").strip(),
            description=request.form.get("description", "").strip(),
            category=request.form.get("category", "ทั่วไป").strip() or "ทั่วไป",
            start_at=parse_dt(request.form.get("start_at")),
            end_at=parse_dt(request.form.get("end_at")),
            status=request.form.get("status", "draft"),
            show_results_public=bool(request.form.get("show_results_public")),
        )
        if not topic.title:
            flash("กรุณากรอกชื่อหัวข้อโหวต", "warning")
            return render_template("admin_topic_form.html", topic=topic)
        db.session.add(topic)
        db.session.commit()
        flash("สร้างหัวข้อโหวตแล้ว", "success")
        return redirect(url_for("admin_topic_detail", topic_id=topic.id))
    return render_template("admin_topic_form.html", topic=None)

@app.route("/admin/topics/<int:topic_id>/edit", methods=["GET", "POST"])
@login_required
def admin_topic_edit(topic_id):
    topic = VoteTopic.query.get_or_404(topic_id)
    if request.method == "POST":
        topic.title = request.form.get("title", "").strip()
        topic.description = request.form.get("description", "").strip()
        topic.category = request.form.get("category", "ทั่วไป").strip() or "ทั่วไป"
        topic.start_at = parse_dt(request.form.get("start_at"))
        topic.end_at = parse_dt(request.form.get("end_at"))
        topic.status = request.form.get("status", "draft")
        topic.show_results_public = bool(request.form.get("show_results_public"))
        db.session.commit()
        flash("บันทึกหัวข้อโหวตแล้ว", "success")
        return redirect(url_for("admin_topic_detail", topic_id=topic.id))
    return render_template("admin_topic_form.html", topic=topic)

@app.route("/admin/topics/<int:topic_id>")
@login_required
def admin_topic_detail(topic_id):
    topic = VoteTopic.query.get_or_404(topic_id)
    candidates = VoteCandidate.query.filter_by(topic_id=topic.id).order_by(VoteCandidate.display_order.asc(), VoteCandidate.id.asc()).all()
    public_url = url_for("public_vote", slug=topic.slug, _external=True)
    return render_template("admin_topic_detail.html", topic=topic, candidates=candidates, public_url=public_url)

@app.route("/admin/topics/<int:topic_id>/delete", methods=["POST"])
@login_required
def admin_topic_delete(topic_id):
    topic = VoteTopic.query.get_or_404(topic_id)
    db.session.delete(topic)
    db.session.commit()
    flash("ลบหัวข้อโหวตแล้ว", "success")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/topics/<int:topic_id>/candidates/new", methods=["POST"])
@login_required
def admin_candidate_new(topic_id):
    topic = VoteTopic.query.get_or_404(topic_id)
    candidate = VoteCandidate(
        topic_id=topic.id,
        name=request.form.get("name", "").strip(),
        description=request.form.get("description", "").strip(),
        image_url=request.form.get("image_url", "").strip(),
        display_order=int(request.form.get("display_order") or 0),
        status=request.form.get("status", "active"),
    )
    if not candidate.name:
        flash("กรุณากรอกชื่อตัวเลือกโหวต", "warning")
    else:
        db.session.add(candidate)
        db.session.commit()
        flash("เพิ่มตัวเลือกโหวตแล้ว", "success")
    return redirect(url_for("admin_topic_detail", topic_id=topic.id))

@app.route("/admin/candidates/<int:candidate_id>/edit", methods=["GET", "POST"])
@login_required
def admin_candidate_edit(candidate_id):
    candidate = VoteCandidate.query.get_or_404(candidate_id)
    if request.method == "POST":
        candidate.name = request.form.get("name", "").strip()
        candidate.description = request.form.get("description", "").strip()
        candidate.image_url = request.form.get("image_url", "").strip()
        candidate.display_order = int(request.form.get("display_order") or 0)
        candidate.status = request.form.get("status", "active")
        db.session.commit()
        flash("แก้ไขตัวเลือกโหวตแล้ว", "success")
        return redirect(url_for("admin_topic_detail", topic_id=candidate.topic_id))
    return render_template("admin_candidate_form.html", candidate=candidate)

@app.route("/admin/candidates/<int:candidate_id>/delete", methods=["POST"])
@login_required
def admin_candidate_delete(candidate_id):
    candidate = VoteCandidate.query.get_or_404(candidate_id)
    topic_id = candidate.topic_id
    db.session.delete(candidate)
    db.session.commit()
    flash("ลบตัวเลือกโหวตแล้ว", "success")
    return redirect(url_for("admin_topic_detail", topic_id=topic_id))

@app.route("/admin/topics/<int:topic_id>/results")
@login_required
def admin_results(topic_id):
    topic = VoteTopic.query.get_or_404(topic_id)
    candidates = VoteCandidate.query.filter_by(topic_id=topic.id).order_by(VoteCandidate.display_order.asc(), VoteCandidate.id.asc()).all()
    summary = []
    for c in candidates:
        summary.append((c, Vote.query.filter_by(candidate_id=c.id).count()))
    summary.sort(key=lambda x: x[1], reverse=True)
    votes = Vote.query.filter_by(topic_id=topic.id).order_by(Vote.created_at.desc()).all()
    return render_template("admin_results.html", topic=topic, summary=summary, votes=votes)

@app.route("/admin/topics/<int:topic_id>/export.xlsx")
@login_required
def admin_export(topic_id):
    topic = VoteTopic.query.get_or_404(topic_id)
    wb = Workbook()
    ws = wb.active
    ws.title = "คะแนนรวม"
    ws.append(["อันดับ", "ตัวเลือก", "คะแนน"])
    candidates = VoteCandidate.query.filter_by(topic_id=topic.id).all()
    summary = [(c.name, Vote.query.filter_by(candidate_id=c.id).count()) for c in candidates]
    summary.sort(key=lambda x: x[1], reverse=True)
    for idx, (name, score) in enumerate(summary, 1):
        ws.append([idx, name, score])

    ws2 = wb.create_sheet("รายชื่อผู้โหวต")
    ws2.append(["เวลา", "ชื่อ-สกุล", "หมู่ที่", "บ้านเลขที่", "โหวตให้"])
    for v in Vote.query.filter_by(topic_id=topic.id).order_by(Vote.created_at.asc()).all():
        ws2.append([v.created_at.strftime("%Y-%m-%d %H:%M:%S"), v.full_name, v.moo, v.house_no, v.candidate.name if v.candidate else ""])

    bio = BytesIO()
    wb.save(bio)
    bio.seek(0)
    filename = f"vote_results_topic_{topic.id}.xlsx"
    return send_file(bio, as_attachment=True, download_name=filename, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@app.route("/admin/topics/<int:topic_id>/qr.png")
@login_required
def admin_qr(topic_id):
    topic = VoteTopic.query.get_or_404(topic_id)
    public_url = url_for("public_vote", slug=topic.slug, _external=True)
    img = qrcode.make(public_url)
    bio = BytesIO()
    img.save(bio, format="PNG")
    bio.seek(0)
    return send_file(bio, mimetype="image/png")

@app.route("/health")
def health():
    return "OK"

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=True)
