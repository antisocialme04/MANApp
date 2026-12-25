"""MANApp extended church hub. All records scoped to the authenticated church."""
import csv, io, datetime, re
from urllib.parse import urlparse
from flask import request, session, abort, redirect, render_template_string, Response, send_file, jsonify
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
import qrcode
from PIL import Image, ImageDraw

def register_hub(app, db, q, one, active, user, field, today, uid, msg):
    with db.begin() as c:
        for sql in [
            "CREATE TABLE IF NOT EXISTS member_details (user_id TEXT PRIMARY KEY REFERENCES users(id), family TEXT NOT NULL DEFAULT '', baptism TEXT NOT NULL DEFAULT '', birthday TEXT NOT NULL DEFAULT '', anniversary TEXT NOT NULL DEFAULT '', membership TEXT NOT NULL DEFAULT 'active')",
            "CREATE TABLE IF NOT EXISTS checkins (church TEXT NOT NULL REFERENCES churches(id), member TEXT NOT NULL REFERENCES users(id), service TEXT NOT NULL, day TEXT NOT NULL, recorded_by TEXT NOT NULL REFERENCES users(id), PRIMARY KEY(church,member,service,day))",
            "CREATE TABLE IF NOT EXISTS hub_items (id TEXT PRIMARY KEY, church TEXT NOT NULL REFERENCES churches(id), kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '', day TEXT NOT NULL DEFAULT '', created TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS hub_joins (item TEXT NOT NULL REFERENCES hub_items(id), member TEXT NOT NULL REFERENCES users(id), PRIMARY KEY(item,member))",
            "CREATE TABLE IF NOT EXISTS hub_help (id TEXT PRIMARY KEY, church TEXT NOT NULL REFERENCES churches(id), member TEXT NOT NULL REFERENCES users(id), body TEXT NOT NULL, reply TEXT NOT NULL DEFAULT '', created TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS church_site (church TEXT PRIMARY KEY REFERENCES churches(id), headline TEXT NOT NULL DEFAULT '', about TEXT NOT NULL DEFAULT '', contact TEXT NOT NULL DEFAULT '', published INTEGER NOT NULL DEFAULT 0)"
        ]: c.execute(text(sql))
    def staff(u): return u["role"] in ("admin","pastor")
    def admin(u):
        if u["role"]!="admin": abort(403)
    def valid_date(value):
        if value:
            try: return datetime.date.fromisoformat(value).isoformat()
            except ValueError: abort(400, "Invalid date")
        return ""
    def safe_link(value):
        if not value: return ""
        p=urlparse(value)
        if p.scheme!="https" or not p.netloc or p.username or p.password: abort(400,"Use a valid HTTPS link.")
        return value
    def get_member(u, mid):
        m=one("SELECT u.id,u.name,u.email,u.role,u.status,p.phone,p.address,p.age,p.photo,d.family,d.baptism,d.birthday,d.anniversary,d.membership FROM users u LEFT JOIN profiles p ON u.id=p.user_id LEFT JOIN member_details d ON d.user_id=u.id WHERE u.church=:c AND u.id=:m",c=u["church"],m=mid)
        if not m: abort(404)
        return m
    def table_csv(name, headers, rows):
        f=io.StringIO(); w=csv.writer(f); w.writerow(headers)
        def safe(v):
            s="" if v is None else str(v)
            return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s
        w.writerows([[safe(v) for v in row] for row in rows])
        return Response("\ufeff"+f.getvalue(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename="+name+".csv"})
    @app.get("/hub/icon/<int:size>.png")
    def hub_icon(size):
        if size not in (192,512): abort(404)
        im=Image.new("RGB",(size,size),"#18181d")
        d=ImageDraw.Draw(im)
        d.rounded_rectangle((size*.46,size*.22,size*.54,size*.74),radius=int(size*.035),fill="#ee2637")
        d.rounded_rectangle((size*.30,size*.38,size*.70,size*.46),radius=int(size*.035),fill="#ee2637")
        out=io.BytesIO(); im.save(out,format="PNG"); out.seek(0)
        return send_file(out,mimetype="image/png")
    @app.get("/hub")
    def church_hub():
        u=active(); c=u["church"]; search=request.args.get("q","")[:100].strip()
        members=q("SELECT u.id,u.name,u.email,u.status,p.phone,d.family,d.baptism,d.membership FROM users u LEFT JOIN profiles p ON p.user_id=u.id LEFT JOIN member_details d ON d.user_id=u.id WHERE u.church=:c AND (LOWER(u.name) LIKE :s OR LOWER(u.email) LIKE :s OR LOWER(COALESCE(d.family,'')) LIKE :s) ORDER BY u.name",c=c,s="%"+search.lower()+"%") if u["role"]=="admin" else []
        items=q("SELECT i.*, (SELECT COUNT(*) FROM hub_joins j WHERE j.item=i.id) AS joined,(SELECT COUNT(*) FROM hub_joins j WHERE j.item=i.id AND j.member=:m) AS mine FROM hub_items i WHERE i.church=:c ORDER BY i.created DESC,i.id DESC",c=c,m=u["id"])
        history=q("SELECT a.*,u.name FROM checkins a JOIN users u ON u.id=a.member WHERE a.church=:c AND (a.member=:m OR :admin=1) ORDER BY a.day DESC LIMIT 200",c=c,m=u["id"],admin=int(u["role"]=="admin"))
        help_rows=q("SELECT h.*,u.name FROM hub_help h JOIN users u ON h.member=u.id WHERE h.church=:c AND (h.member=:m OR :staff=1) ORDER BY h.created DESC",c=c,m=u["id"],staff=int(staff(u)))
        site=one("SELECT * FROM church_site WHERE church=:c",c=c) or {}
        notices=q("SELECT u.name,d.birthday,d.anniversary FROM users u JOIN member_details d ON d.user_id=u.id WHERE u.church=:c AND u.status='approved' AND (substr(d.birthday,6,5)=:md OR substr(d.anniversary,6,5)=:md)",c=c,md=today()[5:]) if staff(u) else []
        return render_template_string(HUB,u=u,staff=staff(u),members=members,me=get_member(u,u["id"]),items=items,history=history,help_rows=help_rows,site=site,search=search,notices=notices,today=today(),csrf=session["csrf"],notice=session.pop("notice",""))
    @app.post("/hub/action")
    def hub_action():
        u=active(); c=u["church"]; action=field("action")
        if action=="details":
            mid=field("member") or u["id"]
            if mid!=u["id"]: admin(u)
            get_member(u,mid)
            membership=field("membership") if u["role"]=="admin" else ""
            if membership and membership not in ("active","inactive","visitor"): abort(400)
            q("INSERT INTO member_details(user_id,family,baptism,birthday,anniversary,membership) VALUES(:m,:f,:b,:bd,:a,COALESCE(NULLIF(:s,''),'active')) ON CONFLICT(user_id) DO UPDATE SET family=excluded.family,baptism=excluded.baptism,birthday=excluded.birthday,anniversary=excluded.anniversary,membership=COALESCE(NULLIF(:s,''),member_details.membership)",m=mid,f=field("family"),b=valid_date(field("baptism")),bd=valid_date(field("birthday")),a=valid_date(field("anniversary")),s=membership)
        elif action=="checkin":
            admin(u); mid=field("member"); service=field("service"); day=valid_date(field("day"))
            if mid.startswith("MANApp:"): mid=mid[7:]
            m=get_member(u,mid)
            if not service or not day or m["status"]!="approved": abort(400,"Approved member, service and date required.")
            q("INSERT INTO checkins(church,member,service,day,recorded_by) VALUES(:c,:m,:s,:d,:r) ON CONFLICT(church,member,service,day) DO NOTHING",c=c,m=mid,s=service,d=day,r=u["id"])
        elif action=="publish":
            if not staff(u): abort(403)
            kind=field("kind"); title=field("title")
            if kind not in ("sermon","bulletin","broadcast","group","campaign","scripture","reminder","event","announcement") or not title: abort(400)
            q("INSERT INTO hub_items(id,church,kind,title,body,link,day,created) VALUES(:id,:c,:k,:t,:b,:l,:d,:dt)",id=uid(),c=c,k=kind,t=title,b=field("body",4000),l=safe_link(field("link",1000)),d=valid_date(field("day")),dt=today())
        elif action=="join":
            item=one("SELECT * FROM hub_items WHERE id=:id AND church=:c AND kind IN ('group','event')",id=field("item"),c=c)
            if not item: abort(404)
            q("INSERT INTO hub_joins(item,member) VALUES(:i,:m) ON CONFLICT(item,member) DO NOTHING",i=item["id"],m=u["id"])
        elif action=="leave":
            q("DELETE FROM hub_joins WHERE item IN (SELECT id FROM hub_items WHERE church=:c) AND item=:i AND member=:m",c=c,i=field("item"),m=u["id"])
        elif action=="delete":
            if not staff(u): abort(403)
            i=field("item")
            with db.begin() as conn:
                conn.execute(text("DELETE FROM hub_joins WHERE item IN (SELECT id FROM hub_items WHERE church=:c AND id=:i)"),dict(c=c,i=i))
                conn.execute(text("DELETE FROM hub_items WHERE church=:c AND id=:i"),dict(c=c,i=i))
        elif action=="help":
            body=field("body",4000)
            if not body: abort(400)
            q("INSERT INTO hub_help(id,church,member,body,created) VALUES(:id,:c,:m,:b,:d)",id=uid(),c=c,m=u["id"],b=body,d=today())
        elif action=="reply":
            if not staff(u): abort(403)
            reply=field("reply",4000)
            if not reply: abort(400)
            q("UPDATE hub_help SET reply=:r WHERE id=:id AND church=:c",r=reply,id=field("id"),c=c)
        elif action=="site":
            admin(u)
            q("INSERT INTO church_site(church,headline,about,contact,published) VALUES(:c,:h,:a,:t,:p) ON CONFLICT(church) DO UPDATE SET headline=excluded.headline,about=excluded.about,contact=excluded.contact,published=excluded.published",c=c,h=field("headline"),a=field("about",4000),t=field("contact"),p=int(field("published")=="yes"))
        else: abort(400)
        session["notice"]="Saved successfully."
        return redirect("/hub")
    @app.get("/hub/member/<mid>")
    def hub_member(mid):
        u=active()
        if mid!=u["id"]: admin(u)
        m=get_member(u,mid)
        return render_template_string(DETAIL,u=u,m=m,csrf=session["csrf"],history=q("SELECT * FROM checkins WHERE church=:c AND member=:m ORDER BY day DESC",c=u["church"],m=mid))
    @app.get("/hub/qr/<mid>")
    def hub_qr(mid):
        u=active()
        if mid!=u["id"]: admin(u)
        m=get_member(u,mid)
        if m["status"]!="approved": abort(403)
        image=qrcode.make("MANApp:"+mid)
        out=io.BytesIO(); image.save(out,format="PNG"); out.seek(0)
        return send_file(out,mimetype="image/png")
    @app.get("/hub/id/<mid>")
    def hub_id(mid):
        u=active()
        if mid!=u["id"]: admin(u)
        m=get_member(u,mid)
        if m["status"]!="approved": abort(403)
        return render_template_string(ID_CARD,u=u,m=m)
    @app.get("/hub/export/<kind>")
    def hub_export(kind):
        u=active(); c=u["church"]
        if kind=="members":
            admin(u)
            rows=q("SELECT u.name,u.email,u.role,u.status,p.phone,p.address,d.family,d.baptism,d.membership FROM users u LEFT JOIN profiles p ON p.user_id=u.id LEFT JOIN member_details d ON d.user_id=u.id WHERE u.church=:c ORDER BY u.name",c=c)
            cols=["name","email","role","status","phone","address","family","baptism","membership"]
        elif kind=="attendance":
            admin(u)
            rows=q("SELECT u.name,a.service,a.day FROM checkins a JOIN users u ON u.id=a.member WHERE a.church=:c ORDER BY a.day DESC",c=c)
            cols=["name","service","day"]
        elif kind=="giving":
            rows=q("SELECT u.name,r.title,r.currency,r.amount,r.created,r.reference FROM records r JOIN users u ON u.id=r.owner WHERE r.church=:c AND r.kind='payment' AND r.status='approved' AND (r.owner=:m OR :staff=1) ORDER BY r.created DESC",c=c,m=u["id"],staff=int(u["role"] in ("admin","finance")))
            for r in rows: r["amount"]=str(r["amount"]//100)+"."+str(r["amount"]%100).zfill(2)
            cols=["name","title","currency","amount","created","reference"]
        else: abort(404)
        return table_csv(kind,cols,[[r[k] for k in cols] for r in rows])
    @app.get("/church/<church_id>")
    def public_church(church_id):
        s=one("SELECT s.*,c.name FROM church_site s JOIN churches c ON c.id=s.church WHERE s.church=:id AND s.published=1",id=church_id)
        if not s: abort(404)
        items=q("SELECT kind,title,body,link,day FROM hub_items WHERE church=:c AND kind IN ('sermon','bulletin','broadcast','event','campaign','scripture','announcement') ORDER BY created DESC",c=church_id)
        return render_template_string(PUBLIC,s=s,items=items)

STYLE="""<!doctype html><html lang="en"><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><meta name=theme-color content="#10243e"><title>MANApp | Church hub</title><style>*{box-sizing:border-box}body{margin:0;background:#f2f5fa;color:#142b44;font:15px system-ui,sans-serif}header{background:#10243e;color:white;padding:18px max(18px,5vw);display:flex;justify-content:space-between;align-items:center}header a{color:white}main{max-width:1150px;padding:22px 16px;margin:auto}h1{font-size:clamp(27px,5vw,40px);margin:8px 0}h2{font-size:20px}h3{margin:8px 0}p{line-height:1.55;white-space:pre-wrap;overflow-wrap:anywhere}a{color:#24586e}nav{display:flex;gap:9px;flex-wrap:wrap;margin:20px 0}nav a,.btn,button{display:inline-block;background:#1b4967;color:white;padding:11px 15px;border:0;border-radius:9px;text-decoration:none;font:inherit;font-weight:650;cursor:pointer}section,.card{background:white;border:1px solid #dce5ef;border-radius:16px;padding:19px;margin:14px 0;scroll-margin-top:20px}.hero{background:linear-gradient(135deg,#10243e,#235b68);color:white;padding:26px;border-radius:20px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:14px}.grid .card{margin:0}input,textarea,select{font:inherit;display:block;width:100%;border:1px solid #bacbd8;border-radius:9px;padding:11px;margin:5px 0 13px}label{font-weight:650}textarea{min-height:80px}small{color:#617487}.tag{display:inline-block;background:#edf3f6;color:#23566e;padding:4px 8px;border-radius:9px;text-transform:uppercase;font-size:11px;font-weight:750}article{border-top:1px solid #e1e7ee;padding:13px 0}.inline{display:inline}.inline button{padding:8px 12px}footer{text-align:center;color:#617487;padding:30px}video{max-width:100%;border-radius:12px}details{margin:10px 0}summary{cursor:pointer;font-weight:650}@media print{header,footer,nav,.no-print{display:none}body{background:white}}</style><link rel="stylesheet" href="/ui/manapp.css"><script defer src="/ui/manapp.js"></script></head><body>"""
HEADER="""{{manapp_shell(u,csrf)}}"""
FOOT="""<footer>MANApp · Developed by Chinenguo Creative Hub</footer>"""
FORM="""{% macro start(action) %}<form method="post" action="/hub/action"><input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="action" value="{{action}}">{% endmacro %}"""
HUB=STYLE+HEADER+FORM+"""<main><div class="hero"><small style="color:#ff6670">CHURCH COMMUNITY</small><h1>{{u.church_name}}</h1><p>Welcome, {{u.name}}. Your church, wherever you are.</p></div>{% if notice %}<section role="status">{{notice}}</section>{% endif %}
<nav><a href="/services">Giving, alerts &amp; live rooms</a><a href="#profile">My ID</a><a href="#media">Media & events</a><a href="#care">Knock for help</a><a href="#giving">Giving</a><a href="#attendance">Attendance</a>{% if u.role=='admin' %}<a href="#directory">Directory</a><a href="#website">Website</a>{% endif %}</nav>
<section id="profile"><h2>My church profile</h2><p>Family: {{me.family or 'Not provided'}} · Membership: {{me.membership or 'active'}}</p><a class="btn" href="/hub/id/{{u.id}}">View / print QR ID card</a> <a class="btn" href="/hub/member/{{u.id}}">Family & baptism details</a></section>
{% if staff %}<section id="publish"><h2>Publish to your community</h2><p>Post content to members. Sermons, bulletins, events, broadcasts, campaigns and scripture are also visible on the public website when published. Never publish confidential information.</p>{{start('publish')}}<label>Type<select name="kind">{% for k in ['sermon','bulletin','broadcast','group','campaign','scripture','reminder','event','announcement'] %}<option>{{k}}</option>{% endfor %}</select></label><label>Title<input name="title" required maxlength="200"></label><label>Description<textarea name="body"></textarea></label><label>External HTTPS video / giving / resource link (optional)<input type="url" name="link" placeholder="https://"></label><label>Event or service date (optional)<input type="date" name="day"></label><button>Publish</button></form><h3>Today's birthdays & anniversaries</h3>{% for n in notices %}<p>{{n.name}} — {% if n.birthday and n.birthday[5:]==today[5:] %}Birthday {% endif %}{% if n.anniversary and n.anniversary[5:]==today[5:] %}Anniversary{% endif %}</p>{% else %}<p>No registered celebrations today.</p>{% endfor %}</section>{% endif %}
<section id="media"><h2>Media, groups & upcoming events</h2><div class="grid">{% for i in items %}<div class="card"><span class="tag">{{i.kind}}</span><h3>{{i.title}}</h3><small>{{i.day or i.created}}</small><p>{{i.body}}</p>{% if i.link %}<a href="{{i.link}}" target="_blank" rel="noopener noreferrer">Open external resource</a>{% endif %}{% if i.kind in ['group','event'] %}<p>{{i.joined}} registered</p>{{start('leave' if i.mine else 'join')}}<input type="hidden" name="item" value="{{i.id}}"><button>{{'Leave' if i.mine else 'Join / register'}}</button></form>{% endif %}{% if staff %}{{start('delete')}}<input type="hidden" name="item" value="{{i.id}}"><button>Remove post</button></form>{% endif %}</div>{% else %}<p>No posts yet.</p>{% endfor %}</div><p><small>Broadcasts use external streaming links. Push notifications, SMS and automatic scheduling are not connected.</small></p></section>
<section id="care"><h2>Knock for Help</h2><p>Send a private request to church administration and pastors. This is not an emergency service.</p>{{start('help')}}<label>Message<textarea name="body" required></textarea></label><button>Send privately</button></form>{% for h in help_rows %}<article><b>{{h.name}}</b> <small>{{h.created}}</small><p>{{h.body}}</p>{% if h.reply %}<p><b>Leadership reply:</b> {{h.reply}}</p>{% endif %}{% if staff %}{{start('reply')}}<input type="hidden" name="id" value="{{h.id}}"><label>Private reply<textarea name="reply" required></textarea></label><button>Reply</button></form>{% endif %}</article>{% endfor %}</section>
<section id="giving"><h2>Giving statements</h2><p>Export approved tithes, offerings and donations. USD and ZWG are recorded separately. Payment records are manually reconciled; no funds are processed by MANApp.</p><a class="btn" href="/hub/export/giving">Download giving history CSV</a> <a href="/#actions">Submit giving reference</a></section>
<section id="attendance"><h2>QR attendance</h2>{% if u.role=='admin' %}<p>Scan a member ID using a supported Android browser camera, or enter the printed code. Duplicate check-ins for the same member, service and day are ignored.</p>{{start('checkin')}}<label>Service<input name="service" required placeholder="Sunday service"></label><label>Date<input type="date" name="day" value="{{today}}" required></label><label>Member QR / printed ID<input id="member-code" name="member" required></label><button type="button" id="scan">Start camera scanner</button> <button type="button" id="stop">Stop camera</button><p id="scan-status" role="status"></p><video id="camera" playsinline muted hidden></video><button>Record attendance</button></form><a class="btn" href="/hub/export/attendance">Export attendance</a>{% endif %}<h3>Attendance history</h3>{% for a in history %}<article><b>{{a.name}}</b> · {{a.service}} · {{a.day}}</article>{% else %}<p>No check-ins yet.</p>{% endfor %}</section>
{% if u.role=='admin' %}<section id="directory"><h2>Member directory</h2><form method="get" action="/hub"><input name="q" value="{{search}}" placeholder="Search name, family or email"><button>Search</button></form><a class="btn" href="/hub/export/members">Export directory</a> <a href="/#members">Manage approvals & roles</a>{% for m in members %}<article><b>{{m.name}}</b> <span class="tag">{{m.status}}</span><p>{{m.email}} · {{m.phone or 'No phone'}} · {{m.family or 'No family'}}</p><a href="/hub/member/{{m.id}}">Profile & history</a>{% if m.status=='approved' %} · <a href="/hub/id/{{m.id}}">QR card</a>{% endif %}</article>{% else %}<p>No matching members.</p>{% endfor %}</section>
<section id="website"><h2>Church website builder</h2>{{start('site')}}<label>Headline<input name="headline" value="{{site.headline or ''}}"></label><label>About the church<textarea name="about">{{site.about or ''}}</textarea></label><label>Public contact<input name="contact" value="{{site.contact or ''}}"></label><label>Visibility<select name="published"><option value="no">Private</option><option value="yes" {% if site.published %}selected{% endif %}>Public</option></select></label><button>Save website</button></form>{% if site.published %}<a class="btn" href="/church/{{u.church}}">Visit public website</a>{% endif %}</section>{% endif %}</main>"""+FOOT+"""<script>
const scan=document.getElementById('scan');if(scan){let stream=null,token=0;const v=document.getElementById('camera'),s=document.getElementById('scan-status');function stop(){token++;if(stream)stream.getTracks().forEach(t=>t.stop());stream=null;v.srcObject=null;v.hidden=true}document.getElementById('stop').onclick=stop;window.addEventListener('pagehide',stop);scan.onclick=async()=>{stop();const current=token;try{if(!window.BarcodeDetector||!navigator.mediaDevices)throw Error('Camera QR scanning is unavailable in this browser. Enter the printed ID instead.');const detector=new BarcodeDetector({formats:['qr_code']});const next=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}},audio:false});if(current!==token){next.getTracks().forEach(t=>t.stop());return}stream=next;v.srcObject=stream;v.hidden=false;await v.play();s.textContent='Point the camera at a MANApp QR card.';async function frame(){if(current!==token)return;try{if(v.readyState>=2){const hits=await detector.detect(v);if(current!==token)return;const hit=hits.find(x=>x.rawValue.startsWith('MANApp:'));if(hit){document.getElementById('member-code').value=hit.rawValue;s.textContent='QR captured. Confirm service and record attendance.';stop();return}}requestAnimationFrame(frame)}catch(e){s.textContent='Scan failed. Enter the printed ID.';stop()}}frame()}catch(e){s.textContent=e.message;stop()}}}
</script>"""
DETAIL=STYLE+HEADER+FORM+"""<main><section><h1>{{m.name}}</h1><p>{{m.email}} · {{m.status}}</p>{{start('details')}}<input type="hidden" name="member" value="{{m.id}}"><label>Family / household<input name="family" value="{{m.family or ''}}"></label><label>Baptism date<input type="date" name="baptism" value="{{m.baptism or ''}}"></label><label>Birthday<input type="date" name="birthday" value="{{m.birthday or ''}}"></label><label>Anniversary<input type="date" name="anniversary" value="{{m.anniversary or ''}}"></label>{% if u.role=='admin' %}<label>Membership<select name="membership">{% for v in ['active','inactive','visitor'] %}<option {% if m.membership==v %}selected{% endif %}>{{v}}</option>{% endfor %}</select></label>{% endif %}<button>Save details</button></form><a href="/hub">Return to hub</a></section><section><h2>Attendance history</h2>{% for a in history %}<article>{{a.day}} · {{a.service}}</article>{% else %}<p>No attendance history.</p>{% endfor %}</section></main>"""+FOOT
ID_CARD=STYLE+"""<main><section style="max-width:360px;margin:auto;text-align:center;border-top:10px solid #c91624"><small>MANApp · MEMBER IDENTIFICATION</small><h2>{{u.church_name}}</h2>{% if m.photo %}<img src="/profile/photo/{{m.id}}" alt="Member photo" width="95" height="95" style="object-fit:cover;border-radius:50%">{% endif %}<h1 style="font-size:24px">{{m.name}}</h1><p>{{m.role}}</p><img src="/hub/qr/{{m.id}}" alt="Attendance QR" width="185" height="185"><p style="font:11px monospace">{{m.id}}</p><small>Chinenguo Creative Hub</small></section><p class="no-print"><button onclick="window.print()">Print / Save PDF</button> <a href="/hub">Back</a></p></main>"""
PUBLIC=STYLE+"""<header><b>{{s.name}}</b><a href="/">Member login</a></header><main><div class="hero"><h1>{{s.headline or s.name}}</h1><p>{{s.about}}</p><p>{{s.contact}}</p></div><h2>Church news, sermons & events</h2><div class="grid">{% for i in items %}<div class="card"><span class="tag">{{i.kind}}</span><h3>{{i.title}}</h3><small>{{i.day}}</small><p>{{i.body}}</p>{% if i.link %}<a href="{{i.link}}" rel="noopener noreferrer" target="_blank">Open resource</a>{% endif %}</div>{% else %}<p>No published content yet.</p>{% endfor %}</div></main>"""+FOOT
