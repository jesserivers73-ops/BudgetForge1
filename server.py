"""BudgetForge V9 local shared service. Python 3.10+, standard library only."""
import argparse, base64, getpass, hashlib, hmac, json, os, re, secrets, sqlite3, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, unquote
from http.cookies import SimpleCookie
ROOT=Path(__file__).resolve().parent
DB=Path(os.environ.get('BF_DB',ROOT/'budgetforge.sqlite3'))
CATS={'Snacks','Curriculum','Provider PPE','Cleaning','Hygiene'}
MAX=8*1024*1024

def db():
    c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; return c

def init():
    with db() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, salt TEXT NOT NULL, hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','user')));
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, username TEXT NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS catalogs(id TEXT PRIMARY KEY, label TEXT NOT NULL, kind TEXT NOT NULL, count INTEGER NOT NULL, updated TEXT NOT NULL, publisher TEXT NOT NULL, body TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL);''')

def now():return datetime.now(timezone.utc).isoformat()
def digest(p,s):return hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(s),600000).hex()
def add_user(u,p,role):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{2,48}',u) or len(p)<12 or len(p)>256:raise ValueError('Username 2–48 simple characters; password 12–256 characters.')
    salt=secrets.token_hex(16)
    with db() as c:
        c.execute('INSERT INTO users VALUES(?,?,?,?) ON CONFLICT(username) DO UPDATE SET salt=excluded.salt,hash=excluded.hash,role=excluded.role',(u,salt,digest(p,salt),role)); c.execute('DELETE FROM sessions WHERE username=?',(u,))
def token_hash(t):return hashlib.sha256(t.encode()).hexdigest()
def audit(c,u,a,t):c.execute('INSERT INTO audit(at,actor,action,target) VALUES(?,?,?,?)',(now(),u,a,t))
def label(v,limit=250):
    if not isinstance(v,str) or not v.strip() or len(v)>limit:raise ValueError('Invalid name or label.')
    return v.strip()
def num(v,lo,hi):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not lo<=v<=hi:raise ValueError('Invalid price or quantity.')
    return v

def cleanrow(x,loc,research=False):
    if not isinstance(x,dict):raise ValueError('Invalid product row.')
    y={k:x[k] for k in ('name','short','category','store','id','idType','upc','retailId','price','max','status','source','date','change') if k in x}
    y['name']=label(y.get('name'),500); y['price']=num(y.get('price'),.01,500); y['max']=num(y.get('max'),1 if research else 0,20)
    if int(y['max'])!=y['max'] or abs(y['price']*100-round(y['price']*100))>1e-6:raise ValueError('Use integer quantities and cent prices.')
    if y.get('category') not in CATS and not (research and y.get('category','')==''):raise ValueError('Unknown category.')
    if not research and y.get('store')!=loc:raise ValueError('Product location mismatch.')
    for k in ('short','id','idType','upc','retailId','source','date'):
        if k in y and (not isinstance(y[k],str) or len(y[k])>2000):raise ValueError('Invalid product identifier or source.')
    if research:y['retailId']=label(y.get('retailId'),500)
    else:y['status']='estimate' # Shared prices are candidates, not transaction evidence.
    return y

def catalog(b):
    kind=b.get('kind'); loc=label(b.get('label'))
    if kind=='working':
        rows=b.get('rows');
        if not isinstance(rows,list) or not 1<=len(rows)<=100:raise ValueError('Working list requires 1–100 products.')
        body={'rows':[cleanrow(x,loc) for x in rows]}; count=len(rows); key=kind+':'+loc.casefold()
    elif kind=='research':
        r=b.get('recipe');
        if not isinstance(r,dict) or r.get('banner') not in ('safeway','albertsons') or not re.fullmatch(r'\d{1,20}',str(r.get('id'))) or r.get('label')!=loc:raise ValueError('Invalid retailer connection.')
        ds=r.get('departments'); rows=r.get('rows')
        if not isinstance(ds,list) or not 1<=len(ds)<=12 or not isinstance(rows,list) or not 1<=len(rows)<=1500:raise ValueError('Invalid departments or research catalog size.')
        rows=[cleanrow(x,loc,True) for x in rows]
        if len({x['retailId'] for x in rows})!=len(rows):raise ValueError('Duplicate product identifier.')
        body={'recipe':{'id':str(r['id']),'banner':r['banner'],'label':loc,'departments':[label(x,150) for x in ds],'rows':rows,'updated':str(r.get('updated',''))[:50]}};count=len(rows);key=kind+':'+r['banner']+':'+str(r['id'])
    else:raise ValueError('Unknown catalog type.')
    return hashlib.sha256(key.encode()).hexdigest()[:32],loc,kind,count,body

LOGIN='''<!doctype html><html><meta name="viewport" content="width=device-width,initial-scale=1"><title>BudgetForge V9 sign in</title><style>body{background:#f2f7f6;font:16px system-ui;color:#183a40}main{max-width:390px;margin:8vh auto;padding:25px;background:white;border:1px solid #d2dfdf;border-radius:14px}label,input,button{display:block;width:100%;box-sizing:border-box;margin:9px 0}input,button{padding:13px;font:inherit;border:1px solid #bdcbcb;border-radius:7px}button{background:#126a65;color:white;font-weight:bold}#msg{color:#9b2424}</style><main><h1>BudgetForge V9</h1><p>Sign in to your shared purchasing workspace.</p><form><label>Username<input id="u" autocomplete="username" required></label><label>Password<input id="p" type="password" autocomplete="current-password" required></label><button>Sign in</button></form><p id="msg" role="status"></p></main><script>document.querySelector('form').onsubmit=async e=>{e.preventDefault();try{let r=await fetch('/api/v8/login',{method:'POST',headers:{'Content-Type':'application/json','X-BudgetForge':'8'},body:JSON.stringify({username:document.querySelector('#u').value,password:document.querySelector('#p').value})});if(r.ok)location.reload();else document.querySelector('#msg').textContent=(await r.json()).error}catch(e){document.querySelector('#msg').textContent='Unable to connect.'}};</script></html>'''
class Handler(BaseHTTPRequestHandler):
    def out(self,status,data,kind='application/json; charset=utf-8',cookie=None):
        raw=json.dumps(data,ensure_ascii=False).encode() if kind.startswith('application/json') else data.encode() if isinstance(data,str) else data
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','no-referrer');
        if cookie:self.send_header('Set-Cookie',cookie)
        self.end_headers();self.wfile.write(raw)
    def fail(self,n,m):self.out(n,{'error':m})
    def cookie(self):
        try:return SimpleCookie(self.headers.get('Cookie',''))['bf8'].value
        except (KeyError,ValueError):return ''
    def user(self):
        with db() as c:return c.execute('SELECT users.username,users.role FROM sessions JOIN users USING(username) WHERE token=? AND expires>?',(token_hash(self.cookie()),int(time.time()))).fetchone()
    def do_GET(self):
        p=urlsplit(self.path).path;u=self.user()
        if p=='/':return self.out(200,(ROOT/'BudgetForge_V9.html').read_bytes() if u else LOGIN,'text/html; charset=utf-8')
        if not p.startswith('/api/v8/'):return self.fail(404,'Not found.')
        if not u:return self.fail(401,'Sign in required.')
        if p=='/api/v8/me':return self.out(200,dict(u)|{'provider':bool(os.environ.get('SCAVIO_API_KEY'))})
        with db() as c:
            if p=='/api/v8/catalogs':return self.out(200,{'catalogs':[dict(r) for r in c.execute('SELECT id,label,kind,count,updated,publisher FROM catalogs ORDER BY label,kind')]})
            if p.startswith('/api/v8/catalogs/'):
                row=c.execute('SELECT * FROM catalogs WHERE id=?',(p.rsplit('/',1)[1],)).fetchone()
                if row:return self.out(200,{k:row[k] for k in row.keys() if k!='body'}|json.loads(row['body']))
        self.fail(404,'Not found.')
    def do_POST(self):
        p=urlsplit(self.path).path
        if self.headers.get('X-BudgetForge')!='8' or not self.headers.get('Content-Type','').startswith('application/json'):return self.fail(403,'Invalid request.')
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=MAX:return self.fail(413,'Invalid request size.')
            b=json.loads(self.rfile.read(n));
            if not isinstance(b,dict):raise ValueError('Expected a JSON object.')
            if p=='/api/v8/login':
                name=b.get('username','');pw=b.get('password','')
                if not isinstance(name,str) or not isinstance(pw,str) or len(name)>48 or len(pw)>256:return self.fail(401,'Incorrect sign-in details.')
                with db() as c:
                    u=c.execute('SELECT * FROM users WHERE username=?',(name,)).fetchone();d=digest(pw,u['salt'] if u else '0'*32)
                    if not u or not hmac.compare_digest(d,u['hash']):return self.fail(401,'Incorrect sign-in details.')
                    t=secrets.token_urlsafe(32);c.execute('DELETE FROM sessions WHERE expires<=?',(int(time.time()),));c.execute('INSERT INTO sessions VALUES(?,?,?)',(token_hash(t),name,int(time.time())+28800));audit(c,name,'login','')
                return self.out(200,{'ok':True},cookie='bf8='+t+'; Path=/; HttpOnly; SameSite=Strict; Max-Age=28800')
            u=self.user()
            if not u:return self.fail(401,'Sign in required.')
            if p=='/api/v8/logout':
                with db() as c:c.execute('DELETE FROM sessions WHERE token=?',(token_hash(self.cookie()),))
                return self.out(200,{'ok':True},cookie='bf8=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')
            if u['role']!='admin':return self.fail(403,'Administrator permission required.')
            if p=='/api/v8/catalogs':
                id,loc,kind,count,body=catalog(b)
                with db() as c:
                    c.execute('INSERT INTO catalogs VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET label=excluded.label,kind=excluded.kind,count=excluded.count,updated=excluded.updated,publisher=excluded.publisher,body=excluded.body',(id,loc,kind,count,now(),u['username'],json.dumps(body)));audit(c,u['username'],'publish',id)
                return self.out(200,{'id':id,'count':count})
            if p.startswith('/api/v8/provider/'):
                action=p.rsplit('/',1)[1];keys={'stores':{'zip','banner'},'categories':{'store_id','banner'},'department':{'store_id','banner','department'}}
                if action not in keys or set(b)!=keys[action] or b.get('banner') not in ('safeway','albertsons'):raise ValueError('Invalid provider request.')
                if action=='stores' and not re.fullmatch(r'\d{5}',str(b['zip'])):raise ValueError('Invalid ZIP.')
                if action!='stores' and not re.fullmatch(r'\d{1,20}',str(b['store_id'])):raise ValueError('Invalid store ID.')
                if action=='department':label(b['department'],150)
                key=os.environ.get('SCAVIO_API_KEY')
                if not key:return self.fail(503,'Administrator has not configured a provider key.')
                req=Request('https://api.scavio.dev/api/v1/albertsons/'+action,data=json.dumps(b).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},method='POST')
                try:
                    with urlopen(req,timeout=90) as r:raw=r.read(MAX+1)
                    if len(raw)>MAX:raise ValueError('Provider response too large.')
                    j=json.loads(raw)
                    if not isinstance(j,dict) or 'data' not in j:raise ValueError('Unexpected provider response.')
                    with db() as c:audit(c,u['username'],'provider',action)
                    return self.out(200,{'data':j['data']})
                except (HTTPError,URLError,TimeoutError):return self.fail(502,'Retailer provider request failed. Previous catalog retained.')
            return self.fail(404,'Not found.')
        except (ValueError,TypeError,KeyError):return self.fail(400,'Invalid request or catalog data. Check fields and limits.')
        except sqlite3.Error:return self.fail(500,'Database unavailable.')

def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd');u=sub.add_parser('add-user');u.add_argument('username');u.add_argument('--role',choices=['admin','user'],default='user');s=sub.add_parser('serve');s.add_argument('--port',type=int,default=8765);a=p.parse_args();init()
    if a.cmd=='add-user':
        pw=getpass.getpass('Password (12+ characters): ');confirm=getpass.getpass('Repeat password: ')
        if pw!=confirm:raise SystemExit('Passwords differ.')
        add_user(a.username,pw,a.role);print('Account ready.');return
    with db() as c:has=c.execute("SELECT 1 FROM users WHERE role='admin'").fetchone()
    if not has:
        print('First run: create an administrator account.');pw=getpass.getpass('Admin password (12+ characters): ');confirm=getpass.getpass('Repeat password: ')
        if pw!=confirm:raise SystemExit('Passwords differ.')
        add_user('admin',pw,'admin')
    port=getattr(a,'port',8765);print(f'Open http://127.0.0.1:{port} in your browser. Local-only development service.',flush=True);ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
if __name__=='__main__':main()
