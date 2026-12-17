import copy
import json
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from team_discovery import TeamDiscovery, SearchClient, hints, eligible, safe_link, MAX_REQUESTS
from registry_remote import reconcile
from registry import resolve_player
from intake_priority import fingerprint, plan

SOURCE='https://www.rffm.es/fichaequipo/123'
ENTRY={'id':'demo','name':'Persona Ficticia Apellidos','federation':'madrid','collaborator':'Colaborador Demo',
       'reported_club':'Club Ejemplo','reported_squad':'Juvenil B','reported_league':'Preferente','age_category':'juvenil','awaiting_team_source':True,'_identity_revision':3}
CANDIDATE={'source':SOURCE,'team':"CLUB EJEMPLO 'B'",'label':'PREFERENTE JUVENIL'}


class FakeClient:
    def __init__(self):self.cache={};self.calls=[]
    def get(self,url,headers=None):
        self.calls.append(url)
        if url in self.cache:return self.cache[url]
        raise AssertionError('Unexpected public request '+url)
    def next_props(self,url):return json.loads(self.get(url))


class Directory(TeamDiscovery):
    def __init__(self,candidates=None):
        self.raw=FakeClient();super().__init__({'madrid':self.raw});self.candidates=candidates if candidates is not None else [CANDIDATE]
    def madrid(self,entry,client):return copy.deepcopy(self.candidates)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):self.roster={'season':'2026-2027','players':[]};self.desired={**self.roster,'revision':3,'players':[copy.deepcopy(ENTRY)]}

    def success(self,request,roster,client=None):
        return {**request,'id':'temporary','team':"CLUB EJEMPLO 'B'",'official_name':'APELLIDOS, PERSONA FICTICIA','player_id':'321','team_id':'123','team_age_category':'juvenil','competition_label':'PREFERENTE JUVENIL','active':True}

    def test_auto_lookup_preserves_public_id_and_caches_only_same_sporting_control(self):
        discovery=Directory()
        updated,status=reconcile(self.roster,self.desired,resolver=self.success,discovery=discovery,selected_ids={'demo'})
        self.assertEqual(updated['players'][0]['id'],'demo')
        self.assertEqual(status['players'][0]['automatic_source'],SOURCE)
        self.assertEqual(status['players'][0]['state'],'verified')
        self.desired['players'][0]['collaborator']='Otro Colaborador'
        class NoLookup:
            def resolve(self,*args):raise AssertionError('No lookup for an assignment')
        again,after=reconcile(updated,self.desired,previous_status=status,discovery=NoLookup())
        self.assertEqual(after['players'][0]['state'],'verified');self.assertEqual(again['players'][0]['collaborator'],'Otro Colaborador')
        self.assertEqual(updated['players'][0]['discovery_fingerprint'],fingerprint(self.desired['players'][0]))

    def test_team_transfer_invalidates_cache_and_hides_old_calendar_even_when_not_selected(self):
        current,status=reconcile(self.roster,self.desired,resolver=self.success,discovery=Directory())
        self.desired['revision']=4;self.desired['players'][0].update(reported_club='Club Nuevo',_identity_revision=4)
        changed,after=reconcile(current,self.desired,previous_status=status,selected_ids=set(),discovery=Directory())
        self.assertFalse(changed['players'][0]['active']);self.assertEqual(after['players'][0]['state'],'pending')
        self.assertEqual(changed['players'][0]['source'],SOURCE)

    def test_ambiguity_or_nonmatching_identity_is_never_published(self):
        for candidates,resolver in [([CANDIDATE,{**CANDIDATE,'source':SOURCE+'4'}],self.success),([CANDIDATE],lambda *a,**k:(_ for _ in ()).throw(ValueError('No matching official name')))]:
            updated,status=reconcile(self.roster,self.desired,resolver=resolver,discovery=Directory(candidates))
            self.assertEqual(updated['players'],[]);self.assertEqual(status['players'][0]['state'],'pending')

    def test_full_real_resolver_rejects_another_player_in_discovered_team(self):
        raw=FakeClient()
        def page(team_members):
            return '<script id="__NEXT_DATA__">'+json.dumps({'props':{'pageProps':{'team':{'nombre_equipo':"CLUB EJEMPLO 'B'",'categoria':'JUVENIL','jugadores_equipo':team_members}}}})+'</script>'
        raw.cache[SOURCE]=page([{'nombre':'APELLIDOS, PERSONA FICTICIA','cod_jugador':'321'}])
        raw.cache['https://www.rffm.es/']= 'public home'
        raw.cache['https://www.rffm.es/fichajugador/321']='<script id="__NEXT_DATA__">'+json.dumps({'props':{'pageProps':{'player':{'nombre_temporada':'2026-2027','codigo_temporada':'22','competiciones_participa':[{'codequipo':'123','codigo_competicion':'1','codgrupo':'2','nombre_competicion':'PREFERENTE JUVENIL','nombre_grupo':'Grupo 1'}]}}}})+'</script>'
        finder=Directory();finder.clients['madrid']=raw
        with patch.dict('registry.ADAPTERS',{'madrid':lambda *a:{'matches':[{'id':'match'}]}}):
            updated,status=reconcile(self.roster,self.desired,discovery=finder)
            self.assertEqual(status['players'][0]['state'],'verified');self.assertEqual(updated['players'][0]['player_id'],'321')
            for name in ['OTRA PERSONA FICTICIA', 'PERSONA FICTICIA APELLIDOS OTRO']:
                desired=copy.deepcopy(self.desired);desired['players'][0]['name']=name
                updated,status=reconcile(self.roster,desired,discovery=finder)
                self.assertEqual(updated['players'],[]);self.assertEqual(status['players'][0]['state'],'pending')
            desired=copy.deepcopy(self.desired);desired['players'][0]['name']='PERSONA FICTICIA'
            updated,status=reconcile(self.roster,desired,discovery=finder)
            self.assertEqual(status['players'][0]['state'],'verified')
            self.assertEqual(updated['players'][0]['player_id'],'321')
            self.assertEqual(updated['players'][0]['id'],desired['players'][0]['id'])
        self.assertTrue(all(url.startswith('https://www.rffm.es/') for url in raw.calls))

    def test_no_team_is_pending_without_requests_and_missing_old_metadata_is_safe(self):
        for club in ['Sin equipo','sin equipos','']:
            entry={**ENTRY,'reported_club':club}
            with self.assertRaises(ValueError):hints(entry)
        finder=Directory();entry={**ENTRY,'reported_club':'sin equipo'}
        with self.assertRaises(ValueError):finder.resolve(entry,self.roster,self.desired,self.success)
        self.assertEqual(finder.raw.calls,[])

    def test_category_league_and_reserve_team_filters(self):
        self.assertTrue(eligible(ENTRY,CANDIDATE))
        for candidate in [{**CANDIDATE,'label':'PRIMERA JUVENIL'},{**CANDIDATE,'label':'PREFERENTE CADETE'},{**CANDIDATE,'team':"CLUB EJEMPLO 'A'"}]:
            self.assertFalse(eligible(ENTRY,candidate))

    def test_denial_stops_this_provider_for_following_players_without_other_urls(self):
        raw=FakeClient()
        def denied(url,headers=None):raw.calls.append(url);raise HTTPError(url,403,'denied',{},None)
        raw.get=denied
        for attempt in range(2):
            bounded=SearchClient(raw)
            with self.assertRaises((HTTPError,ValueError)):bounded.get('https://www.rffm.es/competicion/clubes')
        self.assertEqual(len(raw.calls),1)

    def test_request_budget_and_off_host_directory_links(self):
        raw=FakeClient();client=SearchClient(raw);client.count=MAX_REQUESTS
        with self.assertRaises(ValueError):client.get('https://www.rffm.es/new')
        self.assertEqual(raw.calls,[])
        for href in ['https://evil.invalid/ca/clubs/demo','http://www.fcf.cat/ca/clubs/demo','https://user@www.fcf.cat/ca/clubs/demo','https://www.fcf.cat/ca/clubs/demo#x']:
            with self.assertRaises(ValueError):safe_link('https://www.fcf.cat/ca/clubs',href,'catalunya',r'/ca/clubs/[a-z0-9-]+')

    def test_madrid_directory_uses_returned_ids_and_only_selected_team_category(self):
        raw=FakeClient();finder=TeamDiscovery({'madrid':raw})
        raw.cache['https://www.rffm.es/competicion/clubes?search=EJEMPLO&p=1']='<script id="__NEXT_DATA__">'+json.dumps({'props':{'pageProps':{'clubs':{'clubes':[{'nombre':'CLUB EJEMPLO','codigo_club':'99'}]}}}})+'</script>'
        raw.cache['https://www.rffm.es/fichaclub/99']='<script id="__NEXT_DATA__">'+json.dumps({'props':{'pageProps':{'club':{'equipos_club':[{'codigo_equipo':'123','nombre_equipo':CANDIDATE['team'],'categoria':CANDIDATE['label'],'en_competicion':'1'}]}}}})+'</script>'
        result=finder.resolve(ENTRY,self.roster,self.desired,self.success)
        self.assertEqual(result['discovered_team_source'],SOURCE)

    def test_hint_metadata_does_not_invalidate_already_manually_verified_players(self):
        entry={**ENTRY,'source':SOURCE};entry.pop('awaiting_team_source')
        self.assertEqual(fingerprint(entry),fingerprint({**entry,'reported_club':'Changed metadata'}))
        self.assertNotEqual(fingerprint(ENTRY),fingerprint({**ENTRY,'reported_club':'Club Nuevo'}))

    def test_murcia_directory_follows_only_public_club_and_team_ids(self):
        raw=FakeClient();finder=TeamDiscovery({'murcia':raw})
        raw.cache['https://www.ffrm.es/pnfg/NPcd/NFG_Clubes?cod_primaria=3001859&Buscar=1&nclub=EJEMPLO&NPcd_PageLines=25&NPcd_Page=1']='<a href="javascript:Ver(99)">Club Ejemplo</a>'
        raw.cache['https://www.ffrm.es/pnfg/NPcd/NFG_VerClub?cod_primaria=3001859&codigo_club=99']='<table><tr><td><a href="/pnfg/NPcd/NFG_VisEquipos?Codigo_Equipo=123">CLUB EJEMPLO B</a></td><td>PREFERENTE JUVENIL</td></tr></table>'
        rows=finder.murcia({**ENTRY,'federation':'murcia'},SearchClient(raw))
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['label'],'CLUB EJEMPLO B PREFERENTE JUVENIL')
        self.assertIn('Codigo_Equipo=123',rows[0]['source'])

    def test_ffcv_search_uses_current_confirmed_season_and_returned_team_id(self):
        calls=[]
        class API:
            def __init__(self,client):pass
            def get(self,route,**params):
                calls.append((route,params))
                if route=='clubes/ajax_clubes.php':return {'clubes':[{'nombre':'Club Ejemplo','clave_acceso':'99'}]}
                return {'equipos':[{'codequipo':'123','nombre_equipo':'CLUB EJEMPLO B','categoria':'PRIMERA JUVENIL'}]}
        roster={**self.roster,'players':[{'federation':'valencia','season_id':'CURRENT'}]}
        with patch('valencia_data.PublicFFCV',API):
            rows=TeamDiscovery().valencia({**ENTRY,'federation':'valencia'},FakeClient(),roster)
            self.assertEqual(calls[-1][1]['cod_temporada'],'CURRENT')
            self.assertEqual(rows[0]['source'],'https://ffcv.es/competiciones/equipos/equipo.php?cod_equipo=123')
            with self.assertRaises(ValueError):TeamDiscovery().valencia(ENTRY,FakeClient(),self.roster)

    def test_wrong_season_and_unverified_calendar_remain_pending(self):
        for reason in ['Ficha de otra temporada','No se ha verificado el calendario']:
            def reject(*args,**kwargs):raise ValueError(reason)
            updated,status=reconcile(self.roster,self.desired,resolver=reject,discovery=Directory())
            self.assertEqual(updated['players'],[]);self.assertEqual(status['players'][0]['state'],'pending')

    def test_new_lookup_waits_behind_no_other_player_and_does_not_recheck_everybody(self):
        status={'revision':2,'players':[{'id':'old','state':'verified','control_fingerprint':fingerprint({'id':'old','federation':'madrid'})}]}
        desired={**self.desired,'players':[{'id':'old','federation':'madrid'},ENTRY]}
        self.assertEqual(plan(desired,status,{'players':[]})['resolve_ids'],['demo'])

    def test_known_foreign_publisher_expands_club_without_searching_wrong_federation(self):
        source='https://www.ffcm.es/pnfg/NPcd/NFG_VisEquipos?cod_primaria=1000119&Codigo_Equipo=123'
        club='https://www.ffcm.es/pnfg/NPcd/NFG_VerClub?cod_primaria=1000118&codigo_club=99'
        raw=FakeClient();raw.cache[source]='<a href="NFG_VerClub?cod_primaria=1000118&codigo_club=99">Club</a>'
        newsource=source.replace('Equipo=123','Equipo=456')
        raw.cache[club]='<table><tr><td><a href="'+newsource+'">CLUB EJEMPLO B</a></td><td>PREFERENTE JUVENIL</td></tr></table>'
        known={**CANDIDATE,'source':source,'source_request':source,'provider':'ffcm','federation':'madrid','id':'known','team_id':'ffcm-123'}
        roster={**self.roster,'players':[known]};finder=TeamDiscovery({'madrid':FakeClient()})
        with patch('official_sources.client_for',return_value=raw):
            candidates=finder.other_publishers(ENTRY,roster,self.desired,finder.client('madrid'))
        self.assertEqual([x['source'] for x in candidates],[newsource])
        self.assertEqual(finder.client('madrid').calls,[])
        self.assertEqual(finder.catalog(ENTRY,roster,self.desired)[0]['source'],source)

    def test_unique_requested_team_calendar_does_not_invent_player_membership(self):
        def absent(*args,**kwargs):raise ValueError('No se identifica un único jugador')
        provisional={**ENTRY,'team':CANDIDATE['team'],'team_id':'123','registration_status':'pending','source':SOURCE}
        with patch('team_calendar.resolve',return_value=provisional):
            updated,status=reconcile(self.roster,self.desired,resolver=absent,discovery=Directory())
        self.assertEqual(updated['players'][0]['id'],'demo')
        self.assertNotIn('player_id',updated['players'][0])
        self.assertEqual(status['players'][0]['state'],'pending')
        self.assertTrue(status['players'][0]['calendar_available'])
        with patch('team_calendar.resolve',side_effect=AssertionError('Ambiguous team cannot use fallback')):
            updated,status=reconcile(self.roster,self.desired,resolver=absent,discovery=Directory([CANDIDATE,{**CANDIDATE,'source':SOURCE+'4'}]))
        self.assertEqual(updated['players'],[])


if __name__=='__main__':unittest.main()
