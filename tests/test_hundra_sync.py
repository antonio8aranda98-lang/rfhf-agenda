import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from sync_hundra import sync,URL,NoRedirect
from registry_remote import reconcile


class Reply:
    url=URL
    def __init__(self,result):self.result=result
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def read(self,limit):return json.dumps(self.result).encode()[:limit]


class HundraSyncTests(unittest.TestCase):
    def test_disabled_does_not_make_requests(self):
        class Bad:
            def open(self,*args,**kwargs):raise AssertionError('No network')
        self.assertEqual(sync('',Bad()),{'state':'disabled'})

    def test_only_calls_fixed_trigger_and_never_accepts_os_player_data_from_runner(self):
        class Fake:
            def open(self,request,timeout):
                self.request=request;self.timeout=timeout;return Reply({'ok':True,'changed':True})
        fake=Fake();self.assertEqual(sync('x'*43,fake),{'state':'ok','changed':True})
        self.assertEqual(fake.request.full_url,URL);self.assertEqual(fake.request.data,b'{}');self.assertEqual(fake.timeout,25)

    def test_redirect_is_never_followed_with_service_authorization(self):
        self.assertIsNone(NoRedirect().redirect_request(None,None,302,'',{},'https://example.invalid'))

    def test_failed_or_oversized_response_is_not_a_success(self):
        class Fake:
            def __init__(self,result):self.result=result
            def open(self,*args,**kwargs):return Reply(self.result)
        for result in [{'ok':False},{'ok':True,'padding':'x'*5000}]:
            with self.assertRaises(ValueError):sync('x'*43,Fake(result))

    def test_new_os_player_without_source_stays_pending_without_resolver_call(self):
        desired={'season':'2026-2027','revision':2,'players':[{'id':'p-new','name':'Persona Demo','federation':'madrid','collaborator':'Colaborador Demo','awaiting_team_source':True}]}
        def resolver(*args,**kwargs):raise AssertionError('No sports request without source')
        roster,status=reconcile({'season':'2026-2027','players':[]},desired,resolver=resolver)
        self.assertEqual(roster['players'],[]);self.assertEqual(status['players'][0]['state'],'pending')

    def test_changed_os_club_hides_old_profile_until_source_is_confirmed(self):
        current={'season':'2026-2027','players':[{'id':'p-old','active':True,'source':'old-source'}]}
        desired={'season':'2026-2027','revision':3,'players':[{'id':'p-old','awaiting_team_source':True,'_identity_revision':3}]}
        roster,status=reconcile(current,desired)
        self.assertFalse(roster['players'][0]['active']);self.assertEqual(roster['players'][0]['source'],'old-source');self.assertEqual(status['players'][0]['state'],'pending')
