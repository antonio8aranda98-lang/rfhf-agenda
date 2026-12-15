"""Public Calendaris calendars as a labelled backup for reviewed FCF scopes.

No identity or statistics are inferred from a calendar. Provider sync timestamps
are retained separately from our read time; downloading an ICS is not a sync.
"""
import json
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sync import ROOT, Client, fixture, normalized, MADRID
import sync

BASE='https://calendaris.cat'


def reviewed_scope(player, path=None):
    config=json.loads((path or ROOT/'data/calendaris-fcf.json').read_text())
    if player.get('season')!=config['season']:
        raise ValueError('El respaldo no corresponde a la temporada configurada')
    row=config['teams'].get(str(player['team_id']))
    if not row or str(row['group_id'])!=str(player.get('group_id')) or normalized(row['team'])!=normalized(player['team']):
        raise ValueError('No hay un calendario alternativo verificado para ese equipo y grupo')
    return row


def unescape(text):
    return re.sub(r'\\([nN,;\\])',lambda m:'\n' if m[1] in 'nN' else m[1],text)


def parse_calendar(raw, player, scope, upstream, at=None):
    at=at or datetime.now(timezone.utc)
    checked=datetime.fromisoformat(upstream['last_updated'])
    if checked.tzinfo is None:raise ValueError('El respaldo no fecha su sincronización con zona horaria')
    if checked>at+timedelta(minutes=5) or at-checked>timedelta(hours=24):
        raise ValueError('La última sincronización del respaldo está fuera del plazo admitido')
    if str(upstream.get('team_id'))!=str(scope['id']):raise ValueError('El respaldo responde para otro equipo')
    if not raw.startswith('BEGIN:VCALENDAR') or len(raw)>2_000_000:raise ValueError('Calendario alternativo inválido')
    # RFC5545 line unfolding, including escaped names and date-only fixtures.
    raw=re.sub(r'\r?\n[ \t]','',raw)
    matches=[]
    for block in raw.split('BEGIN:VEVENT')[1:]:
        props={}
        for line in block.split('END:VEVENT',1)[0].splitlines():
            if ':' in line:
                key,value=line.split(':',1);name,*params=key.split(';');props[name]=(params,value)
        required={'UID','DTSTART','SUMMARY','DESCRIPTION'}
        if not required<=props.keys():raise ValueError('Faltan datos verificables en el evento alternativo')
        params,start=props['DTSTART'];summary=unescape(props['SUMMARY'][1]).removeprefix('⚽️ ').removeprefix('⚽ ')
        if ' vs ' not in summary:raise ValueError('El respaldo no identifica los dos equipos')
        home,away=summary.split(' vs ',1)
        target=normalized(scope['team'])
        if target not in (normalized(home),normalized(away)):raise ValueError('Evento ajeno al equipo seguido')
        description=unescape(props['DESCRIPTION'][1]);parts=description.split(' | ')
        if len(parts)<3 or normalized(parts[0])!=normalized(scope['competition']) or normalized(parts[1])!=normalized(scope['group']):
            raise ValueError('Competición o grupo distintos en el calendario alternativo')
        rnd=re.fullmatch(r'Jornada (\d+)',parts[2])
        if not rnd:raise ValueError('El calendario alternativo no identifica la jornada')
        if re.fullmatch(r'\d{8}',start):
            day=datetime.strptime(start,'%Y%m%d').date().isoformat();hour=None
        elif re.fullmatch(r'\d{8}T\d{6}Z?',start):
            if start.endswith('Z'):
                dt=datetime.strptime(start,'%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc).astimezone(MADRID)
            elif params==['TZID=Europe/Madrid']:
                dt=datetime.strptime(start,'%Y%m%dT%H%M%S').replace(tzinfo=MADRID)
            else:raise ValueError('Zona horaria del respaldo no admitida')
            day=dt.date().isoformat();hour=dt.strftime('%H:%M')
        else:raise ValueError('Fecha del respaldo no válida')
        year=int(player['season'].split('-')[0])
        if not f'{year}-07-01'<=day<=f'{year+1}-07-31':raise ValueError('Evento de otra temporada')
        uid=props['UID'][1]
        if not re.fullmatch(r'[a-zA-Z0-9@._-]{1,150}',uid):raise ValueError('Identificador alternativo no válido')
        matches.append(fixture('catalunya',player,'calendaris-'+uid,home,away,day,hour,
            BASE+'/equip/fcf/'+str(scope['id']),round=int(rnd[1]),
            venue=unescape(props.get('LOCATION',([],''))[1]) or None,
            home_team_id=player['team_id'] if normalized(home)==target else None,
            away_team_id=player['team_id'] if normalized(away)==target else None,
            schedule_provider='Calendaris.cat',schedule_upstream_checked_at=checked.isoformat(),
            schedule_upstream_pending=bool(upstream.get('needs_refresh')),
            official_source=player['source']))
    if not matches:raise ValueError('El respaldo entrega un calendario vacío')
    if len({(m['round'],normalized(m['home']),normalized(m['away'])) for m in matches})!=len(matches):
        raise ValueError('Eventos duplicados en el respaldo')
    return matches


def calendar(shared, player):
    scope=reviewed_scope(player)
    if not hasattr(shared,'_calendaris'):shared._calendaris=Client(BASE)
    api=shared._calendaris;key='metadata:'+str(scope['id'])
    if key not in api.cache:
        if sync.REQUEST_GUARD:sync.REQUEST_GUARD()
        time.sleep(max(0,2-(time.monotonic()-api.last_request)));api.last_request=time.monotonic()
        # Same public refresh request offered by Calendaris' subscription button.
        req=urllib.request.Request(BASE+'/fcf/request.php',data=json.dumps({'team_id':str(scope['id'])}).encode(),headers={'Content-Type':'application/json'})
        with api.opener.open(req,timeout=20) as response:
            if response.url!=BASE+'/fcf/request.php':raise ValueError('Redirección inesperada del respaldo')
            api.cache[key]=json.loads(response.read(10000))
    metadata=api.cache[key]
    if metadata.get('ok') is not True:raise ValueError('El respaldo no confirma el equipo')
    raw=api.get(BASE+'/fcf/cal/'+str(scope['id']))
    return parse_calendar(raw,player,scope,metadata)
