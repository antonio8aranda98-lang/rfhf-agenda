"""Read upcoming team calendars independently of rosters, statistics and acts."""
import argparse
import copy
import json
from collections import defaultdict
from datetime import datetime, timedelta
from urllib.parse import urlencode, urljoin
from urllib.error import HTTPError

import sync
from sync import ROOT, FEDERATIONS, Client, now, normalized, fixture, integer, iso_date, http_time
from valencia_fixtures import refresh as refresh_valencia, merge_fixture
from valencia_data import PublicFFCV, BASE
from federation_acts import parse_murcia_calendar
from registry_remote import fetch_registry, atomic_json
from intake_priority import IntakeWatch, IntakeYield
from schedule_refresh_plan import RefreshPlan, mark_failed, ScheduleConflict


def madrid_calendar(client,p):
    url='https://www.rffm.es/competicion/calendario?'+urlencode(dict(competicion=p['competition_id'],grupo=p['group_id'],temporada=p['season_id'],tipojuego=1))
    data=client.next_props(url)['calendar']
    if data.get('temporada') and data['temporada']!=p['season']:raise ValueError('Calendario de otra temporada')
    games=[]
    for rnd in data.get('rounds',[]):
        for m in rnd.get('equipos',[]):
            if p['team_id'] not in (str(m.get('codigo_equipo_local')),str(m.get('codigo_equipo_visitante'))):continue
            home,away=integer(m.get('goles_casa')),integer(m.get('goles_visitante'))
            games.append(fixture('madrid',p,m['codacta'],m['equipo_local'],m['equipo_visitante'],iso_date(m.get('fecha')),http_time(m.get('hora')),
                'https://www.rffm.es/acta-partido/'+str(m['codacta']),round=integer(rnd.get('codjornada')),venue=m.get('campo') or None,
                home_team_id=str(m['codigo_equipo_local']),away_team_id=str(m['codigo_equipo_visitante']),score_home=home,score_away=away,
                home_logo=urljoin('https://www.rffm.es/',m.get('escudo_equipo_local') or ''),away_logo=urljoin('https://www.rffm.es/',m.get('escudo_equipo_visitante') or ''),
                status='finished' if home is not None and away is not None else 'scheduled' if http_time(m.get('hora')) else 'time_pending'))
    if not games:raise ValueError('No se confirma el equipo en su calendario')
    return games


def read_calendar(client,p):
    if p.get('calendar_provider')=='WanaFutbol':
        if getattr(client,'_wana_subscription_denied',False):raise ValueError('El editor ha limitado las consultas; se reintentará más adelante')
        from wana_calendar import calendar
        try:return calendar(client,p)
        except IntakeYield:raise
        except HTTPError as error:
            if error.code not in (500,502,503,504):raise
            from wana_subscription import calendar as subscription
            return subscription(client,p)
        except ValueError as error:
            if 'respuesta vacía' not in str(error):raise
            from wana_subscription import calendar as subscription
            return subscription(client,p)
    if p.get('calendar_provider')=='LaPreferente':
        from wana_subscription import canonical_scope,canonical_calendar
        if canonical_scope(p):return canonical_calendar(client,p)
        from lapreferente_fcf import calendar
        return calendar(client,p)
    if p.get('provider'):
        from official_sources import upcoming_calendar,client_for
        return upcoming_calendar(client_for(client,p['provider']),p)[0]
    if p['federation']=='madrid':return madrid_calendar(client,p)
    if p['federation']=='murcia':
        # Establish the ordinary public session before opening calendar filters.
        if not getattr(client,'_murcia_calendar_session',False):
            try:client.get('https://www.ffrm.es/pnfg/')
            except ValueError as error:
                # The public landing page sometimes sets its session cookies
                # with an empty body. It is not the sporting data source. Only
                # the calendar itself must contain a complete verified payload.
                if 'respuesta vacía' not in str(error):raise
            client._murcia_calendar_session=True
        url='https://www.ffrm.es/pnfg/NPcd/NFG_VisCalendario_Vis?'+urlencode(dict(cod_primaria='1000120',codtemporada=p['season_id'],codcompeticion=p['competition_id'],codgrupo=p['group_id'],CodJornada='1',CDetalle='1'))
        try:raw=client.get(url)
        except ValueError as error:
            if 'respuesta vacía' not in str(error):raise
            from official_sources import browser_page
            raw=browser_page(url)
        return parse_murcia_calendar(raw,p,url)
    # One official attempt per run; no fingerprint, proxy or credential retries.
    from calendaris_fcf import calendar as backup_calendar
    if not getattr(client,'_fcf_primary_unavailable',False):
        try:return _fcf_calendar(client,p)
        except IntakeYield:raise
        except Exception as error:
            client._fcf_primary_unavailable=True
            client._fcf_primary_error=str(error)[:140]
    from wana_subscription import canonical_scope,canonical_calendar
    reviewed_subscription=canonical_scope(p)
    if reviewed_subscription:
        try:return canonical_calendar(client,p)
        except IntakeYield:raise
        except Exception as error:
            print('::warning::'+p['federation']+' suscripción '+p['team']+': '+type(error).__name__+': '+str(error)[:200],flush=True)
    try:return backup_calendar(client,p)
    except IntakeYield:raise
    except Exception:
        if not reviewed_subscription:
            from wana_fcf import calendar
            try:return calendar(client,p)
            except IntakeYield:raise
            except Exception:pass
        from lapreferente_fcf import calendar as independent_calendar
        return independent_calendar(client,p)


def _fcf_calendar(client,p):
    from official_sources import browser_page
    if p['source'] not in client.cache:client.cache[p['source']]=browser_page(p['source'])
    data=sync.initial_data(client.cache[p['source']])
    games=[]
    for m in data.get('matches',[]):
        if p['team_id'] not in (str(m.get('CODEQUIPO_CASA')),str(m.get('CODEQUIPO_FUERA'))):continue
        if str(m.get('CODGRUPO'))!=str(p['group_id']):continue
        start=str(m.get('COMIENZO1') or '').split(' ');closed=str(m.get('CERRADA'))=='1'
        hour=http_time(start[1]) if len(start)>1 else None
        games.append(fixture('catalunya',p,m['CODACTA'],m['NOMBRE_CASA'],m['NOMBRE_FUERA'],iso_date(start[0]),hour,
            'https://www.fcf.cat/ca/competicio/acta/'+str(m['CODACTA']),round=integer(m.get('JORNADA')),venue=m.get('CAMPO') or None,
            home_team_id=str(m['CODEQUIPO_CASA']),away_team_id=str(m['CODEQUIPO_FUERA']),status='finished' if closed else 'scheduled' if hour else 'time_pending',
            score_home=integer(m.get('GOLES_CASA')) if closed else None,score_away=integer(m.get('GOLES_FUERA')) if closed else None))
    if not games:raise ValueError('La fuente no devuelve el calendario del equipo y grupo verificados')
    return games


def targets(roster,desired,feed,fid):
    controls={p['id']:p for p in desired['players']};published={p['id'] for p in feed['players']};groups=defaultdict(list)
    for p in roster['players']:
        e=controls.get(p['id'],{})
        if p['federation']!=fid or not p.get('active',True) or p['id'] not in published or not e or e.get('active') is False or e.get('_identity_revision',0)!=p.get('identity_revision',0):continue
        for scope in [p,*p.get('additional_teams',[])]:
            item={**p,**scope,'season':roster['season']}
            if scope.get('team_source'):item['source']=scope['team_source']
            key=(item.get('provider',''),item['team_id'],item.get('competition_id'),item.get('group_id'))
            groups[key].append(item)
    return groups


def refresh_region(feed,roster,desired,fid,client=None,reader=read_calendar,clock=now,today=None):
    today=today or datetime.now(sync.MADRID).date();start=(today-timedelta(days=2)).isoformat();end=(today+timedelta(days=14)).isoformat()
    result=copy.deepcopy(feed);groups=targets(roster,desired,feed,fid);client=client or Client(FEDERATIONS[fid][2])
    plan=RefreshPlan(result,fid,'regional',clock)
    games={m['id']:copy.deepcopy(m) for m in feed['matches']};fresh={};failed=[];conflicting=set();errors=[];success=0;backups=[];interrupted=False
    # Oldest unchecked teams first, including after a time-budget checkpoint.
    checked={p['id']:p.get('fixtures_checked_at') or '' for p in feed['players']}
    ordered=sorted(groups.values(),key=lambda owners:min(checked.get(p['id'],'') for p in owners))
    def event(m):return (str(m.get('group_id')),m.get('round'),normalized(m['home']),normalized(m['away']))
    known={event(m):m['id'] for m in feed['matches'] if m['federation']==fid}
    for owners in ordered:
        p=owners[0]
        if not plan.due(owners):continue
        try:
            matches=reader(client,p)
            if not matches:raise ValueError('Calendario vacío; se conserva el anterior')
            for m in matches:
                if fid=='murcia' or m.get('schedule_provider'):m['id']=known.get(event(m),m['id'])
                if m.get('schedule_provider') in ('WanaFutbol','LaPreferente'):
                    same=[g for g in games.values() if g['federation']==fid and str(g.get('group_id'))==str(p.get('group_id')) and g.get('round')==m.get('round') and p['id'] in g.get('player_ids',[])]
                    if len(same)==1:m['id']=same[0]['id']
            # A game moved beyond the window must replace its old weekend entry too.
            scoped=[m for m in matches if start<=(m.get('date') or '')<=end or
                    start<=(games.get(m['id'],{}).get('date') or '')<=end]
            if any(not m.get('date') for m in scoped):raise ValueError('No se confirma la fecha del partido')
            for m in scoped:
                old=games.get(m['id'])
                if old and m.get('schedule_provider'):
                    old_stamp=old.get('schedule_upstream_checked_at') or old.get('schedule_checked_at') or old.get('updated_at')
                    try:older=datetime.fromisoformat(m.get('schedule_upstream_checked_at') or m.get('schedule_evidence_at'))<datetime.fromisoformat(old_stamp)
                    except (ValueError,TypeError):older=False
                    conflict=any(old.get(k)!=m.get(k) for k in ('date','time')) or normalized(old.get('venue'))!=normalized(m.get('venue'))
                    if older and conflict:raise ScheduleConflict('El respaldo es anterior al dato guardado y difiere; se conserva el más reciente')
            seen={m['id'] for m in matches}
            for old in games.values():
                if old['federation']==fid and start<=(old.get('date') or '')<=end and old['id'] not in seen and any(
                        o['id'] in old.get('player_ids',[]) and str(o.get('group_id'))==str(old.get('group_id')) for o in owners):
                    old['schedule_status']='unconfirmed'
            stamp=clock()
            if matches[0].get('schedule_provider'):
                backups.append({'team':p['team'],'provider':matches[0]['schedule_provider'],'upstream_checked_at':matches[0].get('schedule_upstream_checked_at'),'public_page_checked_at':matches[0].get('schedule_evidence_at')})
            for m in scoped:
                m['player_ids']=[o['id'] for o in owners]
                if m['id'] in fresh:m['player_ids']=sorted(set(m['player_ids']+fresh[m['id']]['player_ids']))
                fresh[m['id']]=m
            for public in result['players']:
                if public['id'] in {p['id'] for p in owners}:public['fixtures_checked_at']=stamp
            success+=1
            plan.success(owners,matches,stamp)
            print(fid+' horarios: '+p['team']+' · '+str(len(scoped))+' partidos próximos',flush=True)
        except IntakeYield:interrupted=True;break
        except Exception as error:
            failed.append(p['team_id']);errors.append({'team':p['team'],'error':str(error)[:140]})
            if isinstance(error,ScheduleConflict):conflicting.add(p['team_id'])
            plan.failure(owners,clock(),getattr(client,'_wana_subscription_retry_after',None) or getattr(client,'retry_after',None))
            print('::warning::'+fid+' horarios '+p['team']+': '+str(error)[:140],flush=True)
    all_scopes=[p for owners in groups.values() for p in owners]
    failed_scopes=[p for p in all_scopes if p['team_id'] in failed]
    for m in games.values():
        if m['federation']!=fid or not today.isoformat()<=(m.get('date') or '')<=end:continue
        if any(p['id'] in m.get('player_ids',[]) and str(p.get('group_id'))==str(m.get('group_id')) for p in failed_scopes):
            if any(p['team_id'] in conflicting and p['id'] in m.get('player_ids',[]) and str(p.get('group_id'))==str(m.get('group_id')) for p in failed_scopes):m['schedule_status']='unconfirmed'
            else:mark_failed(m,plan.at)
    for m in fresh.values():
        old=games.get(m['id'])
        if old and m.get('schedule_provider') and old.get('venue') and not m.get('venue'):
            for key in ('venue','address','locality','latitude','longitude'):m[key]=old.get(key)
            m['venue_status']='last_known'
            m['venue_checked_at']=old.get('venue_checked_at') or old.get('schedule_checked_at')
        if old and old.get('venue')==m.get('venue'):
            for k in ('address','locality','latitude','longitude'):
                if old.get(k) and not m.get(k):m[k]=old[k]
        for side in ('home','away'):
            if old and not m.get(side+'_team_id') and normalized(old[side])==normalized(m[side]):m[side+'_team_id']=old.get(side+'_team_id')
            m[side+'_player_ids']=sorted({p['id'] for p in all_scopes if str(p['team_id'])==str(m.get(side+'_team_id')) or (normalized(p['team'])==normalized(m[side]) and str(p.get('group_id'))==str(m.get('group_id')))})
        m['player_ids']=sorted(set(m['player_ids']+m['home_player_ids']+m['away_player_ids']))
        m['is_internal_matchup']=bool(m['home_player_ids'] and m['away_player_ids'])
        if old and m.get('schedule_provider') and old.get('status')=='finished':
            for key in ('status','score_home','score_away'):m[key]=old.get(key)
        games[m['id']]=merge_fixture(old,m,clock())
    meta=next(f for f in result['federations'] if f['id']==fid)
    valid=success+plan.healthy
    if plan.reads and (not interrupted or success):
        meta.update(fixtures_checked_at=clock(),fixtures_status=('backup' if backups or plan.healthy and meta.get('fixtures_status')=='backup' else 'ok') if valid==len(groups) and groups else 'partial' if valid else 'error',fixtures_groups_checked=valid,fixtures_groups_total=len(groups),fixtures_failed_groups=failed,fixtures_errors=errors,fixtures_backup_groups=backups or meta.get('fixtures_backup_groups',[]))
    meta['fixtures_interrupted']=interrupted
    if fid=='catalunya':
        if plan.reads:meta['fixtures_primary_error']=getattr(client,'_fcf_primary_error',None)
        deadline=getattr(client,'_wana_subscription_retry_after',None)
        if deadline:meta['fixtures_wana_retry_after']=deadline
        pauses=getattr(client,'_wana_subscription_pauses',None)
        if pauses is not None:meta['fixtures_wana_subscription_pauses']=pauses
        access=getattr(client,'_wana_access_status',None)
        if access:meta['fixtures_wana_access_status']=access
    if success:meta['fixtures_updated_at']=clock()
    if success and valid==len(groups) and groups:meta['fixtures_last_success']=clock()
    plan.finish()
    result['matches']=sorted(games.values(),key=lambda m:(m.get('date') or '9999',m.get('time') or '99:99',m['id']))
    result['generated_at']=clock()
    return result


def main(watch=False):
    desired=fetch_registry();roster=json.loads((ROOT/'data/roster.json').read_text());path=ROOT/'docs/data/feed.json';feed=json.loads(path.read_text())
    if not (desired['season']==roster['season']==feed['season']):raise ValueError('Temporadas distintas')
    previous=sync.REQUEST_GUARD
    if watch:sync.REQUEST_GUARD=IntakeWatch(fetch_registry,desired['revision'])
    try:
        order=sorted(['murcia','madrid','catalunya','valencia'],key=lambda fid:next((f.get('fixtures_checked_at') or '' for f in feed['federations'] if f['id']==fid),''))
        for fid in order:
            previous_meta=copy.deepcopy(next(f for f in feed['federations'] if f['id']==fid))
            if fid=='valencia':
                try:feed=refresh_valencia(feed,roster,desired)
                except IntakeYield:break
                except Exception as e:
                    meta=next(f for f in feed['federations'] if f['id']==fid);meta.update(fixtures_status='error',fixtures_checked_at=now(),fixtures_errors=[{'error':str(e)[:140]}])
                if not next(f for f in feed['federations'] if f['id']==fid).get('fixtures_interrupted') and next(f for f in feed['federations'] if f['id']==fid).get('fixtures_status')!='ok':
                    from valencia_fixtures import backup
                    feed=backup(feed,roster,desired)
            else:feed=refresh_region(feed,roster,desired,fid)
            meta=next(f for f in feed['federations'] if f['id']==fid)
            if meta.get('fixtures_interrupted'):
                # Cooperative handoff is not an outage. Keep completed source
                # health and checkpoint actual match progress before yielding.
                decisions={k:copy.deepcopy(meta[k]) for k in ('fixtures_refresh_plan','fixtures_refresh_schedule') if k in meta}
                meta.clear();meta.update(previous_meta);meta.update(decisions)
                meta['fixtures_interrupted']=True
                atomic_json(path,feed)
                break
            atomic_json(path,feed)
        atomic_json(path,sync.apply_roster(feed,roster))
    finally:sync.REQUEST_GUARD=previous


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--watch-intake',action='store_true');main(parser.parse_args().watch_intake)
