import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from fcf_reviewed_identity import reviewed
from registry import resolve_player
from sync import catalunya
R={'federation':'catalunya','name':'Ignacio Lautaro Barzola','collaborator':'Prueba local','source':'https://www.fcf.cat/ca/clubs/mollerussa-cfj/categories/mollerussa-cfj-a-pj','match_duration':90,'age_category':'juvenil'}

class ReviewedIdentityTests(unittest.TestCase):
    def test_only_the_reviewed_name_team_and_season_are_accepted_and_evidence_expires(self):
        self.assertEqual(reviewed(R,'2026-2027',date(2026,11,30))['player_id'],'53887090')
        for edit in [{'name':'Otro Jugador'},{'source':R['source']+'?other=1'},{'federation':'madrid'}]:self.assertIsNone(reviewed({**R,**edit},'2026-2027',date(2026,11,30)))
        self.assertIsNone(reviewed(R,'2025-2026',date(2026,11,30)))
        self.assertIsNotNone(reviewed(R,'2026-2027',date(2026,12,30)))
        self.assertIsNone(reviewed(R,'2026-2027',date(2026,12,31)))

    @patch('fcf_reviewed_identity.date', wraps=date)
    def test_403_intake_uses_official_evidence_but_still_requires_a_valid_calendar(self, clock):
        clock.today.return_value = date(2026,12,30)
        client=type('Client',(),{'get':lambda self,url:(_ for _ in ()).throw(HTTPError(url,403,'denied',{},None))})()
        with patch('calendaris_fcf.calendar',return_value=[{'id':'one'}]):
            p=resolve_player(R,{'season':'2026-2027','players':[]},client)
        self.assertEqual(p['collaborator'],R['collaborator']);self.assertEqual(p['team_id'],'34032')
        with patch('calendaris_fcf.calendar',return_value=[]):
            with self.assertRaises(ValueError):resolve_player(R,{'season':'2026-2027','players':[]},client)
        clock.today.return_value = date(2026,12,31)
        with self.assertRaises(HTTPError):
            resolve_player(R,{'season':'2026-2027','players':[]},client)
    def test_a_calendar_only_initial_profile_never_fabricates_zero_stats(self):
        with patch('calendaris_fcf.calendar',return_value=[{'id':'one'}]):result=catalunya(object(),{**R,'_calendar_only':True,'reviewed_identity':{'reviewed_on':'2026-11-30'}})
        self.assertTrue(all(v is None for v in result['stats'].values()))
        self.assertFalse(result['calendar_complete'])
        with patch('sync._catalunya_team',side_effect=ValueError('no act data')):
            with self.assertRaises(ValueError):catalunya(object(),{**R,'reviewed_identity':{'reviewed_on':'2026-11-30'}})

if __name__=='__main__':unittest.main()
