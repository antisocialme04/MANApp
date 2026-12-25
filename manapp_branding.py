"""Shared MANApp navigation and visual design."""
from flask import Response, render_template_string, request
from markupsafe import Markup

LOGO="https://raw.githubusercontent.com/antisocialme04/antisocialme04.github.io/main/assets/logo.png"
MENU=[
 ("WORKSPACE",[
  ("Overview","/","overview","home",None),
  ("Members","/","members","users",("admin",)),
  ("Member directory","/hub","directory","book",("admin",)),
  ("My profile","/","profile","user",None),
  ("Digital ID","/hub","profile","qr",None),
  ("Attendance","/hub","attendance","check",None)]),
 ("MINISTRY",[
  ("Events & groups","/hub","media","calendar",None),
  
  ("Knock for help","/hub","care","message",None),
  ("Sermons & live rooms","/services","watch","play",None),
  ("Notifications","/services","alerts","bell",None),
  ("Publish content","/hub","publish","edit",("admin","pastor")),
  ("Church website","/hub","website","globe",("admin",))]),
 ("STEWARDSHIP",[
  ("Online giving","/services","give","wallet",None),
  ("Giving history","/hub","giving","file",None),
  ("Ministry & pastoral care","/","actions","heart",None),
  ("Activity & approvals","/","updates","list",None)])]
ICONS={
 "home":"M3 10l9-7 9 7v10H4V10 M9 20v-6h6v6",
 "users":"M16 21v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2 M9.5 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M17 7a3 3 0 0 1 0 6 M18 15a4 4 0 0 1 3 4v2",
 "book":"M4 4h15v16H4z M8 4v16 M11 9h5 M11 13h5",
 "user":"M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8 M4 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2",
 "qr":"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h3v3h-3z M19 19h2v2h-2z M14 21h3 M21 14v3",
 "check":"M5 3h14v18H5z M9 12l2 2 4-5 M9 18h6",
 "calendar":"M3 6h18v15H3z M7 3v6 M17 3v6 M3 11h18",
 "heart":"M20.8 8.6a5 5 0 0 0-8.8-3.2 5 5 0 0 0-8.8 3.2C3 13 12 20 12 20s9-7 8.8-11.4z",
 "message":"M3 4h18v13H9l-6 4z M7 9h10 M7 13h7",
 "play":"M3 5h18v14H3z M10 9l5 3-5 3z",
 "bell":"M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9 M10 21h4",
 "edit":"M4 16l12-12 4 4-12 12H4z M13 7l4 4",
 "globe":"M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20 M2 12h20 M12 2c5 5 5 15 0 20-5-5-5-15 0-20",
 "wallet":"M3 5h17v15H3z M15 10h7v5h-7z M16 12.5h1",
 "file":"M5 3h10l4 4v14H5z M14 3v5h5 M9 13h6 M9 17h6",
 "grid":"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
 "list":"M8 5h13 M8 12h13 M8 19h13 M3 5h1 M3 12h1 M3 19h1"
}
def shell(u,csrf):
    return Markup(render_template_string(SHELL,u=u,csrf=csrf,logo=LOGO,menu=MENU,icons=ICONS))
def register_branding(app):
    app.jinja_env.globals["manapp_shell"]=shell
    @app.get("/ui/manapp.css")
    def manapp_css():
        return Response(CSS+"\n"+NOTIFICATION_CSS,mimetype="text/css")
    @app.get("/ui/manapp.js")
    def manapp_js():
        return Response(JS+"\n"+NOTIFICATION_JS,mimetype="application/javascript")
    @app.after_request
    def preserve_screen(response):
        # A POST returns to the selected screen, never to an arbitrary URL.
        if request.method=="POST" and response.status_code in (302,303):
            location=response.headers.get("Location","")
            screen=request.form.get("_screen","")
            allowed={path:{item[2] for _,items in MENU for item in items if item[1]==path} for path in ("/","/hub","/services")}
            if screen in allowed.get(location,set()):
                response.headers["Location"]=location+"#"+screen
        return response

SHELL="""<div class="ma-shell">
<header class="ma-topbar"><div class="ma-top-left"><button type="button" class="ma-menu-toggle" aria-label="Open navigation" aria-expanded="false" aria-controls="ma-sidebar"><svg viewBox="0 0 24 24"><path d="M4 6h16M4 12h16M4 18h16"/></svg></button><a class="ma-mobile-brand" href="/">MAN<span>App</span></a><div class="ma-breadcrumb"><small>Workspace /</small><strong id="ma-current">Overview</strong></div></div><div class="ma-top-right"><button type="button" class="ma-sound" id="ma-sound" aria-label="Enable notification sounds" aria-pressed="false" title="Enable notification sounds"><svg viewBox="0 0 24 24"><path d="M3 9h4l5-4v14l-5-4H3z M16 9a4 4 0 0 1 0 6 M19 6a8 8 0 0 1 0 12"/></svg><span class="ma-sound-label">Sound off</span></button><a class="ma-notification" aria-label="Notifications" href="/services#alerts"><svg viewBox="0 0 24 24"><path d="{{icons.bell}}"/></svg><span class="ma-unread" id="ma-unread" hidden></span></a><a class="ma-account" href="/#profile"><span class="ma-avatar">{{u.name[:1]|upper}}</span><span><b>{{u.name}}</b><small>{{u.role|title}}</small></span></a><form action="/logout" method="post"><input type="hidden" name="csrf" value="{{csrf}}"><button class="ma-signout" title="Sign out">Sign out</button></form></div></header>
<div class="ma-toast" id="ma-toast" role="status" hidden><strong id="ma-toast-title">New notification</strong><span id="ma-toast-detail"></span><a href="/services#alerts">View alerts</a></div><button type="button" class="ma-scrim" aria-label="Close navigation" hidden></button>
<aside id="ma-sidebar" class="ma-sidebar"><a href="/" class="ma-brand"><span class="ma-logo"><img src="{{logo}}" alt="Chinenguo Creative Hub logo"></span><span><strong>MAN<span>App</span></strong><small>CHINENGUO CREATIVE HUB</small></span></a><div class="ma-church"><span class="ma-church-initial">{{u.church_name[:1]|upper}}</span><span><b>{{u.church_name}}</b><small>Church workspace</small></span></div><nav aria-label="Main navigation" class="ma-nav">{% for group,items in menu %}<div class="ma-group">{{group}}</div>{% for label,path,screen,icon,roles in items %}{% if not roles or u.role in roles %}<a href="{{path}}{% if not (path=='/' and screen=='overview') %}#{{screen}}{% endif %}" data-screen="{{screen}}" data-path="{{path}}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="{{icons[icon]}}"/></svg><span>{{label}}</span></a>{% endif %}{% endfor %}{% endfor %}</nav><div class="ma-sidebar-footer"><i></i> MANApp workspace <small>Powered by Chinenguo</small></div></aside></div>"""
CSS="""/* Logo-derived palette: black, white, red. Shared responsive app shell. */
:root{--ma-ink:#18181b;--ma-red:#c91624;--ma-red-bright:#ee2637;--ma-bg:#f5f5f7;--ma-line:#e6e6eb;--ma-muted:#6b6b76}
body{background:var(--ma-bg)!important;color:var(--ma-ink)!important;font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif!important}
a{color:#b71927}button,.btn{background:var(--ma-red);color:#fff;border-radius:8px;transition:background .15s ease}button:hover,.btn:hover{background:#a61220}
input,textarea,select{color:var(--ma-ink);border-color:#dcdce2;background:white}input:focus,textarea:focus,select:focus{outline:2px solid #e4525e;outline-offset:1px}
.card,.metric{border:1px solid var(--ma-line);border-radius:14px;box-shadow:0 2px 6px #17171f06;color:var(--ma-ink)}
.pill,.tag{background:#fcebed;color:#a71925}.muted,small,.chart-note{color:var(--ma-muted)}
.hero{background:linear-gradient(115deg,#19191e,#29292f 73%,#501e26)!important;color:#fff;border-radius:17px}
.hero p,.hero small{color:#dedee4}.hero h1{font-weight:750;letter-spacing:-.04em}
.hero .pill{background:#ffffff1c;color:#fff}.hero .btn{background:#ffffff1b;border:1px solid #ffffff30}.hero .btn:hover{background:#ffffff30}
.hero button{background:var(--ma-red)}
body:has(.welcome-shell) header{background:#fff!important;color:#18181b!important}
.welcome-copy{background:radial-gradient(ellipse at 100% 0,#701a25 0,transparent 56%),linear-gradient(135deg,#141418,#2b292e)!important}
.welcome-copy h1 span,.benefit-icon{color:#ff6670!important}.welcome-kicker,.welcome-intro,.benefit small,.welcome-bottom{color:#d0cdd2!important}.live-dot{background:#ff5360!important}
.auth-submit{background:var(--ma-red)!important}.church-link a,.password-wrap button{color:#b71927}.auth-tabs a.selected{color:#b71927}.unified-form input:focus,.unified-form select:focus{outline-color:#e4525e}
.ma-shell{--side:252px;--top:68px}.ma-shell a{text-decoration:none}.ma-shell svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0}
.ma-sidebar{position:fixed;inset:0 auto 0 0;width:252px;z-index:50;background:#18181d;color:#d0d0d7;display:flex;flex-direction:column;padding:21px 13px 12px;overflow:auto;scrollbar-width:thin;scrollbar-color:#44444b transparent}
.ma-brand{display:flex;gap:11px;align-items:center;padding:0 7px 21px;color:white!important}.ma-brand strong{display:block;font-size:24px;line-height:1;letter-spacing:-.06em}.ma-brand strong span,.ma-mobile-brand span{color:#f04452}.ma-brand small{display:block;font-size:8px;font-weight:700;letter-spacing:.08em;color:#b6b6bf;margin-top:5px}
.ma-logo{width:47px;height:47px;background:white;border-radius:10px;display:grid;place-items:center;flex-shrink:0;overflow:hidden}.ma-logo img{width:45px;height:45px;object-fit:contain}
.ma-church{display:flex;align-items:center;gap:10px;padding:11px 9px;background:#ffffff09;border:1px solid #ffffff12;border-radius:10px;margin:0 3px 15px;min-width:0}.ma-church>span:last-child{min-width:0}.ma-church b{display:block;font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#fff}.ma-church small{display:block;font-size:10px;color:#a0a0ab;margin-top:3px}.ma-church-initial,.ma-avatar{width:33px;height:33px;display:grid;place-items:center;border-radius:9px;background:#fce8eb;color:#aa1422;font-weight:800;flex-shrink:0}
.ma-nav{display:block!important;margin:0!important;flex:1}.ma-group{font-size:9px;letter-spacing:.13em;color:#9a9aa6;font-weight:750;padding:15px 11px 6px}.ma-nav a{position:relative;display:flex!important;align-items:center;gap:11px;padding:10px 11px;margin:2px 0;border-radius:8px;background:transparent!important;color:#c5c5cf!important;font-size:12px;font-weight:550;line-height:1.25;min-height:39px}.ma-nav a svg{width:18px;height:18px}.ma-nav a:hover{background:#ffffff0b!important;color:white!important}.ma-nav a[aria-current=page]{background:#c91624!important;color:white!important;box-shadow:0 3px 10px #0003}.ma-sidebar-footer{font-size:10px;margin:16px 9px 0;border-top:1px solid #ffffff16;padding-top:12px;color:#b9b9c2}.ma-sidebar-footer i{display:inline-block;width:6px;height:6px;background:#4ade80;border-radius:50%;margin-right:5px}.ma-sidebar-footer small{display:block;color:#888892;margin:5px 0 0 11px;font-size:9px}
.ma-topbar{position:fixed;top:0;left:252px;right:0;margin-left:0;height:68px;background:#fff!important;color:#18181b!important;border-bottom:1px solid var(--ma-line);display:flex;align-items:center;justify-content:space-between;padding:0 26px!important;gap:12px;z-index:40}.ma-top-left,.ma-top-right,.ma-account{display:flex;align-items:center;gap:14px;min-width:0}.ma-breadcrumb{display:flex;align-items:center;gap:9px;white-space:nowrap}.ma-breadcrumb small{font-size:12px}.ma-breadcrumb strong{font-size:13px}.ma-top-right{gap:16px}.ma-account{gap:8px;color:#18181b!important;min-width:0}.ma-account b,.ma-account small{display:block;max-width:120px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px}.ma-account small{font-size:10px;margin-top:2px}.ma-avatar{border-radius:50%;width:34px;height:34px}.ma-topbar form{margin:0}.ma-topbar .ma-signout{width:auto;background:#f2f2f4!important;color:#34343d!important;padding:8px 11px;margin:0;font-size:11px;white-space:nowrap}.ma-notification{width:35px;height:35px;display:grid;place-items:center;color:#52525c!important;border:1px solid #e8e8ec;border-radius:9px}.ma-menu-toggle,.ma-mobile-brand,.ma-scrim{display:none}.ma-shell{height:68px}.ma-shell~main{margin:0 0 0 252px!important;max-width:none!important;padding:26px 30px!important;min-height:calc(100vh - 120px)}.ma-shell~footer{margin-left:252px;font-size:11px;padding:20px!important;color:#747480}
.ma-shell~main>nav{display:none}.ma-shell~main section{scroll-margin-top:85px}.ma-shell~main>section[id]{margin:18px 0}.ma-shell~main>section[id]:not(#overview){padding:24px;background:white;border:1px solid var(--ma-line);border-radius:14px;box-shadow:0 2px 6px #17171f06}.ma-shell~main section h2{font-size:20px;letter-spacing:-.035em}.ma-shell~main section>h2{font-size:25px;margin:0 0 14px}
.ma-shell~main .dashboard-hero{padding:25px 27px!important;margin-bottom:18px}.ma-shell~main .dashboard-hero h1{font-size:clamp(24px,3vw,34px)}.ma-shell~main .dashboard-hero p{margin:8px 0;font-size:13px}.ma-shell~main .dashboard-hero #invite-code{font:700 14px ui-monospace,monospace;letter-spacing:.06em;color:#ff8791}.ma-shell~main .dashboard-hero .btn,.ma-shell~main #copy-invite{font-size:12px;padding:9px 13px;margin:2px 0}
.ma-page-heading{margin:0 0 18px;display:flex;align-items:flex-end;justify-content:space-between;gap:12px}.ma-page-heading h1{font-size:clamp(25px,3vw,34px);letter-spacing:-.045em;margin:3px 0;font-weight:780}.ma-page-heading p{font-size:13px;color:var(--ma-muted);margin:4px 0}.ma-live{white-space:nowrap;font-size:11px;font-weight:650;border:1px solid #e4e4e9;border-radius:20px;background:#fff;padding:7px 11px;color:#52525c}.ma-live i{display:inline-block;width:7px;height:7px;background:#16a34a;border-radius:50%;margin-right:5px}
.ma-shell~main .stats{grid-template-columns:repeat(auto-fit,minmax(min(100%,155px),1fr));gap:13px;margin:15px 0 22px}.ma-shell~main .metric{border:1px solid var(--ma-line);padding:16px;min-width:0}.metric strong{font-size:clamp(22px,2.5vw,29px);color:#1f1f25;letter-spacing:-.045em;margin:9px 0 4px}.ma-metric-icon{width:33px;height:33px;display:grid;place-items:center;border-radius:9px;background:#fce9ec;color:#b71927;margin-bottom:12px}.ma-metric-icon svg,.ma-shortcut svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}.metric small{font-weight:600;font-size:11px}
.ma-shortcuts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,155px),1fr));gap:12px;margin:0 0 22px}.ma-shortcut{display:flex;align-items:center;gap:10px;background:#fff;border:1px solid var(--ma-line);border-radius:12px;padding:13px;color:#24242b!important;text-decoration:none!important;font-weight:650;font-size:12px;min-height:60px}.ma-shortcut:hover{border-color:#d92d3c}.ma-shortcut span:first-child{color:#bd202d;background:#fce9ec;padding:8px;border-radius:8px;display:grid;place-items:center}
.section-kicker{color:#a71925;font-size:10px;letter-spacing:.12em}.live-tag{background:#e9f5ee;color:#237744}.bar-fill{background:#c91624}.bar-fill.gold{background:#797985}.bar-fill.blue{background:#303038}.vertical-track>div{background:linear-gradient(0deg,#a51220,#ef5361)}.chart-card{padding:20px!important}.chart-card h2{font-weight:720}.chart-label b{color:#27272e}.ring>div{background:#fff}.legend b{color:#27272e}.empty-chart{background:#f8f8fa;border-color:#e0e0e5;color:#777782}
.ma-recent{margin-top:16px}.ma-recent article{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 0}.ma-recent article>div{min-width:0}.ma-recent article b{font-size:13px;overflow-wrap:anywhere}.ma-recent article small{display:block;font-size:11px;margin-top:4px}
.ma-js .ma-shell~main>section[hidden],.ma-js .ma-shell~main>.hero[hidden],.ma-js .ma-shell~main>.ma-page-heading[hidden]{display:none!important}
@media(max-width:1050px){.ma-shell~main{padding:22px!important}.ma-topbar{padding:0 20px!important}.ma-shell~main .analytics-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:780px){.ma-shell{height:60px}.ma-topbar{left:0;margin-left:0;height:60px;padding:0 13px!important;gap:7px}.ma-menu-toggle{display:grid;place-items:center;background:#f3f3f5!important;color:#23232a!important;width:38px;height:38px;margin:0;padding:8px}.ma-mobile-brand{display:inline!important;color:#202026!important;font-size:21px;font-weight:800;letter-spacing:-.06em}.ma-breadcrumb{display:none}.ma-top-left,.ma-top-right{gap:9px}.ma-account>span:last-child{display:none}.ma-sidebar{transform:translateX(-100%);transition:transform .2s ease;width:min(285px,88vw)}.ma-sidebar.open{transform:translateX(0)}.ma-scrim:not([hidden]){display:block!important;position:fixed;inset:0;background:#11111888!important;z-index:45;border:0;width:100%;height:100%;margin:0;border-radius:0}.ma-shell~main{margin:0!important;padding:16px!important;min-height:calc(100vh - 100px)}.ma-shell~footer{margin:0}.ma-shell~main .analytics-grid{grid-template-columns:1fr}.ma-shell~main .stats{grid-template-columns:repeat(2,minmax(0,1fr))}.ma-shell~main>section[id]:not(#overview){padding:16px}.ma-page-heading{align-items:flex-start}.ma-live{font-size:10px}.ma-shell~main .dashboard-hero{padding:20px!important}.ma-shortcuts{grid-template-columns:repeat(2,minmax(0,1fr))}.ma-topbar .ma-signout{font-size:10px;padding:8px}.ma-notification{width:32px;height:32px}.ma-page-heading p{font-size:12px}}
@media(max-width:350px){.ma-account{display:none}.ma-shell~main .stats,.ma-shortcuts{grid-template-columns:1fr}}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto!important;transition:none!important}}
@media print{.ma-shell{display:none!important}.ma-shell~main{margin:0!important;padding:0!important}.ma-shell~footer{margin:0}}
"""
JS="""(()=>{const shell=document.querySelector('.ma-shell');if(!shell)return;const sidebar=shell.querySelector('.ma-sidebar'),toggle=shell.querySelector('.ma-menu-toggle'),scrim=shell.querySelector('.ma-scrim'),main=document.querySelector('main');if(!main)return;
const links=[...sidebar.querySelectorAll('a[data-screen]')],screens=[...main.querySelectorAll(':scope > section[id]')],path=location.pathname,defaults={'/':'overview','/hub':'profile','/services':'alerts'},hero=main.querySelector(':scope > .hero');let current='';
function close(){sidebar.classList.remove('open');scrim.hidden=true;toggle.setAttribute('aria-expanded','false')}
toggle.addEventListener('click',()=>{const open=!sidebar.classList.contains('open');sidebar.classList.toggle('open',open);scrim.hidden=!open;toggle.setAttribute('aria-expanded',String(open))});scrim.addEventListener('click',close);document.addEventListener('keydown',e=>{if(e.key==='Escape')close()});
function view(){let hash=location.hash.slice(1);let valid=screens.some(s=>s.id===hash);let target=valid?hash:defaults[path];if(!screens.some(s=>s.id===target))target='';current=target;let selected=links.find(a=>a.dataset.path===path&&a.dataset.screen===target);links.forEach(a=>{if(a===selected)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')});const label=selected?selected.textContent.trim():'Church workspace';document.getElementById('ma-current').textContent=label;
if(target){document.documentElement.classList.add('ma-js');screens.forEach(s=>s.hidden=s.id!==target);if(hero)hero.hidden=path==='/'&&target!=='overview';const heading=main.querySelector('.ma-page-heading');if(heading)heading.hidden=path==='/'&&target!=='overview';}
close();if(valid)window.scrollTo(0,0);}
links.forEach(a=>a.addEventListener('click',()=>{close();if(a.dataset.path===path&&a.dataset.screen===current)window.scrollTo(0,0)}));window.addEventListener('hashchange',view);main.addEventListener('submit',e=>{let f=e.target;if(!current||f.method.toLowerCase()!=='post')return;let input=f.querySelector('input[name=_screen]');if(!input){input=document.createElement('input');input.type='hidden';input.name='_screen';f.appendChild(input)}input.value=current});view();})();
"""

NOTIFICATION_CSS="""
.ma-sound{display:flex;align-items:center;justify-content:center;gap:5px;background:#f2f2f4!important;color:#50505b!important;width:auto;margin:0;padding:7px 9px;font-size:10px;white-space:nowrap}
.ma-sound[aria-pressed=true]{background:#fce9ec!important;color:#b71927!important}.ma-sound svg{width:17px;height:17px}.ma-notification{position:relative}.ma-unread{position:absolute;top:-6px;right:-6px;background:#c91624;color:white;min-width:18px;height:18px;display:grid;place-items:center;border:2px solid white;border-radius:99px;font-size:9px;font-weight:800;padding:0 3px}.ma-unread[hidden],.ma-toast[hidden]{display:none!important}
.ma-toast{position:fixed;z-index:90;right:18px;top:80px;background:#202026;color:#fff;max-width:min(340px,90vw);border-radius:12px;box-shadow:0 8px 30px #0003;padding:15px 18px;border-left:4px solid #e83544;font-size:13px}.ma-toast strong,.ma-toast span{display:block;margin:0 0 6px}.ma-toast span{color:#d5d5df}.ma-toast a{color:#ff99a1;font-size:12px;font-weight:700}
@media(max-width:780px){.ma-sound{padding:7px;width:32px;height:32px}.ma-sound-label{display:none}.ma-toast{top:70px;right:12px}}
"""
NOTIFICATION_JS="""(()=>{
const toggle=document.getElementById('ma-sound'),badge=document.getElementById('ma-unread'),toast=document.getElementById('ma-toast');if(!toggle||!badge||!toast)return;
let audio=null,account='',known=null,enabled=false,busy=false,timer;
const label=toggle.querySelector('.ma-sound-label');
function storageGet(k){try{return localStorage.getItem(k)}catch(e){return null}}
function storageSet(k,v){try{localStorage.setItem(k,v)}catch(e){}}
function setToggle(on){enabled=on;toggle.setAttribute('aria-pressed',String(on));toggle.setAttribute('aria-label',on?'Mute notification sounds':'Enable notification sounds');toggle.title=on?'Mute notification sounds':'Enable notification sounds';if(label)label.textContent=on?'Sound on':'Sound off'}
async function unlock(){try{const Audio=window.AudioContext||window.webkitAudioContext;if(!Audio)return false;if(!audio)audio=new Audio();if(audio.state==='suspended')await audio.resume();return audio.state==='running'}catch(e){return false}}
function chime(kind){if(!enabled||!audio||audio.state!=='running')return;const notes=kind==='approval'?[660,880,990]:kind==='message'?[740,980]:[523,659,784];const now=audio.currentTime;notes.forEach((freq,i)=>{const osc=audio.createOscillator(),gain=audio.createGain(),t=now+i*.13;osc.type='sine';osc.frequency.value=freq;gain.gain.setValueAtTime(.001,t);gain.gain.exponentialRampToValueAtTime(.11,t+.025);gain.gain.exponentialRampToValueAtTime(.001,t+.17);osc.connect(gain);gain.connect(audio.destination);osc.start(t);osc.stop(t+.18)})}
function announce(items){let kind=items.some(i=>i.kind==='approval')?'approval':items.some(i=>i.kind==='message')?'message':'announcement';document.getElementById('ma-toast-title').textContent=kind==='approval'?'Approval required':kind==='message'?'New message':'New church update';document.getElementById('ma-toast-detail').textContent=items.length===1?'You have a new notification.':items.length+' new notifications.';toast.hidden=false;clearTimeout(timer);timer=setTimeout(()=>toast.hidden=true,9000);if(!document.hidden)chime(kind)}
toggle.addEventListener('click',async()=>{if(enabled){setToggle(false);if(account)storageSet('ma-sound:'+account,'off');return}if(await unlock()){setToggle(true);if(account)storageSet('ma-sound:'+account,'on');chime('message')}else{document.getElementById('ma-toast-title').textContent='Sound unavailable';document.getElementById('ma-toast-detail').textContent='Check browser or device audio settings.';toast.hidden=false}});
document.addEventListener('pointerdown',()=>{if(enabled)unlock()},{passive:true});document.addEventListener('keydown',()=>{if(enabled)unlock()});
async function refresh(){if(busy)return;busy=true;try{const res=await fetch('/api/notifications',{cache:'no-store',credentials:'same-origin'});if(!res.ok)return;const data=await res.json();if(!Array.isArray(data.items))return;if(account!==data.account){account=data.account;setToggle(storageGet('ma-sound:'+account)==='on');try{known=new Set(JSON.parse(storageGet('ma-known:'+account)||'[]'))}catch(e){known=new Set()}if(!storageGet('ma-known:'+account))known=null}
badge.hidden=!data.unread;badge.textContent=data.unread>99?'99+':String(data.unread||'');badge.parentElement.setAttribute('aria-label',data.unread+' unread notifications');
const ids=new Set(data.items.map(i=>i.id));if(known){const fresh=data.items.filter(i=>!known.has(i.id)&&i.kind!=='scripture');if(fresh.length)announce(fresh)}
known=ids;storageSet('ma-known:'+account,JSON.stringify([...ids]));
}catch(e){}finally{busy=false}}
refresh();setInterval(()=>{if(!document.hidden)refresh()},10000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()});window.addEventListener('focus',refresh);
})();"""
