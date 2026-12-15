import copy
import sys
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from refresh_statistics import preserve_upcoming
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
