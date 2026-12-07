"""Request a server-to-server sports sync. Never handle an OS database credential."""
import json
import os
import urllib.request

URL='https://rfhf-control-antonio.opalescentpaper1.chatgpt.site/api/hundra-sync'
EXPORT_URL='https://app.hundraos.com/api/integrations/rfhf'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,request,fp,code,msg,headers,newurl):
        return None


def sync(key=None,opener=None):
    key=key if key is not None else os.environ.get('HUNDRA_RFHF_SYNC_KEY','')
    if not key:
        return {'state':'disabled'}
    if not 43<=len(key)<=256 or any(ord(c)<33 or ord(c)>126 for c in key):
        raise ValueError('Configuración de sincronización no válida')
    transport=opener or urllib.request.build_opener(NoRedirect())
    # Render performs this read: OS deliberately rejects cross-Worker traffic.
    # Fixed destinations and no redirects keep the credential at its two owners.
    export=urllib.request.Request(EXPORT_URL,headers={'Authorization':'Bearer '+key,'Accept':'application/json','User-Agent':'RFHF-Agenda/1.0'})
    with transport.open(export,timeout=12) as response:
        if response.url!=EXPORT_URL:raise ValueError('Origen deportivo no válido')
        raw=response.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError('Exportación demasiado grande')
        snapshot=json.loads(raw)
        if not isinstance(snapshot,dict) or snapshot.get('complete') is not True or snapshot.get('schema_version')!=1:
            raise ValueError('Exportación incompleta')
    request=urllib.request.Request(URL,data=json.dumps({'snapshot':snapshot},ensure_ascii=False).encode(),method='POST',headers={
        'Authorization':'Bearer '+key,'Accept':'application/json','Content-Type':'application/json','User-Agent':'RFHF-Agenda/1.0'})
    with transport.open(request,timeout=12) as response:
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
