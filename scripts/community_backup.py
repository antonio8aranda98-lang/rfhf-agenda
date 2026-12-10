"""Independent, labelled public FFCV coverage. Never bypass federation access.

El Balón publishes the same numeric team/group references. Require the exact
team, season and group before associating its calendar with a followed player.
Only sporting fields are extracted; no contacts, private APIs or login state.
"""
import re
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs, urljoin
from bs4 import BeautifulSoup
from sync import Client, normalized, fixture, now, new_stats
from categories import team_category, verify_category

BASE='https://www.elbalondelacomunitat.es'
LABEL='El Balón de la Comunitat'
MONTHS={'ene':1,'feb':2,'mar':3,'abr':4,'may':5,'jun':6,'jul':7,'ago':8,'sept':9,'sep':9,'oct':10,'nov':11,'dic':12}


def client_for(shared):
    if not hasattr(shared,'_community_backup'):shared._community_backup=Client(BASE)
    return shared._community_backup


def season_page(soup,season):
    short=season[:4]+'/'+season[-2:]
    if not soup.title or short not in soup.title.get_text():raise ValueError('El respaldo no confirma la temporada solicitada')


def header(soup,season):
    season_page(soup,season)
    h=soup.select_one('h1')
    if not h:raise ValueError('El respaldo no identifica el equipo')
    name=h.get_text(' ',strip=True).removeprefix('Partidos de ')
    groups=[]
    for a in soup.select('a[href]'):
        m=re.fullmatch(r'/competicion/(\d+)/grupo/(\d+)/clasificacion',a['href'])
        if m:groups.append((m[1],m[2]))
    if len(set(groups))!=1:raise ValueError('El respaldo no identifica una única competición y grupo')
    return name,*groups[0]


def parse_calendar(raw,player,at=None):
    soup=BeautifulSoup(raw,'html.parser');team,competition,group=header(soup,player['season'])
    if normalized(team)!=normalized(player['team']):raise ValueError('El respaldo corresponde a otro equipo o filial')
    if (str(player['competition_id']),str(player['group_id']))!=(competition,group):raise ValueError('El respaldo corresponde a otra competición o grupo')
    stamp=at or now();year=int(player['season'][:4]);matches=[]
    for row in soup.select('li'):
        spans=row.find_all('span',recursive=False)
        if len(spans)<4 or not re.fullmatch(r'Jornada\s+\d+',spans[0].get_text(' ',strip=True)):continue
        opponent=row.select_one('a[href^="/equipo/"]')
        if not opponent:continue
        code=re.fullmatch(r'/equipo/(\d+)',opponent['href'])
        if not code:raise ValueError('El respaldo no identifica el equipo contrario')
        date_text=spans[1].get_text(' ',strip=True).lower()
        date=re.search(r'\b(\d{1,2})\s+([a-z]+)',date_text)
        if not date or date[2] not in MONTHS:raise ValueError('El respaldo no confirma la fecha de partido')
        month=MONTHS[date[2]];day=datetime(year if month>=7 else year+1,month,int(date[1])).date().isoformat()
        side=spans[2].get('title')
        if side not in ('En casa','Fuera'):raise ValueError('El respaldo no identifica local y visitante')
        clone=BeautifulSoup(str(opponent),'html.parser')
        for hidden in clone.select('.sr-only'):hidden.decompose()
        rival=clone.get_text(' ',strip=True)
        home,away=(team,rival) if side=='En casa' else (rival,team)
        home_id,away_id=(str(player['team_id']),code[1]) if side=='En casa' else (code[1],str(player['team_id']))
        rnd=int(re.search(r'\d+',spans[0].get_text())[0]);score_node=spans[3] if spans[3].name=='span' else spans[-2]
        # In the current public markup, opponent is the fourth direct child
        # and the result/time is the following span (span index 3).
        text=score_node.get_text(' ',strip=True);clock=re.search(r'\b([01]?\d|2[0-3]):([0-5]\d)\b',text)
        hour=f'{int(clock[1]):02}:{clock[2]}' if clock else None
        finished='Finalizado' in text
        scores=[int(x.get_text(strip=True)) for x in score_node.select('.scoreboard-figure') if x.get_text(strip=True).isdigit()]
        if finished and len(scores)!=2:raise ValueError('El respaldo no confirma el resultado')
        act=row.select_one('a[href^="/acta/"]');act_id=re.match(r'/acta/(\d+)',act['href']) if act else None
        key=act_id[1] if act_id else 'backup-'+str(player['team_id'])+'-'+str(rnd)
        status='finished' if finished else 'postponed' if 'aplaz' in text.lower() else 'cancelled' if 'suspend' in text.lower() else 'scheduled' if hour else 'time_pending'
        matches.append(fixture('valencia',player,key,home,away,day,hour,BASE+'/equipo/'+str(player['team_id'])+'/partidos',
            round=rnd,status=status,home_team_id=home_id,away_team_id=away_id,
            score_home=scores[0] if finished else None,score_away=scores[1] if finished else None,
            schedule_provider=LABEL,schedule_evidence_at=stamp,schedule_evidence_kind='public_page',official_source=player.get('source')))
    if not matches or len({m['round'] for m in matches})!=len(matches):raise ValueError('Calendario de respaldo vacío o con jornadas duplicadas')
    # A venue is published for the imminent fixture in the page's summary.
    heading=next((x for x in soup.select('h2,h3,p') if 'Próximo partido' in x.get_text(' ',strip=True)),None)
    if heading:
        box=heading.parent
        for _ in range(3):
            if box and box.select_one('a[href^="/equipo/"]'):break
            box=box.parent if box else None
        if box:
            text=box.get_text(' ',strip=True)
            venue=next((x.get_text(' ',strip=True) for x in box.select('p') if re.search(r'Campo|Camp |Polideport|Instalac|Ciudad Deport',x.get_text())),None)
            r=re.search(r'Jornada\s+(\d+)',text)
            if venue and r:
                for m in matches:
                    if m['round']==int(r[1]):m['venue']=venue
    return matches


def calendar(shared,player):
    return parse_calendar(client_for(shared).get(BASE+'/equipo/'+str(player['team_id'])+'/partidos'),player)


def resolve(request,roster,shared):
    from registry import official_url,name_key
    url=official_url(request['source'],'valencia');team_id=parse_qs(url.query).get('cod_equipo',[''])[0]
    if not team_id.isdigit():raise ValueError('El equipo no tiene identificador público FFCV')
    client=client_for(shared);soup=BeautifulSoup(client.get(BASE+'/equipo/'+team_id),'html.parser');season_page(soup,roster['season'])
    h=soup.select_one('h1')
    if not h:raise ValueError('El respaldo no identifica el equipo')
    people=[]
    for a in soup.select('main a[href^="/jugador/"]'):
        title=a.select_one('h3,h4,strong,span.flex-1')
        if title and name_key(title.get_text(' ',strip=True))==name_key(request['name']):people.append((a['href'],title.get_text(' ',strip=True)))
    if len(set(people))!=1:raise ValueError('El respaldo no confirma un único jugador con ese nombre completo en la plantilla')
    href,official=people[0];code=re.fullmatch(r'/jugador/(\d+)',href)
    if not code:raise ValueError('El respaldo no confirma el identificador de jugador')
    games_raw=client.get(BASE+'/equipo/'+team_id+'/partidos');team,comp,group=header(BeautifulSoup(games_raw,'html.parser'),roster['season'])
    if normalized(team)!=normalized(h.get_text(' ',strip=True)):raise ValueError('La plantilla y calendario de respaldo son de equipos distintos')
    category=team_category(soup.title.get_text());duration=verify_category(request.get('age_category'),category)
    label=soup.title.get_text().split(' — ',1)[-1].split(' 20',1)[0]
    result={**{k:request[k] for k in ('name','federation','collaborator','age_category') if request.get(k)},'id':'backup-'+code[1],
        'team':team,'team_id':team_id,'player_id':code[1],'official_name':official,'source':request['source'],
        'team_source':request['source'],'competition_id':comp,'group_id':group,'season_id':'',
        'competition_label':label,'team_age_category':category,'match_duration':duration,'active':True,
        'identity_provider':LABEL,'identity_source':BASE+href,'registration_status':'backup_verified'}
    # Numerical season is confirmed by the public act links, never hard-coded.
    seasons={parse_qs(urlparse(a['href']).query).get('temporada',[''])[0] for a in BeautifulSoup(games_raw,'html.parser').select('a[href^="/acta/"]')}
    seasons={x for x in seasons if x.isdigit()}
    if len(seasons)!=1:raise ValueError('El respaldo no confirma una única temporada de competición')
    result['season_id']=next(iter(seasons));parse_calendar(games_raw,{**result,'season':roster['season']})
    return result
