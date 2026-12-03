"""Pruebas de la pagina para encender el servidor (deploy/aws/encender/lambda_function.py) con AWS simulado."""
import base64,importlib.util,json,unittest
from pathlib import Path

SPEC=importlib.util.spec_from_file_location('encender',Path(__file__).resolve().parent.parent/'deploy/aws/encender/lambda_function.py')
lam=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(lam)

def fake_token(groups,email='ana@lab.test'):
    part=lambda d:base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip('=')
    return f"{part({'alg':'RS256'})}.{part({'email':email,'name':'Ana','cognito:groups':groups})}.firma"

def aws_error(code,message=''):
    e=Exception(code);e.response={'Error':{'Code':code,'Message':message}};return e

class FakeIdp:
    def __init__(self,groups):self.groups=groups
    def initiate_auth(self,ClientId,AuthFlow,AuthParameters):
        if AuthParameters['PASSWORD']=='Temporal1':return {'ChallengeName':'NEW_PASSWORD_REQUIRED','Session':'s'}
        if AuthParameters['PASSWORD']!='Correcta1':raise aws_error('NotAuthorizedException')
        return {'AuthenticationResult':{'IdToken':fake_token(self.groups)}}
    def respond_to_auth_challenge(self,**kw):return {'AuthenticationResult':{'IdToken':fake_token(self.groups)}}

class FakeEc2:
    def __init__(self,state):self.state=state;self.started=False
    def describe_instances(self,InstanceIds):return {'Reservations':[{'Instances':[{'State':{'Name':self.state}}]}]}
    def start_instances(self,InstanceIds):self.started=True;self.state='pending'

def call(path,body=None,method='POST'):
    event={'rawPath':path,'requestContext':{'http':{'method':method}},'body':json.dumps(body or {})}
    r=lam.handler(event)
    return r['statusCode'],(json.loads(r['body']) if r['headers']['Content-Type'].startswith('application/json') else r['body'])

class PowerPageTests(unittest.TestCase):
    def use(self,groups,state):
        self.ec2=FakeEc2(state);lam._clients.clear();lam._clients.update({'ec2':self.ec2,'cognito-idp':FakeIdp(groups)})

    def test_page_and_status_are_public(self):
        self.use(['admin_lab'],'stopped')
        status,page=call('/',method='GET')
        self.assertEqual(status,200);self.assertIn('Encender ÑawIA',page)
        self.assertEqual(call('/estado')[1]['estado'],'apagado')

    def test_only_lab_admin_with_right_password_starts_it(self):
        self.use(['analista'],'stopped')
        self.assertEqual(call('/encender',{'email':'ana@lab.test','password':'Correcta1'})[0],403)
        self.assertFalse(self.ec2.started)
        self.use(['admin_lab'],'stopped')
        self.assertEqual(call('/encender',{'email':'ana@lab.test','password':'mal'})[0],401)
        self.assertFalse(self.ec2.started)
        status,body=call('/encender',{'email':'ana@lab.test','password':'Correcta1'})
        self.assertEqual((status,body['estado']),(200,'encendiendo'));self.assertTrue(self.ec2.started)

    def test_first_time_password_and_already_running(self):
        self.use(['admin_lab'],'running')
        self.assertEqual(call('/encender',{'email':'ana@lab.test','password':'Temporal1'})[1]['challenge'],'nueva_contrasena')
        status,body=call('/encender',{'email':'ana@lab.test','session':'s','new_password':'NuevaClave1'})
        self.assertEqual((status,body['estado']),(200,'encendido'));self.assertFalse(self.ec2.started)



class DeniedEc2(FakeEc2):
    def start_instances(self,InstanceIds,DryRun=False):
        raise aws_error('UnauthorizedOperation' if not DryRun else 'UnauthorizedOperation')

class AllowedDryRunEc2(FakeEc2):
    def start_instances(self,InstanceIds,DryRun=False):
        if DryRun:raise aws_error('DryRunOperation')
        super().start_instances(InstanceIds)

class PowerBlockedTests(unittest.TestCase):
    def test_clear_message_when_aws_blocks_the_start(self):
        lam._clients.clear();lam._clients.update({'ec2':DeniedEc2('stopped'),'cognito-idp':FakeIdp(['admin_lab'])})
        status,body=call('/encender',{'email':'ana@lab.test','password':'Correcta1'})
        self.assertEqual(status,503);self.assertIn('AWS no permitió encender',body['error'])

    def test_permission_check_only_by_direct_invoke(self):
        lam._clients.clear();lam._clients.update({'ec2':DeniedEc2('stopped')})
        self.assertEqual(lam.handler({'prueba':'permiso'}),{'encender_permitido':False,'codigo':'UnauthorizedOperation'})
        lam._clients.update({'ec2':AllowedDryRunEc2('stopped')})
        self.assertTrue(lam.handler({'prueba':'permiso'})['encender_permitido'])
        # Por la URL publica (con requestContext) no existe esa prueba
        self.assertEqual(call('/',{'prueba':'permiso'},method='POST')[0],404)
if __name__=='__main__':unittest.main(verbosity=2)
