"""Requested team calendar while a player's new licence is still unpublished.

This never establishes player membership or transfers statistics. It follows
the exact team URL Antonio/OS requested, with an explicit pending notice.
"""
from urllib.parse import urlparse
from registry import official_url
from sync import Client,FEDERATIONS,normalized
from categories import team_category,verify_category

NOTE='Calendario del equipo solicitado. La ficha del jugador aún no aparece en su plantilla: participación y estadísticas pendientes de confirmar.'


def resolve(entry,roster,client=None):
    if entry.get('federation')!='madrid':raise ValueError('Sin calendario provisional verificado para esta fuente')
    u=official_url(entry.get('source'),'madrid');team_id=u.path.rsplit('/',1)[1]
    scopes=[p for p in roster['players'] if p.get('federation')=='madrid' and str(p.get('team_id'))==team_id and p.get('active',True) and p.get('registration_status')!='pending']
    fields=('team','team_id','competition_id','group_id','season_id','competition_label')
    identities={tuple(str(p.get(k,'')) for k in fields) for p in scopes}
    if len(identities)!=1:raise ValueError('Todavía no hay un ámbito oficial único comprobado para el equipo solicitado')
    client=client or Client(FEDERATIONS['madrid'][2]);team=client.next_props(u.geturl())['team'];scope={k:scopes[0][k] for k in fields}
    if normalized(team.get('nombre_equipo'))!=normalized(scope['team']):raise ValueError('La ficha del equipo ha cambiado de identidad')
    category=team_category(team.get('categoria','')+' '+scope['competition_label']);duration=verify_category(entry.get('age_category'),category)
    result={**scope,**{k:entry[k] for k in ('name','federation','collaborator','age_category') if entry.get(k)},'source':u.geturl(),'team_source':u.geturl(),
            'registration_status':'pending','match_duration':duration,'team_age_category':category,'active':True}
    from fixtures_refresh import madrid_calendar
    madrid_calendar(client,{**result,'id':entry['id'],'season':roster['season']})
    return result
