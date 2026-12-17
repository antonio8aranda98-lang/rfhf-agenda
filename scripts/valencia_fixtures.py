"""Refresh upcoming FFCV fixtures by group, independently of player statistics."""
import argparse
import copy
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import sync
from sync import ROOT, MADRID, Client, now, iso_date, retain_participation
from intake_priority import IntakeYield, IntakeWatch
from registry_remote import fetch_registry, atomic_json
from valencia_data import BASE, PublicFFCV, round_matches
from schedule_refresh_plan import RefreshPlan, mark_failed, scope_matches


def scopes_for(roster, desired, feed):
    controls={p['id']:p for p in desired['players']}
    published={p['id'] for p in feed['players']}
    groups=defaultdict(list)
    for p in roster['players']:
        entry=controls.get(p['id'])
        if (p['federation']!='valencia' or not p.get('active',True) or p['id'] not in published or
                not entry or entry.get('active') is False or
                entry.get('_identity_revision',0)!=p.get('identity_revision',0)):
            continue
        for scope in [p,*p.get('additional_teams',[])]:
            ids=[str(scope.get(k,'')) for k in ('season_id','competition_id','group_id','team_id')]
            if not all(x.isdigit() for x in ids):continue
            groups[tuple(ids[:3])].append({**p,**scope,'season':roster['season']})
    return groups


def select_rounds(rounds, previous, key, today):
    start=(today-timedelta(days=7)).isoformat();end=(today+timedelta(days=14)).isoformat()
    # Include old rounds whose match was moved into the coming fortnight.
    known={str(m.get('round')) for m in previous if m.get('federation')=='valencia' and
           str(m.get('competition_id'))==key[1] and str(m.get('group_id'))==key[2] and
           start<=(m.get('date') or '')<=end and m.get('status')!='finished'}
    return [r for r in rounds if str(r.get('codjornada','')).isdigit() and
            (start<=(iso_date(r.get('fecha_jornada')) or '')<=end or str(r['codjornada']) in known)]


def merge_fixture(previous, fresh, checked_at):
    if previous and (previous.get('competition_id')!=fresh['competition_id'] or previous.get('group_id')!=fresh['group_id'] or previous.get('season')!=fresh['season']):
        raise ValueError('El identificador del partido corresponde a otra competición o temporada')
    result=copy.deepcopy(fresh)
    from club_logos import retain_logos
    retain_logos(previous,result)
    for pid in fresh['player_ids']:
        retain_participation(result,previous,pid)
    if previous and previous.get('participation_attempted_at'):
        result['participation_attempted_at']={pid:stamp for pid,stamp in previous['participation_attempted_at'].items() if pid in fresh['player_ids']}
    result.update(schedule_checked_at=checked_at,schedule_status='ok',updated_at=checked_at)
    return result


def backup(feed,roster,desired,today=None,clock=now,reader=None):
    """Independent publisher fallback, including while the FFCV API is paused."""
    from community_backup import calendar,LABEL
    from sync import normalized
    reader=reader or calendar;today=today or datetime.now(MADRID).date()
    result=copy.deepcopy(feed);groups=scopes_for(roster,desired,feed);shared=Client(BASE)
    plan=RefreshPlan(result,'valencia','backup',clock)
    primary=next(f for f in feed['federations'] if f['id']=='valencia')
    # A partial primary read already verified some groups this very cycle.
    # The independent publisher must not overwrite those fresh official hours.
    protected=set()
    if primary.get('fixtures_status')=='partial' and primary.get('fixtures_groups_checked',0)>0:
        successful_groups={tuple(g) for g in primary.get('fixtures_successful_groups',[])}
        protected=set(groups)&successful_groups
    groups={key:owners for key,owners in groups.items() if key not in protected}
    games={m['id']:copy.deepcopy(m) for m in feed['matches']};success=set();errors=[];fresh={};yielded=False
    event=lambda m:(str(m.get('group_id')),m.get('round'),str(m.get('home_team_id')),str(m.get('away_team_id')))
    known={event(m):m['id'] for m in feed['matches'] if m.get('federation')=='valencia'}
    scopes=[p for owners in groups.values() for p in owners];teams={}
    for p in scopes:teams.setdefault((p['team_id'],p['group_id']),[]).append(p)
    for owners in teams.values():
        p=owners[0]
        if not plan.due(owners):continue
        try:
            matches=reader(shared,p);stamp=clock()
            if not matches:raise ValueError('Calendario de respaldo vacío; se conserva el anterior')
            seen=set()
            for m in matches:
                m['id']=known.get(event(m),m['id']);old=games.get(m['id'])
                seen.add(m['id'])
                in_window=lambda value:today.isoformat()<=(value or '')<=(today+timedelta(days=14)).isoformat()
                if not in_window(m.get('date')) and not (old and in_window(old.get('date'))):continue
                m['player_ids']=[o['id'] for o in owners]
                if m['id'] in fresh:m['player_ids']+=fresh[m['id']]['player_ids']
                for side in ('home','away'):m[side+'_player_ids']=sorted({o['id'] for o in scopes if str(o['team_id'])==str(m.get(side+'_team_id')) and str(o['group_id'])==str(m['group_id'])})
                m['player_ids']=sorted(set(m['player_ids']+m['home_player_ids']+m['away_player_ids']));m['is_internal_matchup']=bool(m['home_player_ids'] and m['away_player_ids'])
                old=games.get(m['id'])
                if old and old.get('venue') and not m.get('venue'):
                    for field in ('venue','address','locality','latitude','longitude'):m[field]=old.get(field)
                    m['venue_checked_at']=old.get('venue_checked_at') or old.get('schedule_checked_at') or old.get('updated_at')
                    m['venue_status']='last_known'
                fresh[m['id']]=merge_fixture(old,m,stamp)
            for old in games.values():
                if (old.get('federation')=='valencia' and old['id'] not in seen and
                    today.isoformat()<=(old.get('date') or '')<=(today+timedelta(days=14)).isoformat() and
                    str(old.get('group_id'))==str(p['group_id']) and any(o['id'] in old.get('player_ids',[]) for o in owners)):
                    old['schedule_status']='unconfirmed'
            success.add((p['team_id'],p['group_id']))
            plan.success(owners,matches,stamp)
            for public in result['players']:
                if public['id'] in {o['id'] for o in owners}:public['fixtures_checked_at']=stamp
        except IntakeYield:yielded=True;break
        except Exception as error:
            errors.append({'team':p['team'],'error':str(error)[:160]})
            plan.failure(owners,clock(),getattr(shared,'retry_after',None))
    games.update(fresh);result['matches']=list(games.values())
    meta=next(f for f in result['federations'] if f['id']=='valencia')
    valid=len(success)+plan.healthy
    if plan.reads and (not yielded or success):
        meta.update(fixtures_checked_at=clock(),fixtures_status='backup' if valid and valid==len(teams) else 'partial' if valid or protected else 'error',
                    fixtures_backup_provider=LABEL,fixtures_backup_teams_checked=valid,fixtures_backup_teams_total=len(teams),fixtures_backup_errors=errors)
    elif not yielded and valid and valid==len(teams):
        # A failed official probe cannot relabel still-valid cached backup
        # calendars as unavailable or pretend their evidence was read now.
        stamps=[plan.records[plan.key(owners)]['last_success_at'] for owners in teams.values()]
        meta.update(fixtures_status='backup',fixtures_backup_provider=LABEL,
                    fixtures_backup_teams_checked=valid,fixtures_backup_teams_total=len(teams),
                    fixtures_checked_at=min(stamps))
    meta['fixtures_interrupted']=yielded
    if success:meta['fixtures_updated_at']=clock()
    if success and valid==len(teams):meta['fixtures_last_success']=clock()
    plan.finish()
    result['generated_at']=clock()
    return result


def refresh(feed, roster, desired, api=None, today=None, clock=now):
    today=today or datetime.now(MADRID).date()
    result=copy.deepcopy(feed)
    groups=scopes_for(roster,desired,feed)
    plan=RefreshPlan(result,'valencia','official',clock)
    games={m['id']:copy.deepcopy(m) for m in feed['matches']}
    players={p['id']:p for p in result['players']}
    client=api.client if api is not None else Client(BASE)
    successful=set()
    failed=[];errors=[];success=0;changed=0;yielded=False
    for key,scopes in groups.items():
        if not plan.due(scopes):continue
        try:
            if api is None:api=PublicFFCV(client)
            rounds=api.get('filtros/jornadas_fetch.php',cod_grupo=key[2]).get('jornadas',[])
            if not rounds:raise ValueError('La FFCV no devuelve jornadas verificables')
            chosen=select_rounds(rounds,feed['matches'],key,today)
            if not chosen:raise ValueError('No se identifica una jornada cercana; se conserva el calendario')
            for rnd in chosen:
                data=api.get('partidos/resultados_por_grupo_jornada_data.php',cod_temporada=key[0],cod_competicion=key[1],cod_grupo=key[2],cod_jornada=rnd['codjornada'])
                if str(data.get('jornada'))!=str(rnd['codjornada']) or not data.get('partidos'):
                    raise ValueError('Jornada vacía o distinta; no se sustituyen sus horarios')
                fresh={}
                for p in scopes:
                    for m in round_matches(data,rnd,p):
                        if not m['date'] or not m['id'].removeprefix('valencia-').isdigit():
                            raise ValueError('Partido sin fecha o identificador verificable')
                        if m['id'] in fresh:fresh[m['id']]['player_ids'].append(p['id'])
                        else:fresh[m['id']]=m
                stamp=clock()
                for m in fresh.values():
                    m['player_ids']=sorted(set(m['player_ids']))
                    for side in ('home','away'):
                        m[side+'_player_ids']=sorted({p['id'] for p in scopes if p['team_id']==m[side+'_team_id']})
                    m['is_internal_matchup']=bool(m['home_player_ids'] and m['away_player_ids'])
                    old=games.get(m['id'])
                    if old and any(old.get(k)!=m.get(k) for k in ('date','time','venue','status')):changed+=1
                    games[m['id']]=merge_fixture(old,m,stamp)
                # A missing fixture is not proof of cancellation. Keep it visibly unconfirmed.
                for m in games.values():
                    if (m.get('federation')=='valencia' and str(m.get('competition_id'))==key[1] and
                            str(m.get('group_id'))==key[2] and str(m.get('round'))==str(rnd['codjornada']) and
                            m.get('status')!='finished' and m['id'] not in fresh):
                        m['schedule_status']='unconfirmed'
            success+=1
            plan.success(scopes,scope_matches(list(games.values()),scopes,roster['season']),clock())
            successful.add(key)
            for p in scopes:players[p['id']]['fixtures_checked_at']=clock()
            print('FFCV horarios: grupo '+key[2]+' · '+str(len(chosen))+' jornadas',flush=True)
        except IntakeYield:
            yielded=True;break
        except Exception as error:
            failed.append(key[2]);errors.append({'group':key[2],'error':str(error)[:140]});print('::warning::FFCV horarios '+key[2]+': '+str(error)[:160],flush=True)
            plan.failure(scopes,clock(),getattr(client,'retry_after',None))
            # One source-wide refusal stops this batch; never probe every group
            # after an access denial or a persisted rate-limit pause.
            retry=getattr(client,'retry_after',None)
            if (retry and datetime.fromisoformat(retry)>datetime.now(MADRID)) or getattr(error,'code',None) in (403,429):
                for other,owners in groups.items():
                    if other not in successful and other!=key and other[2] not in failed:
                        plan.failure(owners,clock(),retry)
                failed.extend(k[2] for k in groups if k not in successful and k[2] not in failed)
                break
    for m in games.values():
        if m.get('federation')=='valencia' and str(m.get('group_id')) in failed and today.isoformat()<=(m.get('date') or '')<=(today+timedelta(days=14)).isoformat() and m.get('status')!='finished':
            mark_failed(m,plan.at)
    meta=next(f for f in result['federations'] if f['id']=='valencia')
    valid=success+plan.healthy
    if plan.reads:meta.update(fixtures_checked_at=clock(),fixtures_status='ok' if valid==len(groups) and groups else 'partial' if valid else 'error',
                fixtures_failed_groups=failed,fixtures_successful_groups=[list(k) for k in sorted(successful)],
                fixtures_groups_checked=valid,fixtures_groups_total=len(groups),fixtures_errors=errors)
    if success:meta['fixtures_updated_at']=clock()
    if success and valid==len(groups) and groups:meta['fixtures_last_success']=clock()
    if yielded and not success:
        meta.clear();meta.update(copy.deepcopy(next(f for f in feed['federations'] if f['id']=='valencia')))
    elif yielded:meta['fixtures_status']='partial'
    meta['fixtures_interrupted']=yielded
    if getattr(client,'retry_after',None):meta['retry_after']=client.retry_after
    plan.finish()
    result['matches']=sorted(games.values(),key=lambda m:(m.get('date') or '9999',m.get('time') or '99:99',m['id']))
    result['generated_at']=clock()
    print('FFCV horarios: '+str(success)+'/'+str(len(groups))+' grupos; '+str(changed)+' horarios/campos/estados corregidos.',flush=True)
    return result


def main(watch=False):
    desired=fetch_registry()
    roster=json.loads((ROOT/'data/roster.json').read_text())
    path=ROOT/'docs/data/feed.json';feed=json.loads(path.read_text())
    if roster['season']!=desired['season'] or feed['season']!=roster['season']:
        raise ValueError('Las temporadas no coinciden; no se actualiza la agenda')
    client=Client(BASE)
    previous=sync.REQUEST_GUARD
    if watch:sync.REQUEST_GUARD=IntakeWatch(fetch_registry,desired['revision'])
    try:
        result=refresh(feed,roster,desired,PublicFFCV(client))
    except IntakeYield:
        return
    except Exception as error:
        result=copy.deepcopy(feed);meta=next(f for f in result['federations'] if f['id']=='valencia')
        meta.update(fixtures_checked_at=now(),fixtures_status='error')
        if client.retry_after:meta['retry_after']=client.retry_after
        print('::warning::FFCV horarios: '+str(error)[:200],flush=True)
    finally:sync.REQUEST_GUARD=previous
    atomic_json(path,result)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--watch-intake',action='store_true')
    main(parser.parse_args().watch_intake)
