"""Independent public Catalan team calendars, without claiming player membership."""
import json
import re
from datetime import datetime,timedelta
from urllib.parse import urlencode,urlparse
from bs4 import BeautifulSoup
from sync import Client,normalized,fixture,now,MADRID
from categories import team_category,verify_category

BASE='https://wanafutbol.com'
LABEL='WanaFutbol'
MONTHS={'ene':1,'feb':2,'mar':3,'abr':4,'may':5,'jun':6,'jul':7,'ago':8,'sep':9,'sept':9,'oct':10,'nov':11,'dic':12}


def shared_client(shared):
    from wana_subscription import remembered_pause
    from datetime import timezone
    pause=remembered_pause(shared)
    if getattr(shared,'_wana_subscription_denied',False) or pause and pause>datetime.now(timezone.utc):
        raise ValueError('El editor mantiene pausadas las consultas públicas; se respetará la espera')
    if not hasattr(shared,'_wana'):shared._wana=Client(BASE)
    return shared._wana


def safe(url,path):
    u=urlparse(url)
    if u.scheme!='https' or u.netloc!='wanafutbol.com' or u.query or u.fragment or not re.fullmatch(path,u.path):raise ValueError('Enlace de respaldo no permitido')
    return url


def current_team(raw,url,season):
    soup=BeautifulSoup(raw,'html.parser')
    active=[a for a in soup.select('a.dropdown-item.active') if season in a.get_text() and a.get('href')==url]
    if len(active)!=1:raise ValueError('El respaldo no confirma la temporada actual')
    heading=soup.select_one('.fb-ficha-equipo__texto h1')
    comp=soup.select_one('.fb-ficha-equipo__texto a[href*="/competicion/"]')
    if not heading or not comp:raise ValueError('El respaldo no confirma equipo y competición')
    clone=BeautifulSoup(str(heading),'html.parser')
    for sub in clone.select('.fb-subtitulo'):sub.decompose()
    name=clone.get_text(' ',strip=True)
    safe(comp['href'],r'/competicion/[a-z0-9-]+/[a-z0-9-]+')
    ids=set()
    for row in soup.select('.fb-partido[data-equipos]'):
        codes=row['data-equipos'].split();sides=row.select('a.fb-equipo')
        if len(codes)!=2 or len(sides)!=2:continue
        for i,a in enumerate(sides):
            if a.get('href')==url and codes[i].isdigit():ids.add(codes[i])
    if len(ids)!=1:raise ValueError('El respaldo no identifica un equipo único')
    return soup,name,'wana-'+next(iter(ids)),comp['href'],comp.get_text(' ',strip=True)


def calendar(shared,player,today=None):
    client=shared_client(shared);url=safe(player['source'],r'/equipo/[a-z0-9-]+')
    soup,name,team_id,group,label=current_team(client.get(url),url,player['season'])
    if (normalized(name),team_id,group)!=(normalized(player['team']),player['team_id'],player['wana_group_source']):raise ValueError('El calendario de respaldo cambió de equipo o grupo')
    today=today or datetime.now(MADRID).date();year=int(player['season'][:4]);links=[]
    for a in soup.select('a.fb-marcador--hora[href]'):
        text=a.get_text(' ',strip=True).lower();date=re.search(r'\b(\d{1,2})\s+([a-z]+)',text)
        if not date or date[2] not in MONTHS:continue
        month=MONTHS[date[2]];day=datetime(year if month>=7 else year+1,month,int(date[1])).date()
        if today-timedelta(days=2)<=day<=today+timedelta(days=14):links.append(safe(a['href'],r'/partido/\d+-[a-z0-9-]+'))
    if len(set(links))>4:raise ValueError('Hay demasiados partidos próximos en el respaldo')
    matches=[]
    for link in dict.fromkeys(links):
        page=BeautifulSoup(client.get(link),'html.parser');events=[]
        for script in page.select('script[type="application/ld+json"]'):
            try:obj=json.loads(script.get_text())
            except ValueError:continue
            if isinstance(obj,dict) and obj.get('@type')=='SportsEvent':events.append(obj)
        if len(events)!=1:raise ValueError('No se confirma un evento deportivo único')
        e=events[0];dt=datetime.fromisoformat(e['startDate'])
        if not dt.tzinfo:raise ValueError('El respaldo no indica zona horaria')
        dt=dt.astimezone(MADRID);h,a=e.get('homeTeam',{}),e.get('awayTeam',{})
        if url not in (h.get('url'),a.get('url')) or e.get('organizer',{}).get('name')!='Federació Catalana de Futbol':raise ValueError('El partido no corresponde al equipo y federación seguidos')
        if not f'{year}-07-01'<=dt.date().isoformat()<=f'{year+1}-07-31':raise ValueError('Partido de otra temporada')
        rnd=re.search(r'jornada\s+(\d+)',e.get('description',''),re.I)
        if not rnd or normalized(label) not in normalized(e.get('description','')):raise ValueError('El partido no confirma competición, grupo y jornada')
        state=e.get('eventStatus');status='scheduled' if state=='https://schema.org/EventScheduled' else 'postponed' if state=='https://schema.org/EventPostponed' else 'cancelled' if state=='https://schema.org/EventCancelled' else None
        if not status:raise ValueError('Estado de partido no admitido')
        key=urlparse(link).path.split('/')[2].split('-')[0]
        matches.append(fixture('catalunya',player,'wana-'+key,h['name'],a['name'],dt.date().isoformat(),dt.strftime('%H:%M'),link,
            status=status,round=int(rnd[1]),venue=e.get('location',{}).get('name'),locality=e.get('location',{}).get('address',{}).get('addressLocality'),
            home_team_id=team_id if h.get('url')==url else None,away_team_id=team_id if a.get('url')==url else None,
            schedule_provider=LABEL,schedule_evidence_at=now(),schedule_evidence_kind='public_page'))
    if not matches:raise ValueError('No hay partidos próximos verificables en el respaldo')
    return matches


def resolve_team(entry,roster,shared):
    from team_discovery import hints,club_matches,eligible
    club,_,_=hints(entry);client=shared_client(shared)
    soup=BeautifulSoup(client.get(BASE+'/buscar?'+urlencode({'q':club,'federacion':''})),'html.parser');clubs=[]
    for a in soup.select('a[href]'):
        if a['href'].startswith(BASE+'/club/') and club_matches(club,a.get_text(' ',strip=True)):clubs.append(safe(a['href'],r'/club/[a-z0-9-]+'))
    if len(set(clubs))!=1:raise ValueError('El respaldo no identifica un club único')
    page=BeautifulSoup(client.get(clubs[0]),'html.parser');teams=[]
    club_slug=urlparse(clubs[0]).path.rsplit('/',1)[1]
    for a in page.select('a[href]'):
        if not a['href'].startswith(BASE+'/equipo/'+club_slug+'-'):continue
        source=safe(a['href'],r'/equipo/[a-z0-9-]+')
        candidate={'team':club,'label':a.get_text(' ',strip=True)+' '+urlparse(source).path.replace('-',' ')}
        if eligible(entry,candidate):teams.append(source)
    if len(set(teams))!=1:raise ValueError('El respaldo no identifica un único equipo con la categoría y filial solicitados')
    source=teams[0];_,name,team_id,group,label=current_team(client.get(source),source,roster['season'])
    if not club_matches(club,name):raise ValueError('El respaldo es de otro club')
    category=team_category(label);duration=verify_category(entry.get('age_category'),category)
    result={**{k:entry[k] for k in ('name','federation','collaborator','age_category') if entry.get(k)},'source':source,'team_source':source,
            'team':name,'team_id':team_id,'competition_id':'wana-'+urlparse(group).path.split('/')[2],'group_id':'wana-'+urlparse(group).path.split('/')[3],
            'wana_group_source':group,'season_id':roster['season'],'competition_label':label,'team_age_category':category,'match_duration':duration,
            'registration_status':'pending','calendar_provider':LABEL,'discovered_team_source':source,'active':True}
    calendar(shared,{**result,'id':entry['id'],'season':roster['season']})
    return result
