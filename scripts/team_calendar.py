"""Requested team calendar while a player's new licence is still unpublished.

This never establishes player membership or transfers statistics. It follows
the exact team URL Antonio/OS requested, with an explicit pending notice.
"""
from urllib.parse import urlparse
from registry import official_url
from sync import Client,FEDERATIONS,normalized
from categories import team_category,verify_category

NOTE='Calendario del equipo solicitado. La inscripción o competición del jugador con este equipo no está confirmada: participación y estadísticas pendientes.'


def resolve(entry,roster,client=None):
    from official_sources import source_team,discover_direct,client_for,upcoming_calendar,ADAPTER_VERSION
    if source_team(entry.get('source')):
        shared=client or Client('https://www.rffm.es')
        scope=discover_direct(shared,entry,roster['season'],verify_identity=False)
        result={**scope,**{k:entry[k] for k in ('id','name','federation','collaborator','age_category') if entry.get(k)},
                'season':roster['season'],'registration_status':'pending','active':True,'official_adapter_version':ADAPTER_VERSION}
        games,label=upcoming_calendar(client_for(shared,scope['provider']),result)
        if not games:raise ValueError('No se confirma el calendario del equipo solicitado')
        category=team_category(label)
        result.update(source=games[0]['source'],competition_label=label,team_age_category=category,
                      match_duration=verify_category(entry.get('age_category'),category))
        result.pop('season')
        return result
    if entry.get('federation')!='madrid':raise ValueError('Sin calendario provisional verificado para esta fuente')
    u=official_url(entry.get('source'),'madrid');team_id=u.path.rsplit('/',1)[1]
    scopes=[p for p in roster['players'] if p.get('federation')=='madrid' and not p.get('provider') and str(p.get('team_id'))==team_id and p.get('active',True)]
    fields=('team','team_id','competition_id','group_id','season_id','competition_label')
    identities={tuple(str(p.get(k,'')) for k in fields) for p in scopes}
    client=client or Client(FEDERATIONS['madrid'][2]);team=client.next_props(u.geturl())['team']
    if not scopes:
        # A first player at a club has no local scope to reuse. Public members
        # identify the team's competition, never the requested player's licence.
        for member in team.get('jugadores_equipo',[])[:2]:
            code=str(member.get('cod_jugador',''))
            if not code.isdigit():continue
            data=client.next_props('https://www.rffm.es/fichajugador/'+code)['player']
            if data.get('nombre_temporada')!=roster['season'] or not str(data.get('codigo_temporada','')).isdigit():continue
            for c in data.get('competiciones_participa',[]):
                if str(c.get('codequipo'))!=team_id or not all(str(c.get(k,'')).isdigit() for k in ('codigo_competicion','codgrupo')):continue
                scopes.append(dict(team=team.get('nombre_equipo'),team_id=team_id,competition_id=str(c['codigo_competicion']),
                    group_id=str(c['codgrupo']),season_id=str(data['codigo_temporada']),
                    competition_label=str(c.get('nombre_competicion',''))+' · '+str(c.get('nombre_grupo',''))))
        identities={tuple(str(p.get(k,'')) for k in fields) for p in scopes}
    if len(identities)!=1:raise ValueError('Todavía no hay un ámbito oficial único comprobado para el equipo solicitado')
    scope={k:scopes[0][k] for k in fields}
    if normalized(team.get('nombre_equipo'))!=normalized(scope['team']):raise ValueError('La ficha del equipo ha cambiado de identidad')
    category=team_category(team.get('categoria','')+' '+scope['competition_label']);duration=verify_category(entry.get('age_category'),category)
    result={**scope,**{k:entry[k] for k in ('name','federation','collaborator','age_category') if entry.get(k)},'source':u.geturl(),'team_source':u.geturl(),
            'registration_status':'pending','match_duration':duration,'team_age_category':category,'active':True}
    from fixtures_refresh import madrid_calendar
    madrid_calendar(client,{**result,'id':entry['id'],'season':roster['season']})
    return result
