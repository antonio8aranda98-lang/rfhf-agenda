import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from team_calendar import resolve

class RequestedTeamScopeTests(unittest.TestCase):
    def test_first_player_can_follow_team_before_registration_without_copying_member(self):
        entry=dict(id='new',name='Nuevo Jugador Ejemplo',federation='madrid',collaborator='Demo',source='https://www.rffm.es/fichaequipo/123',age_category='juvenil')
        class Public:
            def next_props(self,url):
                if 'fichaequipo' in url:return {'team':{'nombre_equipo':'CLUB DEMO B','categoria':'PREFERENTE JUVENIL','jugadores_equipo':[{'cod_jugador':'77'}]}}
                return {'player':{'nombre_temporada':'2026-2027','codigo_temporada':'22','codigo_jugador':'77','nombre':'OTRO, JUGADOR',
                    'competiciones_participa':[{'codequipo':'123','codigo_competicion':'2','codgrupo':'3','nombre_competicion':'PREFERENTE JUVENIL','nombre_grupo':'Grupo 1'}]}}
        with patch('fixtures_refresh.madrid_calendar',return_value=[{'id':'game'}]):
            result=resolve(entry,{'season':'2026-2027','players':[]},client=Public())
        self.assertEqual(result['competition_id'],'2');self.assertEqual(result['registration_status'],'pending')
        self.assertEqual(result['name'],entry['name']);self.assertNotIn('official_name',result);self.assertNotIn('player_id',result);self.assertNotIn('stats',result)

    def test_unavailable_calendar_prevents_publication(self):
        # A local team scope is insufficient without a current public calendar.
        entry=dict(id='new',name='Nuevo Jugador',federation='madrid',source='https://www.rffm.es/fichaequipo/123')
        roster={'season':'2026-2027','players':[dict(federation='madrid',team_id='123',team='CLUB',competition_id='2',group_id='3',season_id='22',competition_label='JUVENIL')]}
        public=type('Public',(),{'next_props':lambda self,url:{'team':{'nombre_equipo':'CLUB','categoria':'JUVENIL'}}})()
        with patch('fixtures_refresh.madrid_calendar',side_effect=ValueError('No calendar')):
            with self.assertRaises(ValueError):resolve(entry,roster,client=public)

class NearbyOfficialScheduleTests(unittest.TestCase):
    def test_round_page_replaces_round_sunday_with_actual_saturday_without_act(self):
        from official_sources import upcoming_calendar
        from datetime import date
        p={'provider':'ffcm','federation':'madrid'}
        old=dict(id='stable',round=11,date='2026-12-20',time=None,home='CLUB A',away='CLUB B',status='time_pending',date_precision='round')
        actual={**old,'id':'act-link','date':'2026-12-19','time':'12:00','status':'scheduled','venue':'Campo Demo'}
        with patch('official_sources.calendar',return_value=([old],'Liga')),patch('official_sources.page',return_value='public schedule') as read,patch('official_sources.parse_round',return_value=[actual]):
            games,_=upcoming_calendar(object(),p,date(2026,12,17))
        self.assertEqual((games[0]['id'],games[0]['date'],games[0]['time']),('stable','2026-12-19','12:00'))
        self.assertEqual(games[0]['date_precision'],'match')
        self.assertIn('NFG_CmpJornada',read.call_args.args[1]);self.assertNotIn('NFG_CmpPartido',read.call_args.args[1])

class RegistrationWithoutCompetitionTests(unittest.TestCase):
    def test_existing_licence_without_unique_competition_keeps_requested_team_calendar(self):
        from registry_remote import reconcile
        entry=dict(id='pending',name='Persona Demo',federation='madrid',collaborator='Demo',source='https://www.rffm.es/fichaequipo/123')
        roster={'season':'2026-2027','players':[]};desired={**roster,'revision':1,'players':[entry]}
        def incomplete(*args,**kwargs):raise ValueError('La ficha no identifica una única competición para ese equipo')
        with patch('team_calendar.resolve',return_value={**entry,'team':'Club Demo B','registration_status':'pending','active':True}):
            updated,status=reconcile(roster,desired,resolver=incomplete)
        self.assertEqual(updated['players'][0]['id'],'pending');self.assertTrue(status['players'][0]['calendar_available'])
        self.assertEqual(status['players'][0]['state'],'pending');self.assertNotIn('player_id',updated['players'][0])

class ForeignRequestedCalendarTests(unittest.TestCase):
    def test_calendar_only_foreign_scope_never_verifies_or_copies_player_identity(self):
        entry=dict(id='pending',name='Persona No Inscrita',collaborator='Demo',federation='madrid',age_category='juvenil',source='https://www.ffcm.es/pnfg/NPcd/NFG_VisEquipos?cod_primaria=1000119&Codigo_Equipo=123')
        scope=dict(provider='ffcm',team_id='ffcm-123',external_team_id='123',team='Club Ejemplo B',source_request=entry['source'],official_season='2026-2027',official_competition_id='2',official_group_id='3',official_season_id='22')
        with patch('official_sources.discover_direct',return_value=scope) as discover,patch('official_sources.client_for',return_value=object()),patch('official_sources.upcoming_calendar',return_value=([{'source':'https://www.ffcm.es/calendar'}],'PRIMERA JUVENIL')):
            result=resolve(entry,{'season':'2026-2027','players':[]},client=object())
        self.assertIs(discover.call_args.kwargs['verify_identity'],False)
        self.assertEqual(result['registration_status'],'pending');self.assertEqual(result['provider'],'ffcm')
        self.assertEqual(result['name'],entry['name']);self.assertNotIn('official_name',result);self.assertNotIn('player_id',result);self.assertNotIn('stats',result)
