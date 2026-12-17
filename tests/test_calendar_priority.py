import copy
import sys
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from refresh_statistics import preserve_upcoming
from fixtures_refresh import read_calendar
from calendaris_fcf import parse_calendar
from test_calendaris_fcf import ICS,P,S,UP,AT


class CalendarPriorityTests(unittest.TestCase):
    def test_stats_cannot_move_erase_add_or_reconfirm_upcoming_calendars(self):
        old={'players':[{'id':'p','fixtures_checked_at':'2026-12-15T10:00:00Z'}],
             'federations':[{'id':'madrid','fixtures_status':'partial'}],
             'matches':[{'id':'next','date':'2026-12-19','time':'17:00','schedule_status':'unconfirmed'},
                        {'id':'undated','date':None,'time':None},{'id':'past','date':'2026-12-13','minutes':None}]}
        new=copy.deepcopy(old);new['matches']=[{'id':'next','date':'2026-12-20','time':'12:00','schedule_status':'ok'},
                                              {'id':'invented','date':'2026-12-21','time':'13:00'},
                                              {'id':'past','date':'2026-12-13','minutes':45}]
        new['players'][0].update(fixtures_checked_at='2026-12-15T12:00:00Z',stats={'minutes':45})
        new['federations'][0].update(fixtures_status='ok',status='partial')
        result=preserve_upcoming(old,new,'2026-12-15');games={m['id']:m for m in result['matches']}
        self.assertEqual(games['next'],old['matches'][0]);self.assertEqual(games['undated'],old['matches'][1])
        self.assertNotIn('invented',games);self.assertEqual(games['past']['minutes'],45)
        self.assertEqual(result['players'][0]['fixtures_checked_at'],old['players'][0]['fixtures_checked_at'])
        self.assertEqual(result['players'][0]['stats']['minutes'],45)
        self.assertEqual(result['federations'][0]['fixtures_status'],'partial')

    def test_a_week_old_subscription_is_not_a_current_calendar(self):
        at=datetime(2026,12,5,12,tzinfo=timezone.utc)
        with self.assertRaises(ValueError):parse_calendar(ICS,P,S,UP,at)

    def test_murcia_starts_one_public_session_before_calendar_filters(self):
        from fixtures_refresh import read_calendar
        class Fake:
            calls=[]
            def get(self,url):
                self.calls.append(url)
                if 'NFG_VisCalendario' in url:
                    if self.calls[0]!='https://www.ffrm.es/pnfg/':raise AssertionError('No public session')
                return 'public html'
        p={'federation':'murcia','season_id':'22','competition_id':'1','group_id':'2'};c=Fake()
        with patch('fixtures_refresh.parse_murcia_calendar',return_value=['game']):
            self.assertEqual(read_calendar(c,p),['game']);self.assertEqual(read_calendar(c,p),['game'])
        self.assertEqual(c.calls.count('https://www.ffrm.es/pnfg/'),1)

    def test_independent_catalan_backup_checks_group_and_keeps_fcf_identity(self):
        from wana_fcf import calendar
        p={**P,'id':'p','team_age_category':'juvenil','source':'https://www.fcf.cat/ca/clubs/jabac/categories/jabac-a-1j'}
        target={'team_id':'wana-7','wana_group_source':'https://wanafutbol.com/competicion/juvenil-primera-divisio/grup-8'}
        game={'id':'match','home_team_id':'wana-7','home':'Jabac','away':'Rival','group_id':'wana-grup-8'}
        shared=type('Shared',(),{})()
        with patch('wana_fcf.resolve_team',return_value=target),patch('wana_fcf.read_calendar',return_value=[game]):
            result=calendar(shared,p)[0]
            self.assertEqual(result['home_team_id'],p['team_id']);self.assertEqual(result['group_id'],p['group_id'])
        target['wana_group_source']=target['wana_group_source'].replace('grup-8','grup-9')
        with self.assertRaises(ValueError):calendar(shared,p)

class CooperativeScheduleHandoffTests(unittest.TestCase):
    def test_handoff_does_not_turn_a_healthy_source_into_an_outage(self):
        from intake_priority import IntakeYield
        from fixtures_refresh import refresh_region
        from test_fixtures_refresh import F,R,AT
        from datetime import date
        feed=copy.deepcopy(F);feed['federations'][0].update(fixtures_status='ok',fixtures_checked_at='previous',fixtures_last_success='previous')
        def handoff(*args):raise IntakeYield('New owner change')
        result=refresh_region(feed,R,R,'murcia',reader=handoff,clock=lambda:AT,today=date(2026,11,27))
        self.assertEqual(result['federations'][0]['fixtures_status'],'ok')
        self.assertEqual(result['federations'][0]['fixtures_checked_at'],'previous')
        self.assertTrue(result['federations'][0]['fixtures_interrupted'])
        self.assertEqual(result['matches'],feed['matches'])

    def test_handoff_during_ffcv_primary_or_backup_preserves_last_source_health(self):
        from intake_priority import IntakeYield
        from valencia_fixtures import refresh,backup
        from test_valencia_fixtures import F,R,AT,API
        from datetime import date
        feed=copy.deepcopy(F);feed['federations'][0].update(fixtures_status='backup',fixtures_checked_at='previous')
        class Interrupted(API):
            def get(self,*args,**kwargs):raise IntakeYield('New change')
        for result in [refresh(feed,R,R,Interrupted(),clock=lambda:AT,today=date(2026,11,26)),
                       backup(feed,R,R,reader=lambda *a:(_ for _ in ()).throw(IntakeYield('New change')),clock=lambda:AT,today=date(2026,11,26))]:
            self.assertEqual(result['federations'][0]['fixtures_status'],'backup')
            self.assertEqual(result['federations'][0]['fixtures_checked_at'],'previous')
            self.assertTrue(result['federations'][0]['fixtures_interrupted'])

    def test_runner_checkpoints_and_stops_before_touching_other_federations(self):
        import json,tempfile
        import fixtures_refresh
        from test_fixtures_refresh import F,R
        feed=copy.deepcopy(F);feed['federations']=[{'id':fid,'fixtures_status':'ok','fixtures_checked_at':'previous'} for fid in ['murcia','madrid','catalunya','valencia']]
        desired={**R,'revision':1};calls=[]
        def interrupted(current,roster,desired,fid):
            calls.append(fid);result=copy.deepcopy(current);next(f for f in result['federations'] if f['id']==fid).update(fixtures_status='error',fixtures_interrupted=True)
            return result
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'data').mkdir();(root/'docs/data').mkdir(parents=True)
            (root/'data/roster.json').write_text(json.dumps(R));(root/'docs/data/feed.json').write_text(json.dumps(feed))
            with patch.object(fixtures_refresh,'ROOT',root),patch.object(fixtures_refresh,'fetch_registry',return_value=desired),patch.object(fixtures_refresh,'refresh_region',side_effect=interrupted),patch('sync.apply_roster',side_effect=lambda f,r:f):
                fixtures_refresh.main()
            saved=json.loads((root/'docs/data/feed.json').read_text())
        self.assertEqual(calls,['murcia'])
        self.assertTrue(all(f['fixtures_status']=='ok' for f in saved['federations']))
        self.assertEqual(saved['matches'],feed['matches'])

class MurciaLandingPageTests(unittest.TestCase):
    def test_empty_calendar_can_use_ordinary_public_browser_and_still_must_validate_data(self):
        class Public:
            def get(self,url):
                if url.endswith('/pnfg/'):return 'public landing'
                raise ValueError('La fuente ha devuelto una respuesta vacía; no se guarda como calendario válido')
        p={'federation':'murcia','season_id':'22','competition_id':'1','group_id':'2'}
        with patch('official_sources.browser_page',return_value='public calendar') as browser,patch('fixtures_refresh.parse_murcia_calendar',return_value=['game']) as parser:
            self.assertEqual(read_calendar(Public(),p),['game']);browser.assert_called_once()
            self.assertTrue(browser.call_args.args[0].startswith('https://www.ffrm.es/pnfg/NPcd/NFG_VisCalendario_Vis?'))
            self.assertEqual(parser.call_args.args[0],'public calendar')

    def test_calendar_access_denial_does_not_open_another_transport(self):
        from urllib.error import HTTPError
        class Public:
            def get(self,url):
                if url.endswith('/pnfg/'):return 'public landing'
                raise HTTPError(url,403,'denied',{},None)
        p={'federation':'murcia','season_id':'22','competition_id':'1','group_id':'2'}
        with patch('official_sources.browser_page') as browser:
            with self.assertRaises(HTTPError):read_calendar(Public(),p)
            browser.assert_not_called()

    def test_empty_public_landing_page_does_not_prevent_reading_real_calendar(self):
        from fixtures_refresh import read_calendar
        class Public:
            def __init__(self):self.calls=[]
            def get(self,url):
                self.calls.append(url)
                if url=='https://www.ffrm.es/pnfg/':raise ValueError('La fuente ha devuelto una respuesta vacía; no se guarda como calendario válido')
                return 'valid public calendar'
        p={'federation':'murcia','season_id':'22','competition_id':'1','group_id':'2'};client=Public()
        with patch('fixtures_refresh.parse_murcia_calendar',return_value=['game']):
            self.assertEqual(read_calendar(client,p),['game']);self.assertEqual(read_calendar(client,p),['game'])
        self.assertEqual(client.calls.count('https://www.ffrm.es/pnfg/'),1)

    def test_denial_of_landing_page_still_stops_the_source(self):
        from fixtures_refresh import read_calendar
        from urllib.error import HTTPError
        class Public:
            def __init__(self):self.calls=[]
            def get(self,url):self.calls.append(url);raise HTTPError(url,403,'denied',{},None)
        client=Public();p={'federation':'murcia','season_id':'22','competition_id':'1','group_id':'2'}
        with self.assertRaises(HTTPError):read_calendar(client,p)
        self.assertEqual(client.calls,['https://www.ffrm.es/pnfg/'])
