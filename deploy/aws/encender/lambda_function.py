"""Pagina para ENCENDER el servidor de NawIA (AWS Lambda con URL publica, siempre disponible y gratis a este uso).

Con el servidor apagado la app no existe; esta pagina si. Se entra con la cuenta de la app (correo y contrasena de
Cognito) y solo el rol admin_lab puede encender. La contrasena va directo a Cognito y no se guarda.
Rutas: GET / (pagina), POST /estado (apagado/encendiendo/encendido), POST /encender {email, password}
(o {email, session, new_password} si es la primera vez con la contrasena temporal).
Variables: REGION, INSTANCE_ID, CLIENT_ID, APP_URL. Lo crea deploy/aws/cuentas.ps1.
"""
import base64,json,os

REGION=os.environ.get('REGION','us-east-2')
INSTANCE=os.environ.get('INSTANCE_ID','')
CLIENT=os.environ.get('CLIENT_ID','')
APP=os.environ.get('APP_URL','')
ROLE='admin_lab'
_clients={}

def client(name):
    if name not in _clients:
        import boto3
        _clients[name]=boto3.client(name,region_name=REGION)
    return _clients[name]

STATES={'stopped':'apagado','stopping':'apagandose','pending':'encendiendo','running':'encendido'}
ERRORS={'NotAuthorizedException':(401,'Correo o contraseña incorrectos'),'UserNotFoundException':(401,'Correo o contraseña incorrectos'),
        'InvalidPasswordException':(400,'La contraseña debe tener al menos 8 caracteres, con mayúscula, minúscula y número'),
        'PasswordResetRequiredException':(403,'Debes crear una contraseña nueva desde la app'),
        'TooManyRequestsException':(429,'Demasiados intentos; espera unos minutos'),'LimitExceededException':(429,'Demasiados intentos; espera unos minutos'),
        'TooManyFailedAttemptsException':(429,'Demasiados intentos; espera unos minutos'),'InvalidParameterException':(400,'Datos no válidos')}

def reply(body,status=200,kind='application/json'):
    text=body if isinstance(body,str) else json.dumps(body,ensure_ascii=False)
    return {'statusCode':status,'headers':{'Content-Type':kind+'; charset=utf-8','Cache-Control':'no-store',
            'X-Frame-Options':'DENY','Referrer-Policy':'no-referrer'},'body':text}

def state():
    r=client('ec2').describe_instances(InstanceIds=[INSTANCE])
    return r['Reservations'][0]['Instances'][0]['State']['Name']

def claims_of(token):
    """El token llega directo de Cognito en esta misma llamada (TLS): basta leerlo, no hace falta verificar la firma."""
    payload=token.split('.')[1]
    return json.loads(base64.urlsafe_b64decode(payload+'='*(-len(payload)%4)))

def power_on(body):
    email=str(body.get('email','')).strip().lower()
    password=str(body.get('password',''));session=str(body.get('session',''));new=str(body.get('new_password',''))
    if not email or not (password or (session and new)):return reply({'error':'Escribe tu correo y contraseña'},400)
    idp=client('cognito-idp')
    try:
        if session:
            r=idp.respond_to_auth_challenge(ClientId=CLIENT,ChallengeName='NEW_PASSWORD_REQUIRED',Session=session,
                                            ChallengeResponses={'USERNAME':email,'NEW_PASSWORD':new})
        else:
            r=idp.initiate_auth(ClientId=CLIENT,AuthFlow='USER_PASSWORD_AUTH',AuthParameters={'USERNAME':email,'PASSWORD':password})
    except Exception as exc:
        error=(getattr(exc,'response',None) or {}).get('Error',{})
        code=error.get('Code','')
        if code=='NotAuthorizedException' and 'disabled' in (error.get('Message') or '').lower():
            return reply({'error':'Tu cuenta está desactivada'},403)
        status,message=ERRORS.get(code,(502,'El servicio de cuentas no respondió'))
        return reply({'error':message},status)
    if r.get('ChallengeName')=='NEW_PASSWORD_REQUIRED':return reply({'challenge':'nueva_contrasena','session':r['Session']})
    claims=claims_of(r['AuthenticationResult']['IdToken'])
    if ROLE not in (claims.get('cognito:groups') or []):
        return reply({'error':'Solo la Administración del laboratorio puede encender el servidor'},403)
    current=state()
    if current=='stopping':return reply({'error':'El servidor se está apagando; intenta en un minuto','estado':STATES[current]},409)
    if current=='stopped':
        try:client('ec2').start_instances(InstanceIds=[INSTANCE])
        except Exception as exc:
            code=(getattr(exc,'response',None) or {}).get('Error',{}).get('Code','')
            print(json.dumps({'encender_rechazado':claims.get('email'),'codigo':code}))
            return reply({'error':'Tu cuenta es correcta, pero AWS no permitió encender el servidor '
                          '(el proyecto puede estar pausado por el límite de gasto). Avisa a Diego.'},503)
        current='pending'
    print(json.dumps({'encendido_por':claims.get('email'),'estado':current}))
    return reply({'estado':STATES.get(current,current),'app':APP,'nombre':claims.get('name','')})

def permission_check():
    """Prueba sin encender (DryRun) si el rol de esta funcion puede encender la instancia."""
    try:client('ec2').start_instances(InstanceIds=[INSTANCE],DryRun=True)
    except Exception as exc:
        code=(getattr(exc,'response',None) or {}).get('Error',{}).get('Code','')
        return {'encender_permitido':code=='DryRunOperation','codigo':code}
    return {'encender_permitido':True,'codigo':'ok'}

def handler(event,context=None):
    # Invocacion directa con credenciales de AWS (aws lambda invoke): la URL publica siempre trae requestContext.
    if 'requestContext' not in event and event.get('prueba')=='permiso':return permission_check()
    http=(event.get('requestContext') or {}).get('http') or {}
    method=http.get('method','GET');path=event.get('rawPath') or '/'
    if method=='GET' and path=='/':return reply(PAGE.replace('__APP__',APP),kind='text/html')
    if method!='POST':return reply({'error':'No encontrado'},404)
    raw=event.get('body') or '{}'
    if event.get('isBase64Encoded'):raw=base64.b64decode(raw).decode('utf-8')
    try:body=json.loads(raw)
    except ValueError:return reply({'error':'Pedido no válido'},400)
    if path=='/estado':return reply({'estado':STATES.get(state(),'desconocido'),'app':APP})
    if path=='/encender':return power_on(body if isinstance(body,dict) else {})
    return reply({'error':'No encontrado'},404)

PAGE='''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Encender ÑawIA</title><style>
:root{--ink:#213b31;--line:#304336;--green:#c7dfbb;--sage:#e0edd6;--paper:#fffbed;--gold:#f2d184;--quiet:#536456;--white:#fffef9}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.45 'Trebuchet MS','Segoe UI',sans-serif}
header{background:var(--ink);color:#fff;border-bottom:2px solid var(--gold);padding:16px}header b{font-size:1.2rem;letter-spacing:.07em}
header span{color:var(--gold);margin-left:10px}main{width:min(460px,100%);margin:auto;padding:24px 16px}
.panel{background:var(--white);border:2px solid var(--line);border-radius:18px;padding:22px;box-shadow:0 4px 0 var(--line);display:grid;gap:14px}
h1{margin:0;font-size:2rem;letter-spacing:-.04em}label{display:grid;gap:6px;font-weight:700;font-size:.9rem}
input{width:100%;padding:10px 12px;border:1.6px solid var(--line);border-radius:10px;font-size:1rem;background:#fff}
button,.btn{border:1.8px solid var(--line);border-radius:12px;min-height:46px;padding:10px 16px;font-weight:700;font-size:1rem;
background:var(--gold);box-shadow:0 3px 0 var(--line);cursor:pointer;text-align:center;text-decoration:none;color:var(--ink)}
button:disabled{opacity:.5}.estado{display:flex;align-items:center;gap:10px;background:var(--sage);border-radius:12px;padding:12px;font-weight:700}
.dot{width:12px;height:12px;border-radius:50%;background:#999}.encendido .dot{background:#2f8f46}.encendiendo .dot,.apagandose .dot{background:#e0a21b}
.apagado .dot{background:#b5533c}.msg{margin:0}.error{color:#8a3324;background:#fae6e1;border-radius:10px;padding:10px}
.muted{color:var(--quiet);font-size:.85rem;margin:0}[hidden]{display:none!important}</style></head><body>
<header><b>UNALM</b><span>ÑawIA</span></header><main><div class="panel">
<h1>Encender ÑawIA</h1>
<div id="estado" class="estado"><i class="dot"></i><span id="estado-texto">Consultando…</span></div>
<form id="f" novalidate><div style="display:grid;gap:14px">
<label>Correo<input id="email" type="email" autocomplete="username" required></label>
<label id="l-pass">Contraseña<input id="pass" type="password" autocomplete="current-password"></label>
<label id="l-new" hidden>Crea tu contraseña nueva<input id="new" type="password" autocomplete="new-password" minlength="8"></label>
<button id="go" type="submit">Encender servidor</button></div></form>
<p id="msg" class="msg" role="status"></p>
<a id="abrir" class="btn" href="__APP__" hidden>Abrir ÑawIA</a>
<p class="muted">Solo la Administración del laboratorio puede encenderlo. Tarda 2-3 minutos en cargar la IA.
Se apaga solo a las 23:00 o tras 60 minutos sin uso.</p></div></main>
<script>
const $=id=>document.getElementById(id),APP='__APP__',TXT={apagado:'Apagado',apagandose:'Apagándose…',encendiendo:'Encendiendo…',encendido:'Encendido'}
let session='',timer=null
function show(e){$('estado').className='estado '+e;$('estado-texto').textContent=TXT[e]||e}
async function post(p,b){const r=await fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.error||'Error '+r.status);return d}
async function check(){try{const d=await post('/estado');show(d.estado);return d.estado}catch(e){return ''}}
async function appReady(){try{await fetch(APP+'/api/health',{mode:'no-cors',cache:'no-store'});return true}catch(e){return false}}
function wait(){clearInterval(timer);timer=setInterval(async()=>{const e=await check();if(e==='encendido'&&await appReady()){clearInterval(timer);
$('msg').textContent='¡Listo! Abriendo ÑawIA…';$('abrir').hidden=false;setTimeout(()=>location.href=APP,2500)}},5000)}
$('f').addEventListener('submit',async ev=>{ev.preventDefault();$('msg').className='msg';$('msg').textContent='';$('go').disabled=true
const b={email:$('email').value};if(session){b.session=session;b.new_password=$('new').value}else b.password=$('pass').value
try{const d=await post('/encender',b)
if(d.challenge){session=d.session;$('l-pass').hidden=true;$('l-new').hidden=false;$('msg').textContent='Es tu primera vez: crea una contraseña nueva (8+ caracteres, mayúscula, minúscula y número).';return}
show(d.estado);$('f').hidden=true;$('msg').textContent=(d.nombre?d.nombre+': ':'')+(d.estado==='encendido'?'el servidor ya está encendido.':'encendiendo. Esta página avisa cuando esté listo.');wait()
}catch(e){$('msg').className='msg error';$('msg').textContent=e.message}finally{$('go').disabled=false}})
check().then(e=>{if(e==='encendiendo')wait()})
</script></body></html>'''
