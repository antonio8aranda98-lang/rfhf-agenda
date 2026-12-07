"""Request a server-to-server sports sync. Never handle an OS database credential."""
import json
import os
import urllib.request

URL='https://rfhf-control-antonio.opalescentpaper1.chatgpt.site/api/hundra-sync'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,request,fp,code,msg,headers,newurl):
        return None


def sync(key=None,opener=None):
    key=key if key is not None else os.environ.get('HUNDRA_RFHF_SYNC_KEY','')
    if not key:
        return {'state':'disabled'}
    if not 43<=len(key)<=256 or any(ord(c)<33 or ord(c)>126 for c in key):
        raise ValueError('Configuración de sincronización no válida')
    request=urllib.request.Request(URL,data=b'{}',method='POST',headers={
        'Authorization':'Bearer '+key,'Accept':'application/json','Content-Type':'application/json','User-Agent':'RFHF-Agenda/1.0'})
    with (opener or urllib.request.build_opener(NoRedirect())).open(request,timeout=25) as response:
        if response.url!=URL:
            raise ValueError('Destino de sincronización no válido')
        raw=response.read(4097)
        if len(raw)>4096:raise ValueError('Respuesta demasiado grande')
        result=json.loads(raw)
        if result.get('ok') is not True:raise ValueError('Sincronización incompleta')
    return {'state':'ok','changed':bool(result.get('changed'))}


if __name__=='__main__':
    try:
        result=sync()
        print('Hundra OS: '+{'disabled':'conexión sin activar.','ok':'cartera comprobada.'}[result['state']])
    except Exception:
        # A failed export must never interrupt calendar recovery or print
        # credentials, authorization headers or private OS response bodies.
        print('Hundra OS no está disponible; se conserva la última cartera y se reintentará.')
