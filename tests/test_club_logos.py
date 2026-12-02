import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from club_logos import restore_logos
from valencia_fixtures import merge_fixture

URL='https://files.fcf.cat/escudos/club.png'
OTHER='https://files.fcf.cat/escudos/other.png'
M=dict(id='catalunya-1',federation='catalunya',season='2026-2027',competition_id='1',group_id='2',round=1,home='CLUB "A"',away='RIVAL',home_team_id='10',away_team_id='20',home_logo=URL,away_logo=OTHER,player_ids=['p'],participation={},status='scheduled',score_home=None,score_away=None,date='2026-12-05',time='18:00',updated_at='2026-11-25')


class ClubLogosTests(unittest.TestCase):
    def test_calendar_refresh_retains_logos_but_clears_a_removed_time(self):
        fresh={**M,'home_logo':None,'away_logo':None,'time':None,'status':'time_pending'}
        merged=merge_fixture(M,fresh,'2026-12-02')
        self.assertEqual((merged['home_logo'],merged['away_logo']),(URL,OTHER))
        self.assertIsNone(merged['time'])
        self.assertEqual(merge_fixture(M,{**fresh,'home_logo':OTHER},'today')['home_logo'],OTHER)

    def test_changed_side_does_not_inherit_the_wrong_club(self):
        for change in [{'home':'OTHER'},{'home_team_id':'99'}]:
            self.assertIsNone(merge_fixture(M,{**M,**change,'home_logo':None},'today')['home_logo'])

    def test_historical_crests_repair_backup_calendars_without_changing_sporting_data(self):
        blank={**M,'id':'calendaris-2','home':'CLUB A','home_logo':None,'away_logo':None,'round':2,'date':'2026-12-12'}
        feed=dict(season='2026-2027',matches=[copy.deepcopy(M),blank]);before=copy.deepcopy(feed)
        restore_logos(feed)
        self.assertEqual((blank['home_logo'],blank['away_logo']),(URL,OTHER))
        for m,old in zip(feed['matches'],before['matches']):
            self.assertEqual({k:v for k,v in m.items() if not k.endswith('_logo')},{k:v for k,v in old.items() if not k.endswith('_logo')})

    def test_ambiguous_names_and_other_federations_or_seasons_are_not_used(self):
        for change in [{'federation':'madrid'},{'season':'2025-2026'},{'home_team_id':'99'}]:
            blank={**M,**change,'home_logo':None};restore_logos(dict(season='2026-2027',matches=[copy.deepcopy(M),blank]))
            self.assertIsNone(blank['home_logo'])
        blank={**M,'home_team_id':None,'home_logo':None}
        restore_logos(dict(season='2026-2027',matches=[copy.deepcopy(M),{**M,'home_team_id':'99','home_logo':OTHER},blank]))
        self.assertIsNone(blank['home_logo'])

    def test_legacy_madrid_image_urls_are_repaired(self):
        m={**M,'home_logo':'https://www.rffm.es/pnfg/pimg/Clubes/club.png'}
        restore_logos(dict(season='2026-2027',matches=[m]))
        self.assertEqual(m['home_logo'],'https://appweb.rffm.es/pnfg/pimg/Clubes/club.png')

    def test_followed_club_crest_can_come_from_its_verified_player_profile(self):
        blank={**M,'home_logo':None,'away_logo':None}
        feed=dict(season='2026-2027',players=[dict(federation='catalunya',team='CLUB A',team_id='10',logo=URL)],matches=[blank])
        restore_logos(feed)
        self.assertEqual(blank['home_logo'],URL)
        self.assertIsNone(blank['away_logo'])
