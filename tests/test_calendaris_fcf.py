import copy
import sys
import unittest
from datetime import datetime,date,timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from calendaris_fcf import parse_calendar,reviewed_scope
from fixtures_refresh import refresh_region,read_calendar
from sync import apply_roster

P={'id':'p','federation':'catalunya','team_id':'44581','group_id':'58161945','team':'UNIO F. BASE JABAC I TERRASSA A','source':'https://www.fcf.cat/ca/clubs/u/categories/u-a-1j','season':'2026-2027','competition_id':None}
S={'id':940643,'team':P['team'],'competition':'JUVENIL PRIMERA DIVISIÓ','group':'GRUP 8'}
UP={'team_id':940643,'last_updated':'2026-11-29T12:00:00+00:00','needs_refresh':1}
AT=datetime(2026,11,30,12,tzinfo=timezone.utc)
ICS='''BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:public-id@fcf.cat
DTSTART;TZID=Europe/Madrid:20261213T160000
SUMMARY:⚽️ UNIO F. BASE JABAC I TERRASSA A vs SURIA\\, C.E. A
LOCATION:CAMPO
DESCRIPTION:JUVENIL PRIMERA DIVISIÓ | GRUP 8 | Jornada 11 | CAMPO
END:VEVENT
END:VCALENDAR
'''

class CalendarisTests(unittest.TestCase):
    def test_calendar_keeps_upstream_sync_distinct_from_download_and_never_infers_statistics(self):
        m=parse_calendar(ICS,P,S,UP,AT)[0]
        self.assertEqual(m['time'],'16:00');self.assertEqual(m['round'],11)
        self.assertEqual(m['schedule_upstream_checked_at'],UP['last_updated'])
        self.assertEqual(m['participation'],{});self.assertIsNone(m['score_home'])
        self.assertEqual(m['schedule_provider'],'Calendaris.cat')
    def test_foreign_team_group_competition_old_season_and_stale_sync_are_rejected(self):
        for raw in [ICS.replace(P['team'],'OTHER'),ICS.replace('GRUP 8','GRUP 9'),ICS.replace('JUVENIL PRIMERA DIVISIÓ','FUTSAL'),ICS.replace('20261213','20251213')]:
            with self.assertRaises(ValueError):parse_calendar(raw,P,S,UP,AT)
        with self.assertRaises(ValueError):parse_calendar(ICS,P,S,{**UP,'last_updated':'2026-11-01T12:00:00+00:00'},AT)
        with self.assertRaises(ValueError):parse_calendar(ICS,P,S,{**UP,'team_id':7},AT)
        with self.assertRaises(ValueError):reviewed_scope({**P,'season':'2025-2026'})
    def test_date_only_event_never_creates_a_midnight_match(self):
        m=parse_calendar(ICS.replace('DTSTART;TZID=Europe/Madrid:20261213T160000','DTSTART;VALUE=DATE:20261213'),P,S,UP,AT)[0]
        self.assertIsNone(m['time']);self.assertEqual(m['status'],'time_pending')
    def test_utc_and_folded_names_are_supported(self):
        raw=ICS.replace('DTSTART;TZID=Europe/Madrid:20261213T160000','DTSTART:20261213T150000Z').replace('JABAC I TERRASSA','JABAC I \n TERRASSA')
        self.assertEqual(parse_calendar(raw,P,S,UP,AT)[0]['time'],'16:00')
    def test_official_denial_is_not_retried_for_every_team_in_the_same_run(self):
        c=type('Client',(),{'cache':{}})()
        with patch('official_sources.browser_page',side_effect=ValueError('denied')) as primary,patch('calendaris_fcf.calendar',return_value=[{}]) as backup,patch('wana_subscription.canonical_scope',return_value=None):
            read_calendar(c,P);read_calendar(c,{**P,'team_id':'2'})
            self.assertEqual(primary.call_count,1);self.assertEqual(backup.call_count,2)
    def test_backup_retains_existing_fixture_id_scores_and_statistics(self):
        m=parse_calendar(ICS,P,S,UP,AT)[0];old={**m,'id':'catalunya-123','status':'finished','score_home':2,'score_away':0,'player_ids':['p']}
        f={'season':'2026-2027','players':[{**P,'stats':{'minutes':90},'updated_at':'old-stats'}],'matches':[old],'federations':[{'id':'catalunya'}]};r={'season':'2026-2027','players':[P]}
        result=refresh_region(f,r,r,'catalunya',client=object(),reader=lambda *a:[m],clock=lambda:AT.isoformat(),today=date(2026,11,30))
        self.assertEqual(result['federations'][0]['fixtures_status'],'backup')
        self.assertEqual(len(result['matches']),1);self.assertEqual(result['matches'][0]['id'],'catalunya-123')
        self.assertEqual(result['matches'][0]['score_home'],2);self.assertEqual(result['matches'][0]['status'],'finished')
        self.assertEqual(result['players'][0]['stats'],f['players'][0]['stats']);self.assertEqual(result['players'][0]['updated_at'],'old-stats')
    def test_an_older_backup_cannot_replace_a_newer_different_kickoff(self):
        m=parse_calendar(ICS,P,S,UP,AT)[0]
        old={**m,'id':'catalunya-123','time':'18:00','player_ids':['p'],'schedule_upstream_checked_at':AT.isoformat()}
        f={'season':'2026-2027','players':[P],'matches':[old],'federations':[{'id':'catalunya'}]};r={'season':'2026-2027','players':[P]}
        # The newer saved hour is reused until its next scheduled check.
        result=refresh_region(f,r,r,'catalunya',client=object(),reader=lambda *a:[m],clock=lambda:AT.replace(hour=18).isoformat(),today=date(2026,11,30))
        self.assertEqual(result['matches'][0]['time'],'18:00')
        self.assertEqual(result['matches'][0]['schedule_status'],'unconfirmed')
        self.assertEqual(result['federations'][0]['fixtures_groups_checked'],0)
    def test_official_and_backup_ids_merge_without_erasing_verified_results(self):
        primary={**parse_calendar(ICS,P,S,UP,AT)[0],'id':'catalunya-official','schedule_provider':None,'schedule_upstream_checked_at':None,'updated_at':AT.isoformat(),'status':'finished','score_home':2,'score_away':0,'player_ids':['p'],'participation':{'p':{'minutes':90}}}
        backup={**parse_calendar(ICS,P,S,UP,AT)[0],'player_ids':['other'],'updated_at':'2026-12-01T12:00:00+00:00'}
        other={**P,'id':'other','team':'SURIA, C.E. A','team_id':'2'}
        feed={'players':[P,other],'matches':[primary,backup]}
        result=apply_roster(feed,{'players':[P,other]})
        self.assertEqual(len(result['matches']),1)
        m=result['matches'][0];self.assertEqual(m['id'],'catalunya-official')
        self.assertEqual(m['score_home'],2);self.assertEqual(m['participation']['p']['minutes'],90)
        self.assertEqual(set(m['player_ids']),{'p','other'});self.assertTrue(m['is_internal_matchup'])
    def test_newer_calendar_without_results_cannot_remove_an_older_closed_act(self):
        primary={**parse_calendar(ICS,P,S,UP,AT)[0],'id':'catalunya-official','schedule_provider':None,'schedule_upstream_checked_at':None,'updated_at':UP['last_updated'],'status':'finished','score_home':2,'score_away':0,'player_ids':['p'],'participation':{'p':{'minutes':90}}}
        backup={**parse_calendar(ICS,P,S,{**UP,'last_updated':AT.isoformat()},AT)[0],'player_ids':['p'],'updated_at':AT.isoformat()}
        result=apply_roster({'players':[P],'matches':[primary,backup]},{'players':[P]})
        self.assertEqual(result['matches'][0]['status'],'finished')
        self.assertEqual(result['matches'][0]['participation']['p']['minutes'],90)
    def test_old_historical_disagreement_does_not_block_upcoming_fixtures(self):
        m=parse_calendar(ICS,P,S,UP,AT)[0]
        historical={**m,'id':'old','round':1,'date':'2026-09-20','time':'18:00','schedule_upstream_checked_at':AT.isoformat(),'player_ids':['p']}
        copy_old={**historical,'time':'16:00','schedule_upstream_checked_at':UP['last_updated']}
        f={'season':'2026-2027','players':[P],'matches':[historical],'federations':[{'id':'catalunya'}]};r={'season':'2026-2027','players':[P]}
        result=refresh_region(f,r,r,'catalunya',client=object(),reader=lambda *a:[m,copy_old],clock=lambda:AT.isoformat(),today=date(2026,11,30))
        self.assertEqual(result['federations'][0]['fixtures_groups_checked'],1)
        self.assertEqual(next(x for x in result['matches'] if x['id']=='old')['time'],'18:00')

if __name__=='__main__':unittest.main()
