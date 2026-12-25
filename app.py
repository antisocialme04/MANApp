import os, secrets, uuid, datetime, decimal, io, base64, re, unicodedata
from PIL import Image, ImageOps, UnidentifiedImageError
from flask import Flask, request, session, redirect, render_template_string, abort, Response, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
app=Flask(__name__)
app.secret_key=os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(PERMANENT_SESSION_LIFETIME=datetime.timedelta(days=14),SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Lax",SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),MAX_CONTENT_LENGTH=3*1024*1024)
url=os.environ.get("DATABASE_URL","sqlite:///manapp.sqlite3")
if url.startswith("postgres://"): url=url.replace("postgres://","postgresql+psycopg://",1)
elif url.startswith("postgresql://"): url=url.replace("postgresql://","postgresql+psycopg://",1)
db=create_engine(url,pool_pre_ping=True)
trial=url.startswith("sqlite") and bool(os.environ.get("RENDER"))
DEPTS=["Media","Usher","Worship team","Sound engineers","Security","Infant teachers"]
ROLES=["member","pastor","finance","hod"]
AGE_GROUPS=["Child (0–12)","Teen (13–17)","Youth (18–24)","Young adult (25–35)","Adult (36–59)","Senior (60+)"]
def age_group(age):
    if age is None: return "Not provided"
    return AGE_GROUPS[0 if age<=12 else 1 if age<=17 else 2 if age<=24 else 3 if age<=35 else 4 if age<=59 else 5]
LOGO="https://raw.githubusercontent.com/antisocialme04/antisocialme04.github.io/main/assets/logo.png"
def q(sql, **p):
    with db.begin() as c:
        r=c.execute(text(sql),p)
        return [dict(x) for x in r.mappings()] if r.returns_rows else []
def uid(): return uuid.uuid4().hex
def today(): return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=2))).date().isoformat()
with db.begin() as c:
    for s in [
    "CREATE TABLE IF NOT EXISTS churches (id TEXT PRIMARY KEY, name TEXT NOT NULL, code TEXT UNIQUE NOT NULL, expires TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, church TEXT NOT NULL REFERENCES churches(id), name TEXT NOT NULL, email TEXT NOT NULL, pw TEXT NOT NULL, role TEXT NOT NULL, dept TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, UNIQUE(church,email))",
    "CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, church TEXT NOT NULL REFERENCES churches(id), owner TEXT NOT NULL REFERENCES users(id), kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', dept TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'posted', amount BIGINT NOT NULL DEFAULT 0, currency TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '', response TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE IF NOT EXISTS profiles (user_id TEXT PRIMARY KEY REFERENCES users(id), address TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', age INTEGER, photo TEXT NOT NULL DEFAULT '')",
    "CREATE INDEX IF NOT EXISTS records_church_kind ON records(church,kind)",
    "CREATE INDEX IF NOT EXISTS records_owner ON records(owner)",
    "CREATE UNIQUE INDEX IF NOT EXISTS event_registration_unique ON records(church,owner,reference) WHERE kind='registration'",
    "CREATE UNIQUE INDEX IF NOT EXISTS payment_reference_unique ON records(church,currency,reference) WHERE kind='payment'"]:
        c.execute(text(s))
def one(sql,**p):
    r=q(sql,**p); return r[0] if r else None
def user():
    return one("SELECT u.*,c.name AS church_name,c.code,c.expires,p.address,p.phone,p.age,CASE WHEN p.photo IS NOT NULL AND p.photo!=\'\' THEN 1 ELSE 0 END AS has_photo FROM users u JOIN churches c ON u.church=c.id LEFT JOIN profiles p ON p.user_id=u.id WHERE u.id=:id",id=session.get("uid",""))
def active():
    u=user()
    if not u or u["status"]!="approved": abort(403)
    if u["expires"]<today(): abort(403,"Church subscription expired. Contact Chinenguo Creative Hub.")
    return u
def csrf():
    if not secrets.compare_digest(session.get("csrf","!"),request.form.get("csrf","")): abort(400,"Your session expired. Reopen MANApp and submit again.")
def invitation_code(value):
    value=unicodedata.normalize("NFKC",value).upper()
    return re.sub(r"[\s\-\u200b\u200c\u200d\ufeff]+","",value)
@app.get("/join/<code>")
def invite_link(code):
    from flask import url_for
    return redirect(url_for("home",mode="join",code=invitation_code(code)))
@app.before_request
def guard():
    if "csrf" not in session: session["csrf"]=secrets.token_hex(24)
    if request.method=="POST" and request.endpoint!="paynow_result": csrf()
@app.after_request
def headers(r):
    r.headers["Cache-Control"]="no-store"
    r.headers["X-Content-Type-Options"]="nosniff"
    r.headers["X-Frame-Options"]="DENY"
    r.headers["Referrer-Policy"]="no-referrer"
    return r
def field(k,n=200): return request.form.get(k,"").strip()[:n]
def msg(s): session["notice"]=s; return redirect("/")
def add(u,kind,title,body="",dept="",status="posted",amount=0,currency="",reference=""):
    q("INSERT INTO records(id,church,owner,kind,title,body,dept,status,amount,currency,created,reference) VALUES(:id,:c,:u,:k,:t,:b,:d,:s,:a,:cu,:dt,:r)",id=uid(),c=u["church"],u=u["id"],k=kind,t=title,b=body,d=dept,s=status,a=amount,cu=currency,dt=today(),r=reference)
def money():
    try:
        a=decimal.Decimal(field("amount"))
        if not a.is_finite() or a<=0 or a>100000000 or a!=a.quantize(decimal.Decimal(".01")): raise ValueError()
        return int(a*100)
    except: abort(400,"Enter a valid positive amount, up to two decimal places.")
def currency():
    c=field("currency")
    if c not in ["USD","ZWG"]: abort(400)
    return c
@app.post("/account")
def account():
    action=field("action")
    if action in ["login","join","create"]: session["account_mode"]=action
    email=field("email").lower()
    pw=request.form.get("password","")
    if len(pw)>128: return msg("Password must be at most 128 characters.")
    if "@" not in email or len(pw)<8: return msg("Enter a valid email and a password of at least 8 characters.")
    code=invitation_code(field("code"))
    session["account_code"]=code
    if action=="login":
        if code:
            u=one("SELECT u.* FROM users u JOIN churches c ON c.id=u.church WHERE c.code=:code AND u.email=:e",code=code,e=email)
        else:
            candidates=q("SELECT * FROM users WHERE email=:e LIMIT 2",e=email)
            if len(candidates)>1: return msg("This email is registered in multiple churches. Enter your church invitation code to sign in.")
            u=candidates[0] if candidates else None
        if not u or not check_password_hash(u["pw"],pw):
            return msg("Sign-in failed. Check your email, password and church code if entered. If your church was created before the hosting storage reset, ask the administrator to re-register it.")
        if u["status"]=="disabled": return msg("Your account is disabled. Contact your church administrator.")
        session.clear(); session.permanent=True; session["uid"]=u["id"]; session["csrf"]=secrets.token_hex(24); return redirect("/")
    name=field("name")
    if not name: return msg("Enter your name.")
    try:
        if action=="create":
            church=field("church")
            if not church: return msg("Enter the church name.")
            cid=uid(); code=secrets.token_hex(5).upper(); aid=uid()
            expires=(datetime.date.fromisoformat(today())+datetime.timedelta(days=14)).isoformat()
            with db.begin() as c:
                c.execute(text("INSERT INTO churches VALUES(:id,:n,:code,:ex)"),dict(id=cid,n=church,code=code,ex=expires))
                c.execute(text("INSERT INTO users(id,church,name,email,pw,role,status) VALUES(:id,:c,:n,:e,:p,'admin','approved')"),dict(id=aid,c=cid,n=name,e=email,p=generate_password_hash(pw)))
            session.clear(); session.permanent=True; session["uid"]=aid; session["csrf"]=secrets.token_hex(24)
        elif action=="join":
            ch=one("SELECT * FROM churches WHERE code=:c",c=code)
            if not ch: return msg("Invitation code not found. Ask your administrator for the current code or invitation link. Codes from a lost temporary database cannot be recovered automatically.")
            role=field("role")
            if role not in ["member","pastor"]: abort(400)
            aid=uid()
            q("INSERT INTO users(id,church,name,email,pw,role,status) VALUES(:id,:c,:n,:e,:p,:r,'pending')",id=aid,c=ch["id"],n=name,e=email,p=generate_password_hash(pw),r=role)
            session.clear(); session.permanent=True; session["uid"]=aid; session["csrf"]=secrets.token_hex(24)
        else: abort(400)
    except IntegrityError: return msg("This email is already registered in the church. Sign in instead of registering again.")
    return redirect("/")
@app.post("/logout")
def logout():
    u=user()
    if u: q("UPDATE alert_preferences SET push=\x27\x27 WHERE member=:m",m=u["id"])
    session.clear(); return redirect("/")
@app.post("/member")
def member():
    u=active()
    if u["role"]!="admin": abort(403)
    target=one("SELECT * FROM users WHERE id=:id AND church=:c",id=field("id"),c=u["church"])
    if not target or target["role"]=="admin": abort(403)
    role=field("role"); status=field("status"); dept=field("dept")
    if role not in ROLES or status not in ["approved","pending","disabled"] or dept not in [""]+DEPTS or (role=="hod" and not dept): abort(400)
    q("UPDATE users SET role=:r,status=:s,dept=:d WHERE id=:id AND church=:c",r=role,s=status,d=dept,id=target["id"],c=u["church"])
    return msg("Member updated.")
@app.post("/record")
def record():
    u=active(); role=u["role"]; k=field("kind"); title=field("title"); body=field("body",4000); dept=field("dept"); ref=field("reference")
    if k in ["announcement","highlight","event"] and role=="admin":
        if not title: abort(400)
        add(u,k,title,body)
    elif k in ["devotional","emergency"] and role in ["admin","pastor"]:
        if not title: abort(400)
        add(u,k,title,body)
    elif k in ["prayer","appointment"]:
        if not body: abort(400)
        add(u,k,title or k.title(),body,status="pending")
    elif k=="department":
        if dept not in DEPTS: abort(400)
        add(u,k,dept,body,dept,status="pending")
    elif k=="registration":
        ev=one("SELECT * FROM records WHERE church=:c AND id=:id AND kind='event'",c=u["church"],id=ref)
        if not ev: abort(404)
        try: add(u,k,ev["title"],body,reference=ref)
        except IntegrityError: return msg("Already registered.")
    elif k=="payment":
        if title not in ["Tithe","Offering","Donation","Other"] or not ref or not body or ref.upper().startswith("MANAPP-"): abort(400)
        try: add(u,k,title,body,status="pending",amount=money(),currency=currency(),reference=ref)
        except IntegrityError: return msg("That transaction reference was already submitted.")
    elif k=="chat":
        if not u["dept"] or not body: abort(403)
        add(u,k,"Department message",body,dept=u["dept"])
    elif k=="ledger" and role=="hod" and u["dept"]:
        if title not in ["Income","Expense"] or not body: abort(400)
        add(u,k,title,body,dept=u["dept"],amount=money(),currency=currency())
    elif k=="attendance" and role=="admin":
        try: a=int(field("amount"))
        except: abort(400)
        if not title or a<0 or a>1000000: abort(400)
        add(u,k,title,body,amount=a)
    elif k=="statement" and role=="finance":
        start=(datetime.date.fromisoformat(today())-datetime.timedelta(days=6)).isoformat()
        totals=q("SELECT currency,COALESCE(SUM(amount),0) AS total FROM records WHERE church=:c AND kind='payment' AND status='approved' AND created>=:s GROUP BY currency",c=u["church"],s=start)
        add(u,k,"Weekly financial statement "+today(),start+" to "+today()+" | "+("; ".join(x["currency"]+" "+format(x["total"]/100,",.2f") for x in totals) or "No approved payments in period"))
    else: abort(403)
    return msg("Saved successfully.")
@app.post("/review")
def review():
    u=active(); r=one("SELECT * FROM records WHERE id=:id AND church=:c",id=field("id"),c=u["church"])
    if not r or r["status"]!="pending": abort(404)
    status=field("status")
    if status not in ["approved","rejected"]: abort(400)
    allowed=(r["kind"]=="payment" and u["role"] in ["finance","admin"]) or (r["kind"]=="department" and u["role"]=="admin") or (r["kind"] in ["prayer","appointment"] and u["role"]=="pastor")
    if not allowed: abort(403)
    reply=field("response",4000)
    with db.begin() as c:
        result=c.execute(text("UPDATE records SET status=:s,response=:r WHERE id=:id AND church=:c AND status='pending'"),dict(s=status,r=reply,id=r["id"],c=u["church"]))
        if result.rowcount and r["kind"]=="department" and status=="approved":
            c.execute(text("UPDATE users SET dept=:d WHERE church=:c AND id=:id"),dict(d=r["dept"],c=u["church"],id=r["owner"]))
    return msg("Decision saved. Sender can view the update.")
@app.post("/subscription")
def subscription():
    key=os.environ.get("PLATFORM_KEY","")
    if not key or not secrets.compare_digest(key,field("key",256)): abort(403)
    try: expires=datetime.date.fromisoformat(field("expires")).isoformat()
    except: abort(400)
    q("UPDATE churches SET expires=:e WHERE code=:c",e=expires,c=field("code").upper())
    return msg("Subscription updated.")
@app.get("/receipt/<rid>")
def receipt(rid):
    u=active(); r=one("SELECT r.*,u.name FROM records r JOIN users u ON r.owner=u.id WHERE r.id=:id AND r.church=:c AND r.kind='payment' AND r.status='approved'",id=rid,c=u["church"])
    if not r or (r["owner"]!=u["id"] and u["role"] not in ["admin","finance"]): abort(403)
    return render_template_string("""<!doctype html><meta name="viewport" content="width=device-width"><title>Receipt</title><style>body{font:16px system-ui;max-width:600px;margin:40px auto;padding:24px}small{color:#555}@media print{button,a{display:none}}</style><h1>{{u.church_name}}</h1><h2>Payment acknowledgement</h2><p>Receipt no: {{r.id}}</p><p>Received from: {{r.name}}</p><p>{{r.title}} · {{r.currency}} {{'%.2f'|format(r.amount/100)}}</p><p>Submitted: {{r.created}} · Reference: {{r.reference}}</p><p>Approved by church administration / finance. Manual reconciliation.</p><button onclick="print()">Print or save PDF</button> <a href="/">Back</a>""",u=u,r=r)
@app.get("/health")
def health(): return jsonify(status="ok",database="sqlite" if url.startswith("sqlite") else "postgres")
@app.get("/manifest.webmanifest")
def manifest():
    return jsonify(name="MANApp Church Management",short_name="MANApp",start_url="/",display="standalone",background_color="#f5f5f7",theme_color="#18181d",icons=[{"src":"/hub/icon/192.png","sizes":"192x192","type":"image/png"},{"src":"/hub/icon/512.png","sizes":"512x512","type":"image/png","purpose":"any maskable"}])
@app.get("/icon.svg")
def icon(): return Response('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="100" fill="#18181d"/><path d="M256 94v264M157 192h198" stroke="#ee2637" stroke-width="36" stroke-linecap="round"/><path d="M112 382h288" stroke="white" stroke-width="18" stroke-linecap="round"/></svg>',mimetype="image/svg+xml")
@app.get("/sw.js")
def sw(): return Response("self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));self.addEventListener('fetch',()=>{});self.addEventListener('push',e=>e.waitUntil(self.registration.showNotification('MANApp',{body:'You have church updates. Open MANApp to view them.',icon:'/hub/icon/192.png',tag:'manapp-update',renotify:true,vibrate:[120,80,120],data:{url:'/services#alerts'}})));self.addEventListener('notificationclick',e=>{e.notification.close();e.waitUntil(clients.openWindow('/services#alerts'));});",mimetype="application/javascript")

@app.post("/profile")
def profile():
    u=active()
    name=field("name")
    address=field("address",400)
    phone=field("phone",35)
    if not name: return msg("Your full name is required.")
    raw=field("age")
    try:
        age=int(raw) if raw else None
        if age is not None and not 0<=age<=120: raise ValueError()
    except ValueError: return msg("Enter an age from 0 to 120, or leave it blank.")
    photo=None
    f=request.files.get("photo")
    if f and f.filename:
        data=f.read(2*1024*1024+1)
        if len(data)>2*1024*1024: return msg("Choose a photo smaller than 2 MB.")
        try:
            with Image.open(io.BytesIO(data)) as im:
                if im.format not in ("JPEG","PNG","WEBP") or im.width*im.height>20000000: raise ValueError()
                im=ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((512,512))
                out=io.BytesIO()
                im.save(out,format="JPEG",quality=85,optimize=True)
                photo=base64.b64encode(out.getvalue()).decode("ascii")
        except (ValueError,OSError,Image.DecompressionBombError,UnidentifiedImageError):
            return msg("Choose a valid JPG, PNG or WebP image.")
    if field("remove_photo")=="yes": photo=""
    with db.begin() as c:
        c.execute(text("UPDATE users SET name=:n WHERE id=:id AND church=:ch"),dict(n=name,id=u["id"],ch=u["church"]))
        c.execute(text("INSERT INTO profiles(user_id,address,phone,age,photo) VALUES(:id,:a,:p,:age,COALESCE(:photo,'')) ON CONFLICT(user_id) DO UPDATE SET address=excluded.address,phone=excluded.phone,age=excluded.age,photo=COALESCE(:photo,profiles.photo)"),dict(id=u["id"],a=address,p=phone,age=age,photo=photo))
    session["notice"]="Profile updated successfully."
    return redirect("/#profile")
@app.get("/profile/photo/<rid>")
def profile_photo(rid):
    u=active()
    if rid!=u["id"] and u["role"]!="admin": abort(403)
    row=one("SELECT p.photo FROM profiles p JOIN users m ON m.id=p.user_id WHERE m.id=:id AND m.church=:ch",id=rid,ch=u["church"])
    if not row or not row["photo"]: abort(404)
    return Response(base64.b64decode(row["photo"]),mimetype="image/jpeg")
@app.errorhandler(413)
def upload_too_large(e):
    return "Upload too large. Profile photos must be smaller than 2 MB.",413
def make_analytics(members,allr):
    approved=[m for m in members if m["status"]=="approved"]
    payments=[r for r in allr if r["kind"]=="payment"]
    given=[r for r in payments if r["status"]=="approved"]
    def bars(pairs,scale=1):
        peak=max([v for _,v in pairs]+[1])
        return [{"label":k,"value":format(v/scale,",.2f") if scale==100 else str(v),"pct":round(v*100/peak,1)} for k,v in pairs]
    attendance={}
    for r in allr:
        if r["kind"]=="attendance": attendance[r["created"]]=attendance.get(r["created"],0)+r["amount"]
    attendance_pairs=sorted(attendance.items())[-7:]
    return {"total":len(members),"approved":len(approved),"pending":sum(m["status"]=="pending" for m in members),"disabled":sum(m["status"]=="disabled" for m in members),
        "member_status":bars([(x.title(),sum(m["status"]==x for m in members)) for x in ["approved","pending","disabled"]]),
        "ages":bars([(x,sum(age_group(m["age"])==x for m in approved)) for x in AGE_GROUPS+["Not provided"]]),
        "departments":bars([(x,sum(m["dept"]==x for m in approved)) for x in DEPTS]+[("Unassigned",sum(not m["dept"] for m in approved))]),
        "attendance":bars(attendance_pairs),
        "giving":{cu:bars([(k,sum(r["amount"] for r in given if r["currency"]==cu and r["title"]==k)) for k in ["Tithe","Offering","Donation","Other"]],100) for cu in ["USD","ZWG"]},
        "payment_status":bars([(x.title(),sum(r["status"]==x for r in payments)) for x in ["approved","pending","rejected"]])}

@app.get("/")
def home():
    u=user(); notice=session.pop("notice",""); records=[]; members=[]; stats={}; events=[]; analytics=None
    if u and u["status"]=="approved" and u["expires"]>=today():
        c=u["church"]; role=u["role"]
        allr=q("SELECT r.*,u.name AS author FROM records r JOIN users u ON r.owner=u.id WHERE r.church=:c ORDER BY r.created DESC,r.id DESC",c=c)
        for r in allr:
            k=r["kind"]
            if k in ["announcement","highlight","event","devotional","emergency"] or r["owner"]==u["id"] or (k in ["chat","ledger"] and u["dept"] and r["dept"]==u["dept"]) or (role=="pastor" and k in ["prayer","appointment"]) or (role in ["admin","finance"] and k in ["payment","statement","ledger"]) or (role=="admin" and k in ["department","registration","attendance"]): records.append(r)
        events=[r for r in allr if r["kind"]=="event"]
        if role=="admin":
            members=q("SELECT u.id,u.name,u.email,u.role,u.dept,u.status,p.address,p.phone,p.age,CASE WHEN p.photo IS NOT NULL AND p.photo!='' THEN 1 ELSE 0 END AS has_photo FROM users u LEFT JOIN profiles p ON p.user_id=u.id WHERE u.church=:c AND u.role!='admin' ORDER BY u.name",c=c)
            allmembers=members+[{"status":u["status"],"age":u["age"],"dept":u["dept"]}]
            analytics=make_analytics(allmembers,allr)
        if role in ["admin","finance"]:
            stats["Members"]=one("SELECT COUNT(*) AS n FROM users WHERE church=:c AND status='approved'",c=c)["n"]
            stats["Pending payments"]=sum(r["kind"]=="payment" and r["status"]=="pending" for r in allr)
            stats["QR check-ins"]=one("SELECT COUNT(*) AS n FROM checkins WHERE church=:c",c=c)["n"]
            stats["Manual headcount"]=sum(r["amount"] for r in allr if r["kind"]=="attendance")
            if role=="admin": stats["Pending members"]=sum(m["status"]=="pending" for m in members)
            for cu in ["USD","ZWG"]: stats["Approved "+cu]=format(sum(r["amount"] for r in allr if r["kind"]=="payment" and r["status"]=="approved" and r["currency"]==cu)/100,",.2f")
        else: stats={"My submissions":sum(r["owner"]==u["id"] for r in allr),"Upcoming events":len(events),"Department":u["dept"] or "Not assigned"}
    return render_template_string(PAGE,u=u,notice=notice,records=records,members=members,stats=stats,events=events,depts=DEPTS,roles=ROLES,csrf=session["csrf"],today=today(),trial=trial,logo=LOGO,analytics=analytics,age_group=age_group)
PAGE="""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#18181d"><link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/icon.svg"><title>MANApp | Church management</title><style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#10243e;font-family:Inter,system-ui,sans-serif;font-size:15px}header{background:#10243e;color:white;padding:16px clamp(18px,5vw,70px);display:flex;align-items:center;justify-content:space-between;gap:16px}header img{width:65px;height:48px;object-fit:contain;background:white;border-radius:8px;padding:4px}.brand{display:flex;gap:12px;align-items:center}.brand b{font-size:23px;letter-spacing:-1px}.brand small{display:block;color:#c9d7e7}main{max-width:1240px;margin:auto;padding:26px clamp(15px,4vw,45px)}h1{font-size:clamp(25px,4vw,38px);letter-spacing:-1px;margin:5px 0}h2{font-size:19px;margin:0 0 15px}p{line-height:1.6}small,.muted{color:#64758b}.hero{background:linear-gradient(110deg,#10243e,#1b4967);color:white;border-radius:24px;padding:32px;margin-bottom:22px}.hero p{color:#d4e1ec}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px;margin:20px 0}.card,.metric{background:white;border:1px solid #e2e8f0;border-radius:17px;padding:19px;box-shadow:0 4px 14px #12243c08}.metric strong{font-size:25px;display:block;margin-top:8px;overflow-wrap:anywhere}.pill{display:inline-block;border-radius:30px;padding:5px 10px;background:#e6f0f4;color:#1b4967;font-size:12px;text-transform:uppercase;font-weight:700}.warning{background:#fff3da;border:1px solid #dfbf79;padding:14px;border-radius:10px;margin:12px 0;color:#62430c}input,select,textarea,button{font:inherit;width:100%;padding:11px;border:1px solid #cdd7e2;border-radius:9px;margin:5px 0 10px;background:white;color:#10243e}textarea{min-height:75px;resize:vertical}button,.btn{border:0;background:#1b4967;color:white;font-weight:700;cursor:pointer;padding:12px;border-radius:9px;text-decoration:none;display:inline-block}button:hover,.btn:hover{background:#10243e}header button{background:#ffffff22;margin:0}details{margin:12px 0}summary{cursor:pointer;font-weight:700;padding:9px 0}nav{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}nav a{color:#1b4967;font-weight:700;text-decoration:none;padding:8px 12px;background:white;border-radius:9px}article{border-bottom:1px solid #e2e8f0;padding:15px 0;overflow-wrap:anywhere}article p{white-space:pre-wrap;margin:7px 0}footer{text-align:center;padding:28px;color:#64758b}label{font-size:13px;font-weight:650}section{scroll-margin-top:20px;margin:20px 0}@media(max-width:550px){header{padding:12px}.hero{padding:22px}.grid{grid-template-columns:1fr}.stats{grid-template-columns:repeat(2,1fr)}}

/* MANApp unified entry experience */
body:has(.welcome-shell){background:#eef2f7}body:has(.welcome-shell) header{background:#fff;color:#172e43;border-bottom:1px solid #dce4eb;padding-top:13px;padding-bottom:13px}body:has(.welcome-shell) header .brand small{color:#66788a;letter-spacing:.12em;font-size:10px}body:has(.welcome-shell) header img{width:76px;height:49px;padding:0}body:has(.welcome-shell) main{max-width:1190px;padding-top:35px;padding-bottom:12px}
.welcome-shell{display:grid;grid-template-columns:1.1fr 1fr;min-height:650px;overflow:hidden;border:1px solid #dce5ed;border-radius:26px;background:#fff;box-shadow:0 20px 70px #142b4420}.welcome-copy{position:relative;isolation:isolate;overflow:hidden;background:radial-gradient(ellipse at 96% 6%,#2d656f 0,transparent 46%),linear-gradient(145deg,#10263d,#164557 95%);color:#fff;padding:52px 42px 30px;display:flex;flex-direction:column;align-items:flex-start}.welcome-copy:before,.welcome-copy:after{content:"";position:absolute;z-index:-1;pointer-events:none;border:1px solid #a4d1d124;border-radius:50%;width:470px;height:470px;right:-255px;top:-190px}.welcome-copy:after{width:550px;height:550px;right:-295px;top:-230px}.eyebrow{font-size:10px;letter-spacing:.105em;font-weight:750;display:flex;align-items:center;gap:8px;background:#ffffff0c;border:1px solid #ffffff28;padding:9px 12px;border-radius:30px}.live-dot{height:7px;width:7px;background:#e6bd7a;border-radius:100%}.welcome-kicker{font-size:10px;font-weight:750;letter-spacing:.16em;color:#c1d8da;margin-top:44px}.welcome-copy h1{font-size:clamp(40px,4.8vw,64px);line-height:1.02;letter-spacing:-.055em;margin:17px 0 10px;font-weight:800;max-width:470px}.welcome-copy h1 span{display:block;color:#edc58a}.welcome-intro{font-size:16px;line-height:1.7;color:#d1e0e6;max-width:410px;margin:8px 0 26px}.benefits{display:grid;gap:19px;margin:8px 0 36px}.benefit{display:flex;gap:13px;align-items:center}.benefit-icon{width:42px;height:42px;border-radius:12px;background:#ffffff0e;border:1px solid #ffffff25;color:#eac78c;display:grid;place-items:center;flex-shrink:0}.benefit-icon svg{width:22px;height:22px}.benefit b{display:block;font-size:14px;font-weight:700}.benefit small{display:block;color:#b9d0d8;font-size:12px;margin-top:4px;line-height:1.4}.welcome-bottom{margin-top:auto;display:flex;align-items:center;gap:10px;flex-wrap:wrap;font-size:11px;color:#a6c1cc;border-top:1px solid #ffffff26;padding-top:20px;width:100%}.welcome-bottom span:first-child{font-weight:800;color:#fff;font-size:15px;letter-spacing:-.04em}
.welcome-form{padding:36px clamp(24px,4vw,48px) 24px;display:flex;flex-direction:column;justify-content:center;min-width:0}.auth-brand{display:flex;align-items:center;gap:12px;margin-bottom:22px}.auth-brand img{width:58px;height:46px;object-fit:contain;border:1px solid #e0e7ef;border-radius:10px;padding:4px}.auth-brand b{font-size:21px;letter-spacing:-.06em;display:block}.auth-brand small{font-size:9px;letter-spacing:.13em;font-weight:700}.auth-tabs{display:flex;background:#edf2f5;border:1px solid #e4eaf0;padding:4px;border-radius:12px;gap:4px;margin-bottom:26px}.auth-tabs a{flex:1;text-align:center;text-decoration:none;padding:10px 4px;font-weight:650;font-size:14px;color:#5d7082;border-radius:8px}.auth-tabs a.selected{background:#fff;color:#183e53;box-shadow:0 2px 8px #14243a0e}.welcome-form h2{font-size:30px;line-height:1.15;letter-spacing:-.04em;margin:0 0 6px}.auth-description{font-size:14px;color:#64758b;line-height:1.5;margin:0 0 21px}.unified-form label{display:block;color:#263e50;font-size:13px;font-weight:700;margin-top:5px}.unified-form input,.unified-form select{height:47px;border:1px solid #d6e0e8;border-radius:9px;padding:12px;margin:6px 0 13px;background:#fcfdfe}.unified-form input:focus,.unified-form select:focus{outline:2px solid #5b9b9f;outline-offset:1px}.unified-form input::placeholder{color:#8a98a6}.password-wrap{position:relative}.password-wrap input{padding-right:64px}.password-wrap button{position:absolute;right:5px;top:7px;width:55px;height:44px;padding:0;margin:0;background:transparent;color:#286176;font-size:12px;border-radius:8px}.password-wrap button:hover{background:#e9f1f3}.auth-submit{display:flex;justify-content:space-between;align-items:center;background:#16495a;height:48px;border-radius:10px;margin:4px 0 0;box-shadow:0 5px 14px #16495a25}.auth-submit span{font-size:19px}.auth-hint{font-size:12px;color:#64758b;line-height:1.5;margin:13px 0 17px}.church-link{border-top:1px solid #e4eaf0;padding-top:16px;margin-top:3px}.church-link p{font-size:12px;color:#64758b;margin:0 0 3px}.church-link a{color:#17536a;font-size:14px;font-weight:750;text-decoration:none}.church-link a:hover{text-decoration:underline}.church-link a span{margin-left:5px}.auth-footer{display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;border-top:1px solid #edf1f5;margin-top:23px;padding-top:13px;font-size:10px;color:#708196}.trial-note{background:#f2f6f7;color:#32596a;border-radius:8px;padding:10px;font-size:12px;margin:0 0 13px}.welcome-form a:focus-visible,.welcome-form button:focus-visible{outline:2px solid #5b9b9f;outline-offset:3px}
@media(max-width:800px){.welcome-shell{grid-template-columns:1fr}.welcome-copy{padding:30px 25px}.welcome-copy h1{font-size:43px}.welcome-kicker{margin-top:23px}.welcome-intro{margin-bottom:14px}.benefits{display:none}.welcome-bottom{display:none}.welcome-form{padding:28px 25px}.auth-brand{display:none}body:has(.welcome-shell) main{padding:15px}.welcome-shell{border-radius:18px;min-height:0}.eyebrow{font-size:9px}.auth-tabs{margin-bottom:22px}}
@media(prefers-reduced-motion:no-preference){.auth-submit,.auth-tabs a{transition:background .18s ease,box-shadow .18s ease}}

/* Live analytics and member profiles */
.dashboard-identity,.member-identity{display:flex;gap:16px;align-items:center}.avatar{width:44px;height:44px;border-radius:50%;object-fit:cover;flex-shrink:0;border:2px solid #dfe8ef}.avatar-large{width:70px;height:70px;border:3px solid #ffffff66}.avatar.initials{display:grid;place-items:center;background:#e3edf1;color:#1d5366;font-weight:800;font-size:20px}.avatar-large.initials{font-size:30px;background:#ffffff20;color:#fff}.avatar-preview{width:120px;height:120px;border:3px solid #d6e5eb}.avatar-preview.initials{font-size:46px}.avatar[hidden]{display:none}.section-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap}.section-heading h2{font-size:25px;letter-spacing:-.04em;margin:4px 0}.section-heading p{margin:4px 0 12px;font-size:13px}.section-kicker{font-size:10px;letter-spacing:.12em;font-weight:800;color:#52758a}.live-tag{font-size:11px;font-weight:650;color:#217b79;background:#e5f4ef;padding:8px 12px;border-radius:20px}.analytics-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:16px}.chart-card{min-width:0;padding:22px}.chart-card h2{margin:6px 0 4px;font-size:19px;letter-spacing:-.025em}.chart-note{font-size:12px;color:#6c7b8b;margin:3px 0 19px}.chart-bars{display:grid;gap:14px;margin-top:17px}.chart-label{display:flex;justify-content:space-between;gap:10px;font-size:12px;line-height:1.35;margin-bottom:5px;color:#52677a}.chart-label b{color:#15354c;font-variant-numeric:tabular-nums;white-space:nowrap}.bar-track{height:9px;background:#edf2f6;border-radius:9px;overflow:hidden}.bar-fill{height:100%;border-radius:9px;background:#217b79}.bar-fill.gold{background:#c99042}.bar-fill.blue{background:#386b99}.membership-summary{display:flex;gap:20px;align-items:center;justify-content:space-around;flex-wrap:wrap;padding:18px 0}.ring{width:142px;height:142px;border-radius:50%;display:grid;place-items:center;flex-shrink:0}.ring>div{width:108px;height:108px;border-radius:50%;background:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center}.ring strong{font-size:30px;line-height:1.2}.ring small{font-size:11px}.legend{display:grid;gap:13px;flex:1;min-width:110px}.legend span{display:flex;align-items:center;gap:8px;font-size:12px;color:#536779}.legend i{width:9px;height:9px;border-radius:3px;flex-shrink:0}.legend b{margin-left:auto;color:#15354c}.vertical-chart{display:flex;align-items:flex-end;gap:9px;height:175px;margin-top:15px}.vertical-col{display:flex;flex-direction:column;align-items:center;gap:5px;flex:1;min-width:0}.vertical-col b{font-size:11px}.vertical-col small{font-size:10px;white-space:nowrap}.vertical-track{height:112px;width:min(32px,95%);background:#edf2f6;border-radius:6px;display:flex;align-items:flex-end;overflow:hidden}.vertical-track>div{width:100%;background:linear-gradient(0deg,#1a5368,#35938b);border-radius:6px}.empty-chart{background:#f4f7fa;border:1px dashed #d9e3ea;border-radius:12px;padding:28px 15px;text-align:center;color:#728394;font-size:13px}.profile-layout{display:grid;grid-template-columns:minmax(160px,230px) 1fr;gap:24px;margin-top:12px}.profile-photo-block{display:flex;flex-direction:column;align-items:flex-start;gap:8px}.profile-photo-block input[type=file]{font-size:12px;max-width:100%}.profile-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 16px}.profile-wide{grid-column:1/-1}.profile-fields input[readonly]{background:#eef3f6;color:#677b8a}.remove-photo{display:flex;align-items:center;gap:8px}.remove-photo input{width:auto;margin:0}.save-profile{max-width:250px;background:#16495a}.profile-wide small{display:block}.member-identity{align-items:flex-start}.member-identity p{font-size:12px;margin:4px 0}.metric{border-top:3px solid #217b79}.metric:nth-child(2n){border-top-color:#d2a056}.metric strong{font-variant-numeric:tabular-nums}
@media(max-width:700px){.analytics-grid{grid-template-columns:1fr}.profile-layout{grid-template-columns:1fr}.profile-fields{grid-template-columns:1fr}.profile-photo-block{align-items:center}.profile-wide{grid-column:auto}.save-profile{max-width:none}.avatar-large{width:52px;height:52px}.chart-card{padding:17px}.dashboard-identity{gap:10px}}
</style><link rel="stylesheet" href="/ui/manapp.css"><script defer src="/ui/manapp.js"></script></head><body>{% if u and u.status=="approved" and u.expires>=today %}{{manapp_shell(u,csrf)}}{% else %}<header><div class="brand"><img src="{{logo}}" alt="Chinenguo Creative Hub"><div><b>MANApp</b><small>CHINENGUO CREATIVE HUB</small></div></div>{% if u %}<form method="post" action="/logout"><input type="hidden" name="csrf" value="{{csrf}}"><button>Sign out</button></form>{% endif %}</header>{% endif %}<main>
{% macro token() %}<input type="hidden" name="csrf" value="{{csrf}}">{% endmacro %}
{% macro form(k) %}<form action="/record" method="post">{{token()}}<input type="hidden" name="kind" value="{{k}}">{% endmacro %}
{% macro textfield(n,l) %}<label>{{l}}<input name="{{n}}" required maxlength="200"></label>{% endmacro %}
{% macro bodyfield(l) %}<label>{{l}}<textarea name="body" required maxlength="4000"></textarea></label>{% endmacro %}
{% macro currencies() %}<label>Currency<select name="currency"><option value="USD">USD</option><option value="ZWG">ZiG (ZWG)</option></select></label><label>Amount<input type="number" name="amount" min="0.01" step=".01" required></label>{% endmacro %}
{% macro deptsfield() %}<label>Department<select name="dept">{% for d in depts %}<option>{{d}}</option>{% endfor %}</select></label>{% endmacro %}
{% if trial %}<div class="warning"><b>Hosted trial only.</b> Storage may reset on restart. Do not enter real personal, financial or prayer information. No money is transferred by this app.</div>{% endif %}
{% if notice %}<div class="warning" role="status">{{notice}}</div>{% endif %}
{% if not u %}
{% set prefill=request.args.get("code",session.pop("account_code","")) %}
{% set mode=request.args.get('mode',session.pop('account_mode','login')) %}
{% if mode not in ['login','join','create'] %}{% set mode='login' %}{% endif %}
<div class="welcome-shell">
 <div class="welcome-copy">
  <div class="eyebrow"><span class="live-dot"></span> BUILT FOR CHURCHES IN ZIMBABWE</div>
  <div class="welcome-kicker">MINISTRY · COMMUNITY · STEWARDSHIP</div>
  <h1>Bring your church <span>closer together.</span></h1>
  <p class="welcome-intro">One connected workspace for the people, purpose and everyday operations of your ministry.</p>
  <div class="benefits">
   <div class="benefit"><span class="benefit-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-3.9"/><circle cx="9" cy="7" r="4"/><path d="M16 3.1a4 4 0 0 1 0 7.8"/></svg></span><div><b>One community, every role</b><small>Members, pastors and ministry teams in one place.</small></div></div>
   <div class="benefit"><span class="benefit-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="3" y="5" width="18" height="15" rx="3"/><path d="M3 10h18M7 15h4m4 0h2"/></svg></span><div><b>Transparent stewardship</b><small>Track giving, departmental finances and receipts.</small></div></div>
   <div class="benefit"><span class="benefit-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M20.8 8.6a5 5 0 0 0-8.8-3.2A5 5 0 0 0 3.2 8.6c0 4.4 8.8 10 8.8 10s8.8-5.6 8.8-10Z"/></svg></span><div><b>Care beyond Sunday</b><small>Prayer requests, devotionals, events and pastoral care.</small></div></div>
  </div>
  <div class="welcome-bottom"><span>MANApp</span><span>Designed for a connected ministry.</span></div>
 </div>
 <div class="welcome-form">
  <div class="auth-brand"><img src="{{logo}}" alt="Chinenguo Creative Hub logo"><div><b>MANApp</b><small>YOUR CHURCH WORKSPACE</small></div></div>
  <div class="auth-tabs" aria-label="Account options">
   <a href="/?mode=login#account" {% if mode=='login' %}class="selected" aria-current="page"{% endif %}>Sign in</a>
   <a href="/?mode=join#account" {% if mode=='join' %}class="selected" aria-current="page"{% endif %}>Register</a>
  </div>
  <div id="account">
  <h2>{{'Welcome back' if mode=='login' else 'Join your church' if mode=='join' else 'Start your church'}}</h2>
  <p class="auth-description">{{'Sign in to access your personal ministry dashboard.' if mode=='login' else 'Use the invitation code from your church administrator.' if mode=='join' else 'Create your church workspace and become its administrator.'}}</p>
  {% if mode=='create' %}<div class="trial-note">14-day evaluation · Subscription activation is manual.</div>{% endif %}
  <form method="post" action="/account" class="unified-form">{{token()}}<input type="hidden" name="action" value="{{mode}}">
    {% if mode!='login' %}<label for="full-name">Full name</label><input id="full-name" name="name" autocomplete="name" placeholder="Your full name" required maxlength="200">{% endif %}
    {% if mode=='create' %}<label for="church-name">Church name</label><input id="church-name" name="church" placeholder="Name of your ministry" required maxlength="200">{% else %}<label for="church-code">Church invitation code {{ "(optional for sign in)" if mode=="login" else "" }}</label><input id="church-code" name="code" value="{{prefill}}" placeholder="Enter your church code" autocapitalize="characters" spellcheck="false" {% if mode=="join" %}required{% endif %} maxlength="200">{% endif %}
    <label for="email">Email address</label><input id="email" name="email" type="email" autocomplete="email" placeholder="you@example.com" required>
    <label for="password">Password</label><div class="password-wrap"><input id="password" name="password" type="password" autocomplete="{{'current-password' if mode=='login' else 'new-password'}}" placeholder="{{'Enter your password' if mode=='login' else 'At least 8 characters'}}" minlength="8" maxlength="128" required><button type="button" id="toggle-password" aria-label="Show password" aria-pressed="false">Show</button></div>
    {% if mode=='join' %}<label for="role">Account type</label><select id="role" name="role"><option value="member">Church member</option><option value="pastor">Pastor (requires approval)</option></select>{% endif %}
    <button class="auth-submit" type="submit">{{'Sign in to MANApp' if mode=='login' else 'Request membership' if mode=='join' else 'Create church workspace'}} <span aria-hidden="true">→</span></button>
  </form>
  {% if mode=='login' %}<p class="auth-hint">All roles sign in here. Your assigned dashboard opens automatically.</p>{% elif mode=='join' %}<p class="auth-hint">Your church administrator must approve your registration.</p>{% else %}<p class="auth-hint">You will receive an invitation code to share with your church.</p>{% endif %}
  </div>
  <div class="church-link">{% if mode=='create' %}<p>Already have a church workspace?</p><a href="/?mode=login#account">Return to sign in <span>→</span></a>{% else %}<p>New church or ministry?</p><a href="/?mode=create#account">Create a church workspace <span>→</span></a>{% endif %}</div>
  <div class="auth-footer"><span>Powered by Chinenguo Creative Hub</span><span>Zimbabwe · USD &amp; ZiG</span></div>
 </div>
</div>
<script>(function(){const b=document.getElementById('toggle-password'),p=document.getElementById('password');if(b&&p)b.addEventListener('click',function(){const show=p.type==='password';p.type=show?'text':'password';b.textContent=show?'Hide':'Show';b.setAttribute('aria-label',show?'Hide password':'Show password');b.setAttribute('aria-pressed',String(show));});})();</script>
{% elif u.status!='approved' %}<div class="card"><h1>Account {{u.status}}</h1><p>Your church administrator must approve your account before you can enter the workspace.</p><p>Church: {{u.church_name}}</p><a class="btn" href="/">Refresh approval status</a></div>
{% elif u.expires<today %}<div class="card"><h1>Subscription expired</h1><p>Contact Chinenguo Creative Hub to renew your church's subscription.</p></div>
{% else %}<div class="ma-page-heading"><div><small class="section-kicker">YOUR CHURCH WORKSPACE</small><h1>{{"Administration dashboard" if u.role=="admin" else "Finance dashboard" if u.role=="finance" else "Pastoral dashboard" if u.role=="pastor" else "Ministry dashboard" if u.role=="hod" else "Member dashboard"}}</h1><p>{{u.church_name}} · {{today}}</p></div><span class="ma-live"><i></i>Live records</span></div><div class="hero dashboard-hero"><div class="dashboard-identity">{% if u.has_photo %}<img class="avatar avatar-large" src="/profile/photo/{{u.id}}" alt="Your profile photo">{% else %}<div class="avatar avatar-large initials">{{u.name[:1]|upper}}</div>{% endif %}<div><span class="pill">{{u.role}}</span><h1>Welcome, {{u.name}}</h1></div></div><p>{{u.church_name}} · {{today}} · Subscription through {{u.expires}}</p>{% if u.role=='admin' %}<p>Church invitation code: <b id="invite-code">{{u.code}}</b></p><p><button type="button" id="copy-invite" style="max-width:260px">Copy invitation link</button> <a class="btn" href="/join/{{u.code}}">Open invitation form</a></p><script>document.getElementById("copy-invite").onclick=async()=>{const link=location.origin+"/join/"+document.getElementById("invite-code").textContent;try{await navigator.clipboard.writeText(link);document.getElementById("copy-invite").textContent="Copied invitation link"}catch(e){window.prompt("Copy this invitation link",link)}};</script>{% endif %}</div>
<nav><a href="/hub">Church hub &amp; QR ID</a><a href="/services">Giving, alerts &amp; live rooms</a><a href="#overview">Overview</a><a href="#profile">My profile</a><a href="#actions">Services</a><a href="#updates">Updates & records</a>{% if u.role=='admin' %}<a href="#members">Members</a>{% endif %}</nav>
{% macro chart(rows,style='teal',empty='No records yet') %}<div class="chart-bars">{% for item in rows %}<div class="chart-row"><div class="chart-label"><span>{{item.label}}</span><b>{{item.value}}</b></div><div class="bar-track"><div class="bar-fill {{style}}" style="width:{{item.pct}}%"></div></div></div>{% else %}<p class="empty-chart">{{empty}}</p>{% endfor %}</div>{% endmacro %}
<section id="overview">
{% if analytics %}<div class="section-heading"><div><div class="section-kicker">CHURCH INTELLIGENCE</div><h2>Analytics overview</h2><p class="muted">Live figures from your church records · {{today}}</p></div><span class="live-tag">● Database records</span></div>{% endif %}
<div class="stats">{% for k,v in stats.items() %}<div class="metric"><span class="ma-metric-icon"><svg viewBox="0 0 24 24" aria-hidden="true">{% if "Member" in k %}<path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2"/>{% elif "giving" in k|lower or "USD" in k or "ZWG" in k %}<path d="M3 5h17v15H3z M15 10h7v5h-7z"/>{% elif "Attendance" in k or "QR" in k %}<path d="M5 3h14v18H5z M9 12l2 2 4-5 M9 18h6"/>{% else %}<path d="M3 20h18 M6 16v-4 M12 16V6 M18 16V9"/>{% endif %}</svg></span><small>{{k}}</small><strong>{{v}}</strong></div>{% endfor %}</div>
<div class="section-heading"><div><h2>Quick access</h2><p class="muted">Jump directly to the tools you use most.</p></div></div><div class="ma-shortcuts">{% if u.role=="admin" %}<a class="ma-shortcut" href="/#members"><span>＋</span>Approve members</a><a class="ma-shortcut" href="/hub#attendance"><span>▦</span>QR attendance</a><a class="ma-shortcut" href="/hub#publish"><span>✎</span>Publish update</a><a class="ma-shortcut" href="/hub#website"><span>↗</span>Church website</a>{% else %}<a class="ma-shortcut" href="/hub#profile"><span>▦</span>My digital ID</a><a class="ma-shortcut" href="/hub#media"><span>＋</span>Events & groups</a><a class="ma-shortcut" href="/hub#care"><span>♡</span>Knock for help</a><a class="ma-shortcut" href="/services#give"><span>↗</span>Online giving</a>{% endif %}</div>
{% if analytics %}<div class="analytics-grid">
<div class="card chart-card"><div class="section-kicker">PEOPLE</div><h2>Membership status</h2><div class="membership-summary"><div class="ring" style="background:conic-gradient(#c91624 0% {{analytics.approved*100/(analytics.total or 1)}}%,#777783 {{analytics.approved*100/(analytics.total or 1)}}% {{(analytics.approved+analytics.pending)*100/(analytics.total or 1)}}%,#dedee4 {{(analytics.approved+analytics.pending)*100/(analytics.total or 1)}}% 100%)"><div><strong>{{analytics.total}}</strong><small>Total accounts</small></div></div><div class="legend"><span><i style="background:#c91624"></i>Approved <b>{{analytics.approved}}</b></span><span><i style="background:#777783"></i>Pending <b>{{analytics.pending}}</b></span><span><i style="background:#dedee4"></i>Disabled <b>{{analytics.disabled}}</b></span></div></div></div>
<div class="card chart-card"><div class="section-kicker">ENGAGEMENT</div><h2>Manual attendance trend</h2><p class="chart-note">Last 7 recorded dates · manual headcounts, separate from QR check-ins</p>{% if analytics.attendance %}<div class="vertical-chart">{% for a in analytics.attendance %}<div class="vertical-col"><b>{{a.value}}</b><div class="vertical-track"><div style="height:{{a.pct}}%"></div></div><small>{{a.label[5:]}}</small></div>{% endfor %}</div>{% else %}<p class="empty-chart">No attendance records yet. Record a service to see the chart.</p>{% endif %}</div>
<div class="card chart-card"><div class="section-kicker">STEWARDSHIP · USD</div><h2>Approved giving in USD</h2><p class="chart-note">All recorded approved payments by category</p>{{chart(analytics.giving.USD,'teal')}}</div>
<div class="card chart-card"><div class="section-kicker">STEWARDSHIP · ZiG</div><h2>Approved giving in ZiG</h2><p class="chart-note">ZWG · separate currency totals</p>{{chart(analytics.giving.ZWG,'gold')}}</div>
<div class="card chart-card"><div class="section-kicker">DEMOGRAPHICS</div><h2>Age groups</h2><p class="chart-note">Approved accounts · based on profile ages</p>{{chart(analytics.ages,'blue')}}</div>
<div class="card chart-card"><div class="section-kicker">MINISTRY TEAMS</div><h2>Department distribution</h2><p class="chart-note">Approved accounts by assigned department</p>{{chart(analytics.departments,'teal')}}</div>
<div class="card chart-card"><div class="section-kicker">FINANCE WORKFLOW</div><h2>Payment review status</h2><p class="chart-note">Number of submissions, not monetary value</p>{{chart(analytics.payment_status,'blue')}}</div>
</div>{% endif %}<div class="card ma-recent"><div class="section-heading"><div><h2>Recent activity</h2><p class="muted">Latest records available to your role.</p></div><a href="/#updates">View all</a></div>{% for r in records[:5] %}<article><div><b>{{r.kind|title}}</b><small>{{r.created}}</small></div><span class="pill">{{r.status}}</span></article>{% else %}<p class="empty-chart">No activity yet. New church records will appear here.</p>{% endfor %}</div></section>
<section id="profile" class="card profile-card"><div class="section-heading"><div><div class="section-kicker">PERSONAL ACCOUNT</div><h2>My profile</h2><p class="muted">Update your contact details and profile picture.</p></div><span class="pill">{{age_group(u.age)}}</span></div>
<form action="/profile" method="post" enctype="multipart/form-data">{{token()}}<div class="profile-layout"><div class="profile-photo-block">{% if u.has_photo %}<img class="avatar avatar-preview" id="photo-preview" src="/profile/photo/{{u.id}}" alt="Your current profile photo">{% else %}<div class="avatar avatar-preview initials" id="photo-placeholder">{{u.name[:1]|upper}}</div><img class="avatar avatar-preview" id="photo-preview" alt="Selected profile photo" hidden>{% endif %}<label for="profile-photo">Upload profile picture</label><input type="file" id="profile-photo" name="photo" accept="image/jpeg,image/png,image/webp"><small>JPG, PNG or WebP · max 2 MB</small>{% if u.has_photo %}<label class="remove-photo"><input type="checkbox" name="remove_photo" value="yes"> Remove current photo</label>{% endif %}</div><div class="profile-fields"><label>Full name<input name="name" value="{{u.name}}" maxlength="200" required></label><label>Phone number<input type="tel" name="phone" value="{{u.phone or ''}}" placeholder="+263 ..." maxlength="35"></label><label>Age in years<input type="number" name="age" value="{{u.age if u.age is not none else ''}}" min="0" max="120" id="profile-age"></label><label>Age group<input id="profile-group" value="{{age_group(u.age)}}" readonly></label><label class="profile-wide">Address<textarea name="address" maxlength="400" placeholder="Your residential address">{{u.address or ''}}</textarea></label><label class="profile-wide">Email address<input value="{{u.email}}" readonly></label><div class="profile-wide"><button class="save-profile">Save profile changes</button><small>Age group is calculated from your age. Contact details are visible to you and your church administrator.</small></div></div></div></form></section>
<script>(function(){const p=document.getElementById('profile-photo'),img=document.getElementById('photo-preview'),placeholder=document.getElementById('photo-placeholder'),age=document.getElementById('profile-age'),group=document.getElementById('profile-group');let src;if(p&&img)p.addEventListener('change',()=>{if(!p.files[0])return;if(p.files[0].size>2097152){p.value='';alert('Choose a photo smaller than 2 MB.');return;}if(src)URL.revokeObjectURL(src);src=URL.createObjectURL(p.files[0]);img.src=src;img.hidden=false;if(placeholder)placeholder.hidden=true;});if(age&&group)age.addEventListener('input',()=>{const n=Number(age.value);group.value=age.value===''?'Not provided':n<=12?'Child (0–12)':n<=17?'Teen (13–17)':n<=24?'Youth (18–24)':n<=35?'Young adult (25–35)':n<=59?'Adult (36–59)':'Senior (60+)';});})();</script>
<section id="actions"><h2>Quick actions</h2><div class="grid">
<div class="card"><h2>Giving & payments</h2>{{form('payment')}}<label>Category<select name="title"><option>Tithe</option><option>Offering</option><option>Donation</option><option>Other</option></select></label>{{currencies()}}{{textfield('reference','External transaction reference')}}{{bodyfield('Payment method / reconciliation details')}}<small>Record a payment already sent via bank, cash or mobile money. Finance checks it before issuing a receipt.</small><button>Submit payment record</button></form></div>
<div class="card"><h2>Pastoral care</h2>{{form('prayer')}}{{bodyfield('Private prayer request')}}<button>Send to pastors</button></form><details><summary>Book one on one</summary>{{form('appointment')}}{{textfield('title','Preferred date and time')}}{{bodyfield('Reason / availability')}}<button>Request appointment</button></form></details></div>
<div class="card"><h2>Departments</h2>{{form('department')}}{{deptsfield()}}{{bodyfield('Why would you like to join?')}}<button>Request membership</button></form>{% if u.dept %}<p class="pill">{{u.dept}}</p>{{form('chat')}}{{bodyfield('Message to department')}}<button>Post message</button></form>{% endif %}</div>
<div class="card"><h2>Event registration</h2>{% for e in events %}<p><b>{{e.title}}</b><br>{{e.body}}</p>{{form('registration')}}<input type="hidden" name="reference" value="{{e.id}}"><button>Register for event</button></form>{% else %}<p class="muted">No events posted.</p>{% endfor %}</div>
{% if u.role=='admin' %}<div class="card"><h2>Church communication</h2>{% for k in ['announcement','highlight','event'] %}<details><summary>Post {{k}}</summary>{{form(k)}}{{textfield('title','Title')}}{{bodyfield('Details / event date and venue')}}<button>Publish</button></form></details>{% endfor %}</div><div class="card"><h2>Attendance</h2>{{form('attendance')}}{{textfield('title','Service / date')}}<label>Headcount<input name="amount" type="number" min="0" required></label>{{bodyfield('Notes')}}<button>Record attendance</button></form></div>{% endif %}
{% if u.role in ['admin','pastor'] %}<div class="card"><h2>Pastoral broadcast</h2>{% for k in ['devotional','emergency'] %}<details><summary>Post {{k}}</summary>{{form(k)}}{{textfield('title','Title')}}{{bodyfield('Message')}}<button>Publish to church</button></form></details>{% endfor %}</div>{% endif %}
{% if u.role=='hod' %}<div class="card"><h2>Department ledger</h2>{{form('ledger')}}<label>Type<select name="title"><option>Income</option><option>Expense</option></select></label>{{currencies()}}{{bodyfield('Description / reference')}}<button>Save ledger entry</button></form></div>{% endif %}
{% if u.role=='finance' %}<div class="card"><h2>Weekly statement</h2><p>Publish the last 7 days of approved giving to finance and administration. Review on Friday or Saturday.</p>{{form('statement')}}<button>Generate and send statement</button></form></div>{% endif %}
</div></section>
{% if u.role=='admin' %}<section id="members" class="card"><h2>Member management</h2>{% for m in members %}<article><div class="member-identity">{% if m.has_photo and m.status=="approved" %}<img class="avatar" src="/profile/photo/{{m.id}}" alt="">{% else %}<div class="avatar initials">{{m.name[:1]|upper}}</div>{% endif %}<div><b>{{m.name}}</b><p class="muted">{{m.email}} · {{m.phone or "No phone provided"}}</p><span class="pill">{{m.status}}</span> <span class="pill">{{age_group(m.age)}}</span>{% if m.address %}<p class="muted">Address: {{m.address}}</p>{% endif %}</div></div><form method="post" action="/member">{{token()}}<input type="hidden" name="id" value="{{m.id}}"><div class="grid"><label>Role<select name="role">{% for r in roles %}<option {% if m.role==r %}selected{% endif %}>{{r}}</option>{% endfor %}</select></label><label>Department<select name="dept"><option value="">None</option>{% for d in depts %}<option {% if m.dept==d %}selected{% endif %}>{{d}}</option>{% endfor %}</select></label><label>Status<select name="status">{% for s in ['approved','pending','disabled'] %}<option {% if m.status==s %}selected{% endif %}>{{s}}</option>{% endfor %}</select></label></div><button>Update member</button></form></article>{% else %}<p>No members registered yet.</p>{% endfor %}</section>{% endif %}
<section id="updates" class="card"><h2>Updates, notifications & records</h2><p class="muted">Live database records. Refresh to check for new updates and decisions.</p>{% for r in records %}<article><span class="pill">{{r.kind}} · {{r.status}}</span><h3>{{r.title}}</h3><small>{{r.author}} · {{r.created}} {% if r.dept %}· {{r.dept}}{% endif %}</small><p>{{r.body}}</p>{% if r.currency %}<b>{{r.currency}} {{'%.2f'|format(r.amount/100)}}</b>{% endif %}{% if r.kind=='attendance' %}<b>{{r.amount}} attendees</b>{% endif %}{% if r.reference and r.kind=='payment' %}<p>Reference: {{r.reference}}</p>{% endif %}{% if r.response %}<p><b>Reply:</b> {{r.response}}</p>{% endif %}{% if r.kind=='payment' and r.status=='approved' %}<a class="btn" href="/receipt/{{r.id}}">View / print receipt</a>{% endif %}
{% if r.status=='pending' and ((r.kind=='payment' and u.role in ['admin','finance']) or (r.kind=='department' and u.role=='admin') or (r.kind in ['prayer','appointment'] and u.role=='pastor')) %}<form action="/review" method="post">{{token()}}<input type="hidden" name="id" value="{{r.id}}"><label>Decision<select name="status"><option value="approved">Approve / respond</option><option value="rejected">Reject</option></select></label><label>Reply / reconciliation note<textarea name="response"></textarea></label><button>Save decision</button></form>{% endif %}</article>{% else %}<p>No records yet. New activity will appear here.</p>{% endfor %}</section>
{% endif %}</main><footer>MANApp · A product of Chinenguo Creative Hub · Zimbabwe</footer><script>if('serviceWorker'in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});</script></body></html>"""
from church_hub import register_hub
register_hub(app, db, q, one, active, user, field, today, uid, msg)
from church_services import register_services
register_services(app, db, q, one, active, field, today, uid, money)
from manapp_branding import register_branding
register_branding(app)

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT","8000")))
