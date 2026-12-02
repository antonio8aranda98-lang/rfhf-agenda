"""Keep club crests independent from calendar-only refreshes."""
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit


def logo_url(value):
    if not isinstance(value, str):return None
    try:
        parts=urlsplit(value)
        if parts.scheme not in ('http','https') or not parts.hostname or parts.username or parts.password or parts.path in ('','/'):
            return None
        # RFFM's public website serves HTML at legacy PNFG image paths. The
        # federation's image host is the appweb host used by existing crests.
        if parts.hostname=='www.rffm.es' and parts.path.startswith('/pnfg/'):
            return urlunsplit(('https','appweb.rffm.es',parts.path,parts.query,''))
        return value
    except ValueError:return None


def team_name(value):
    return re.sub(r'[^A-Z0-9]+',' ',unicodedata.normalize('NFKD',str(value)).encode('ascii','ignore').decode().upper()).strip()


def same_side(old, fresh, side):
    if team_name(old.get(side))!=team_name(fresh.get(side)):return False
    a,b=old.get(side+'_team_id'),fresh.get(side+'_team_id')
    return not (a and b and str(a)!=str(b))


def retain_logos(old, fresh):
    for side in ('home','away'):
        key=side+'_logo'
        fresh[key]=logo_url(fresh.get(key))
        if not fresh[key] and old and same_side(old,fresh,side):
            fresh[key]=logo_url(old.get(key))


def restore_logos(feed):
    """Recover only exact identities within the same federation and season.

    Calendar-only sources omit crests; existing match evidence remains useful.
    A name shared by different team IDs and different crests is ambiguous.
    """
    by_id={};by_name={}
    def remember(scope,tid,name,url):
        if tid:by_id[(*scope,tid)]=url
        by_name.setdefault((*scope,team_name(name)),[]).append((tid,url))
    for p in feed.get('players',[]):
        for team in [p,*(p.get('additional_teams') or [])]:
            url=logo_url(team.get('logo'))
            if not url:continue
            scope=(p['federation'],team.get('season') or p.get('season') or feed.get('season'))
            tid=str(team['team_id']) if team.get('team_id') else None
            remember(scope,tid,team.get('team'),url)
            team['logo']=url
    for m in sorted(feed['matches'],key=lambda x:x.get('updated_at') or ''):
        scope=(m['federation'],m.get('season') or feed.get('season'))
        for side in ('home','away'):
            key=side+'_logo';url=logo_url(m.get(key));m[key]=url
            if not url:continue
            tid=str(m[side+'_team_id']) if m.get(side+'_team_id') else None
            remember(scope,tid,m[side],url)
    for m in feed['matches']:
        scope=(m['federation'],m.get('season') or feed.get('season'))
        for side in ('home','away'):
            key=side+'_logo'
            if m.get(key):continue
            tid=str(m[side+'_team_id']) if m.get(side+'_team_id') else None
            if tid and (*scope,tid) in by_id:
                m[key]=by_id[(*scope,tid)];continue
            candidates=by_name.get((*scope,team_name(m[side])),[])
            ids={t for t,u in candidates if t};urls={u for t,u in candidates}
            if candidates and (not tid or not ids or ids=={tid}) and (len(ids)<=1 or len(urls)==1):
                m[key]=candidates[-1][1]
    return feed
