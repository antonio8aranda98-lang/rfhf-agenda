import copy,json,sys,unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from lapreferente_fcf import parse_calendar,parse_detail,safe_url,reviewed_scope
from wana_subscription import parse as parse_subscription
from fixtures_refresh import read_calendar,refresh_region

P=dict(id='followed',name='Persona Demo',federation='catalunya',team='CLUB OFICIAL A',team_id='77',group_id='88',season='2026-2027',source='https://www.fcf.cat/ca/clubs/demo/categories/demo-a-1j')
S=dict(team=P['team'],group_id='88',lp_team='Club Demo',lp_team_id='123',lp_competition_id='900',category='juvenil',competition_label='Liga Demo Juvenil',calendar_source='https://www.lapreferente.com/C900-9/liga-demo/calendario.html')
CONFIG=dict(season=P['season'],teams={'77':S},requested={})
AT='2026-12-17T10:00:00+00:00'


def context(category='2',season='20262027',comp='900'):
    label={'1':'Senior','2':'Juvenil','3':'Cadete'}.get(category,'Otra')
    return f'<select><option selected value="{season}">Temporada</option></select><select name="grupo"><option selected value="C{comp}-9/liga-demo/calendario.html">Liga Demo</option></select><select name="cat_grupos"><option selected value="{category}">{label}</option></select>'


def panel(number=1,time='S-17:15',opponent='Rival Demo'):
    day=datetime(2026,12,19)+timedelta(days=(number-1)*7)
    slug="club-demo-vs-rival-d\\'exemple" if "'" in opponent else 'club-demo-vs-rival-demo'
    return f'<table id="panelResultados900-{number}"><tr><th>JORNADA {number} - {day.strftime("%d/%m/%Y")}</th></tr><tr onclick="window.location=\'P{100+number}C900-9/2026-2027/{slug}\'"><td><span>Club Demo</span></td><td>{time}</td><td><span>{opponent}</span></td></tr></table>'


def page(**kwargs):return context(**kwargs)+'<a href="E123C900-9/club-demo">Club Demo</a>'+''.join(panel(i) for i in range(1,9))


class LaPreferenteTests(unittest.TestCase):
    def test_calendar_reconciles_identity_date_and_canonical_followed_team(self):
        games=parse_calendar(page(),P,S,CONFIG,AT)
        self.assertEqual(len(games),8);m=games[0]
        self.assertEqual((m['home'],m['home_team_id'],m['date'],m['time']),('CLUB OFICIAL A','77','2026-12-19','17:15'))
        self.assertEqual(m['schedule_evidence_at'],AT);self.assertEqual(m['schedule_provider'],'LaPreferente')
        self.assertEqual(m['participation'],{})

    def test_wrong_season_category_competition_or_team_are_rejected(self):
        for raw in [page(season='20252026'),page(category='3'),page(comp='901'),page().replace('E123C900','E124C900')]:
            with self.assertRaises(ValueError):parse_calendar(raw,P,S,CONFIG,AT)
        with self.assertRaises(ValueError):reviewed_scope({**P,'group_id':'89'},CONFIG)
        with self.assertRaises(ValueError):reviewed_scope({**P,'season':'2027-2028'},CONFIG)

    def test_duplicate_sidebar_is_deduplicated_and_conflicting_hours_rejected(self):
        self.assertEqual(len(parse_calendar(page()+panel(),P,S,CONFIG,AT)),8)
        with self.assertRaises(ValueError):parse_calendar(page()+panel(time='S-19:00'),P,S,CONFIG,AT)

    def test_apostrophes_are_decoded_as_a_url_without_executing_javascript(self):
        raw=page().replace(panel(),panel(opponent="Rival d'Exemple"))
        game=parse_calendar(raw,P,S,CONFIG,AT)[0]
        self.assertIn('%27',game['source']);self.assertEqual(game['publisher_away'],"Rival d'Exemple")
        for bad in ['https://evil.invalid/C900-9/liga/calendario.html','https://user@www.lapreferente.com/C900-9/liga/calendario.html','https://www.lapreferente.com/C900-9/liga/calendario.html?other=1']:
            with self.assertRaises(ValueError):safe_url(bad)

    def test_unknown_clock_keeps_round_date_and_no_confirmed_time(self):
        game=parse_calendar(page().replace(panel(),panel(time='-')),P,S,CONFIG,AT)[0]
        self.assertIsNone(game['time']);self.assertEqual(game['date_precision'],'round')

    def test_match_detail_confirms_real_day_hour_and_rejects_another_pair(self):
        game=parse_calendar(page(),P,S,CONFIG,AT)[0]
        raw='<title>Partido Club Demo - Rival Demo</title>'+context()+'<h3>FICHA DEL PARTIDO</h3><p>Fecha: Domingo, 20 De Diciembre De 2026 a las 12:45</p><p>Estadio: Campo Demo.</p>'
        result=parse_detail(raw,game,P,S)
        self.assertEqual((result['date'],result['time'],result['venue']),('2026-12-20','12:45','Campo Demo'))
        with self.assertRaises(ValueError):parse_detail(raw.replace('Club Demo - Rival Demo','Otro Club - Rival Demo'),game,P,S)

    def test_secondary_match_keeps_existing_id_and_reconfirms_old_hour(self):
        player={**P,'competition_id':None};old=dict(id='catalunya-official',federation='catalunya',season=P['season'],group_id='88',competition_id=None,round=1,date='2026-12-19',time='17:30',home=P['team'],away='NOMBRE OFICIAL RIVAL A',status='scheduled',player_ids=[P['id']],participation={},venue='Campo anterior')
        feed=dict(season=P['season'],players=[P],matches=[old],federations=[{'id':'catalunya'}]);roster=dict(season=P['season'],players=[player])
        games=parse_calendar(page(),P,S,CONFIG,AT)
        result=refresh_region(feed,roster,roster,'catalunya',client=object(),reader=lambda *a:games,clock=lambda:AT,today=datetime(2026,12,17).date())
        m=next(m for m in result['matches'] if m['id']=='catalunya-official')
        self.assertEqual(m['time'],'17:15');self.assertEqual(m['venue_status'],'last_known')
        self.assertEqual(len([m for m in result['matches'] if m['round']==1]),1)


W=dict(P,team='Club Demo',team_id='wana-7',group_id='wana-grup-30',competition_label='Juvenil Segona Divisió Grup 30',calendar_provider='WanaFutbol',source='https://wanafutbol.com/equipo/club-demo-juvenil-segona-divisio-a',wana_group_source='https://wanafutbol.com/competicion/juvenil-segona-divisio/grup-30')
WS=dict(calendar_name='Club Demo (Juvenil Segona Divisió)',group_source=W['wana_group_source'])
ICS='''BEGIN:VCALENDAR
VERSION:2.0
X-WR-CALNAME:Club Demo (Juvenil Segona Divisió)
BEGIN:VEVENT
UID:partido-123@wanafutbol.com
DTSTAMP:20251201T000000Z
SUMMARY:Club Rival - Club Demo
DTSTART;TZID=Europe/Madrid:20261220T123000
DESCRIPTION:Juvenil Segona Divisió · Jornada 11
URL:https://wanafutbol.com/partido/123-club-rival-vs-club-demo
LOCATION:Campo Demo\\, Ciudad
END:VEVENT
END:VCALENDAR
'''


class PublicSubscriptionTests(unittest.TestCase):
    def test_real_clock_and_field_are_read_without_treating_dtstamp_as_upstream_sync(self):
        m=parse_subscription(ICS,W,WS,AT)[0]
        self.assertEqual((m['date'],m['time'],m['venue']),('2026-12-20','12:30','Campo Demo, Ciudad'))
        self.assertEqual(m['schedule_evidence_at'],AT);self.assertEqual(m['schedule_evidence_kind'],'public_subscription')
        self.assertNotIn('schedule_upstream_checked_at',m);self.assertEqual(m['participation'],{})

    def test_wrong_team_season_timezone_or_uid_are_rejected(self):
        for raw in [ICS.replace('Club Demo (Juvenil','Other Club (Juvenil'),ICS.replace('20261220T','20251220T'),ICS.replace(';TZID=Europe/Madrid',''),ICS.replace('UID:partido-123','UID:partido-124')]:
            with self.assertRaises(ValueError):parse_subscription(raw,W,WS,AT)

    def test_date_only_cancelled_event_never_invents_midnight(self):
        raw=ICS.replace('DTSTART;TZID=Europe/Madrid:20261220T123000','DTSTART;VALUE=DATE:20261220').replace('END:VEVENT','STATUS:CANCELLED\nEND:VEVENT')
        m=parse_subscription(raw,W,WS,AT)[0];self.assertIsNone(m['time']);self.assertEqual(m['status'],'cancelled')

    def test_subscription_fallback_is_only_used_for_transport_failures(self):
        for code in (500,503):
            with patch('wana_calendar.calendar',side_effect=HTTPError(W['source'],code,'temporary',{},None)),patch('wana_subscription.calendar',return_value=['game']) as sub:
                self.assertEqual(read_calendar(object(),W),['game']);self.assertEqual(sub.call_count,1)
        for error in [HTTPError(W['source'],403,'denied',{},None),ValueError('El calendario de respaldo cambió de equipo o grupo')]:
            with patch('wana_calendar.calendar',side_effect=error),patch('wana_subscription.calendar') as sub:
                with self.assertRaises(Exception):read_calendar(object(),W)
                self.assertEqual(sub.call_count,0)

class RequestedCatalanCalendarTests(unittest.TestCase):
    def test_existing_official_team_link_can_use_calendar_without_licence(self):
        from lapreferente_fcf import resolve_requested
        config=copy.deepcopy(CONFIG);config['teams']['77'].update(official_source=P['source'],competition_label='Primera Juvenil')
        entry=dict(id='new',name='Nuevo Jugador',federation='catalunya',collaborator='Demo',source=P['source'])
        with patch('lapreferente_fcf.configuration',return_value=config),patch('lapreferente_fcf.calendar',return_value=[{'id':'game'}]):
            result=resolve_requested(entry,{'season':P['season']},object())
        self.assertEqual(result['team_id'],'77');self.assertEqual(result['group_id'],'88');self.assertEqual(result['registration_status'],'pending')
        self.assertNotIn('official_name',result);self.assertNotIn('player_id',result);self.assertNotIn('stats',result)
        self.assertEqual(reviewed_scope({**result,'season':P['season']},config)['lp_team_id'],'123')

    def test_automatic_lookup_requires_club_category_rank_and_explicit_filial(self):
        from lapreferente_fcf import resolve_requested
        config=copy.deepcopy(CONFIG);config['teams']['77'].update(official_source=P['source'],competition_label='Primera Juvenil')
        entry=dict(id='new',name='Nuevo Jugador',federation='catalunya',collaborator='Demo',reported_club='Club Oficial',reported_squad='Juvenil A',reported_league='Primera')
        with patch('lapreferente_fcf.configuration',return_value=config),patch('lapreferente_fcf.calendar',return_value=[{'id':'game'}]):
            self.assertEqual(resolve_requested(entry,{'season':P['season']},object())['team_id'],'77')
            for change in [dict(reported_squad='Juvenil'),dict(reported_squad='Juvenil B'),dict(reported_league='Preferente'),dict(reported_club='Otro Club')]:
                with self.assertRaises(ValueError):resolve_requested({**entry,**change},{'season':P['season']},object())

class CanonicalSubscriptionTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name);(root/'data').mkdir()
        self.scope=dict(team=P['team'],group_id=P['group_id'],public_team=W['team'],source=W['source'],group_source=W['wana_group_source'],calendar_name=WS['calendar_name'])
        self.config=dict(season=P['season'],reviewed_at='2026-12-17',canonical_teams={'77':self.scope,'66':{**self.scope,'team':'RIVAL OFICIAL','public_team':'Club Rival'}})
        (root/'data/wana-subscriptions.json').write_text(json.dumps(self.config))
        patcher=patch('wana_subscription.ROOT',root);patcher.start();self.addCleanup(patcher.stop)

    def test_subscription_preserves_official_ids_and_maps_both_followed_sides(self):
        from types import SimpleNamespace
        from wana_subscription import canonical_calendar
        transport=SimpleNamespace(get=lambda url:ICS,cache={},last_request=0)
        with patch('wana_subscription.shared_client',return_value=transport):m=canonical_calendar(SimpleNamespace(),P)[0]
        self.assertEqual((m['home'],m['away'],m['home_team_id'],m['away_team_id']),('RIVAL OFICIAL',P['team'],'66','77'))
        self.assertEqual((m['group_id'],m['date'],m['time']),('88','2026-12-20','12:30'))
        self.assertEqual(m['schedule_scope_reviewed_at'],'2026-12-17');self.assertEqual(m['schedule_evidence_kind'],'public_subscription')
        self.assertEqual(m['participation'],{});self.assertNotIn('official_name',m)

    def test_other_team_group_or_season_never_fetches_subscription(self):
        from types import SimpleNamespace
        from wana_subscription import canonical_calendar
        with patch('wana_subscription.public_subscription') as fetch:
            for change in [dict(team_id='78'),dict(group_id='89'),dict(team='OTRO CLUB'),dict(season='2027-2028'),dict(federation='madrid')]:
                with self.assertRaises(ValueError):canonical_calendar(SimpleNamespace(),{**P,**change})
            fetch.assert_not_called()

    def test_fcf_denial_can_use_independent_offered_subscription(self):
        from types import SimpleNamespace
        with patch('fixtures_refresh._fcf_calendar',side_effect=HTTPError(P['source'],403,'denied',{},None)),patch('wana_subscription.canonical_calendar',return_value=['current']) as read,patch('calendaris_fcf.calendar') as old:
            self.assertEqual(read_calendar(SimpleNamespace(),P),['current']);read.assert_called_once();old.assert_not_called()

    def test_existing_secondary_identity_uses_subscription_without_requesting_denied_html(self):
        from types import SimpleNamespace
        with patch('wana_subscription.canonical_calendar',return_value=['current']),patch('lapreferente_fcf.calendar') as denied:
            self.assertEqual(read_calendar(SimpleNamespace(),{**P,'calendar_provider':'LaPreferente'}),['current']);denied.assert_not_called()

    def test_subscription_denial_stops_other_subscriptions_and_html_for_that_run(self):
        from types import SimpleNamespace
        from wana_subscription import public_subscription
        from wana_fcf import calendar as other_html
        shared=SimpleNamespace()
        with patch('wana_subscription.shared_client') as transport:
            transport.return_value.cache={};transport.return_value.last_request=0
            transport.return_value.get.side_effect=HTTPError(W['source'],403,'denied',{},None)
            with self.assertRaises(HTTPError):public_subscription(shared,W['source']+'/calendario.ics')
            with self.assertRaises(ValueError):public_subscription(shared,W['source']+'/calendario.ics')
            with self.assertRaises(ValueError):other_html(shared,P)
            self.assertEqual(transport.return_value.get.call_count,1)

    def test_temporary_503_retries_once_with_backoff(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from wana_subscription import public_subscription
        client=SimpleNamespace(cache={},last_request=0,get=Mock(side_effect=[HTTPError(W['source'],503,'temporary',{},None),ICS]))
        with patch('wana_subscription.shared_client',return_value=client),patch('wana_subscription.time.sleep') as wait:
            self.assertEqual(public_subscription(SimpleNamespace(),W['source']+'/calendario.ics'),ICS)
            self.assertEqual(client.get.call_count,2);self.assertIn(unittest.mock.call(5),wait.call_args_list)

    def test_503_challenge_or_long_retry_after_is_not_retried(self):
        import io
        from types import SimpleNamespace
        from unittest.mock import Mock
        from wana_subscription import public_subscription
        for headers,body in [({},b'<html>cf-chl-platform</html>'),({'Retry-After':'120 '},b'Service unavailable'),({'Retry-After':'Fri, 01 Jan 2100 00:00:00 GMT'},b'Service unavailable')]:
            shared=SimpleNamespace();client=SimpleNamespace(cache={},last_request=0,get=Mock(side_effect=HTTPError(W['source'],503,'unavailable',headers,io.BytesIO(body))))
            with patch('wana_subscription.shared_client',return_value=client),patch('wana_subscription.time.sleep'):
                with self.assertRaises(ValueError):public_subscription(shared,W['source']+'/calendario.ics')
                self.assertEqual(client.get.call_count,1)
                if headers:
                    self.assertFalse(getattr(shared,'_wana_subscription_denied',False));self.assertIn(W['source']+'/calendario.ics',shared._wana_subscription_pauses)
                else:self.assertTrue(shared._wana_subscription_denied)

    def test_publisher_pause_survives_a_new_client_and_another_execution(self):
        from types import SimpleNamespace
        from datetime import timedelta
        from wana_subscription import public_subscription
        deadline=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
        for path,data in [('feed.json',{'federations':[{'id':'catalunya','fixtures_wana_retry_after':deadline,'fixtures_wana_access_status':'verification_required'}]}),('registry-status.json',{'wana_retry_after':deadline,'wana_access_status':'verification_required'})]:
            target=Path(self.tmp.name)/'docs/data'/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(data))
            with patch('wana_subscription.shared_client') as transport:
                shared=SimpleNamespace()
                with self.assertRaisesRegex(ValueError,'pausadas hasta'):public_subscription(shared,W['source']+'/calendario.ics')
                transport.assert_not_called()
                self.assertEqual(shared._wana_access_status,'verification_required')
            from wana_calendar import shared_client
            with patch('wana_calendar.Client') as transport:
                with self.assertRaisesRegex(ValueError,'pausadas'):shared_client(SimpleNamespace())
                transport.assert_not_called()
            target.unlink()

    def test_one_unavailable_calendar_does_not_pause_another_public_calendar(self):
        from types import SimpleNamespace
        from datetime import timedelta
        from unittest.mock import Mock
        from wana_subscription import public_subscription
        first=W['source']+'/calendario.ics';other='https://wanafutbol.com/equipo/otro-club-juvenil-a/calendario.ics'
        deadline=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()
        target=Path(self.tmp.name)/'docs/data/feed.json';target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps({'federations':[{'id':'catalunya','fixtures_wana_subscription_pauses':{first:deadline}}]}))
        client=SimpleNamespace(cache={},last_request=0,get=Mock(return_value=ICS));shared=SimpleNamespace()
        with patch('wana_subscription.shared_client',return_value=client),patch('wana_subscription.time.sleep'):
            with self.assertRaisesRegex(ValueError,'Este calendario'):public_subscription(shared,first)
            self.assertEqual(public_subscription(shared,other),ICS)
        self.assertEqual(client.get.call_args.args[0],other);self.assertEqual(client.get.call_count,1)

    def test_a_reviewed_subscription_failure_does_not_try_its_html_as_another_transport(self):
        from types import SimpleNamespace
        client=SimpleNamespace(_fcf_primary_unavailable=True)
        with patch('wana_subscription.canonical_calendar',side_effect=ValueError('calendario pausado')),patch('calendaris_fcf.calendar',side_effect=ValueError('origen antiguo')),patch('wana_fcf.calendar') as html,patch('lapreferente_fcf.calendar',return_value=['independent']):
            self.assertEqual(read_calendar(client,P),['independent']);html.assert_not_called()

    def test_spanish_browser_verification_is_not_treated_as_temporary_calendar_availability(self):
        import io
        from types import SimpleNamespace
        from unittest.mock import Mock
        from wana_subscription import public_subscription
        body=b'<html><title>Comprobando tu navegador | WanaFutbol</title><p>No se ha podido comprobar tu navegador. Activa JavaScript.</p></html>'
        shared=SimpleNamespace();client=SimpleNamespace(cache={},last_request=0,get=Mock(side_effect=HTTPError(W['source'],503,'unavailable',{'Retry-After':'300'},io.BytesIO(body))))
        with patch('wana_subscription.shared_client',return_value=client),patch('wana_subscription.time.sleep'):
            with self.assertRaisesRegex(ValueError,'verificaci'):public_subscription(shared,W['source']+'/calendario.ics')
        self.assertEqual(client.get.call_count,1);self.assertEqual(shared._wana_access_status,'verification_required');self.assertTrue(shared._wana_subscription_denied)
