"""Optional integrations, notification inbox and moderated video room directory."""
import os, json, hashlib, hmac, datetime, decimal, re, secrets
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse, parse_qsl, parse_qs
import requests
from sqlalchemy import text
from flask import request, session, redirect, abort, render_template_string, jsonify
from church_hub import STYLE, HEADER, FOOT

VERSES=[
    ("Psalm 23:1","Yahweh is my shepherd: I shall lack nothing."),
    ("Psalm 46:1","God is our refuge and strength, a very present help in trouble."),
    ("Philippians 4:4","Rejoice in the Lord always! Again I will say, Rejoice!"),
    ("1 John 4:19","We love him, because he first loved us."),
    ("Psalm 119:105","Your word is a lamp to my feet, and a light for my path."),
    ("Romans 12:12","Rejoicing in hope; enduring in troubles; continuing steadfastly in prayer;"),
    ("1 Thessalonians 5:16","Always rejoice.")
]
def env_map(name):
    try:
        v=json.loads(os.environ.get(name,"{}"))
        return v if isinstance(v,dict) else {}
    except (ValueError,TypeError): return {}
def gateway_config(church):
    v=env_map("MANAPP_PAYNOW_CHURCHES").get(church)
    # Prevent real charges on ephemeral storage and prevent routing one church's funds to another's merchant.
    if not os.environ.get("DATABASE_URL","").startswith(("postgres://","postgresql://","postgresql+psycopg://")) or not os.environ.get("SECRET_KEY"): return None
    if not isinstance(v,dict) or not v.get("id") or not v.get("key") or v.get("currency")!="USD": return None
    return v
def pay_hash(pairs,key):
    return hashlib.sha512(("".join(str(v) for k,v in pairs if k.lower()!="hash")+key).encode("utf-8")).hexdigest().upper()
def checked_pairs(pairs,key):
    lower=[(k.lower(),v) for k,v in pairs]
    if len({k for k,v in lower})!=len(lower): raise ValueError("Duplicate response field")
    data=dict(lower)
    if not hmac.compare_digest(data.get("hash","").upper(),pay_hash(lower,key)): raise ValueError("Invalid payment signature")
    return data
def provider_url(value):
    u=urlparse(value)
    if u.scheme!="https" or u.hostname not in ("www.paynow.co.zw","paynow.co.zw") or u.username or u.password or u.port not in (None,443): raise ValueError("Invalid Paynow URL")
    return value
def pay_post(url,pairs,key):
    result=requests.post(provider_url(url),data=pairs,timeout=12,allow_redirects=False)
    if result.status_code!=200: raise ValueError("Payment provider unavailable")
    return checked_pairs(parse_qsl(result.text,keep_blank_values=True),key)
def verified_status(data,row):
    if data.get("reference")!=row["reference"] or not data.get("paynowreference"): raise ValueError("Reference mismatch")
    try: amount=decimal.Decimal(data["amount"])
    except (KeyError,decimal.InvalidOperation): raise ValueError("Invalid amount")
    if not amount.is_finite() or amount!=decimal.Decimal(row["amount"])/100: raise ValueError("Amount mismatch")
    state=data.get("status","").lower()
    if state not in ("paid","awaiting delivery","delivered","created","sent","cancelled","disputed","refunded"): raise ValueError("Unrecognized status")
    return state
def push_endpoint(value):
    p=urlparse(value)
    return p.scheme=="https" and p.hostname in ("fcm.googleapis.com","updates.push.services.mozilla.com","web.push.apple.com","wns2-bl2p.notify.windows.com") and not p.username and not p.password and p.port in (None,443)
def video_id(value):
    try:
        u=urlparse(value)
        if u.scheme!="https" or u.username or u.password or u.port not in (None,443): return ""
        if u.hostname=="youtu.be": v=u.path.strip("/")
        elif u.hostname in ("www.youtube.com","youtube.com","m.youtube.com"):
            v=parse_qs(u.query).get("v",[""])[0] if u.path=="/watch" else u.path.split("/")[-1] if u.path.startswith(("/live/","/embed/")) else ""
        else: return ""
        return v if re.fullmatch(r"[A-Za-z0-9_-]{11}",v) else ""
    except ValueError: return ""
def register_services(app,db,q,one,active,field,today,uid,money):
    with db.begin() as c:
        for sql in [
            "CREATE TABLE IF NOT EXISTS gateway_gifts (reference TEXT PRIMARY KEY, church TEXT NOT NULL REFERENCES churches(id), member TEXT NOT NULL REFERENCES users(id), category TEXT NOT NULL, amount BIGINT NOT NULL, status TEXT NOT NULL, poll TEXT NOT NULL DEFAULT '', checkout TEXT NOT NULL DEFAULT '', provider_reference TEXT NOT NULL DEFAULT '', created TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS alert_seen (member TEXT NOT NULL REFERENCES users(id), alert TEXT NOT NULL, PRIMARY KEY(member,alert))",
            "CREATE TABLE IF NOT EXISTS alert_preferences (member TEXT PRIMARY KEY REFERENCES users(id), sms INTEGER NOT NULL DEFAULT 0, phone TEXT NOT NULL DEFAULT '', push TEXT NOT NULL DEFAULT '')",
            "CREATE TABLE IF NOT EXISTS push_event_deliveries (member TEXT NOT NULL REFERENCES users(id), alert TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(member,alert))",
            "CREATE TABLE IF NOT EXISTS alert_deliveries (member TEXT NOT NULL REFERENCES users(id), day TEXT NOT NULL, channel TEXT NOT NULL, status TEXT NOT NULL, PRIMARY KEY(member,day,channel))",
            "CREATE TABLE IF NOT EXISTS video_rooms (id TEXT PRIMARY KEY, church TEXT NOT NULL REFERENCES churches(id), title TEXT NOT NULL, url TEXT NOT NULL, day TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0)"
        ]: c.execute(text(sql))
    def notify_items(u):
        day=today(); date=datetime.date.fromisoformat(day); verse=VERSES[date.toordinal()%len(VERSES)]
        recent=(date-datetime.timedelta(days=14)).isoformat()
        items=[]
        def add(id,title,body,when,kind,link):
            items.append(dict(id=id,title=title,body=body,day=when,kind=kind,link=link))
        c=u["church"]; mid=u["id"]; role=u["role"]; dept=u["dept"]
        for r in q("SELECT id,title,kind,day,created FROM hub_items WHERE church=:c AND (created>=:start OR (kind IN ('event','broadcast','reminder') AND day>=:d AND day<=:end)) ORDER BY created DESC,id DESC",c=c,d=day,end=(date+datetime.timedelta(days=3)).isoformat(),start=recent):
            add("hub:"+r["id"],r["kind"].title()+": "+r["title"],"New church update"+(" · "+r["day"] if r["day"] else ""),r["created"],"announcement","/hub#media")
        for r in q("SELECT id,title,kind,created,owner,dept,status,response FROM records WHERE church=:c AND created>=:start ORDER BY created DESC,id DESC",c=c,start=recent):
            k=r["kind"]; own=r["owner"]==mid
            if k in ("announcement","emergency","devotional","event","highlight") and r["status"]=="posted" and not own:
                add("record:"+r["id"],r["title"],"New "+k+" from church leadership",r["created"],"announcement","/#updates")
            if k=="chat" and dept and r["dept"]==dept and not own:
                add("chat:"+r["id"],"New department message","A message is available in your department.",r["created"],"message","/#updates")
            can_review=(role=="admin" and k in ("department","payment")) or (role=="finance" and k in ("payment","statement","ledger")) or (role=="pastor" and k in ("prayer","appointment"))
            if can_review and r["status"]=="pending" and not own:
                add("review:"+r["id"],"Pending "+k.replace("_"," ")+" request","A request needs your attention.",r["created"],"approval","/#updates")
            if own and k in ("department","payment","prayer","appointment","statement","ledger") and (r["status"] in ("approved","rejected") or r["response"]):
                revision=hashlib.sha256((r["status"]+"|"+(r["response"] or "")).encode()).hexdigest()[:16]
                add("decision:"+r["id"]+":"+revision,"Request updated","Your "+k+" request has a new status or response.",r["created"],"message","/#updates")
        if role=="admin":
            for r in q("SELECT id FROM users WHERE church=:c AND status='pending' ORDER BY id",c=c):
                add("member:"+r["id"],"New membership approval","A member is waiting for administrator approval.",day,"approval","/#members")
        if role in ("admin","pastor"):
            for r in q("SELECT id,created FROM hub_help WHERE church=:c AND member!=:m AND reply='' AND created>=:start ORDER BY created DESC,id DESC",c=c,m=mid,start=recent):
                add("help:"+r["id"],"New private help request","Open the secure care inbox to read it.",r["created"],"message","/hub#care")
        for r in q("SELECT id,created,reply FROM hub_help WHERE church=:c AND member=:m AND reply!='' AND created>=:start",c=c,m=mid,start=recent):
            revision=hashlib.sha256(r["reply"].encode()).hexdigest()[:16]
            add("reply:"+r["id"]+":"+revision,"New pastoral reply","Leadership responded to your private request.",r["created"],"message","/hub#care")
        d=one("SELECT birthday,anniversary FROM member_details WHERE user_id=:m",m=mid) or {}
        for k,label in [("birthday","Happy birthday!"),("anniversary","Happy anniversary!")]:
            if d.get(k) and d[k][5:]==day[5:]: add(k+":"+day,label,"Your MANApp church community wishes you a blessed day.",day,"announcement","/services#alerts")
        add("scripture:"+day,"Daily scripture · "+verse[0],verse[1],day,"scripture","/services#alerts")
        return items

    @app.get("/api/notifications")
    def notifications_feed():
        u=active()
        seen={r["alert"] for r in q("SELECT alert FROM alert_seen WHERE member=:m",m=u["id"])}
        unread=[i for i in notify_items(u) if i["id"] not in seen]
        # Return generic event metadata only, not private message content or account names.
        return jsonify({"unread":len(unread),"items":[{"id":i["id"],"kind":i["kind"]} for i in unread],"account":u["id"]})

    def apply_status(row,data):
        status=verified_status(data,row)
        # Never credit pending, disputed or refunded funds. A later authenticated reversal removes approval.
        paid=status=="paid"
        with db.begin() as c:
            locked=c.execute(text("UPDATE gateway_gifts SET status=:s,provider_reference=:p WHERE reference=:r AND church=:ch AND (provider_reference='' OR provider_reference=:p)"),dict(s=status,p=data["paynowreference"],r=row["reference"],ch=row["church"]))
            if not locked.rowcount: raise ValueError("Provider reference mismatch")
            if paid:
                c.execute(text("INSERT INTO records(id,church,owner,kind,title,body,status,amount,currency,created,reference) VALUES(:id,:c,:m,'payment',:t,'Verified Paynow checkout','approved',:a,'USD',:d,:r) ON CONFLICT(id) DO UPDATE SET status='approved'"),dict(id=row["reference"],c=row["church"],m=row["member"],t=row["category"],a=row["amount"],d=row["created"],r=row["reference"]))
            elif status in ("refunded","disputed","cancelled"):
                c.execute(text("UPDATE records SET status=:s WHERE id=:r AND church=:c AND kind='payment'"),dict(s=status,r=row["reference"],c=row["church"]))
        return status
    def poll(row,config):
        if not row["poll"]: raise ValueError("Checkout has no polling URL")
        data=pay_post(row["poll"],[],str(config["key"]))
        return apply_status(row,data)
    def note(message):
        session["notice"]=message
        return redirect("/services")
    @app.get("/services")
    def services_page():
        u=active(); c=u["church"]; staff=u["role"] in ("admin","pastor"); finance=u["role"] in ("admin","finance")
        seen={r["alert"] for r in q("SELECT alert FROM alert_seen WHERE member=:m",m=u["id"])}
        prefs=one("SELECT * FROM alert_preferences WHERE member=:m",m=u["id"]) or {}
        alerts=notify_items(u)
        gifts=q("SELECT g.*,u.name FROM gateway_gifts g JOIN users u ON u.id=g.member WHERE g.church=:c AND (g.member=:m OR :f=1) ORDER BY g.created DESC,g.reference DESC LIMIT 100",c=c,m=u["id"],f=int(finance))
        rooms=q("SELECT * FROM video_rooms WHERE church=:c AND closed=0 ORDER BY day DESC",c=c)
        broadcasts=q("SELECT id,title,link,body FROM hub_items WHERE church=:c AND kind IN ('broadcast','sermon') ORDER BY created DESC",c=c)
        for i in broadcasts: i["youtube"]=video_id(i["link"])
        return render_template_string(SERVICES,u=u,staff=staff,finance=finance,alerts=alerts,seen=seen,prefs=prefs,gifts=gifts,rooms=rooms,broadcasts=broadcasts,csrf=session["csrf"],today=today(),notice=session.pop("notice",""),gateway=bool(gateway_config(c)),vapid=os.environ.get("VAPID_PUBLIC_KEY","") if os.environ.get("VAPID_PRIVATE_KEY") else "",sms_ready=bool(os.environ.get("TWILIO_ACCOUNT_SID") and os.environ.get("TWILIO_AUTH_TOKEN") and os.environ.get("TWILIO_FROM") and c in os.environ.get("MANAPP_SMS_CHURCHES","").split(",")))
    @app.post("/services/action")
    def service_action():
        u=active(); action=field("action"); c=u["church"]
        if action=="read":
            with db.begin() as conn:
                for i in notify_items(u):
                    conn.execute(text("INSERT INTO alert_seen(member,alert) VALUES(:m,:a) ON CONFLICT(member,alert) DO NOTHING"),dict(m=u["id"],a=i["id"]))
        elif action=="sms":
            phone=field("phone",25)
            opt=field("consent")=="yes"
            if opt and not re.fullmatch(r"\+[1-9][0-9]{7,14}",phone): return note("Use an international phone number such as +263…")
            q("INSERT INTO alert_preferences(member,sms,phone) VALUES(:m,:s,:p) ON CONFLICT(member) DO UPDATE SET sms=excluded.sms,phone=excluded.phone",m=u["id"],s=int(opt),p=phone if opt else "")
        elif action=="push":
            if not os.environ.get("VAPID_PUBLIC_KEY") or not os.environ.get("VAPID_PRIVATE_KEY"): abort(503)
            try:
                sub=json.loads(field("subscription",5000))
                if not push_endpoint(sub["endpoint"]) or not isinstance(sub["keys"]["p256dh"],str) or not isinstance(sub["keys"]["auth"],str): raise ValueError()
                clean=json.dumps(dict(endpoint=sub["endpoint"],keys=dict(p256dh=sub["keys"]["p256dh"],auth=sub["keys"]["auth"])))
            except (ValueError,KeyError,TypeError): abort(400)
            with db.begin() as conn:
                conn.execute(text("INSERT INTO alert_preferences(member,push) VALUES(:m,:p) ON CONFLICT(member) DO UPDATE SET push=excluded.push"),dict(m=u["id"],p=clean))
                for item in notify_items(u):
                    conn.execute(text("INSERT INTO push_event_deliveries(member,alert,status) VALUES(:m,:a,\x27baseline\x27) ON CONFLICT(member,alert) DO NOTHING"),dict(m=u["id"],a=item["id"]))
        elif action=="push_off":
            q("UPDATE alert_preferences SET push='' WHERE member=:m",m=u["id"])
        elif action=="room":
            if u["role"] not in ("admin","pastor"): abort(403)
            title=field("title")
            try: day=datetime.date.fromisoformat(field("day")).isoformat()
            except ValueError: abort(400)
            if not title: abort(400)
            room="MANApp-"+secrets.token_hex(20)
            q("INSERT INTO video_rooms(id,church,title,url,day) VALUES(:id,:c,:t,:url,:d)",id=uid(),c=c,t=title,url="https://meet.jit.si/"+room,d=day)
        elif action=="close_room":
            if u["role"] not in ("admin","pastor"): abort(403)
            q("UPDATE video_rooms SET closed=1 WHERE id=:id AND church=:c",id=field("id"),c=c)
        else: abort(400)
        return note("Saved.")
    @app.post("/gateway/paynow/start")
    def paynow_start():
        u=active(); config=gateway_config(u["church"])
        if not config: return note("Online payment is not activated for this church. No money has been moved.")
        category=field("category")
        if category not in ("Tithe","Offering","Donation","Other"): abort(400)
        amount=money(); ref="MANAPP-"+uid()
        base=os.environ.get("MANAPP_PUBLIC_URL","https://manapp-church-zimbabwe.onrender.com").rstrip("/")
        if not base.startswith("https://"): abort(503)
        q("INSERT INTO gateway_gifts(reference,church,member,category,amount,status,created) VALUES(:r,:c,:m,:t,:a,'initiating',:d)",r=ref,c=u["church"],m=u["id"],t=category,a=amount,d=today())
        pairs=[("id",str(config["id"])),("reference",ref),("amount",format(decimal.Decimal(amount)/100,".2f")),("additionalinfo",category),("returnurl",base+"/services"),("resulturl",base+"/gateway/paynow/result/"+ref),("status","Message")]
        pairs.append(("hash",pay_hash(pairs,str(config["key"]))))
        try:
            data=pay_post("https://www.paynow.co.zw/interface/initiatetransaction",pairs,str(config["key"]))
            if data.get("status","").lower()!="ok": raise ValueError()
            checkout=provider_url(data["browserurl"]); poll_url=provider_url(data["pollurl"])
            q("UPDATE gateway_gifts SET status='created',poll=:p,checkout=:u WHERE reference=:r AND church=:c",p=poll_url,u=checkout,r=ref,c=u["church"])
        except (ValueError,KeyError,requests.RequestException):
            q("UPDATE gateway_gifts SET status='initiation uncertain' WHERE reference=:r",r=ref)
            return note("Checkout could not be confirmed. Do not retry a payment already made; contact church finance.")
        return redirect(checkout,303)
    @app.post("/gateway/paynow/check")
    def paynow_check():
        u=active()
        row=one("SELECT * FROM gateway_gifts WHERE reference=:r AND church=:c AND (member=:m OR :f=1)",r=field("reference"),c=u["church"],m=u["id"],f=int(u["role"] in ("admin","finance")))
        if not row: abort(404)
        config=gateway_config(u["church"])
        if not config: return note("Gateway disabled.")
        try: state=poll(row,config)
        except (ValueError,KeyError,requests.RequestException): return note("Could not verify payment. No approval was recorded.")
        return note("Paynow verified status: "+state)
    @app.post("/gateway/paynow/result/<ref>")
    def paynow_result(ref):
        row=one("SELECT * FROM gateway_gifts WHERE reference=:r",r=ref)
        if not row: abort(404)
        config=gateway_config(row["church"])
        if not config: abort(503)
        try:
            data=checked_pairs(list(request.form.items(multi=True)),str(config["key"]))
            verified_status(data,row)
            # Only use stored polling URL, not a URL supplied by a webhook.
            poll(row,config)
        except (ValueError,KeyError): abort(400)
        except requests.RequestException: abort(503)
        return "OK"

    def dispatch_event_push(church):
        """Deliver newly committed alert events to opted-in browser subscribers.
        One generic, privacy-preserving OS notification per member per batch.
        Failures are recorded; never fail the originating church action."""
        private=os.environ.get("VAPID_PRIVATE_KEY"); subject=os.environ.get("VAPID_SUBJECT")
        if not private or not subject: return
        recipients=q("SELECT u.*,p.push FROM users u JOIN alert_preferences p ON p.member=u.id JOIN churches c ON c.id=u.church WHERE u.church=:c AND u.status='approved' AND c.expires>=:d AND p.push!=''",c=church,d=today())
        jobs=[]
        for u in recipients:
            try:
                sub=json.loads(u["push"])
                if not push_endpoint(sub["endpoint"]): continue
                unseen={r["alert"] for r in q("SELECT alert FROM alert_seen WHERE member=:m",m=u["id"])}
                # claim before sending, including only new, unread actionable items
                claimed=[]
                with db.begin() as conn:
                    for i in notify_items(u):
                        if i["kind"]=="scripture" or i["id"] in unseen: continue
                        row=conn.execute(text("INSERT INTO push_event_deliveries(member,alert,status) VALUES(:m,:a,'attempted') ON CONFLICT(member,alert) DO NOTHING"),dict(m=u["id"],a=i["id"]))
                        if row.rowcount: claimed.append(i["id"])
                if claimed: jobs.append((u["id"],sub,claimed))
            except Exception: app.logger.warning("Could not prepare an opted-in browser notification")
        def send(job):
            mid,sub,ids=job
            status="submitted"
            try:
                from pywebpush import webpush
                webpush(subscription_info=sub,data="MANApp",vapid_private_key=private,vapid_claims={"sub":subject},ttl=3600,timeout=4)
            except Exception:
                status="failed_or_uncertain"
            try:
                with db.begin() as conn:
                    for aid in ids:
                        conn.execute(text("UPDATE push_event_deliveries SET status=:s WHERE member=:m AND alert=:a"),dict(s=status,m=mid,a=aid))
            except Exception: app.logger.warning("Unable to record web push delivery status")
        if jobs:
            with ThreadPoolExecutor(max_workers=12) as executor:
                list(executor.map(send,jobs))
    @app.after_request
    def on_church_change(response):
        if request.method=="POST" and response.status_code in (302,303) and request.endpoint in ("account","member","record","review","hub_action"):
            try:
                actor=one("SELECT church FROM users WHERE id=:m",m=session.get("uid",""))
                if actor: dispatch_event_push(actor["church"])
            except Exception: app.logger.warning("Church update saved; browser push delivery could not be completed")
        return response

    @app.cli.command("deliver-notifications")
    def deliver_notifications():
        """Run once daily from a configured cron service. Explicit opt-ins only; do not retry ambiguous delivery."""
        day=today()
        recipients=q("SELECT u.id,u.church,p.sms,p.phone,p.push FROM users u JOIN churches c ON c.id=u.church JOIN alert_preferences p ON p.member=u.id WHERE u.status='approved' AND c.expires>=:d",d=day)
        for u in recipients:
            for channel in ("sms","push"):
                if channel=="sms":
                    if not u["sms"] or not u["phone"] or u["church"] not in os.environ.get("MANAPP_SMS_CHURCHES","").split(",") or not all(os.environ.get(k) for k in ("TWILIO_ACCOUNT_SID","TWILIO_AUTH_TOKEN","TWILIO_FROM")): continue
                elif not u["push"] or not all(os.environ.get(k) for k in ("VAPID_PRIVATE_KEY","VAPID_SUBJECT")): continue
                with db.begin() as c:
                    claim=c.execute(text("INSERT INTO alert_deliveries(member,day,channel,status) VALUES(:m,:d,:c,'attempted') ON CONFLICT(member,day,channel) DO NOTHING"),dict(m=u["id"],d=day,c=channel))
                    if not claim.rowcount: continue
                status="submitted"
                try:
                    if channel=="sms":
                        sid=os.environ["TWILIO_ACCOUNT_SID"]
                        if not re.fullmatch(r"AC[0-9a-fA-F]{32}",sid): raise ValueError()
                        res=requests.post("https://api.twilio.com/2010-04-01/Accounts/"+sid+"/Messages.json",auth=(sid,os.environ["TWILIO_AUTH_TOKEN"]),data={"From":os.environ["TWILIO_FROM"],"To":u["phone"],"Body":"MANApp: Your daily scripture and church updates are ready. Open MANApp. Manage alerts in the app."},timeout=12,allow_redirects=False)
                        if res.status_code!=201: raise ValueError()
                    else:
                        from pywebpush import webpush
                        sub=json.loads(u["push"])
                        if not push_endpoint(sub["endpoint"]): raise ValueError()
                        webpush(subscription_info=sub,data="MANApp",vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],vapid_claims={"sub":os.environ["VAPID_SUBJECT"]},ttl=3600,timeout=12)
                except Exception: status="failed_or_uncertain"
                q("UPDATE alert_deliveries SET status=:s WHERE member=:m AND day=:d AND channel=:c",s=status,m=u["id"],d=day,c=channel)

FORM="""{% macro start(action) %}<form method="post" action="/services/action"><input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="action" value="{{action}}">{% endmacro %}"""
SERVICES=STYLE+HEADER+FORM+"""<main><div class="hero"><small style="color:#ff6670">CONNECTED CHURCH</small><h1>Giving, alerts & live rooms</h1><p>{{u.church_name}} · {{u.name}}</p></div>{% if notice %}<section role="status">{{notice}}</section>{% endif %}<nav><a href="/hub">Church hub</a><a href="#alerts">Alerts</a><a href="#give">Online giving</a><a href="#watch">Watch & meet</a></nav>
<section id="alerts"><h2>Notification centre</h2><p>New messages, approvals and church updates appear here automatically. Use the sound button in the top bar to enable or mute alerts.</p><p>Daily scripture (World English Bible), service reminders and church news are generated automatically in this inbox. Only you see your personal celebrations.</p>{{start('read')}}<button>Mark all as read</button></form>{% for i in alerts %}<article><span class="tag">{{'Read' if i.id in seen else 'New'}}</span><h3>{{i.title}}</h3><p>{{i.body}}</p><small>{{i.day}}</small> <a href="{{i.link}}">Open</a></article>{% endfor %}
<h3>Notification preferences</h3>{{start('sms')}}<label>Mobile number<input name="phone" value="{{prefs.phone or ''}}" placeholder="+263..."></label><label>SMS daily updates<select name="consent"><option value="no">Off</option><option value="yes" {% if prefs.sms %}selected{% endif %}>Opt in</option></select></label><button>Save SMS preference</button></form><small>{{'SMS provider configured; delivery requires the scheduled worker.' if sms_ready else 'SMS provider not activated. No messages will be sent.'}}</small>
{% if vapid %}<p><button type="button" id="push-on">Enable background browser notifications</button></p>{{start('push_off')}}<button>Disable background browser notifications</button></form><p id="push-status" role="status"></p>{% else %}<p>Background browser alerts are not configured. In-app alerts remain available.</p>{% endif %}</section>
<section id="give"><h2>Secure online giving</h2>{% if gateway %}<p>Paynow hosted checkout · USD. Confirm the church name and amount before paying. Payment methods depend on the church's merchant account.</p><form method="post" action="/gateway/paynow/start"><input type="hidden" name="csrf" value="{{csrf}}"><label>Giving type<select name="category"><option>Tithe</option><option>Offering</option><option>Donation</option><option>Other</option></select></label><label>USD amount<input type="number" name="amount" min="0.01" step="0.01" required></label><button>Continue to Paynow</button></form>{% else %}<p>Online checkout is disabled until this church has its own verified merchant account, production database and secure configuration. No real funds are collected.</p>{% endif %}<a class="btn" href="/hub/export/giving">Download approved giving statement</a> <a href="/#actions">Manual giving records</a>{% for g in gifts %}<article><b>{{g.category}} · USD {{'%.2f'|format(g.amount/100)}}</b><p>{{g.name}} · {{g.status}}</p><small>{{g.reference}}</small>{% if gateway and g.poll %}<form method="post" action="/gateway/paynow/check"><input type="hidden" name="csrf" value="{{csrf}}"><input type="hidden" name="reference" value="{{g.reference}}"><button>Verify payment status</button></form>{% endif %}{% if gateway and g.checkout and g.status=='created' and g.member==u.id %}<a href="{{g.checkout}}" rel="noopener noreferrer">Resume checkout</a>{% endif %}</article>{% endfor %}</section>
<section id="watch"><h2>Live services & sermons</h2>{% for b in broadcasts %}<article><h3>{{b.title}}</h3><p>{{b.body}}</p>{% if b.youtube %}<iframe title="{{b.title}}" width="100%" height="280" style="border:0;max-width:700px" src="https://www.youtube-nocookie.com/embed/{{b.youtube}}" allow="accelerometer; encrypted-media; picture-in-picture; fullscreen" allowfullscreen loading="lazy" referrerpolicy="strict-origin-when-cross-origin"></iframe>{% endif %}{% if b.link %}<p><a href="{{b.link}}" target="_blank" rel="noopener noreferrer">Open broadcast</a></p>{% endif %}</article>{% else %}<p>No streams published. Leadership can publish a YouTube live link or sermon from the church hub.</p>{% endfor %}
<h2>Video meeting rooms</h2><p>Rooms use Jitsi Meet, an external provider. The host may be asked to sign in. Use the provider's lobby and password controls; do not use public rooms for confidential pastoral discussions. Closing a listing does not terminate an external meeting.</p>{% if staff %}{{start('room')}}<label>Meeting title<input name="title" required></label><label>Date<input type="date" name="day" value="{{today}}" required></label><button>Create meeting room</button></form>{% endif %}{% for r in rooms %}<article><h3>{{r.title}}</h3><p>{{r.day}}</p><a class="btn" href="{{r.url}}" target="_blank" rel="noopener noreferrer">Join video room</a>{% if staff %}{{start('close_room')}}<input type="hidden" name="id" value="{{r.id}}"><button>Close listing</button></form>{% endif %}</article>{% else %}<p>No active meeting rooms.</p>{% endfor %}</section></main>"""+FOOT+"""{% if vapid %}<script>
const btn=document.getElementById('push-on');btn.onclick=async()=>{const status=document.getElementById('push-status');try{if(!('serviceWorker'in navigator)||!('PushManager'in window))throw Error('Push is not supported in this browser.');await navigator.serviceWorker.register('/sw.js');const reg=await navigator.serviceWorker.ready;const p=await Notification.requestPermission();if(p!=='granted')throw Error('Permission not granted.');const key={{vapid|tojson}};const raw=atob(key.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-key.length%4)%4));const sub=await reg.pushManager.getSubscription()||await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:Uint8Array.from(raw,c=>c.charCodeAt(0))});const body=new URLSearchParams({csrf:{{csrf|tojson}},action:'push',subscription:JSON.stringify(sub)});const response=await fetch('/services/action',{method:'POST',body});if(!response.ok)throw Error('Subscription could not be saved.');location.reload()}catch(e){status.textContent=e.message}};
</script>{% endif %}"""
