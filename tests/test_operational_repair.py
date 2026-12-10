import copy
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from community_backup import parse_calendar,resolve
from valencia_fixtures import backup
from registry_remote import reconcile
from intake_priority import source_ready
from sync import collect_player,new_stats
from wana_calendar import safe,current_team

P={'id':'p','name':'Persona Ejemplo','federation':'valencia','collaborator':'Colaborador Demo','team':'CLUB DEMO A','team_id':'1','competition_id':'2','group_id':'3','season_id':'22','source':'https://ffcv.es/competiciones/equipos/equipo.php?cod_equipo=1','season':'2026-2027','active':True}
HTML='''<title>Partidos de CLUB DEMO A — Primera FFCV Juvenil 2026/27</title><h1>Partidos de CLUB DEMO A</h1><a href="/competicion/2/grupo/3/clasificacion">Clasificación</a><ol><li><span>Jornada 10</span><span>sáb, 12 dic</span><span title="En casa">Casa</span><a href="/equipo/8"><span class="sr-only">Contra </span>RIVAL B</a><span>17:30</span><span></span></li></ol>'''
R={'season':'2026-2027','players':[P]}
M={'id':'valencia-42','federation':'valencia','player_ids':['p'],'home':'CLUB DEMO A','away':'RIVAL B','home_team_id':'1','away_team_id':'8','competition_id':'2','group_id':'3','season':'2026-2027','date':'2026-12-12','time':'12:00','round':10,'status':'scheduled','participation':{},'venue':'CAMPO ANTERIOR','updated_at':'2026-12-01T10:00:00+00:00'}
F={'season':'2026-2027','players':[dict(P,stats={'minutes':123})],'matches':[M],'federations':[{'id':'valencia','fixtures_status':'error','retry_after':'2026-12-10T14:00:00+00:00'}]}


class RepairTests(unittest.TestCase):
    def test_backup_calendar_preserves_exact_team_group_date_and_timezone(self):
        games=parse_calendar(HTML,P,at='2026-12-10T11:00:00+00:00')
        self.assertEqual(len(games),1);m=games[0]
        self.assertEqual((m['home_team_id'],m['away_team_id'],m['date'],m['time']),('1','8','2026-12-12','17:30'))
        self.assertEqual(m['schedule_evidence_kind'],'public_page');self.assertNotIn('schedule_upstream_checked_at',m)
        self.assertEqual(m['participation'],{})

    def test_wrong_team_group_season_or_invalid_date_cannot_replace_a_calendar(self):
        for html in [HTML.replace('2026/27','2025/26'),HTML.replace('/grupo/3/','/grupo/4/'),HTML.replace('CLUB DEMO A','OTHER TEAM'),HTML.replace('12 dic','45 dic')]:
            with self.assertRaises(ValueError):parse_calendar(html,P)

    def test_missing_hour_is_unknown_and_postponement_is_preserved(self):
        for value,status in [('', 'time_pending'),('Aplazado','postponed')]:
            m=parse_calendar(HTML.replace('17:30',value),P)[0]
            self.assertIsNone(m['time']);self.assertEqual(m['status'],status)

    def test_backup_during_primary_pause_keeps_ids_assignments_and_stats(self):
        original=copy.deepcopy(F)
        out=backup(F,R,R,today=date(2026,12,10),clock=lambda:'2026-12-10T11:00:00+00:00',reader=lambda c,p:parse_calendar(HTML,p))
        self.assertEqual(F,original);self.assertEqual(out['players'][0]['stats'],{'minutes':123})
        self.assertEqual(len(out['matches']),1);m=out['matches'][0]
        self.assertEqual((m['id'],m['time']),('valencia-42','17:30'));self.assertEqual(m['venue'],'CAMPO ANTERIOR')
        self.assertEqual(m['venue_checked_at'],M['updated_at']);self.assertEqual(out['federations'][0]['fixtures_status'],'backup')
        self.assertIn('retry_after',out['federations'][0])

    def test_moved_fixture_beyond_refresh_window_replaces_old_weekend_entry(self):
        out=backup(F,R,R,today=date(2026,12,10),reader=lambda c,p:parse_calendar(HTML.replace('12 dic','28 dic'),p))
        self.assertEqual(len(out['matches']),1);self.assertEqual(out['matches'][0]['date'],'2026-12-28')

    def test_backup_error_never_marks_old_fixture_as_fresh(self):
        def fail(*args):raise ValueError('Wrong team')
        out=backup(F,R,R,today=date(2026,12,10),reader=fail)
        self.assertEqual(out['matches'],F['matches']);self.assertEqual(out['federations'][0]['fixtures_status'],'error')

    def test_primary_pause_is_respected_but_independent_publisher_is_eligible(self):
        self.assertTrue(source_ready(P,F))
        self.assertFalse(source_ready({'federation':'valencia'},F,at=__import__('datetime').datetime.fromisoformat('2026-12-10T11:00:00+00:00')))

    def test_requested_team_calendar_never_verifies_a_player_or_copies_old_stats(self):
        current={'season':'2026-2027','players':[dict(P,federation='madrid',official_name='OLD NAME',stats={'minutes':999})]}
        entry=dict(P,federation='madrid',source='https://www.rffm.es/fichaequipo/11',_identity_revision=7,match_duration=90)
        desired={'season':'2026-2027','revision':7,'players':[entry]}
        def missing(*args,**kwargs):raise ValueError('No se identifica un único jugador con ese nombre completo')
        provisional={k:v for k,v in entry.items() if k not in ('stats','official_name')};provisional.update(team='DESTINO B',team_id='11',registration_status='pending',active=True)
        with patch('team_calendar.resolve',return_value=provisional):
            out,status=reconcile(current,desired,resolver=missing,selected_ids={'p'})
        p=out['players'][0];self.assertEqual(p['id'],'p');self.assertEqual(p['team'],'DESTINO B');self.assertNotIn('stats',p);self.assertNotIn('official_name',p)
        self.assertEqual(status['players'][0]['state'],'pending');self.assertTrue(status['players'][0]['calendar_available'])
        unchanged,again=reconcile(out,desired,selected_ids=set(),previous_status=status)
        self.assertTrue(unchanged['players'][0]['active']);self.assertEqual(again['players'][0]['state'],'pending')
        desired['players'][0]['_identity_revision']=8;desired['revision']=8
        changed,after=reconcile(out,desired,selected_ids=set(),previous_status=status)
        self.assertFalse(changed['players'][0]['active']);self.assertFalse(after['players'][0].get('calendar_available'))

    def test_team_only_collect_never_calls_rosters_or_individual_stats(self):
        p={**P,'registration_status':'pending'}
        with patch('fixtures_refresh.read_calendar',return_value=[M]),patch.dict('sync.ADAPTERS',{'valencia':lambda *a:(_ for _ in ()).throw(AssertionError('No individual stats'))}):
            data=collect_player(None,None,p)
        self.assertEqual(data['stats'],new_stats());self.assertNotIn('p',data['matches'][0]['participation'])

    def test_future_only_team_calendar_cannot_publish_individual_zero_totals(self):
        import sync
        p={**P,'federation':'catalunya','registration_status':'pending','calendar_provider':'WanaFutbol','competition_label':'Juvenil'}
        game={**M,'federation':'catalunya','id':'catalunya-demo'}
        f={'schema_version':1,'season':'2026-2027','registry_revision':1,'players':[],'matches':[],
           'federations':[{'id':k,'status':'empty'} for k in sync.FEDERATIONS]}
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);(root/'data').mkdir();(root/'docs/data').mkdir(parents=True)
            for path,data in [('data/roster.json',{'season':'2026-2027','registry_revision':1,'players':[p]}),('docs/data/feed.json',f),('docs/data/registry-status.json',{'intake_ids':['p'],'players':[]})]:
                (root/path).write_text(json.dumps(data))
            with patch.object(sync,'ROOT',root),patch('sync.collect_player',return_value={'matches':[game],'stats':new_stats(),'logo':None,'calendar_complete':False}):sync._sync(intake=True)
            result=json.loads((root/'docs/data/feed.json').read_text())['players'][0]
        self.assertTrue(all(v is None for v in result['stats'].values()))
        self.assertEqual(result['coverage']['confirmed'],{})

    def test_interrupted_intake_cannot_attach_unpublished_teammates_to_live_games(self):
        from sync import apply_roster
        from validate_feed import validate
        roster={'season':'2026-2027','players':[P,{**P,'id':'waiting','registration_status':'pending'}]}
        feed={'schema_version':1,'season':'2026-2027','registry_revision':1,'players':[P],'matches':[{**M,'player_ids':['p','waiting']}],
              'federations':[{'id':k} for k in ('madrid','catalunya','murcia','valencia')]}
        result=apply_roster(feed,roster)
        self.assertEqual(result['matches'][0]['player_ids'],['p'])
        self.assertEqual(result['matches'][0]['home_player_ids'],['p'])
        validate(result,roster)
        result['players'].append({**P,'id':'waiting','registration_status':'pending'})
        published=apply_roster(result,roster)
        self.assertEqual(published['matches'][0]['player_ids'],['p','waiting'])
        validate(published,roster)

    def test_backup_membership_rejects_abbreviated_names(self):
        class Fake:
            def get(self,url):return '<title>CLUB DEMO A — Juvenil 2026/27</title><h1>CLUB DEMO A</h1><main><a href="/jugador/99"><span class="flex-1">Persona Ejemplo Apellido</span></a></main>'
        shared=type('Shared',(),{'_community_backup':Fake()})()
        with self.assertRaisesRegex(ValueError,'nombre completo'):resolve(P,R,shared)

    def test_calendar_only_teammate_does_not_block_a_new_verified_identity(self):
        from registry import resolve_player
        class Paused:
            def get(self,*args,**kwargs):raise ValueError('Consultas en pausa')
        verified={**P,'id':'generated','player_id':'99','official_name':'EJEMPLO, PERSONA','team_age_category':'juvenil','identity_provider':'El Balón de la Comunitat'}
        request={**P,'match_duration':90,'age_category':'juvenil'}
        roster={'season':'2026-2027','players':[{'id':'other','name':'Otro Jugador','federation':'valencia','registration_status':'pending'}]}
        with patch('valencia_data.PublicFFCV',side_effect=ValueError('Consultas en pausa')),patch('community_backup.resolve',return_value=verified),patch('community_backup.calendar',return_value=[M]):
            result=resolve_player(request,roster,Paused());self.assertEqual(result['player_id'],'99')
            roster['players'][0]['official_name']='EJEMPLO, PERSONA'
            with self.assertRaisesRegex(ValueError,'ya está registrado'):resolve_player(request,roster,Paused())

    def test_catalan_independent_source_rejects_cross_host_or_historical_team(self):
        for url in ['https://evil.invalid/equipo/demo','https://wanafutbol.com/equipo/demo?temporada=2025-2026','http://wanafutbol.com/equipo/demo','https://user@wanafutbol.com/equipo/demo']:
            with self.assertRaises(ValueError):safe(url,r'/equipo/[a-z0-9-]+')
        with self.assertRaises(ValueError):current_team('<a class="dropdown-item active">2025-2026</a>','https://wanafutbol.com/equipo/demo','2026-2027')

    def test_catalan_season_selector_is_scoped_to_this_team_not_the_navigation(self):
        raw='''<a class="dropdown-item active">Cataluña</a><a class="dropdown-item active" href="https://wanafutbol.com/equipo/demo">2026-2027</a><div class="fb-ficha-equipo__texto"><h1>CLUB DEMO<span class="fb-subtitulo">Juvenil</span></h1><a href="https://wanafutbol.com/competicion/juvenil-segona-divisio/grup-30">Juvenil Segona Divisió Grup 30</a></div><div class="fb-partido" data-equipos="123 456"><a class="fb-equipo" href="https://wanafutbol.com/equipo/demo">CLUB DEMO</a><a class="fb-equipo" href="https://wanafutbol.com/equipo/other">OTHER</a></div>'''
        _,name,team,group,label=current_team(raw,'https://wanafutbol.com/equipo/demo','2026-2027')
        self.assertEqual((name,team),('CLUB DEMO','wana-123'));self.assertTrue(group.endswith('grup-30'))


if __name__=='__main__':unittest.main()
