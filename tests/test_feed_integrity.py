import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from validate_feed import validate,health

F={'schema_version':1,'season':'2026-2027','registry_revision':1,'generated_at':'2026-12-02T10:00:00Z',
   'federations':[{'id':i,'fixtures_status':'ok'} for i in ['madrid','catalunya','murcia','valencia']],
   'players':[{'id':'p','name':'Player','team':'Club','collaborator':'Person','federation':'madrid','stats':{'minutes':None}}],
   'matches':[{'id':'m','home':'A','away':'B','date':'2026-12-05','time':'18:00','federation':'madrid','status':'scheduled','player_ids':['p']}]}


class FeedIntegrityTests(unittest.TestCase):
    def test_valid_unknown_stats_are_not_zeroed(self):
        original=copy.deepcopy(F);self.assertTrue(validate(F));self.assertEqual(F,original)
    def test_corrupt_matches_and_cross_region_or_inactive_assignments_are_rejected(self):
        for change in [{'time':'25:30'},{'date':'2026-02-31'},{'player_ids':['unknown']},{'federation':'valencia'},{'participation':{'unknown':{'minutes':30}}}]:
            f=copy.deepcopy(F);f['matches'][0].update(change)
            with self.assertRaises(ValueError):validate(f)
        with self.assertRaises(ValueError):validate(F,{'season':F['season'],'players':[{'id':'p','active':False}]})
    def test_duplicates_invalid_statistics_and_missing_federations_are_rejected(self):
        for key in ['players','matches','federations']:
            f=copy.deepcopy(F);f[key].append(copy.deepcopy(f[key][0]))
            with self.assertRaises(ValueError):validate(f)
        f=copy.deepcopy(F);f['players'][0]['stats']['minutes']=-1
        with self.assertRaises(ValueError):validate(f)
    def test_backup_is_visible_in_health_instead_of_claiming_full_success(self):
        f=copy.deepcopy(F);f['federations'][1]['fixtures_status']='backup'
        result=health(f);self.assertEqual(result['status'],'attention');self.assertTrue(result['validation_ok'])
        self.assertTrue(any('respaldo' in x for x in result['warnings']))
