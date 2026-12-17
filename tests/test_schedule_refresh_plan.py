import copy
import json
import sys
import unittest
from datetime import date
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from fixtures_refresh import refresh_region
from valencia_fixtures import refresh, backup
from schedule_refresh_plan import mark_failed, timestamp
from test_fixtures_refresh import F, R, P, M, AT
from test_valencia_fixtures import API, F as VF, R as VR, M as VM, AT as VAT


def persisted(feed):
    # Each call represents a separate Actions process, not an in-memory cache.
    return json.loads(json.dumps(feed))


class ScheduleRefreshPlanTests(unittest.TestCase):
    def regional(self, feed, stamp, reader, roster=R):
        return refresh_region(persisted(feed), roster, roster, 'murcia', client=object(),
                              reader=reader, clock=lambda:stamp, today=date.fromisoformat(stamp[:10]))

    def test_confirmed_hour_survives_other_jobs_without_another_source_read(self):
        calls=[]
        def reader(*args):
            calls.append(1)
            return [{**M,'time':'17:00','status':'scheduled'}]
        first=self.regional(F,AT,reader)
        second=self.regional(first,'2026-11-27T12:15:00+00:00',reader)
        self.assertEqual(len(calls),1)
        self.assertEqual(first['matches'],second['matches'])
        self.assertEqual(second['federations'][0]['fixtures_checked_at'],AT)
        self.assertEqual(second['players'][0]['fixtures_checked_at'],AT)
        # A later due read detects an actual rescheduling.
        third=self.regional(second,'2026-11-27T18:00:00+00:00',
                            lambda *args:[{**M,'time':'19:00','status':'scheduled'}])
        self.assertEqual(third['matches'][0]['time'],'19:00')
        self.assertEqual(third['matches'][0]['schedule_checked_at'],'2026-11-27T18:00:00+00:00')
        self.assertEqual(third['players'][0]['stats'],F['players'][0]['stats'])

    def test_near_kickoff_checks_every_half_hour_instead_of_every_job(self):
        calls=[]
        def reader(*args):
            calls.append(1)
            return [{**M,'time':'17:00','status':'scheduled'}]
        first=self.regional(F,'2026-11-29T10:00:00+00:00',reader)
        second=self.regional(first,'2026-11-29T10:15:00+00:00',reader)
        self.regional(second,'2026-11-29T10:30:00+00:00',reader)
        self.assertEqual(len(calls),2)

    def test_last_48_hours_check_hourly_and_do_not_freeze_a_known_hour(self):
        calls=[]
        def reader(*args):
            calls.append(1)
            return [{**M,'time':'17:00','status':'scheduled'}]
        first=self.regional(F,'2026-11-28T10:00:00+00:00',reader)
        second=self.regional(first,'2026-11-28T10:30:00+00:00',reader)
        self.assertEqual(len(calls),1)
        self.regional(second,'2026-11-28T11:00:00+00:00',reader)
        self.assertEqual(len(calls),2)

    def test_publisher_pause_longer_than_our_backoff_is_preserved(self):
        from schedule_refresh_plan import RefreshPlan
        feed=copy.deepcopy(F)
        plan=RefreshPlan(feed,'murcia','regional',lambda:AT)
        plan.failure([P],AT,'2026-11-28T12:00:00Z')
        plan.finish()
        resumed=RefreshPlan(persisted(feed),'murcia','regional',lambda:'2026-11-28T11:00:00+00:00')
        self.assertFalse(resumed.due([P]))

    def test_transient_failure_preserves_recent_hour_then_backs_off(self):
        first=self.regional(F,AT,lambda *args:[{**M,'time':'17:00','status':'scheduled'}])
        calls=[]
        def unavailable(*args):
            calls.append(1)
            raise ValueError('temporary empty response')
        failed=self.regional(first,'2026-11-27T18:00:00+00:00',unavailable)
        self.assertEqual(failed['matches'],first['matches'])
        self.assertEqual(failed['matches'][0]['schedule_checked_at'],AT)
        skipped=self.regional(failed,'2026-11-27T18:15:00+00:00',unavailable)
        again=self.regional(skipped,'2026-11-27T18:30:00+00:00',unavailable)
        self.regional(again,'2026-11-27T19:00:00+00:00',unavailable)
        self.assertEqual(len(calls),2)
        saved=copy.deepcopy(first['matches'][0])
        mark_failed(saved,timestamp('2026-11-28T12:01:00+00:00'))
        self.assertEqual(saved['schedule_status'],'unconfirmed')
        self.assertEqual(saved['time'],'17:00')

    def test_new_owner_and_changed_team_bypass_old_calendar_plan(self):
        first=self.regional(F,AT,lambda *args:[{**M,'time':'17:00','status':'scheduled'}])
        roster={**R,'players':[P,{**P,'id':'new-player'}]}
        feed=copy.deepcopy(first);feed['players'].append({**P,'id':'new-player'})
        calls=[]
        def reader(client,p):
            calls.append(p['team_id'])
            return [{**M,'time':'17:00','status':'scheduled'}]
        added=self.regional(feed,'2026-11-27T12:15:00+00:00',reader,roster)
        self.assertEqual(calls,['1'])
        self.assertEqual(added['matches'][0]['player_ids'],['new-player','p'])
        changed={**R,'players':[{**P,'team_id':'7','group_id':'8','identity_revision':2,'_identity_revision':2}]}
        self.regional(first,'2026-11-27T12:15:00+00:00',reader,changed)
        self.assertEqual(calls,['1','7'])

    def test_collaborator_change_does_not_reread_the_federation(self):
        first=self.regional(F,AT,lambda *args:[{**M,'time':'17:00','status':'scheduled'}])
        roster={**R,'players':[{**P,'collaborator':'Nueva persona'}]}
        self.regional(first,'2026-11-27T12:15:00+00:00',
                      lambda *args:self.fail('assignment must not trigger a source read'),roster)

    def test_secondary_team_has_its_own_plan(self):
        first=self.regional(F,AT,lambda *args:[{**M,'time':'17:00','status':'scheduled'}])
        roster={**R,'players':[{**P,'additional_teams':[{**P,'team_id':'4','group_id':'5','team':'CLUB B'}]}]}
        calls=[]
        def reader(client,p):
            calls.append(p['team_id'])
            return [{**M,'id':'other','group_id':'5','home_team_id':'4','home':'CLUB B','time':'12:00'}]
        self.regional(first,'2026-11-27T12:15:00+00:00',reader,roster)
        self.assertEqual(calls,['4'])

    def test_recent_existing_evidence_bootstraps_without_first_deployment_surge(self):
        feed=copy.deepcopy(F)
        feed['matches']=[{**M,'time':'17:00','status':'scheduled','schedule_status':'ok','schedule_checked_at':AT}]
        result=self.regional(feed,'2026-11-27T12:15:00+00:00',
                             lambda *args:self.fail('the existing verified calendar is fresh'))
        self.assertEqual(result['matches'],feed['matches'])

    def test_valencia_group_is_cached_between_processes(self):
        first=refresh(VF,VR,VR,API(),today=date(2026,11,26),clock=lambda:VAT)
        api=API()
        second=refresh(persisted(first),VR,VR,api,today=date(2026,11,26),clock=lambda:'2026-11-26T12:15:00+00:00')
        self.assertEqual(api.calls,[])
        self.assertEqual(second['matches'],first['matches'])
        self.assertEqual(second['federations'][0]['fixtures_checked_at'],VAT)

    def test_valencia_failed_official_probe_keeps_cached_backup_without_rereading_it(self):
        def reader(*args):
            return [{**VM,'schedule_provider':'Backup','schedule_evidence_kind':'public_page','schedule_evidence_at':VAT}]
        first=backup(VF,VR,VR,today=date(2026,11,26),clock=lambda:VAT,reader=reader)
        api=API(fail=True)
        official=refresh(persisted(first),VR,VR,api,today=date(2026,11,26),clock=lambda:'2026-11-26T12:15:00+00:00')
        self.assertEqual(len(api.calls),1)  # Backup evidence never claims official API success.
        saved=backup(official,VR,VR,today=date(2026,11,26),clock=lambda:'2026-11-26T12:15:00+00:00',
                     reader=lambda *args:self.fail('backup still valid, no second fetch'))
        self.assertEqual(saved['matches'],first['matches'])
        self.assertEqual(saved['federations'][0]['fixtures_status'],'backup')
        self.assertEqual(saved['federations'][0]['fixtures_checked_at'],VAT)

    def test_valencia_denial_persists_backoff_for_all_groups(self):
        from urllib.error import HTTPError
        class Denied(API):
            def get(self,*args,**kwargs):
                self.calls.append(args)
                raise HTTPError('https://ffcv.es/',403,'Forbidden',{},None)
        roster={**VR,'players':[VR['players'][0],{**VR['players'][0],'id':'other','group_id':'4'}]}
        feed=copy.deepcopy(VF);feed['players'].append(roster['players'][1])
        first=refresh(feed,roster,roster,Denied(),today=date(2026,11,26),clock=lambda:VAT)
        api=Denied()
        refresh(persisted(first),roster,roster,api,today=date(2026,11,26),clock=lambda:'2026-11-26T12:15:00+00:00')
        self.assertEqual(api.calls,[])
