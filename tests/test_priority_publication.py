import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import registry_remote as registry


class PriorityPublicationTests(unittest.TestCase):
    def run_registry(self,mode,revision=2,new_calendar=True,changed=True):
        old=dict(id='old',name='Jugador antiguo',team='Equipo antiguo',team_id='old-team',
                 federation='madrid',collaborator='Persona Uno',source='https://www.rffm.es/fichaequipo/1',active=True)
        new={**old,'id':'new','name':'Jugador nuevo','team':'Equipo nuevo','team_id':'new-team'}
        before={'season':'2026-2027','registry_revision':1,'players':[old]}
        feed=dict(schema_version=1,season=before['season'],registry_revision=1,
                  players=[{**old,'updated_at':'2026-12-17T10:00:00+00:00','stats':{'minutes':90}}],
                  matches=[],federations=[{'id':'madrid'}])
        desired={'season':before['season'],'revision':revision,'players':[old,new] if new_calendar else [old]}
        previous={'revision':1,'resolver_version':registry.RESOLVER_VERSION,'players':[{'id':'old','state':'verified'}]}
        target='new' if new_calendar else 'old'
        ids=[] if mode=='controls' else [target]
        intake=dict(mode=mode,resolve_ids=ids,calendar_ids=ids)
        resolved={**before,'registry_revision':revision,'players':desired['players']}
        status={'revision':revision,'resolver_version':registry.RESOLVER_VERSION,
                'players':[{'id':p['id'],'state':'verified'} for p in desired['players']]}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'data').mkdir();(root/'docs/data').mkdir(parents=True)
            for path,data in [('data/roster.json',before),('docs/data/feed.json',feed),('docs/data/registry-status.json',previous)]:
                (root/path).write_text(json.dumps(data))
            output=root/'outputs'
            with patch.object(registry,'ROOT',root),patch.object(registry,'fetch_registry',return_value=desired),\
                 patch.object(registry,'intake_plan',return_value=intake),patch.object(registry,'needed',return_value=changed),\
                 patch.object(registry,'calendars_due',return_value=False),\
                 patch.object(registry,'reconcile',return_value=(resolved,status)) as resolve,\
                 patch.dict(os.environ,{'GITHUB_OUTPUT':str(output)}):
                registry.main(priority=True)
            outputs=dict(line.split('=',1) for line in output.read_text().splitlines())
            return outputs,resolve.call_args,json.loads((root/'docs/data/feed.json').read_text())

    def test_new_registration_publishes_without_a_general_calendar_batch(self):
        outputs,call,feed=self.run_registry('priority')
        self.assertEqual(call.kwargs['selected_ids'],{'new'})
        self.assertEqual(outputs['priority_publish'],'true')
        self.assertEqual(outputs['intake_count'],'1')
        self.assertEqual(feed['players'][0]['stats']['minutes'],90)

    def test_assignment_or_removal_publishes_without_any_calendar_intake(self):
        outputs,call,feed=self.run_registry('controls',new_calendar=False)
        self.assertEqual(call.kwargs['selected_ids'],set())
        self.assertEqual(outputs['priority_publish'],'true')
        self.assertEqual(outputs['intake_count'],'0')

    def test_old_profile_retry_does_not_starve_general_schedule_updates(self):
        outputs,_,_=self.run_registry('backfill',revision=1,new_calendar=False)
        self.assertEqual(outputs['priority_publish'],'false')
        self.assertEqual(outputs['intake_count'],'1')

    def test_ready_first_calendar_gets_priority_even_for_an_older_registration(self):
        outputs,_,_=self.run_registry('backfill',revision=1)
        self.assertEqual(outputs['priority_publish'],'true')

    def test_unchanged_portfolio_has_no_calendar_intake(self):
        outputs,call,_=self.run_registry('backfill',revision=1,new_calendar=False,changed=False)
        self.assertIsNone(call)
        self.assertEqual(outputs['changed'],'false')
        self.assertEqual(outputs['priority_publish'],'false')
        self.assertEqual(outputs['intake_count'],'0')
