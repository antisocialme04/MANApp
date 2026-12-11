import os, secrets, uuid, datetime, decimal
from flask import Flask, request, session, redirect, render_template_string, abort, Response, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
app=Flask(__name__)
app.secret_key=os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Lax",SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER")),MAX_CONTENT_LENGTH=128*1024)
url=os.environ.get("DATABASE_URL","sqlite:///manapp.sqlite3")
if url.startswith("postgres://"): url=url.replace("postgres://","postgresql+psycopg://",1)
elif url.startswith("postgresql://"): url=url.replace("postgresql://","postgresql+psycopg://",1)
db=create_engine(url,pool_pre_ping=True)
trial=url.startswith("sqlite") and bool(os.environ.get("RENDER"))
DEPTS=["Media","Usher","Worship team","Sound engineers","Security","Infant teachers"]
ROLES=["member","pastor","finance","hod"]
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
    "CREATE INDEX IF NOT EXISTS records_church_kind ON records(church,kind)",
    "CREATE INDEX IF NOT EXISTS records_owner ON records(owner)",
    "CREATE UNIQUE INDEX IF NOT EXISTS event_registration_unique ON records(church,owner,reference) WHERE kind='registration'",
    "CREATE UNIQUE INDEX IF NOT EXISTS payment_reference_unique ON records(church,currency,reference) WHERE kind='payment'"]:
        c.execute(text(s))
def one(sql,**p):
    r=q(sql,**p); return r[0] if r else None
def user():
    return one("SELECT u.*,c.name AS church_name,c.code,c.expires FROM users u JOIN churches c ON u.church=c.id WHERE u.id=:id",id=session.get("uid",""))
def active():
    u=user()
    if not u or u["status"]!="approved": abort(403)
    if u["expires"]<today(): abort(403,"Church subscription expired. Contact Chinenguo Creative Hub.")
    return u
def csrf():
    if not secrets.compare_digest(session.get("csrf","!"),request.form.get("csrf","")): abort(400)
@app.before_request
def guard():
    if "csrf" not in session: session["csrf"]=secrets.token_hex(24)
    if request.method=="POST": csrf()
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
    email=field("email").lower()
    pw=field("password",128)
    if "@" not in email or len(pw)<8: return msg("Enter a valid email and a password of at least 8 characters.")
    code=field("code").upper()
    if action=="login":
        u=one("SELECT u.* FROM users u JOIN churches c ON c.id=u.church WHERE c.code=:code AND u.email=:e",code=code,e=email)
        if not u or not check_password_hash(u["pw"],pw): return msg("Invalid church code, email or password.")
        session.clear(); session["uid"]=u["id"]; session["csrf"]=secrets.token_hex(24); return redirect("/")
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
            session["uid"]=aid
        elif action=="join":
            ch=one("SELECT * FROM churches WHERE code=:c",c=code)
            if not ch: return msg("Church code not found.")
            role=field("role")
            if role not in ["member","pastor"]: abort(400)
            aid=uid()
            q("INSERT INTO users(id,church,name,email,pw,role,status) VALUES(:id,:c,:n,:e,:p,:r,'pending')",id=aid,c=ch["id"],n=name,e=email,p=generate_password_hash(pw),r=role)
            session["uid"]=aid
        else: abort(400)
    except IntegrityError: return msg("Account already exists.")
    return redirect("/")
@app.post("/logout")
def logout(): session.clear(); return redirect("/")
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
        if title not in ["Tithe","Offering","Donation","Other"] or not ref or not body: abort(400)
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
    return jsonify(name="MANApp Church Management",short_name="MANApp",start_url="/",display="standalone",background_color="#f3f6fa",theme_color="#10243e",icons=[{"src":"/icon.svg","sizes":"any","type":"image/svg+xml","purpose":"any"}])
@app.get("/icon.svg")
def icon(): return Response('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="100" fill="#10243e"/><path d="M256 94v264M157 192h198" stroke="#e7b66d" stroke-width="36" stroke-linecap="round"/><path d="M112 382h288" stroke="white" stroke-width="18" stroke-linecap="round"/></svg>',mimetype="image/svg+xml")
@app.get("/sw.js")
def sw(): return Response("self.addEventListener('install',()=>self.skipWaiting());self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));self.addEventListener('fetch',()=>{});",mimetype="application/javascript")
@app.get("/")
def home():
    u=user(); notice=session.pop("notice",""); records=[]; members=[]; stats={}; events=[]
    if u and u["status"]=="approved" and u["expires"]>=today():
        c=u["church"]; role=u["role"]
        allr=q("SELECT r.*,u.name AS author FROM records r JOIN users u ON r.owner=u.id WHERE r.church=:c ORDER BY r.created DESC,r.id DESC",c=c)
        for r in allr:
            k=r["kind"]
            if k in ["announcement","highlight","event","devotional","emergency"] or r["owner"]==u["id"] or (k in ["chat","ledger"] and u["dept"] and r["dept"]==u["dept"]) or (role=="pastor" and k in ["prayer","appointment"]) or (role in ["admin","finance"] and k in ["payment","statement","ledger"]) or (role=="admin" and k in ["department","registration","attendance"]): records.append(r)
        events=[r for r in allr if r["kind"]=="event"]
        if role=="admin": members=q("SELECT id,name,email,role,dept,status FROM users WHERE church=:c AND role!='admin' ORDER BY name",c=c)
        if role in ["admin","finance"]:
            stats["Members"]=one("SELECT COUNT(*) AS n FROM users WHERE church=:c AND status='approved'",c=c)["n"]
            stats["Pending payments"]=sum(r["kind"]=="payment" and r["status"]=="pending" for r in allr)
            stats["Attendance recorded"]=sum(r["amount"] for r in allr if r["kind"]=="attendance")
            for cu in ["USD","ZWG"]: stats["Approved "+cu]=format(sum(r["amount"] for r in allr if r["kind"]=="payment" and r["status"]=="approved" and r["currency"]==cu)/100,",.2f")
        else: stats={"My submissions":sum(r["owner"]==u["id"] for r in allr),"Upcoming events":len(events),"Department":u["dept"] or "Not assigned"}
    return render_template_string(PAGE,u=u,notice=notice,records=records,members=members,stats=stats,events=events,depts=DEPTS,roles=ROLES,csrf=session["csrf"],today=today(),trial=trial,logo=LOGO)
PAGE="""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#10243e"><link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/icon.svg"><title>MANApp | Church management</title><style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#10243e;font-family:Inter,system-ui,sans-serif;font-size:15px}header{background:#10243e;color:white;padding:16px clamp(18px,5vw,70px);display:flex;align-items:center;justify-content:space-between;gap:16px}header img{width:65px;height:48px;object-fit:contain;background:white;border-radius:8px;padding:4px}.brand{display:flex;gap:12px;align-items:center}.brand b{font-size:23px;letter-spacing:-1px}.brand small{display:block;color:#c9d7e7}main{max-width:1240px;margin:auto;padding:26px clamp(15px,4vw,45px)}h1{font-size:clamp(25px,4vw,38px);letter-spacing:-1px;margin:5px 0}h2{font-size:19px;margin:0 0 15px}p{line-height:1.6}small,.muted{color:#64758b}.hero{background:linear-gradient(110deg,#10243e,#1b4967);color:white;border-radius:24px;padding:32px;margin-bottom:22px}.hero p{color:#d4e1ec}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px;margin:20px 0}.card,.metric{background:white;border:1px solid #e2e8f0;border-radius:17px;padding:19px;box-shadow:0 4px 14px #12243c08}.metric strong{font-size:25px;display:block;margin-top:8px;overflow-wrap:anywhere}.pill{display:inline-block;border-radius:30px;padding:5px 10px;background:#e6f0f4;color:#1b4967;font-size:12px;text-transform:uppercase;font-weight:700}.warning{background:#fff3da;border:1px solid #dfbf79;padding:14px;border-radius:10px;margin:12px 0;color:#62430c}input,select,textarea,button{font:inherit;width:100%;padding:11px;border:1px solid #cdd7e2;border-radius:9px;margin:5px 0 10px;background:white;color:#10243e}textarea{min-height:75px;resize:vertical}button,.btn{border:0;background:#1b4967;color:white;font-weight:700;cursor:pointer;padding:12px;border-radius:9px;text-decoration:none;display:inline-block}button:hover,.btn:hover{background:#10243e}header button{background:#ffffff22;margin:0}details{margin:12px 0}summary{cursor:pointer;font-weight:700;padding:9px 0}nav{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}nav a{color:#1b4967;font-weight:700;text-decoration:none;padding:8px 12px;background:white;border-radius:9px}article{border-bottom:1px solid #e2e8f0;padding:15px 0;overflow-wrap:anywhere}article p{white-space:pre-wrap;margin:7px 0}footer{text-align:center;padding:28px;color:#64758b}label{font-size:13px;font-weight:650}section{scroll-margin-top:20px;margin:20px 0}@media(max-width:550px){header{padding:12px}.hero{padding:22px}.grid{grid-template-columns:1fr}.stats{grid-template-columns:repeat(2,1fr)}}
</style></head><body><header><div class="brand"><img src="{{logo}}" alt="Chinenguo Creative Hub"><div><b>MANApp</b><small>CHINENGUO CREATIVE HUB</small></div></div>{% if u %}<form method="post" action="/logout"><input type="hidden" name="csrf" value="{{csrf}}"><button>Sign out</button></form>{% endif %}</header><main>
{% macro token() %}<input type="hidden" name="csrf" value="{{csrf}}">{% endmacro %}
{% macro form(k) %}<form action="/record" method="post">{{token()}}<input type="hidden" name="kind" value="{{k}}">{% endmacro %}
{% macro textfield(n,l) %}<label>{{l}}<input name="{{n}}" required maxlength="200"></label>{% endmacro %}
{% macro bodyfield(l) %}<label>{{l}}<textarea name="body" required maxlength="4000"></textarea></label>{% endmacro %}
{% macro currencies() %}<label>Currency<select name="currency"><option value="USD">USD</option><option value="ZWG">ZiG (ZWG)</option></select></label><label>Amount<input type="number" name="amount" min="0.01" step=".01" required></label>{% endmacro %}
{% macro deptsfield() %}<label>Department<select name="dept">{% for d in depts %}<option>{{d}}</option>{% endfor %}</select></label>{% endmacro %}
{% if trial %}<div class="warning"><b>Hosted trial only.</b> Storage may reset on restart. Do not enter real personal, financial or prayer information. No money is transferred by this app.</div>{% endif %}
{% if notice %}<div class="warning" role="status">{{notice}}</div>{% endif %}
{% if not u %}<div class="hero"><span class="pill">Zimbabwe · Church operations</span><h1>One community.<br>One connected church.</h1><p>Manage ministry, giving, pastoral care and church operations in a secure, role-based workspace.</p></div><div class="grid">
{% for action,title in [('login','Sign in'),('join','Join your church'),('create','Start a church workspace')] %}<div class="card"><h2>{{title}}</h2><form method="post" action="/account">{{token()}}<input type="hidden" name="action" value="{{action}}">{% if action!='login' %}{{textfield('name','Full name')}}{% endif %}{% if action=='create' %}{{textfield('church','Church name')}}<p class="muted">14-day evaluation. Subscription activation is manual.</p>{% else %}{{textfield('code','Church code')}}{% endif %}<label>Email<input name="email" type="email" required></label><label>Password<input name="password" type="password" minlength="8" required></label>{% if action=='join' %}<label>Account type<select name="role"><option value="member">Member</option><option value="pastor">Pastor (approval required)</option></select></label>{% endif %}<button>{{title}}</button></form></div>{% endfor %}</div>
{% elif u.status!='approved' %}<div class="card"><h1>Account {{u.status}}</h1><p>Your church administrator must approve your account before you can enter the workspace.</p></div>
{% elif u.expires<today %}<div class="card"><h1>Subscription expired</h1><p>Contact Chinenguo Creative Hub to renew your church's subscription.</p></div>
{% else %}<div class="hero"><span class="pill">{{u.role}}</span><h1>Welcome, {{u.name}}</h1><p>{{u.church_name}} · {{today}} · Subscription through {{u.expires}}</p>{% if u.role=='admin' %}<p>Church invitation code: <b>{{u.code}}</b> — share with your members.</p>{% endif %}</div>
<nav><a href="#overview">Overview</a><a href="#actions">Services</a><a href="#updates">Updates & records</a>{% if u.role=='admin' %}<a href="#members">Members</a>{% endif %}</nav>
<section id="overview"><div class="stats">{% for k,v in stats.items() %}<div class="metric"><small>{{k}}</small><strong>{{v}}</strong></div>{% endfor %}</div></section>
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
{% if u.role=='admin' %}<section id="members" class="card"><h2>Member management</h2>{% for m in members %}<article><b>{{m.name}}</b> · {{m.email}} <span class="pill">{{m.status}}</span><form method="post" action="/member">{{token()}}<input type="hidden" name="id" value="{{m.id}}"><div class="grid"><label>Role<select name="role">{% for r in roles %}<option {% if m.role==r %}selected{% endif %}>{{r}}</option>{% endfor %}</select></label><label>Department<select name="dept"><option value="">None</option>{% for d in depts %}<option {% if m.dept==d %}selected{% endif %}>{{d}}</option>{% endfor %}</select></label><label>Status<select name="status">{% for s in ['approved','pending','disabled'] %}<option {% if m.status==s %}selected{% endif %}>{{s}}</option>{% endfor %}</select></label></div><button>Update member</button></form></article>{% else %}<p>No members registered yet.</p>{% endfor %}</section>{% endif %}
<section id="updates" class="card"><h2>Updates, notifications & records</h2><p class="muted">Live database records. Refresh to check for new updates and decisions.</p>{% for r in records %}<article><span class="pill">{{r.kind}} · {{r.status}}</span><h3>{{r.title}}</h3><small>{{r.author}} · {{r.created}} {% if r.dept %}· {{r.dept}}{% endif %}</small><p>{{r.body}}</p>{% if r.currency %}<b>{{r.currency}} {{'%.2f'|format(r.amount/100)}}</b>{% endif %}{% if r.kind=='attendance' %}<b>{{r.amount}} attendees</b>{% endif %}{% if r.reference and r.kind=='payment' %}<p>Reference: {{r.reference}}</p>{% endif %}{% if r.response %}<p><b>Reply:</b> {{r.response}}</p>{% endif %}{% if r.kind=='payment' and r.status=='approved' %}<a class="btn" href="/receipt/{{r.id}}">View / print receipt</a>{% endif %}
{% if r.status=='pending' and ((r.kind=='payment' and u.role in ['admin','finance']) or (r.kind=='department' and u.role=='admin') or (r.kind in ['prayer','appointment'] and u.role=='pastor')) %}<form action="/review" method="post">{{token()}}<input type="hidden" name="id" value="{{r.id}}"><label>Decision<select name="status"><option value="approved">Approve / respond</option><option value="rejected">Reject</option></select></label><label>Reply / reconciliation note<textarea name="response"></textarea></label><button>Save decision</button></form>{% endif %}</article>{% else %}<p>No records yet. New activity will appear here.</p>{% endfor %}</section>
{% endif %}</main><footer>MANApp · A product of Chinenguo Creative Hub · Zimbabwe</footer><script>if('serviceWorker'in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});</script></body></html>"""
if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT","8000")))
