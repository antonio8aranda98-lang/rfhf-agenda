"""Independent current calendars for already reviewed FCF teams, not licences."""
import re
from urllib.parse import urlparse
from calendaris_fcf import reviewed_scope
from wana_calendar import resolve_team, calendar as read_calendar


def calendar(shared, player):
    if getattr(shared,'_wana_subscription_denied',False):raise ValueError('El editor ha limitado las consultas; se reintentará más adelante')
    scope = reviewed_scope(player)
    source = urlparse(player['source'])
    match = re.fullmatch(r'/ca/clubs/([a-z0-9-]+)/categories/[a-z0-9-]+-([a-h])-[a-z0-9]+', source.path)
    if source.hostname not in ('www.fcf.cat', 'fcf.cat') or not match:
        raise ValueError('No se confirma el club y filial FCF del respaldo')
    entry = dict(player, reported_club=match[1].replace('-', ' '),
                 reported_squad=player.get('team_age_category', 'juvenil')+' '+match[2].upper(),
                 reported_league=scope['competition'])
    cache = getattr(shared, '_wana_fcf_scopes', None)
    if cache is None:
        cache = shared._wana_fcf_scopes = {}
    key = (player['season'], player['team_id'], player['group_id'])
    if key not in cache:
        cache[key] = resolve_team(entry, {'season': player['season']}, shared)
    target = cache[key]
    expected = re.search(r'\b(\d+)\s*$', scope['group'])
    actual = re.search(r'/grup-(\d+)$', target['wana_group_source'])
    if not expected or not actual or expected[1] != actual[1]:
        raise ValueError('El respaldo no confirma el mismo grupo FCF')
    games = read_calendar(shared, dict(target, id=player['id'], season=player['season']))
    for game in games:
        for side in ('home', 'away'):
            if game.get(side+'_team_id') == target['team_id']:
                game[side+'_team_id'] = player['team_id']
                game[side] = player['team']
        game.update(group_id=player['group_id'], competition_id=player.get('competition_id'),
                    official_source=player['source'])
    return games
