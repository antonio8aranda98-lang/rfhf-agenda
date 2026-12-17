"""Reject corrupt publications and write an honest public health summary."""
import json
import os
import re
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FEDERATIONS={'madrid','catalunya','murcia','valencia'}


def validate(feed,roster=None):
    def require(ok,message):
        if not ok:raise ValueError(message)
    require(feed.get('schema_version')==1,'Versión de datos no válida')
    require(bool(re.fullmatch(r'\d{4}-\d{4}',str(feed.get('season')))),'Temporada no válida')
    require(type(feed.get('registry_revision')) is int and feed['registry_revision']>=0,'Revisión de cartera no válida')
    require(isinstance(feed.get('players'),list) and isinstance(feed.get('matches'),list),'Listas de datos no válidas')
    fids=[f.get('id') for f in feed.get('federations',[])]
    require(len(fids)==4 and set(fids)==FEDERATIONS,'Faltan federaciones o hay duplicados')
    ids=[p.get('id') for p in feed['players']]
    require(all(isinstance(x,str) and x for x in ids) and len(ids)==len(set(ids)),'Jugadores duplicados o sin identificador')
    mids=[m.get('id') for m in feed['matches']]
    require(all(isinstance(x,str) and x for x in mids) and len(mids)==len(set(mids)),'Partidos duplicados o sin identificador')
    players={p['id']:p for p in feed['players']}
    for p in feed['players']:
        require(p.get('federation') in FEDERATIONS,'Federación de jugador no válida')
        require(all(isinstance(p.get(k),str) and p[k].strip() for k in ('name','team','collaborator')),'Ficha sin nombre equipo o colaborador')
        for value in (p.get('stats') or {}).values():require(value is None or type(value) is int and value>=0,'Estadística no válida')
    for m in feed['matches']:
        require(m.get('federation') in FEDERATIONS,'Federación de partido no válida')
        require(m.get('season',feed['season'])==feed['season'],'Partido de otra temporada')
        require(all(isinstance(m.get(k),str) and m[k].strip() for k in ('home','away')),'Partido sin equipos')
        require(m.get('status') in {'finished','scheduled','time_pending','postponed','cancelled'},'Estado de partido no válido')
        refs=m.get('player_ids');require(isinstance(refs,list) and refs and len(refs)==len(set(refs)) and all(x in players for x in refs),'Partido asociado a un jugador inexistente')
        require(all(players[x]['federation']==m['federation'] for x in refs),'Partido asociado a otra federación')
        if m.get('date') is not None:datetime.strptime(m['date'],'%Y-%m-%d')
        if m.get('time') is not None:require(bool(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',m['time'])),'Hora no válida')
        for key in ('score_home','score_away'):require(m.get(key) is None or type(m[key]) is int and m[key]>=0,'Resultado no válido')
        require(set(m.get('participation',{}))<=set(refs),'Participación sin jugador del partido')
    if roster is not None:
        active={p['id'] for p in roster['players'] if p.get('active',True)}
        require(set(ids)<=active,'Perfil inactivo publicado')
        require(roster['season']==feed['season'],'Cartera de otra temporada')
    return True


def health(feed,at=None):
    at=at or datetime.now(timezone.utc)
    warnings=[]
    for f in feed['federations']:
        if f.get('fixtures_status') not in ('ok','backup'):warnings.append(f['id']+': calendario pendiente de reconfirmar')
        if f.get('fixtures_status')=='backup':warnings.append(f['id']+': calendario de respaldo; actas oficiales pendientes')
    conflicts=[m['id'] for m in feed['matches'] if m.get('date') and m['date']>at.date().isoformat() and m['status']=='finished' and (m.get('score_home') is None or m.get('score_away') is None)]
    if conflicts:warnings.append('Partidos futuros con estado de acta contradictorio: '+', '.join(conflicts))
    pipeline={key:os.environ.get('RFHF_CYCLE_'+key.upper(),'unknown') for key in ('registry','fixtures','stats')}
    for key,value in pipeline.items():
        if value=='failure':warnings.append(key+': no se completó el paso; se conserva el último dato válido')
    return dict(schema_version=1,checked_at=at.isoformat(timespec='seconds'),feed_generated_at=feed['generated_at'],validation_ok=True,
                status='attention' if warnings else 'ok',pipeline=pipeline,players=len(feed['players']),matches=len(feed['matches']),warnings=warnings,
                federations=[{k:v for k,v in f.items() if k in ('id','fixtures_status','fixtures_checked_at','fixtures_last_success','fixtures_groups_checked','fixtures_groups_total','fixtures_wana_retry_after','retry_after','last_success')} for f in feed['federations']])


def main():
    path=ROOT/'docs/data/feed.json';feed=json.loads(path.read_text());roster=json.loads((ROOT/'data/roster.json').read_text())
    validate(feed,roster)
    result=health(feed)
    target=ROOT/'docs/data/health.json';tmp=target.with_suffix('.tmp');tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');tmp.replace(target)
    print('Integridad correcta:',len(feed['players']),'fichas,',len(feed['matches']),'partidos; avisos:',len(result['warnings']))
    for warning in result['warnings']:print('::warning::'+warning)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as summary:summary.write('Integridad de agenda comprobada.\n\n'+'\n'.join('- '+x for x in result['warnings'])+'\n')


if __name__=='__main__':main()
