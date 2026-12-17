"""Public subscription offered on a previously reviewed Wana team page.

DTSTAMP is a generation time, not evidence of federation synchronization. The
read is labelled as a subscription and never establishes a player's licence.
"""
import json
import re
import time
from datetime import datetime,timezone,timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse
from urllib.error import HTTPError
from calendaris_fcf import unescape
from sync import ROOT,fixture,normalized,now,MADRID
from wana_calendar import shared_client,safe,BASE,LABEL


def remembered_pause(shared):
    if not hasattr(shared,'_wana_subscription_retry_after'):
        deadlines=[];best=None;best_access=None
        for path in (ROOT/'docs/data/feed.json',ROOT/'docs/data/registry-status.json'):
            try:
                data=json.loads(path.read_text())
                federation=next((f for f in data.get('federations',[]) if f['id']=='catalunya'),{})
                value=data.get('wana_retry_after') if path.name=='registry-status.json' else federation.get('fixtures_wana_retry_after')
                access=data.get('wana_access_status') if path.name=='registry-status.json' else federation.get('fixtures_wana_access_status')
                if value:
                    stamp=datetime.fromisoformat(value)
                    if stamp.tzinfo:
                        deadlines.append(stamp)
                        if best is None or stamp>best:best=stamp;best_access=access
            except (OSError,ValueError,TypeError,KeyError):pass
        shared._wana_subscription_retry_after=max(deadlines).isoformat() if deadlines else None
        if best_access:shared._wana_access_status=best_access
    value=shared._wana_subscription_retry_after
    return datetime.fromisoformat(value) if value else None


def retry_deadline(error):
    value=error.headers.get('Retry-After','').strip()
    if not value:return None
    try:
        stamp=datetime.now(timezone.utc)+timedelta(seconds=int(value)) if value.isdigit() else parsedate_to_datetime(value)
        return (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except (TypeError,ValueError,OverflowError):return None


def remembered_calendar_pauses(shared):
    if not hasattr(shared,'_wana_subscription_pauses'):
        deadlines={}
        for path in (ROOT/'docs/data/feed.json',ROOT/'docs/data/registry-status.json'):
            try:
                data=json.loads(path.read_text())
                values=data.get('wana_subscription_pauses',{}) if path.name=='registry-status.json' else next((f.get('fixtures_wana_subscription_pauses',{}) for f in data.get('federations',[]) if f['id']=='catalunya'),{})
                for url,value in values.items():
                    safe(url.removesuffix('/calendario.ics'),r'/equipo/[a-z0-9-]+')
                    stamp=datetime.fromisoformat(value)
                    if stamp.tzinfo and (url not in deadlines or stamp>datetime.fromisoformat(deadlines[url])):deadlines[url]=value
            except (OSError,ValueError,TypeError,KeyError,AttributeError):pass
        shared._wana_subscription_pauses=deadlines
    return shared._wana_subscription_pauses


def public_subscription(shared,url):
    pause=remembered_pause(shared)
    if pause and pause>datetime.now(timezone.utc):
        shared._wana_subscription_denied=True
        raise ValueError('Suscripciones pausadas hasta '+pause.isoformat()+'; se respetará la espera entre ejecuciones')
    if getattr(shared,'_wana_subscription_denied',False):raise ValueError('El editor ha limitado las suscripciones; se reintentará más adelante')
    pauses=remembered_calendar_pauses(shared)
    if url in pauses and datetime.fromisoformat(pauses[url])>datetime.now(timezone.utc):
        raise ValueError('Este calendario de respaldo está pausado hasta '+pauses[url]+'; los demás mantienen su revisión')
    client=shared_client(shared)
    for attempt in range(2):
        if url not in client.cache:time.sleep(max(0,3-(time.monotonic()-client.last_request)))
        try:
            result=client.get(url);pauses.pop(url,None)
            if result.startswith('BEGIN:VCALENDAR'):shared._wana_access_status='available'
            return result
        except HTTPError as error:
            deadline=retry_deadline(error)
            if deadline:
                if error.code==503:pauses[url]=deadline.isoformat()
                else:shared._wana_subscription_retry_after=deadline.isoformat()
            if error.code in (401,403,429):shared._wana_subscription_denied=True
            if error.code!=503:raise
            body=error.read(8192) if getattr(error,'fp',None) else b''
            visible=re.sub(br'\s+',b' ',re.sub(br'<[^>]+>',b' ',body))
            if re.search(br'cf-chl-|/cdn-cgi/challenge-platform/|checking your browser|verify you are human|request blocked|access denied|<title>\s*just a moment|enable javascript and cookies',body,re.I) or re.search(br'comprobando tu navegador|comprobamos tu navegador|no se ha podido comprobar tu navegador|activa javascript',visible,re.I):
                shared._wana_subscription_denied=True
                shared._wana_access_status='verification_required'
                if deadline:shared._wana_subscription_retry_after=deadline.isoformat()
                if getattr(error,'fp',None):error.close()
                raise ValueError('El editor solicita una verificación; no se repite la consulta') from error
            if attempt:raise
            delay=max(0,(deadline-datetime.now(timezone.utc)).total_seconds()) if deadline else 5
            if delay>10:
                if getattr(error,'fp',None):error.close()
                raise ValueError('Este calendario solicita una pausa hasta '+deadline.isoformat()+'; los demás mantienen su revisión') from error
            if getattr(error,'fp',None):error.close()
            time.sleep(delay)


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
    return parse(public_subscription(shared,url),player,scope)


def canonical_scope(player,config=None):
    config=config or json.loads((ROOT/'data/wana-subscriptions.json').read_text())
    scope=config.get('canonical_teams',{}).get(str(player.get('team_id')))
    if (player.get('federation')!='catalunya' or player.get('season')!=config['season'] or not scope or
        str(player.get('group_id'))!=scope['group_id'] or normalized(player.get('team'))!=normalized(scope['team'])):
        return None
    return scope


def canonical_calendar(shared,player):
    """Use a reviewed public subscription, retaining the existing team identity.

    The team page and its offered webcal link were reviewed together. The ICS
    confirms the team/category/season; the group mapping is that reviewed scope,
    not a live group field claimed to be present in the ICS.
    """
    config=json.loads((ROOT/'data/wana-subscriptions.json').read_text());scope=canonical_scope(player,config)
    if not scope:raise ValueError('No hay suscripción revisada para este equipo, grupo y temporada')
    url=safe(scope['source'],r'/equipo/[a-z0-9-]+')+'/calendario.ics'
    games=parse(public_subscription(shared,url),{**player,'team':scope['public_team']},scope)
    known={normalized(s['public_team']):(key,s['team']) for key,s in config['canonical_teams'].items() if s['group_id']==scope['group_id']}
    for game in games:
        for side in ('home','away'):
            if normalized(game[side]) in known:game[side+'_team_id'],game[side]=known[normalized(game[side])]
        game['official_source']=player.get('team_source') or player.get('source')
        game['schedule_scope_reviewed_at']=config['reviewed_at']
    return games
