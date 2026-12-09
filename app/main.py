"""STM Karyera: nomzod xodimlar anketasi (ish.stmuz.uz).

Nomzod anketani to'ldiradi: avval «O'qituvchi» yoki «Ma'muriyat xodimi»ni tanlaydi.
Ma'muriyat xodimi tanlansa - lavozimlar ro'yxati (paneldan boshqariladi), o'qituvchi tanlansa - fanlar.
Panelda: nomzodlar ro'yxati, filtr, holat, izohlar, Excel'ga yuklab olish, lavozimlar/fanlar, xodimlar.
"""
import os, io, re, json, html, hashlib, secrets, threading, urllib.request, urllib.parse
import datetime as dt
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request, Form
from fastapi.responses import JSONResponse, HTMLResponse, RedirectResponse, Response, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy import create_engine, select, func, ForeignKey, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .regions import PLACE_GROUPS, PLACES

TZ = ZoneInfo("Asia/Tashkent")
APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)
DATA_DIR = os.getenv("DATA_DIR", os.path.join(ROOT, "data"))
DB_URL = os.getenv("DATABASE_URL") or ("sqlite:///" + os.path.join(DATA_DIR, "stm_ish.db"))
if DB_URL.startswith("postgres://"):
    DB_URL = DB_URL.replace("postgres://", "postgresql://", 1)
if DB_URL.startswith("sqlite"):
    os.makedirs(DATA_DIR, exist_ok=True)
RESUME_DIR = os.path.join(DATA_DIR, "resumes")
os.makedirs(RESUME_DIR, exist_ok=True)
RESUME_EXT = ("pdf", "doc", "docx", "jpg", "jpeg", "png")
RESUME_MAX = 10 * 1024 * 1024
RESUME_RE = re.compile(r"^[a-f0-9]{32}\.(pdf|doc|docx|jpg|jpeg|png)$")

engine = create_engine(DB_URL, pool_pre_ping=True,
                       connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def utcnow():
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


# ------------------------------------------------------------------ anketa savollari (ClickUp'dagi anketa bilan bir xil)
EXPERIENCE = ["Tajriba yo`q", "1 yil", "2-3 yil", "3-4 yil", "4-5 yil", "5-7 yil", "8-10 yil", "10 yildan ortiq"]
FIELDS = [
    # kalit, savol, turi, variantlar, majburiy, placeholder
    ("fio", "Familiya, ism, otasining ismi", "text", None, True, "Masalan: Aliyev Vali Karimovich"),
    ("birth_date", "Tug'ilgan kun", "date", None, True, ""),
    ("birth_place", "Tug'ilgan joyingiz (viloyat, shahar/tuman)", "place", None, True, "Hududni izlang: masalan, Payariq"),
    ("address", "Hozirgi doimiy yashash joyingiz", "textarea", None, True, "Hozirgi yashash joyingizni to'liq kiriting"),
    ("marital", "Oilaviy holatingiz (uylangan yoki turmush qurgan)", "select",
     ["Uylangan / turmush qurgan", "Uylanmagan / turmush qurmagan"], True, ""),
    ("education", "Ta'lim olganlik holatingiz", "select", ["Oliy", "To'liqsiz oliy", "O'rta maxsus"], True, ""),
    ("institution", "Oʻqiyotgan yoki bitirgan taʼlim muassasangiz", "text", None, False, ""),
    ("study_time", "Agar oʻqiyotgan bo'lsangiz, dars vaqtlaringiz", "select",
     ["08:00 - 12:30", "13:30 - 17:00", "17:00 - 20:00", "O'qimayman", "Sirtqi // masofaviy"], True, ""),
    ("specialty", "Mutaxassisligingiz", "text", None, False, ""),
    ("experience", "Aynan shu sohada ish tajribangiz", "select", EXPERIENCE, True, ""),
    ("languages", "Qaysi tillarni bilasiz?", "multi",
     ["O'zbek", "Tojik", "Ingliz", "Rus", "Nemis", "Arab", "Yapon", "Fransuz", "Xitoy", "Boshqa"], True, ""),
    ("prev_jobs", "Avval ishlagan ish joylaringiz (har bir ishlagan joyingiz, ishlagan yillaringiz va ishlagan muddatingizni batafsil kiriting)",
     "textarea", None, False, ""),
    ("leave_reason", "Avvalgi ish joylaringizni tark etish sababi (aniq va batafsil bayon qiling)", "textarea", None, False, ""),
    ("plans", "Yaqin 5 yillikdagi asosiy reja va maqsadingiz", "textarea", None, True, "Batafsil yozing"),
    ("subject", "Qaysi fandan dars berasiz?", "subject", None, True, ""),          # faqat o'qituvchi
    ("duration", "Ushbu ishda qancha vaqt faoliyat yuritmoqchisiz?", "select",
     ["6 oy", "1 yil", "2 yil", "3 yil", "4 yil", "5 yil", "Cheklanmagan muddatda"], True, ""),
    ("certificates", "O'z sohangizga yoki faningizga oid qanday sertifikatlaringiz mavjud?", "textarea", None, True, "Sertifikatlarni kiriting"),
    ("why_us", "Bizning vakansiya sizni nima sababdan qiziqtirdi?", "textarea", None, True, "Batafsil yozing"),
    ("salary", "Hozirgi vaziyatingizdan kelib chiqib, sizni qanoatlantiradigan maosh miqdori (soʻmda)", "text", None, False, "Masalan: 4 000 000"),
    ("phone", "Telefon raqamingiz", "tel", None, True, "90 123 45 67"),
    ("telegram", "Telegramdagi shaxsiy profil manzilingiz (username)", "text", None, False, "@username"),
    ("instagram", "Instagramdagi shaxsiy profil manzilingiz (username)", "text", None, False, "@username"),
]
FIELD_MAP = {f[0]: f for f in FIELDS}
STATUSES = ["Yangi", "Ko'rib chiqildi", "Suhbatga chaqirildi", "Sinovda", "Qabul qilindi", "Zaxirada", "Rad etildi"]
STATUS_COLOR = {"Yangi": "b", "Ko'rib chiqildi": "", "Suhbatga chaqirildi": "y", "Sinovda": "y",
                "Qabul qilindi": "ok", "Zaxirada": "", "Rad etildi": "r"}
DEFAULT_POSITIONS = ["Sotuv menejeri", "Administrator", "Bosh administrator", "Operatsion direktor", "SMM menejeri",
                     "Call operator", "Buxgalter", "Farrosh", "Qorovul"]
DEFAULT_SUBJECTS = ["Ona tili va adabiyot", "Ingliz tili (grammatika)", "CEFR", "IELTS", "Tarix", "Huquqshunoslik",
                    "Matematika", "Rus tili", "Fizika", "Kimyo", "Biologiya", "Turk tili", "Mental arifmetika", "Kids english"]


# ------------------------------------------------------------------ baza
class Base(DeclarativeBase):
    pass


class Position(Base):
    __tablename__ = "positions"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    kind: Mapped[str] = mapped_column(default="staff")  # staff = ma'muriyat lavozimi, teacher = fan
    active: Mapped[bool] = mapped_column(default=True)
    sort: Mapped[int] = mapped_column(default=0)


class Candidate(Base):
    __tablename__ = "candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow, index=True)
    kind: Mapped[str]                                   # teacher | staff
    position_id: Mapped[int | None] = mapped_column(ForeignKey("positions.id"), default=None)
    position_name: Mapped[str] = mapped_column(default="")
    fio: Mapped[str]
    phone: Mapped[str] = mapped_column(index=True)
    birth_date: Mapped[dt.date | None] = mapped_column(default=None)
    status: Mapped[str] = mapped_column(default="Yangi")
    data: Mapped[str] = mapped_column(Text, default="{}")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidates.id"), index=True)
    author: Mapped[str] = mapped_column(default="")
    text: Mapped[str] = mapped_column(Text)
    ts: Mapped[dt.datetime] = mapped_column(default=utcnow)


class Staff(Base):
    """Nomzodlarni ko'radigan xodim (HR). Rahbar tayinlaydi."""
    __tablename__ = "staff"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    login: Mapped[str] = mapped_column(unique=True)
    pw_hash: Mapped[str] = mapped_column(default="")
    active: Mapped[bool] = mapped_column(default=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


def get_setting(s, key, default=""):
    row = s.get(Setting, key)
    return row.value if row else default


def set_setting(s, key, value):
    row = s.get(Setting, key)
    if row:
        row.value = value
    else:
        s.add(Setting(key=key, value=value))


def init_db():
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        if not s.scalar(select(func.count(Position.id))):
            for i, n in enumerate(DEFAULT_POSITIONS):
                s.add(Position(name=n, kind="staff", sort=i))
            for i, n in enumerate(DEFAULT_SUBJECTS):
                s.add(Position(name=n, kind="teacher", sort=i))
        key = os.getenv("SECRET_KEY") or get_setting(s, "secret_key")
        if not key:
            key = secrets.token_urlsafe(48)
            set_setting(s, "secret_key", key)
        s.commit()
        return key


SECRET_KEY = init_db()
CFG = {"bot": os.getenv("BOT_TOKEN", ""), "chat": os.getenv("NOTIFY_CHAT_ID", "")}
with SessionLocal() as _s:
    CFG["bot"] = CFG["bot"] or get_setting(_s, "bot_token")
    CFG["chat"] = CFG["chat"] or get_setting(_s, "notify_chat")


# ------------------------------------------------------------------ yordamchilar
def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()


def check_pw(pw, stored):
    if not stored or "$" not in stored:
        return False
    return secrets.compare_digest(hash_pw(pw, stored.split("$", 1)[0]), stored)


def norm_phone(p):
    d = re.sub(r"\D", "", p or "")
    if len(d) == 9:
        d = "998" + d
    return "+" + d if len(d) == 12 and d.startswith("998") else None


def age_of(d):
    if not d:
        return None
    t = dt.datetime.now(TZ).date()
    return t.year - d.year - ((t.month, t.day) < (d.month, d.day))


def lt(v, f="%d.%m.%Y %H:%M"):
    if not v:
        return ""
    return v.replace(tzinfo=dt.timezone.utc).astimezone(TZ).strftime(f)


def tg_send(text):
    if not CFG["bot"] or not CFG["chat"]:
        return

    def run():
        try:
            data = urllib.parse.urlencode({"chat_id": CFG["chat"], "text": text, "parse_mode": "HTML",
                                           "disable_web_page_preview": "true"}).encode()
            urllib.request.urlopen(f"https://api.telegram.org/bot{CFG['bot']}/sendMessage", data, timeout=15)
        except Exception as e:  # noqa
            print("Telegram xato:", e)
    threading.Thread(target=run, daemon=True).start()


# ------------------------------------------------------------------ ilova
app = FastAPI(title="STM Karyera")
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, max_age=60 * 60 * 24 * 14)
templates = Jinja2Templates(directory=os.path.join(APP_DIR, "templates"))
app.mount("/static", StaticFiles(directory=os.path.join(APP_DIR, "static")), name="static")
templates.env.filters["lt"] = lt
templates.env.globals.update(STATUSES=STATUSES, STATUS_COLOR=STATUS_COLOR, age_of=age_of)

NAV_OWNER = [("/panel", "Nomzodlar"), ("/panel/lavozimlar", "Lavozimlar va fanlar"), ("/panel/xodimlar", "Xodimlar"),
             ("/panel/sozlamalar", "Sozlamalar"), ("/chiqish", "Chiqish")]
NAV_STAFF = [("/panel", "Nomzodlar"), ("/panel/lavozimlar", "Lavozimlar va fanlar"), ("/chiqish", "Chiqish")]


def role(req):
    return req.session.get("role")


def nav_for(req):
    return NAV_OWNER if role(req) == "owner" else NAV_STAFF


def who(req):
    return "Rahbar" if role(req) == "owner" else req.session.get("name", "Xodim")


def render(req, name, **ctx):
    ctx.setdefault("path", req.url.path)
    return templates.TemplateResponse(req, name, ctx)


def go(url):
    return RedirectResponse(url, status_code=303)


def need_login(req):
    return None if role(req) in ("owner", "staff") else go("/panel/kirish")


@app.get("/health")
def health():
    return {"ok": True}


# ------------------------------------------------------------------ nomzod anketasi
def positions(s, kind):
    return s.scalars(select(Position).where(Position.kind == kind, Position.active.is_(True))
                     .order_by(Position.sort, Position.name)).all()


@app.get("/", response_class=HTMLResponse)
def form_page(req: Request):
    with SessionLocal() as s:
        return render(req, "form.html", places=PLACE_GROUPS, fields=FIELDS, staff_pos=positions(s, "staff"), subjects=positions(s, "teacher"),
                      form={}, errors={}, narrow=True)


@app.post("/", response_class=HTMLResponse)
async def form_submit(req: Request):
    f = await req.form()
    form = {k: (f.get(k) or "").strip() for k in f.keys() if k not in ("languages", "resume")}
    form["languages"] = f.getlist("languages")
    errors = {}
    kind = form.get("kind")
    if kind not in ("teacher", "staff"):
        errors["kind"] = "Kim bo'lib ishlamoqchi ekaningizni tanlang"
    with SessionLocal() as s:
        pos = None
        if kind == "staff":
            pos = s.get(Position, int(form["position"])) if form.get("position", "").isdigit() else None
            if not pos or pos.kind != "staff":
                errors["position"] = "Lavozimni tanlang"
        elif kind == "teacher":
            pos = s.get(Position, int(form["subject"])) if form.get("subject", "").isdigit() else None
            if not pos or pos.kind != "teacher":
                errors["subject"] = "Fanni tanlang"
        for key, label, typ, opts, req_, _ in FIELDS:
            if typ == "subject":
                continue
            val = form.get(key)
            if req_ and (not val or (isinstance(val, list) and not val)):
                errors[key] = "Bu maydonni to'ldiring"
            elif opts and typ == "select" and val and val not in opts:
                errors[key] = "Variantlardan birini tanlang"
            elif typ == "place" and val and val not in PLACES:
                errors[key] = "Hududni ro'yxatdan tanlang"
        bd = None
        if form.get("birth_date"):
            try:
                bd = dt.date.fromisoformat(form["birth_date"])
                if not (14 <= age_of(bd) <= 80):
                    errors["birth_date"] = "Tug'ilgan kun noto'g'ri"
            except ValueError:
                errors["birth_date"] = "Tug'ilgan kun noto'g'ri"
        # rezyume: yangi fayl yoki avval (xato bilan qaytgan anketada) yuklangani
        up = f.get("resume")
        if up is not None and getattr(up, "filename", ""):
            ext = up.filename.rsplit(".", 1)[-1].lower() if "." in up.filename else ""
            body = await up.read(RESUME_MAX + 1)
            if ext not in RESUME_EXT:
                errors["resume"] = "Faqat PDF, Word (doc, docx) yoki rasm (jpg, png) fayl yuklang"
            elif len(body) > RESUME_MAX:
                errors["resume"] = "Fayl hajmi 10 MB dan oshmasin"
            elif not body:
                errors["resume"] = "Fayl bo'sh"
            else:
                fn = secrets.token_hex(16) + "." + ext
                with open(os.path.join(RESUME_DIR, fn), "wb") as fh:
                    fh.write(body)
                form["resume_file"], form["resume_name"] = fn, os.path.basename(up.filename)[:150]
        if form.get("resume_file") and (not RESUME_RE.match(form["resume_file"])
                                        or not os.path.exists(os.path.join(RESUME_DIR, form["resume_file"]))):
            form["resume_file"] = form["resume_name"] = ""
        ph = norm_phone(form.get("phone"))
        if form.get("phone") and not ph:
            errors["phone"] = "Telefon raqam noto'g'ri. Masalan: 90 123 45 67"
        if errors:
            return render(req, "form.html", places=PLACE_GROUPS, fields=FIELDS, staff_pos=positions(s, "staff"), subjects=positions(s, "teacher"),
                          form=form, errors=errors, narrow=True)
        data = {k: form.get(k) for k in FIELD_MAP if k not in ("fio", "phone", "birth_date", "subject")}
        if form.get("resume_file"):
            data["_resume_file"], data["_resume_name"] = form["resume_file"], form.get("resume_name") or form["resume_file"]
        c = Candidate(kind=kind, position_id=pos.id, position_name=pos.name, fio=form["fio"][:150], phone=ph,
                      birth_date=bd, data=json.dumps(data, ensure_ascii=False))
        s.add(c)
        s.commit()
        e = html.escape
        tg_send(f"🆕 <b>Yangi nomzod</b>\n👤 {e(c.fio)}, {age_of(bd)} yosh\n"
                f"💼 {'O‘qituvchi' if kind == 'teacher' else 'Ma’muriyat'}: {e(pos.name)}\n"
                f"📞 {e(ph)}\n{'📎 Rezyume yuklangan' + chr(10) if data.get('_resume_file') else ''}⏳ Tajriba: {e(data.get('experience') or '-')}\n💰 Maosh: {e(data.get('salary') or '-')}")
    return go("/rahmat")


@app.get("/rahmat", response_class=HTMLResponse)
def thanks(req: Request):
    return render(req, "msg.html", title="Rahmat! Anketangiz qabul qilindi",
                  text="Ma'lumotlaringiz bizga yetib keldi. Mas'ul xodimimiz anketangizni ko'rib chiqib, siz bilan bog'lanadi.",
                  narrow=True)


# ------------------------------------------------------------------ kirish
@app.get("/panel/kirish", response_class=HTMLResponse)
def login_form(req: Request):
    with SessionLocal() as s:
        first = not get_setting(s, "owner_pw")
    return render(req, "login.html", first=first, err=None, narrow=True)


@app.post("/panel/kirish", response_class=HTMLResponse)
def login(req: Request, login: str = Form(""), password: str = Form(""), password2: str = Form("")):
    with SessionLocal() as s:
        owner_pw = get_setting(s, "owner_pw")
        if not owner_pw:  # birinchi kirish: rahbar parolini o'zi o'rnatadi
            if len(password) < 8 or password != password2:
                return render(req, "login.html", first=True, narrow=True,
                              err="Parol kamida 8 belgi bo'lsin va ikkalasi bir xil bo'lsin")
            set_setting(s, "owner_pw", hash_pw(password))
            s.commit()
            req.session.clear()
            req.session["role"] = "owner"
            return go("/panel")
        lg = login.strip().lower()
        if lg in ("", "rahbar") and check_pw(password, owner_pw):
            req.session.clear()
            req.session["role"] = "owner"
            return go("/panel")
        st = s.scalar(select(Staff).where(Staff.login == lg, Staff.active.is_(True))) if lg else None
        if st and check_pw(password, st.pw_hash):
            req.session.clear()
            req.session.update({"role": "staff", "uid": st.id, "name": st.name})
            return go("/panel")
    return render(req, "login.html", first=False, err="Login yoki parol noto'g'ri", narrow=True)


@app.get("/chiqish")
def logout(req: Request):
    req.session.clear()
    return go("/panel/kirish")


# ------------------------------------------------------------------ nomzodlar ro'yxati
def parse_day(v):
    try:
        return dt.date.fromisoformat(v)
    except (TypeError, ValueError):
        return None


def query_candidates(s, p):
    q = select(Candidate)
    if p.get("kind") in ("teacher", "staff"):
        q = q.where(Candidate.kind == p["kind"])
    if p.get("pos", "").isdigit():
        q = q.where(Candidate.position_id == int(p["pos"]))
    if p.get("status") in STATUSES:
        q = q.where(Candidate.status == p["status"])
    d1, d2 = parse_day(p.get("d1")), parse_day(p.get("d2"))
    if d1:
        q = q.where(Candidate.created_at >= dt.datetime.combine(d1, dt.time(), TZ).astimezone(dt.timezone.utc).replace(tzinfo=None))
    if d2:
        q = q.where(Candidate.created_at < dt.datetime.combine(d2 + dt.timedelta(days=1), dt.time(), TZ)
                    .astimezone(dt.timezone.utc).replace(tzinfo=None))
    text = (p.get("q") or "").strip()
    if text:
        digits = re.sub(r"\D", "", text)
        cond = Candidate.fio.ilike(f"%{text}%")
        if len(digits) >= 4:
            cond = cond | Candidate.phone.like(f"%{digits}%")
        q = q.where(cond)
    order = (Candidate.created_at.asc(), Candidate.id.asc()) if p.get("sort") == "old" else (Candidate.created_at.desc(), Candidate.id.desc())
    rows = s.scalars(q.order_by(*order)).all()
    return [c for c in rows if extra_match(c, p)]


NO_CERT_RE = re.compile(r"^[\s\-–—.,]*(yo[`'’‘ʻʼ]?q|йўқ|йок|нет|no|none|mavjud emas|hozircha yo[`'’ʻ]?q|hech qanday|hechqanday|yoq)?[\s\-–—.,!]*$", re.I)


def norm_txt(v):
    return re.sub(r"[`'’‘ʻʼ\s]", "", (v or "").lower())


def has_cert(v):
    v = (v or "").strip()
    return bool(v) and not NO_CERT_RE.match(v) and not re.match(r"^(hozircha\s+)?(yo[`'’‘ʻʼ]?q|mavjud emas)\b", v, re.I)


def extra_match(c, p):
    """JSON ichidagi anketa javoblari bo'yicha qo'shimcha filtrlar."""
    keys = ("addr", "cert", "certq", "dur", "exp", "edu", "lang", "a1", "a2", "marital")
    if not any(p.get(k) for k in keys):
        return True
    d = json.loads(c.data or "{}")
    if (t := norm_txt(p.get("addr"))) and t not in norm_txt(d.get("address")):
        return False
    cert = d.get("certificates") or ""
    if p.get("cert") == "bor" and not has_cert(cert):
        return False
    if p.get("cert") == "yoq" and has_cert(cert):
        return False
    if (t := (p.get("certq") or "").strip()) and t.lower() not in cert.lower():
        return False
    for key, fld in (("dur", "duration"), ("exp", "experience"), ("edu", "education"), ("marital", "marital")):
        if p.get(key) and d.get(fld) != p[key]:
            return False
    if p.get("lang") and p["lang"] not in (d.get("languages") or []):
        return False
    age = age_of(c.birth_date)
    if p.get("a1", "").isdigit() and (age is None or age < int(p["a1"])):
        return False
    if p.get("a2", "").isdigit() and (age is None or age > int(p["a2"])):
        return False
    return True


@app.get("/panel", response_class=HTMLResponse)
def panel(req: Request):
    if (r := need_login(req)):
        return r
    p = req.query_params
    req.session["lastq"] = str(p)[:1500]   # oxirgi filtr — nomzod sahifasidan qaytganda tiklanadi
    with SessionLocal() as s:
        rows = query_candidates(s, p)
        all_pos = s.scalars(select(Position).order_by(Position.kind, Position.sort, Position.name)).all()
        counts = dict(s.execute(select(Candidate.status, func.count(Candidate.id)).group_by(Candidate.status)).all())
        today = dt.datetime.combine(dt.datetime.now(TZ).date(), dt.time(), TZ).astimezone(dt.timezone.utc).replace(tzinfo=None)
        new_today = s.scalar(select(func.count(Candidate.id)).where(Candidate.created_at >= today))
        total = s.scalar(select(func.count(Candidate.id)))
    rows_view = [{"c": c, "d": json.loads(c.data or "{}")} for c in rows[:1000]]
    F = {k: FIELD_MAP[k][3] for k in ("duration", "experience", "education", "languages", "marital")}
    sam = next((r for r in __import__("app.regions", fromlist=["REGIONS"]).REGIONS if r[0].startswith("Samarqand")), None)
    places = sorted(set((sam[1] + sam[2]) if sam else []))
    fresh = utcnow() - dt.timedelta(hours=24)
    today_s = dt.datetime.now(TZ).date().isoformat()
    return render(req, "list.html", today_s=today_s, fresh=fresh, places=places, F=F, more=any(p.get(k) for k in ("addr", "cert", "certq", "dur", "exp", "edu", "lang", "a1", "a2", "marital")), rows=rows_view, found=len(rows), p=p, all_pos=all_pos, counts=counts,
                  new_today=new_today, total=total, nav=nav_for(req))


@app.get("/panel/nomzod/{cid}", response_class=HTMLResponse)
def candidate_page(req: Request, cid: int):
    if (r := need_login(req)):
        return r
    with SessionLocal() as s:
        c = s.get(Candidate, cid)
        if not c:
            return go("/panel")
        notes = s.scalars(select(Note).where(Note.candidate_id == cid).order_by(Note.ts.desc())).all()
        same = s.scalars(select(Candidate).where(Candidate.phone == c.phone, Candidate.id != cid)
                         .order_by(Candidate.created_at.desc())).all()
    data = json.loads(c.data or "{}")
    answers = []
    for key, label, typ, *_ in FIELDS:
        if key in ("fio", "phone", "birth_date", "subject"):
            continue
        v = data.get(key)
        answers.append((label, ", ".join(v) if isinstance(v, list) else (v or "")))
    tg = (data.get("telegram") or "").strip().lstrip("@").replace("https://t.me/", "")
    ig = (data.get("instagram") or "").strip().lstrip("@").replace("https://www.instagram.com/", "").replace("https://instagram.com/", "").strip("/")
    return render(req, "candidate.html", c=c, d=data, req_err=req.query_params.get("xato") == "1", answers=answers, notes=notes, same=same, tg=tg, ig=ig, nav=nav_for(req),
                  back="/panel" + ("?" + req.session["lastq"] if req.session.get("lastq") else ""))


@app.post("/panel/nomzod/{cid}/holat")
def set_status(req: Request, cid: int, status: str = Form(""), note: str = Form("")):
    if (r := need_login(req)):
        return r
    with SessionLocal() as s:
        c = s.get(Candidate, cid)
        if c and status in STATUSES and status != c.status:
            s.add(Note(candidate_id=cid, author=who(req), text=f"Holat: «{c.status}» → «{status}»"))
            c.status = status
        if c and note.strip():
            s.add(Note(candidate_id=cid, author=who(req), text=note.strip()[:3000]))
        s.commit()
    return go(f"/panel/nomzod/{cid}")


@app.post("/panel/nomzod/{cid}/qaror")
def decide(req: Request, cid: int, decision: str = Form(""), comment: str = Form(""), fast: int = Form(0)):
    if (r := need_login(req)):
        return r
    comment = comment.strip()[:3000]
    if fast and not comment:
        comment = "Ro'yxatdan tez saralandi (izohsiz)"
    if decision not in ("approve", "reject") or not comment:
        return go(f"/panel/nomzod/{cid}?xato=1#qaror")
    with SessionLocal() as s:
        c = s.get(Candidate, cid)
        if not c:
            return go("/panel")
        d = json.loads(c.data or "{}")
        new = "Qabul qilindi" if decision == "approve" else "Rad etildi"
        d.update(_decision=decision, _decision_note=comment, _decision_by=who(req),
                 _decision_at=lt(utcnow()))
        c.data = json.dumps(d, ensure_ascii=False)
        title = "✅ Anketa tasdiqlandi" if decision == "approve" else "❌ Anketa rad etildi"
        if c.status != new:
            s.add(Note(candidate_id=cid, author=who(req), text=f"Holat: «{c.status}» → «{new}»"))
            c.status = new
        s.add(Note(candidate_id=cid, author=who(req), text=f"{title}. Izoh: {comment}"))
        s.commit()
    if fast:
        return JSONResponse({"ok": True, "status": new})
    return go(f"/panel/nomzod/{cid}")


@app.get("/panel/nomzod/{cid}/rezyume")
def resume_file(req: Request, cid: int, view: int = 0):
    if (r := need_login(req)):
        return r
    with SessionLocal() as s:
        c = s.get(Candidate, cid)
    d = json.loads(c.data or "{}") if c else {}
    fn = d.get("_resume_file") or ""
    path = os.path.join(RESUME_DIR, fn)
    if not RESUME_RE.match(fn) or not os.path.exists(path):
        return HTMLResponse("Fayl topilmadi", status_code=404)
    name = d.get("_resume_name") or fn
    ext = fn.rsplit(".", 1)[-1]
    if view and ext in ("pdf", "jpg", "jpeg", "png"):
        mt = {"pdf": "application/pdf", "png": "image/png"}.get(ext, "image/jpeg")
        return FileResponse(path, media_type=mt, filename=name, content_disposition_type="inline")
    return FileResponse(path, filename=name)


@app.get("/panel/excel")
def export_excel(req: Request):
    if (r := need_login(req)):
        return r
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    with SessionLocal() as s:
        rows = query_candidates(s, req.query_params)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Nomzodlar"
    head = (["Sana", "Holat", "Yo'nalish", "Lavozim / fan", "Yosh"] + [f[1] for f in FIELDS if f[0] != "subject"]
            + ["Rezyume", "Qaror izohi"])
    ws.append(head)
    for c in rows:
        d = json.loads(c.data or "{}")
        line = [lt(c.created_at), c.status, "O'qituvchi" if c.kind == "teacher" else "Ma'muriyat", c.position_name,
                age_of(c.birth_date)]
        for key, *_ in FIELDS:
            if key == "subject":
                continue
            if key == "fio":
                line.append(c.fio)
            elif key == "phone":
                line.append(c.phone)
            elif key == "birth_date":
                line.append(c.birth_date.strftime("%d.%m.%Y") if c.birth_date else "")
            else:
                v = d.get(key)
                line.append(", ".join(v) if isinstance(v, list) else (v or ""))
        line += ["Bor" if d.get("_resume_file") else "",
                 (("Tasdiqlandi: " if d.get("_decision") == "approve" else "Rad etildi: ") + d["_decision_note"])
                 if d.get("_decision_note") else ""]
        ws.append(line)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0047AB")
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for i in range(1, len(head) + 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 22
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=nomzodlar.xlsx"})


# ------------------------------------------------------------------ lavozimlar va fanlar
@app.get("/panel/lavozimlar", response_class=HTMLResponse)
def positions_page(req: Request):
    if (r := need_login(req)):
        return r
    with SessionLocal() as s:
        staff_pos = s.scalars(select(Position).where(Position.kind == "staff").order_by(Position.sort, Position.name)).all()
        subj = s.scalars(select(Position).where(Position.kind == "teacher").order_by(Position.sort, Position.name)).all()
        cnt = dict(s.execute(select(Candidate.position_id, func.count(Candidate.id)).group_by(Candidate.position_id)).all())
    return render(req, "positions.html", staff_pos=staff_pos, subjects=subj, cnt=cnt, nav=nav_for(req),
                  info=req.query_params.get("info"))


@app.post("/panel/lavozimlar")
async def positions_save(req: Request):
    if (r := need_login(req)):
        return r
    f = await req.form()
    kind = f.get("kind") if f.get("kind") in ("staff", "teacher") else "staff"
    ids, names, sorts = f.getlist("pid"), f.getlist("name"), f.getlist("sort")
    actives = set(f.getlist("active"))
    with SessionLocal() as s:
        for i, pid in enumerate(ids):
            name = (names[i] if i < len(names) else "").strip()
            try:
                sort = int(sorts[i])
            except (ValueError, IndexError):
                sort = 0
            p = s.get(Position, int(pid)) if pid.isdigit() else None
            if p and p.kind == kind:
                if name:
                    p.name = name[:100]
                p.sort, p.active = sort, pid in actives
            elif not p and name:
                s.add(Position(name=name[:100], kind=kind, sort=sort, active=True))
        s.commit()
    return go("/panel/lavozimlar?info=" + urllib.parse.quote("Saqlandi"))


# ------------------------------------------------------------------ xodimlar va sozlamalar (faqat rahbar)
@app.get("/panel/xodimlar", response_class=HTMLResponse)
def staff_page(req: Request):
    if role(req) != "owner":
        return go("/panel")
    with SessionLocal() as s:
        items = s.scalars(select(Staff).order_by(Staff.name)).all()
    return render(req, "staff.html", items=items, nav=nav_for(req), err=req.query_params.get("err"),
                  info=req.query_params.get("info"))


@app.post("/panel/xodimlar")
def staff_save(req: Request, id: int = Form(0), name: str = Form(""), login: str = Form(""), password: str = Form(""),
               active: str = Form("")):
    if role(req) != "owner":
        return go("/panel")
    lg = re.sub(r"[^a-z0-9_.-]", "", login.strip().lower())[:40]
    if not name.strip() or not lg or lg == "rahbar":
        return go("/panel/xodimlar?err=" + urllib.parse.quote("Ism va login yozing (login lotin harflarida)"))
    if (not id and len(password) < 6) or (password and len(password) < 6):
        return go("/panel/xodimlar?err=" + urllib.parse.quote("Parol kamida 6 belgi bo'lsin"))
    with SessionLocal() as s:
        other = s.scalar(select(Staff).where(Staff.login == lg, Staff.id != id))
        if other:
            return go("/panel/xodimlar?err=" + urllib.parse.quote(f"«{lg}» logini band"))
        st = s.get(Staff, id) if id else Staff()
        st.name, st.login = name.strip(), lg
        st.active = bool(active) if id else True
        if password:
            st.pw_hash = hash_pw(password)
        s.add(st)
        s.commit()
    return go("/panel/xodimlar?info=" + urllib.parse.quote("Saqlandi"))


@app.get("/panel/sozlamalar", response_class=HTMLResponse)
def settings_page(req: Request):
    if role(req) != "owner":
        return go("/panel")
    return render(req, "settings.html", nav=nav_for(req), bot_ready=bool(CFG["bot"]), chat_ready=bool(CFG["chat"]),
                  info=req.query_params.get("info"), err=req.query_params.get("err"))


@app.post("/panel/sozlamalar/bot")
def settings_bot(req: Request, token: str = Form(""), chat: str = Form("")):
    if role(req) != "owner":
        return go("/panel")
    token, chat = token.strip(), chat.strip()
    with SessionLocal() as s:
        if token:
            if not re.fullmatch(r"\d{6,12}:[A-Za-z0-9_-]{30,}", token):
                return go("/panel/sozlamalar?err=" + urllib.parse.quote("Token noto'g'ri ko'rinishda"))
            CFG["bot"] = token
            set_setting(s, "bot_token", token)
        if chat:
            CFG["chat"] = chat
            set_setting(s, "notify_chat", chat)
        s.commit()
    tg_send("✅ STM Karyera: yangi nomzodlar haqidagi xabarlar shu yerga keladi.")
    return go("/panel/sozlamalar?info=" + urllib.parse.quote("Saqlandi. Telegramga sinov xabari yuborildi."))


@app.post("/panel/sozlamalar/parol")
def settings_pw(req: Request, old: str = Form(""), password: str = Form(""), password2: str = Form("")):
    if role(req) != "owner":
        return go("/panel")
    with SessionLocal() as s:
        if not check_pw(old, get_setting(s, "owner_pw")):
            return go("/panel/sozlamalar?err=" + urllib.parse.quote("Eski parol noto'g'ri"))
        if len(password) < 8 or password != password2:
            return go("/panel/sozlamalar?err=" + urllib.parse.quote("Yangi parol kamida 8 belgi va ikkalasi bir xil bo'lsin"))
        set_setting(s, "owner_pw", hash_pw(password))
        s.commit()
    return go("/panel/sozlamalar?info=" + urllib.parse.quote("Parol o'zgartirildi"))
