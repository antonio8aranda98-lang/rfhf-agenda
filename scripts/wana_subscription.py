"""Public subscription offered on a previously reviewed Wana team page.

DTSTAMP is a generation time, not evidence of federation synchronization. The
read is labelled as a subscription and never establishes a player's licence.
"""
import json
import re
from datetime import datetime,timezone
from urllib.parse import urlparse
from calendaris_fcf import unescape
from sync import ROOT,fixture,normalized,now,MADRID
from wana_calendar import shared_client,safe,BASE,LABEL


def parse(raw,player,scope,at=None):
    if not raw.startswith('BEGIN:VCALENDAR') or len(raw)>2_000_000:raise ValueError('Suscripción deportiva no válida')
    raw=re.sub(r'\r?\n[ \t]','',raw)
    title=re.search(r'^X-WR-CALNAME:(.*)$',raw,re.M)
    if not title or normalized(unescape(title[1]))!=normalized(scope['calendar_name']):raise ValueError('La suscripción no confirma equipo, categoría y filial')
    comp=urlparse(scope['group_source']).path.split('/')[2].replace('-',' ');games=[];year=int(player['season'][:4])
    for block in raw.split('BEGIN:VEVENT')[1:]:
        props={}
        for line in block.split('END:VEVENT',1)[0].splitlines():
            if ':' not in line:continue
            key,value=line.split(':',1);name,*params=key.split(';');props[name]=(params,value.strip())
        if not {'UID','DTSTART','SUMMARY','DESCRIPTION','URL'}<=props.keys():raise ValueError('Evento sin identidad, fecha o competición')
        uid=re.fullmatch(r'partido-(\d+)@wanafutbol.com',props['UID'][1]);link=safe(props['URL'][1],r'/partido/\d+-[a-z0-9-]+')
        if not uid or urlparse(link).path.split('/')[2].split('-')[0]!=uid[1]:raise ValueError('Identificador de evento incoherente')
        summary=unescape(props['SUMMARY'][1]);score=re.fullmatch(r'(.+?) (\d+)-(\d+) (.+)',summary)
        sides=[score[1],score[4]] if score else summary.split(' - ')
        if len(sides)!=2 or normalized(player['team']) not in {normalized(s) for s in sides}:raise ValueError('La suscripción contiene un partido de otro equipo')
        description=normalized(unescape(props['DESCRIPTION'][1]));rnd=re.search(r'JORNADA (\d+)',description)
        if not rnd or not description.startswith(normalized(comp)+' '):raise ValueError('No se confirma competición y jornada en el evento')
        params,start=props['DTSTART'];hour=None;precision='round'
        if re.fullmatch(r'\d{8}',start) and params==['VALUE=DATE']:day=datetime.strptime(start,'%Y%m%d').date()
        elif re.fullmatch(r'\d{8}T\d{6}Z?',start):
            if start.endswith('Z'):dt=datetime.strptime(start,'%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc).astimezone(MADRID)
            elif params==['TZID=Europe/Madrid']:dt=datetime.strptime(start,'%Y%m%dT%H%M%S').replace(tzinfo=MADRID)
            else:raise ValueError('Zona horaria no verificable')
            day=dt.date();hour=dt.strftime('%H:%M');precision='match'
        else:raise ValueError('Fecha de suscripción no válida')
        if not f'{year}-07-01'<=day.isoformat()<=f'{year+1}-07-31':raise ValueError('La suscripción corresponde a otra temporada')
        state=props.get('STATUS',([],''))[1]
        status='cancelled' if state=='CANCELLED' else 'time_pending' if state=='TENTATIVE' else 'finished' if score else 'scheduled' if hour else 'time_pending'
        if state=='TENTATIVE':hour=None
        index=next(i for i,s in enumerate(sides) if normalized(s)==normalized(player['team']));sides[index]=player['team']
        games.append(fixture('catalunya',player,'wana-'+uid[1],*sides,day.isoformat(),hour,link,round=int(rnd[1]),status=status,
            score_home=int(score[2]) if score and status=='finished' else None,score_away=int(score[3]) if score and status=='finished' else None,
            venue=unescape(props.get('LOCATION',([],''))[1]) or None,date_precision=precision,
            home_team_id=player['team_id'] if index==0 else None,away_team_id=player['team_id'] if index==1 else None,
            schedule_provider=LABEL,schedule_evidence_kind='public_subscription',schedule_evidence_at=at or now()))
    if not games or len({m['id'] for m in games})!=len(games):raise ValueError('Suscripción vacía o con eventos repetidos')
    return games


def calendar(shared,player):
    config=json.loads((ROOT/'data/wana-subscriptions.json').read_text());scope=config['teams'].get(str(player.get('team_id')))
    if (player.get('season')!=config['season'] or not scope or normalized(player.get('team'))!=normalized(scope['team']) or
        player.get('source')!=scope['source'] or player.get('wana_group_source')!=scope['group_source']):raise ValueError('No hay una suscripción revisada para este equipo, grupo y temporada')
    url=safe(scope['source'],r'/equipo/[a-z0-9-]+')+'/calendario.ics'
    return parse(shared_client(shared).get(url),player,scope)
