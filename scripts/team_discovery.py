"""Bounded discovery from public federation directories; identity is verified separately.

No guessed club slugs, search-engine dependency, private APIs or access bypasses.
The requested name must still match an official licence, season and calendar.
"""
import re
from urllib.parse import urljoin, urlparse, parse_qs, urlencode
from urllib.error import HTTPError
from bs4 import BeautifulSoup
from sync import Client, FEDERATIONS, normalized
from categories import team_category, DURATION, ORDER

MAX_TEAMS = 8
MAX_CLUBS = 3
MAX_REQUESTS = 45
STOP = set('C D F U A B S CF CD FC UD AD CE CDE RCD REAL CLUB DE DEL LA EL LOS LES LAS FUTBOL FUTBOLCLUB ATLETICO AGRUPACIO DEPORTIVO DEPORTIVA'.split())


def club_tokens(value):
    return set(normalized(value).split()) - STOP


def club_matches(wanted, actual):
    tokens = club_tokens(wanted)
    return bool(tokens) and tokens <= club_tokens(actual)


def hints(entry):
    parts = str(entry.get('reported_team') or '').split(' · ')
    club = str(entry.get('reported_club') or parts[0]).strip()
    squad = str(entry.get('reported_squad') or '').strip()
    league = str(entry.get('reported_league') or '').strip()
    if not club or re.fullmatch(r'(?:SIN|SENSE) (?:EQUIPOS?|CLUB)|LIBRE|NO TEAM', normalized(club)):
        raise ValueError('Sin equipo indicado en Hundra OS. La búsqueda se iniciará automáticamente cuando tenga club.')
    if not club_tokens(club):
        raise ValueError('Falta un nombre de club suficientemente concreto en Hundra OS para buscar su equipo.')
    return club, squad, league


def rank(value):
    value = normalized(value)
    for token, key in [('SUPERLIGA','superliga'),('HONOR','honor'),('NACIONAL','nacional'),('COMUNITAT','comunitat'),('AUTONOM','autonomica'),('PREFERENT','preferente')]:
        if token in value:return key
    for number, tokens in [(1,('PRIMERA','PRIMER','1 FFCV','1FFCV')),(2,('SEGUNDA','SEGONA','2 FFCV','2FFCV')),(3,('TERCERA','3 FFCV','3FFCV')),(4,('CUARTA','QUARTA'))]:
        if any(t in value for t in tokens):return str(number)
    return None


def explicit_category(value):
    if re.search(r'JUVEN|CADET|INFANT|SENIOR|AFICION|REGIONAL|CATALANA|SUB\s*23', normalized(value)):
        return team_category(value)
    return None


def eligible(entry, candidate):
    _, squad, league = hints(entry)
    label = candidate.get('label', '')
    actual = candidate.get('category') or explicit_category(label)
    requested = explicit_category(squad) or entry.get('age_category')
    if requested and not actual:return False
    if requested and actual and ORDER.get(actual, -1) < ORDER.get(requested, 0):return False
    # Explicit team category takes precedence over the player's age category.
    if explicit_category(squad) and actual and actual != explicit_category(squad):return False
    wanted_rank, actual_rank = rank(league), rank(label)
    if wanted_rank and wanted_rank != actual_rank:return False
    letter = re.search(r'\b([A-H])\s*$', normalized(squad))
    actual_letter = re.search(r'\b([A-H])\s*$', normalized(candidate.get('team', '')))
    if letter and actual_letter and letter[1] != actual_letter[1]:return False
    return True


def safe_link(base, href, fid, path_pattern):
    url = urljoin(base, str(href))
    u = urlparse(url)
    host = urlparse(FEDERATIONS[fid][2]).hostname
    if u.scheme != 'https' or u.hostname != host or u.port not in (None,443) or u.username or u.password or u.fragment or not re.fullmatch(path_pattern,u.path):
        raise ValueError('El directorio devuelve un enlace fuera de la federación; no se utiliza.')
    return url


class SearchClient:
    """Share the runner's cookies/cache/rate limit and bound a single lookup."""
    def __init__(self, client):self.client=client;self.count=0;self.blocked=bool(getattr(client,'_discovery_blocked',False))
    def get(self, url, headers=None):
        if self.blocked:raise ValueError('La federación ha bloqueado la consulta. Se reintentará automáticamente más adelante.')
        if url not in self.client.cache:
            if self.count >= MAX_REQUESTS:raise ValueError('Búsqueda aplazada para respetar el límite de consultas; continuará automáticamente.')
            self.count+=1
        try:return self.client.get(url,headers=headers)
        except HTTPError as error:
            if error.code in (401,403,429):self.blocked=True;self.client._discovery_blocked=True
            raise
        except ValueError:
            if getattr(self.client,'retry_after',None):self.blocked=True;self.client._discovery_blocked=True
            raise
    def next_props(self,url):
        # Reuse Client's parser with this bounded get().
        return Client.next_props(self,url)
    def __getattr__(self,key):return getattr(self.client,key)


class TeamDiscovery:
    def __init__(self, clients=None):self.clients=clients if clients is not None else {};self.directories={}

    def client(self,fid):
        if fid not in self.clients:self.clients[fid]=Client(FEDERATIONS[fid][2])
        return self.clients[fid]

    def catalog(self,entry,roster,desired):
        club,_,_=hints(entry);fid=entry['federation'];candidates=[]
        controls={p['id']:p for p in desired.get('players',[])}
        for player in roster['players']:
            if player.get('federation')!=fid:continue
            control=controls.get(player['id'],{})
            # A previous team's resolved source cannot stand for a new OS club.
            if control.get('awaiting_team_source') and not player.get('discovery_fingerprint'):continue
            if not club_matches(club,player.get('team','')):continue
            source=player.get('team_source') or control.get('source') or player.get('source_request') or player.get('source')
            if player.get('provider') in ('ffcm','rfcylf','frf') and str(player.get('external_team_id','')).isdigit():
                from official_sources import PROVIDERS
                source=PROVIDERS[player['provider']]['base']+'/pnfg/NPcd/NFG_VisEquipos?'+urlencode({'cod_primaria':'1000119','Codigo_Equipo':player['external_team_id']})
            if fid=='madrid' and not player.get('provider') and str(player.get('team_id','')).isdigit():source='https://www.rffm.es/fichaequipo/'+player['team_id']
            try:
                from registry import official_url
                from official_sources import source_team
                if not source_team(source):official_url(source,fid)
            except ValueError:continue
            candidates.append({'source':source,'team':player.get('team',''),'label':player.get('competition_label',''),'category':player.get('team_age_category')})
        return candidates

    def other_publishers(self,entry,roster,desired,shared):
        """Expand a known official club even when its publisher is outside the view.

        Follow only observed club links on an already reviewed team fiche. The
        directory does not establish a player's identity or select a season.
        """
        from official_sources import source_team,client_for,PROVIDERS,page
        club,_,_=hints(entry);result=[];seen=set()
        for seed in self.catalog(entry,roster,desired):
            target=source_team(seed['source'])
            if not target:continue
            provider,_=target;base=PROVIDERS[provider]['base'];host=urlparse(base).hostname
            client=SearchClient(client_for(shared,provider))
            soup=BeautifulSoup(page(client,seed['source']),'html.parser')
            for link in soup.select('a[href*="NFG_VerClub"]'):
                url=urljoin(seed['source'],link['href']);u=urlparse(url);q=parse_qs(u.query)
                if (u.scheme!='https' or u.hostname!=host or u.username or u.password or u.port not in (None,443) or u.fragment or
                    u.path!='/pnfg/NPcd/NFG_VerClub' or set(q)-{'cod_primaria','codigo_club'} or
                    len(q.get('codigo_club',[]))!=1 or not q['codigo_club'][0].isdigit()):continue
                if url in seen:continue
                seen.add(url);directory=BeautifulSoup(page(client,url),'html.parser')
                for a in directory.select('a[href*="NFG_VisEquipos"]'):
                    source=urljoin(url,a['href']);resolved=source_team(source)
                    if not resolved or resolved[0]!=provider or not club_matches(club,a.get_text(' ',strip=True)):continue
                    row=a.find_parent('tr')
                    result.append({'source':source,'team':a.get_text(' ',strip=True),'label':row.get_text(' ',strip=True) if row else ''})
        return result

    def madrid(self,entry,client):
        club,_,_=hints(entry);base='https://www.rffm.es'
        query=max(club_tokens(club),key=len)
        data=client.next_props(base+'/competicion/clubes?'+urlencode({'search':query,'p':1}))['clubs']
        if int(data.get('total_paginas') or 1)>1:raise ValueError('Hay demasiados clubes coincidentes. Concreta el nombre del club en Hundra OS.')
        clubs=[c for c in data.get('clubes',[]) if club_matches(club,c.get('nombre',''))]
        if len(clubs)>MAX_CLUBS:raise ValueError('Hay varios clubes con ese nombre. Concreta el club en Hundra OS.')
        result=[]
        for c in clubs:
            code=str(c.get('codigo_club',''))
            if not code.isdigit():continue
            data=client.next_props(base+'/fichaclub/'+code)['club']
            for team in data.get('equipos_club',[]):
                code=str(team.get('codigo_equipo',''))
                if code.isdigit() and str(team.get('en_competicion','1'))=='1':
                    result.append({'source':base+'/fichaequipo/'+code,'team':team.get('nombre_equipo',''),'label':team.get('categoria','')})
        return result

    def murcia(self,entry,client):
        club,_,_=hints(entry);base='https://www.ffrm.es';query=max(club_tokens(club),key=len)
        url=base+'/pnfg/NPcd/NFG_Clubes?'+urlencode({'cod_primaria':'3001859','Buscar':'1','nclub':query,'NPcd_PageLines':25,'NPcd_Page':1})
        soup=BeautifulSoup(client.get(url),'html.parser');clubs=[]
        for a in soup.select('a[href]'):
            match=re.fullmatch(r'javascript:Ver\((\d+)\)',a['href'])
            if match and club_matches(club,a.get_text(' ',strip=True)):clubs.append(match[1])
        if len(set(clubs))>MAX_CLUBS:raise ValueError('Hay varios clubes con ese nombre. Concreta el club en Hundra OS.')
        result=[]
        for code in dict.fromkeys(clubs):
            url=base+'/pnfg/NPcd/NFG_VerClub?'+urlencode({'cod_primaria':'3001859','codigo_club':code})
            page=BeautifulSoup(client.get(url),'html.parser')
            for a in page.select('a[href*="NFG_VisEquipos"]'):
                source=safe_link(url,a['href'],'murcia',r'/pnfg/NPcd/NFG_VisEquipos')
                row=a.find_parent('tr')
                result.append({'source':source,'team':a.get_text(' ',strip=True),'label':row.get_text(' ',strip=True) if row else ''})
        return result

    def valencia(self,entry,client,roster):
        from valencia_data import PublicFFCV, BASE
        club,_,_=hints(entry);api=PublicFFCV(client)
        # Reuse only season IDs already confirmed by official individual fichas
        # in this very season. Never hard-code last year's numerical ID.
        seasons={str(p['season_id']) for p in roster['players'] if p.get('federation')=='valencia' and p.get('season_id') and not p.get('provider')}
        if len(seasons)!=1:raise ValueError('Todavía no se confirma la temporada FFCV para buscar equipos automáticamente.')
        data=api.get('clubes/ajax_clubes.php',nclub=max(club_tokens(club),key=len),NPcd_PageLines=25,NPcd_Page=1)
        if int(data.get('total_paginas') or 1)>1:raise ValueError('Hay demasiados clubes coincidentes. Concreta el club en Hundra OS.')
        clubs=[c for c in data.get('clubes',[]) if club_matches(club,c.get('nombre',''))]
        if len(clubs)>MAX_CLUBS:raise ValueError('Hay varios clubes con ese nombre. Concreta el club en Hundra OS.')
        result=[]
        for c in clubs:
            teams=api.get('clubes/ajax_club_equipos.php',clave=str(c['clave_acceso']),cod_temporada=next(iter(seasons)))
            for t in teams.get('equipos',[]):
                code=str(t.get('codequipo',''))
                if code.isdigit():result.append({'source':BASE+'equipos/equipo.php?cod_equipo='+code,'team':t.get('nombre_equipo',''),'label':t.get('categoria','')})
        return result

    def catalunya(self,entry,client):
        club,_,_=hints(entry);base='https://www.fcf.cat';directory=base+'/ca/clubs'
        soup=BeautifulSoup(client.get(directory),'html.parser')
        # Follow actual public links only, including a GET search form when one
        # is provided. A 403 stops here; no alternate hostname or fingerprint.
        form=next((f for f in soup.select('form') if (f.get('method') or 'get').lower()=='get' and f.select_one('input[name]')),None)
        if form:
            field=form.select_one('input[type="search"][name], input[name="search"], input[name="q"], input[name="cerca"]')
            if field:
                target=safe_link(directory,form.get('action') or directory,'catalunya',r'/ca/clubs')
                soup=BeautifulSoup(client.get(target+'?'+urlencode({field['name']:club})),'html.parser')
        clubs=[]
        for a in soup.select('a[href]'):
            path=urlparse(urljoin(directory,a['href'])).path
            if re.fullmatch(r'/ca/clubs/[a-z0-9-]+',path) and club_matches(club,a.get_text(' ',strip=True)):
                clubs.append(safe_link(directory,a['href'],'catalunya',r'/ca/clubs/[a-z0-9-]+'))
        if len(set(clubs))>MAX_CLUBS:raise ValueError('Hay varios clubes con ese nombre. Concreta el club en Hundra OS.')
        result=[]
        for url in dict.fromkeys(clubs):
            page=BeautifulSoup(client.get(url),'html.parser')
            for a in page.select('a[href]'):
                if '/categories/' not in a['href']:continue
                source=safe_link(url,a['href'],'catalunya',r'/ca/clubs/[a-z0-9-]+/categories/[a-z0-9-]+')
                result.append({'source':source,'team':a.get_text(' ',strip=True),'label':a.parent.get_text(' ',strip=True)})
        return result

    def resolve(self,entry,roster,desired,resolver):
        club,_,_=hints(entry);fid=entry.get('federation')
        if fid not in FEDERATIONS:raise ValueError('Selecciona una federación de la agenda para buscar el club.')
        client=SearchClient(self.client(fid))
        candidates=self.catalog(entry,roster,desired)
        # Expand through the official directory even when a known team exists:
        # another age group or reserve team may be the intended destination.
        key=(fid,normalized(club),roster['season'])
        if key not in self.directories:
            method=getattr(self,fid)
            try:
                foreign=self.other_publishers(entry,roster,desired,client)
                self.directories[key]=foreign or (method(entry,client,roster) if fid=='valencia' else method(entry,client))
            except (ValueError,HTTPError) as error:
                # Access denial is never a reason to try more URLs this run.
                if (client.blocked or isinstance(error,HTTPError)) and not (fid=='valencia' and candidates):raise
                if not candidates:raise
        candidates+=self.directories.get(key,[])
        candidates={c['source']:c for c in candidates if eligible(entry,c)}
        if not candidates:raise ValueError('No se encuentra todavía un equipo oficial que coincida con el club y categoría de Hundra OS. Se reintentará automáticamente.')
        if len(candidates)>MAX_TEAMS:raise ValueError('Hay demasiados equipos posibles. Concreta filial y categoría en Hundra OS; no se asigna un calendario al azar.')
        matches=[]
        for candidate in candidates.values():
            request={k:entry[k] for k in ('name','federation','collaborator','age_category') if entry.get(k)}
            request.update(source=candidate['source'],match_duration=DURATION.get(candidate.get('category') or team_category(candidate.get('label','')),90))
            try:
                verified=resolver(request,roster,client=client)
            except ValueError:
                if client.blocked and fid!='valencia':raise
                continue
            category=verified.get('team_age_category') or team_category(verified.get('competition_label',''))
            if not club_matches(club,verified.get('team','')) or not eligible(entry,{'team':verified.get('team',''),'label':verified.get('competition_label',''),'category':category}):continue
            matches.append((verified,candidate['source']))
        if not matches and len(candidates)==1:
            # A requested team can have a verified calendar before the transfer
            # licence is published. Never borrow another member's identity.
            from team_calendar import resolve as requested_calendar
            candidate=next(iter(candidates.values()))
            try:
                provisional=requested_calendar({**entry,'source':candidate['source']},roster,client=client)
                return {**provisional,'discovered_team_source':candidate['source']}
            except ValueError:pass
        if len(matches)!=1:
            raise ValueError('El nombre completo no confirma un único equipo con ficha y calendario de esta temporada. Se reintentará automáticamente; revisa nombre, filial y categoría en Hundra OS.')
        verified,source=matches[0]
        return {**verified,'discovered_team_source':source}
