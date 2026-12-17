"""Reviewed, labelled public Catalan calendars. No licences or individual stats.

Match links, active competition and selected season must agree. Secondary hours
are evidence of what this publisher currently displays, never official status.
"""
import json
import re
import time
import urllib.request
import http.cookiejar
from urllib.error import HTTPError
from urllib.parse import urljoin,urlparse,quote,unquote
from datetime import datetime,timedelta
from bs4 import BeautifulSoup
import sync
from sync import ROOT,Client,normalized,fixture,now,MADRID
from categories import verify_category

BASE='https://www.lapreferente.com'
LABEL='LaPreferente'
MONTHS={v:i+1 for i,v in enumerate(['ENERO','FEBRERO','MARZO','ABRIL','MAYO','JUNIO','JULIO','AGOSTO','SEPTIEMBRE','OCTUBRE','NOVIEMBRE','DICIEMBRE'])}


def safe_url(value):
    u=urlparse(urljoin(BASE+'/',value));path=unquote(u.path)
    if (u.scheme!='https' or u.hostname!='www.lapreferente.com' or u.username or u.password or u.port not in (None,443) or u.query or u.fragment or len(value)>700 or
        not re.fullmatch(r'/(?:C\d+-9/[a-z0-9-]+/calendario\.html|P\d+C\d+-9/\d{4}-\d{4}/[^/]+)',path) or '..' in path or '\\' in path):
        raise ValueError('Enlace fuera del calendario público permitido')
    return BASE+quote(path,safe='/,-')


class SamePublisher(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,request,fp,code,msg,headers,newurl):
        u=urlparse(newurl)
        if u.scheme!='https' or u.hostname!='www.lapreferente.com' or u.username or u.password or u.port not in (None,443):
            raise ValueError('El respaldo redirige fuera de su calendario público')
        return super().redirect_request(request,fp,code,msg,headers,newurl)


def public_page(shared,url):
    url=safe_url(url)
    if not hasattr(shared,'_lapreferente'):
        client=shared._lapreferente=Client(BASE)
        headers=client.opener.addheaders
        client.opener=urllib.request.build_opener(SamePublisher(),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        client.opener.addheaders=headers
    client=shared._lapreferente
    if getattr(client,'denied',False):raise ValueError('El respaldo ha limitado esta consulta; se reintentará más adelante')
    if url not in client.cache:
        if sync.REQUEST_GUARD:sync.REQUEST_GUARD()
        time.sleep(max(0,2-(time.monotonic()-client.last_request)))
    try:return client.get(url)
    except HTTPError as error:
        if error.code in (401,403,429):client.denied=True
        raise


def configuration():
    return json.loads((ROOT/'data/lapreferente-fcf.json').read_text())


def club_logo(cell):
    node=cell.select_one('img[src]')
    if not node:return None
    url=urljoin(BASE+'/',node['src']);u=urlparse(url)
    if u.scheme=='https' and u.hostname=='www.lapreferente.com' and not u.username and not u.password and u.port in (None,443) and re.fullmatch(r'/imagenes/escudos/(?:thumbs/)?escudo-\d+\.(?:png|jpg|gif)',u.path):return url
    return None


def reviewed_scope(player,config=None):
    config=config or configuration()
    if player.get('federation')!='catalunya' or player.get('season')!=config['season']:raise ValueError('Respaldo de otra federación o temporada')
    if player.get('calendar_provider')==LABEL:
        key=player.get('lapreferente_key','')
        official=key.startswith('fcf:')
        scope=config['teams'].get(key[4:]) if official else config['requested'].get(key)
        valid=scope and (str(player.get('team_id'))==key[4:] and str(player.get('group_id'))==str(scope['group_id']) if official else player.get('team_id')=='lp-'+scope['lp_team_id'] and player.get('group_id')=='lp-'+scope['lp_competition_id'])
    else:
        scope=config['teams'].get(str(player.get('team_id')))
        valid=scope and str(player.get('group_id'))==str(scope['group_id'])
    if not valid or normalized(player.get('team'))!=normalized(scope['team']):raise ValueError('No hay un ámbito de respaldo revisado para este equipo y grupo')
    return scope


def validate_context(soup,player,scope):
    years=player['season'].replace('-','')
    if not any(o.get('value')==years for o in soup.select('select option[selected]')):raise ValueError('El respaldo no confirma la temporada actual')
    options=soup.select('select[name="grupo"] option[selected]')
    comp=scope['lp_competition_id']
    if len(options)!=1 or not re.match(r'C'+re.escape(comp)+r'-9/',options[0].get('value','')):raise ValueError('El respaldo muestra otra competición')
    category=soup.select_one('select[name="cat_grupos"] option[selected]')
    wanted={'senior':'1','juvenil':'2','cadete':'3','infantil':'4'}[scope['category']]
    if not category or category.get('value')!=wanted:raise ValueError('El respaldo muestra otra categoría')
    label=options[0].get_text(' ',strip=True)+' '+category.get_text(' ',strip=True)
    if normalized(label)!=normalized(scope['competition_label']):raise ValueError('El respaldo no confirma el nombre y grupo de la competición')


def parse_calendar(raw,player,scope,config=None,stamp=None):
    config=config or configuration();stamp=stamp or now();soup=BeautifulSoup(raw,'html.parser');validate_context(soup,player,scope)
    comp=scope['lp_competition_id'];target=normalized(scope['lp_team'])
    identity={a.get_text(' ',strip=True) for a in soup.select('a[href]') if re.match(r'E'+re.escape(scope['lp_team_id'])+'C'+re.escape(comp)+r'(?:-|/|$)',a['href']) and a.get_text(' ',strip=True)}
    if {normalized(x) for x in identity}!={target}:raise ValueError('El respaldo no confirma el identificador y nombre del equipo')
    known={normalized(scope['lp_team']):(player['team_id'],player['team'])}
    for key,other in config['teams'].items():
        if other['lp_competition_id']==comp and str(other['group_id'])==str(player.get('group_id')):known[normalized(other['lp_team'])]=(key,other['team'])
    if player.get('calendar_provider')==LABEL:
        for other in config['requested'].values():
            if other['lp_competition_id']==comp:known[normalized(other['lp_team'])]=('lp-'+other['lp_team_id'],other['team'])
    games={}
    for panel in soup.select('table[id^="panelResultados"]'):
        match=re.fullmatch(r'panelResultados'+re.escape(comp)+r'-(\d+)',panel.get('id',''))
        header=panel.find('th')
        date=re.search(r'JORNADA\s+(\d+)\s*-\s*(\d{1,2}/\d{1,2}/\d{4})',header.get_text(' ',strip=True) if header else '',re.I)
        if not match or not date or match[1]!=date[1]:continue
        base=datetime.strptime(date[2],'%d/%m/%Y').date();number=int(match[1])
        for row in panel.select('tr[onclick]'):
            if row.find_parent('table',id=re.compile(r'^panelResultados\d+-\d+$')) is not panel:continue
            cells=row.find_all('td',recursive=False)
            if len(cells)!=3:continue
            home,away=cells[0].get_text(' ',strip=True),cells[2].get_text(' ',strip=True)
            if target not in (normalized(home),normalized(away)):continue
            link=re.fullmatch(r"window.location='(P(\d+)C"+re.escape(comp)+r"-9/"+re.escape(player['season'])+r"/(?:\\'|[^'])+)'",row.get('onclick',''))
            if not link:raise ValueError('El partido no confirma competición y temporada en su enlace')
            source=safe_url(link[1].replace("\\'","'"));value=cells[1].get_text(' ',strip=True);clock=re.fullmatch(r'([LMXJVSD])-(\d{1,2}:\d{2})',value)
            score=re.fullmatch(r'(\d+)\s*-\s*(\d+)',value);day=base;hour=None;precision='round'
            if clock and clock[1] in 'SD' and clock[2]!='00:00':
                week=base-timedelta(days=base.weekday());day=week+timedelta(days=5 if clock[1]=='S' else 6)
                hour=datetime.strptime(clock[2],'%H:%M').strftime('%H:%M');precision='match'
            year=int(player['season'][:4])
            if not f'{year}-07-01'<=day.isoformat()<=f'{year+1}-07-31':raise ValueError('Partido fuera de temporada')
            state='finished' if score else 'postponed' if re.search('aplaz|pospuest',value,re.I) else 'cancelled' if re.search('anulad|cancelad',value,re.I) else 'scheduled' if hour else 'time_pending'
            raw_home,raw_away=home,away;home_id,home=known.get(normalized(home),(None,home));away_id,away=known.get(normalized(away),(None,away))
            game=fixture('catalunya',player,'lp-'+link[2],home,away,day.isoformat(),hour,source,round=number,status=state,
                score_home=int(score[1]) if score else None,score_away=int(score[2]) if score else None,date_precision=precision,
                home_team_id=home_id,away_team_id=away_id,schedule_provider=LABEL,schedule_evidence_kind='public_page',schedule_evidence_at=stamp,
                home_logo=club_logo(cells[0]),away_logo=club_logo(cells[2]),
                official_source=player.get('source'),publisher_home=raw_home,publisher_away=raw_away)
            old=games.get(game['id'])
            if old and any(old.get(k)!=game.get(k) for k in ('date','time','home','away','status')):raise ValueError('El respaldo publica datos contradictorios del mismo partido')
            games[game['id']]=game
    if len(games)<8:raise ValueError('No se confirma un calendario suficiente del equipo')
    return list(games.values())


def parse_detail(raw,game,player,scope):
    soup=BeautifulSoup(raw,'html.parser');validate_context(soup,player,scope)
    title=normalized(soup.title.get_text() if soup.title else '')
    if any(normalized(game['publisher_'+side]) not in title for side in ('home','away')):raise ValueError('La ficha de partido responde para otros equipos')
    text=normalized(soup.get_text(' ',strip=True));detail=text.rsplit('FICHA DEL PARTIDO',1)[-1]
    date=re.search(r'FECHA\s+[A-Z]+\s+(\d{1,2})\s+DE\s+([A-Z]+)\s+DE\s+(\d{4})(?:\s+A\s+LAS\s+(\d{1,2})\s+(\d{2}))?',detail)
    if not date or date[2] not in MONTHS:raise ValueError('La ficha no confirma la fecha del partido')
    day=datetime(int(date[3]),MONTHS[date[2]],int(date[1])).date().isoformat();year=int(player['season'][:4])
    if not f'{year}-07-01'<=day<=f'{year+1}-07-31':raise ValueError('La ficha de partido corresponde a otra temporada')
    game['date']=day;game['time']=f'{int(date[4]):02}:{date[5]}' if date[4] and (date[4],date[5])!=('00','00') else None
    if game['status'] in ('scheduled','time_pending'):game['status']='scheduled' if game['time'] else 'time_pending'
    game['date_precision']='match' if game['time'] else 'round'
    field=soup.find(string=re.compile(r'Estadio:',re.I))
    if field:
        value=field.parent.get_text(' ',strip=True);venue=re.sub(r'^.*?Estadio:\s*','',value,flags=re.I).strip().rstrip('.')
        if 2<len(venue)<250:game['venue']=venue
    return game


def calendar(shared,player,today=None):
    config=configuration();scope=reviewed_scope(player,config);games=parse_calendar(public_page(shared,scope['calendar_source']),player,scope,config)
    today=today or datetime.now(MADRID).date()
    for game in games:
        if today-timedelta(days=2)<=datetime.fromisoformat(game['date']).date()<=today+timedelta(days=14) and game['status']!='finished':
            try:parse_detail(public_page(shared,game['source']),game,player,scope)
            except HTTPError as error:
                if error.code in (401,403,429):break
                if error.code not in (404,500,502,503,504):raise
    return games


def resolve_requested(entry,roster,shared):
    from team_discovery import rank,explicit_category,club_matches,eligible
    config=configuration()
    if entry.get('federation')!='catalunya' or roster['season']!=config['season']:raise ValueError('No se confirma un respaldo para esta vista o temporada')
    candidates=[]
    for key,scope in config['requested'].items():
        exact=scope.get('requested_source') and entry.get('source')==scope['requested_source']
        club=normalized(entry.get('reported_club') or '')
        if not exact and not (club in {normalized(x) for x in scope.get('club_aliases',[])} and rank(entry.get('reported_league',''))==scope.get('requested_rank') and explicit_category(entry.get('reported_squad',''))==scope['category']):continue
        candidates.append((key,scope))
    for key,scope in config['teams'].items():
        direct=bool(scope.get('official_source')) and entry.get('source')==scope['official_source']
        squad=entry.get('reported_squad','');club=entry.get('reported_club','')
        precise=bool(re.search(r'\b[A-H]\s*$',normalized(squad))) and rank(entry.get('reported_league','')) is not None
        if direct or (precise and club_matches(club,scope['team']) and eligible(entry,{'team':scope['team'],'label':scope['competition_label'],'category':scope['category']})):
            candidates.append(('fcf:'+key,scope))
    if len(candidates)!=1:raise ValueError('No hay un calendario alternativo único revisado para el equipo solicitado')
    key,scope=candidates[0];official=key.startswith('fcf:')
    result={**{k:entry[k] for k in ('id','name','federation','collaborator','age_category') if entry.get(k)},'team':scope['team'],
        'team_id':key[4:] if official else 'lp-'+scope['lp_team_id'],'competition_id':None if official else 'lp-'+scope['lp_competition_id'],'group_id':scope['group_id'] if official else 'lp-'+scope['lp_competition_id'],
        'source':scope['calendar_source'],'team_source':entry.get('source') or scope.get('official_source') or scope['calendar_source'],'season_id':roster['season'],
        'competition_label':scope['competition_label'],'team_age_category':scope['category'],'match_duration':verify_category(entry.get('age_category'),scope['category']),
        'calendar_provider':LABEL,'lapreferente_key':key,'registration_status':'pending','discovered_team_source':scope['calendar_source'],'active':True}
    from wana_subscription import canonical_scope,canonical_calendar
    scoped={**result,'season':roster['season']}
    if canonical_scope(scoped):canonical_calendar(shared,scoped)
    else:calendar(shared,scoped)
    return result
