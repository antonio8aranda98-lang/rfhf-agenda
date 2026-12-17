"""Persist calendar check decisions between jobs without redating sporting data.

A stored hour cannot announce its own rescheduling. Check the owning calendar
less often until kickoff approaches; a failed check never erases a recent hour.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MADRID = ZoneInfo('Europe/Madrid')


class ScheduleConflict(ValueError):
    """A returned calendar explicitly disagrees with newer saved evidence."""


def timestamp(value):
    try:
        value = datetime.fromisoformat(value.replace('Z', '+00:00') if isinstance(value, str) else value)
        return value.astimezone(timezone.utc) if value.tzinfo else None
    except (TypeError, ValueError):
        return None


def evidence(match):
    if match.get('schedule_provider'):
        return timestamp(match.get('schedule_upstream_checked_at') or
                         (match.get('schedule_evidence_at') if match.get('schedule_evidence_kind') in
                          ('public_page', 'public_subscription') else None))
    return timestamp(match.get('schedule_checked_at'))


def scope_matches(matches, owners, season):
    def belongs(match, owner):
        return (owner['id'] in match.get('player_ids', []) and
                match.get('federation') == owner['federation'] and
                match.get('season', season) == season and
                str(match.get('competition_id')) == str(owner.get('competition_id')) and
                str(match.get('group_id')) == str(owner.get('group_id')) and
                (str(owner.get('team_id')) in {str(match.get('home_team_id')), str(match.get('away_team_id'))} or
                 owner.get('team') in (match.get('home'), match.get('away'))))
    return [match for match in matches if any(belongs(match, owner) for owner in owners)]


def interval(matches, at):
    upcoming = []
    for match in matches:
        if match.get('status') in ('finished', 'cancelled'):
            continue
        try:
            start = datetime.fromisoformat(match['date'] + 'T' + (match.get('time') or '00:00')).replace(tzinfo=MADRID)
        except (KeyError, TypeError, ValueError):
            continue
        # A match earlier today may not yet have a result. Revisit it without
        # letting old, unclosed fixtures force frequent polling forever.
        if start.date() >= at.astimezone(MADRID).date():
            upcoming.append(start)
    if not upcoming:
        return timedelta(hours=12)
    distance = min(upcoming) - at
    if distance <= timedelta(hours=12):
        return timedelta(minutes=30)
    if distance <= timedelta(hours=48):
        return timedelta(hours=1)
    return timedelta(hours=6)


def mark_failed(match, at):
    """Keep the last verified value and stamp; expire its confidence after 24h.

    Disappearance from a successful calendar is different and remains an
    immediate unconfirmed flag in the readers. Never promote that flag here.
    """
    checked = evidence(match)
    if not checked or not timedelta(minutes=-5) <= at - checked <= timedelta(hours=24):
        match['schedule_status'] = 'unconfirmed'


class RefreshPlan:
    def __init__(self, feed, federation, kind, clock):
        self.feed = feed
        self.season = feed['season']
        self.meta = next(f for f in feed['federations'] if f['id'] == federation)
        self.kind = kind
        self.at = timestamp(clock())
        if self.at is None:
            raise ValueError('Fecha de planificación no válida')
        self.records = self.meta.setdefault('fixtures_refresh_plan', {}).setdefault(kind, {})
        self.reads = self.reused = self.healthy = 0

    def key(self, owners):
        owner = owners[0]
        group = self.kind == 'official'
        values = [self.season, owner.get('provider'), owner.get('season_id'),
                  owner.get('competition_id'), owner.get('group_id')]
        if not group:
            values += [owner.get('team_id'), owner.get('source')]
        return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:24]

    def members(self, owners):
        return {p['id']: p.get('identity_revision', 0) for p in owners}

    def matches(self, owners):
        return scope_matches(self.feed['matches'], owners, self.season)

    def bootstrap(self, owners):
        games = [m for m in self.matches(owners) if m.get('date') and
                 self.at.astimezone(MADRID).date().isoformat() <= m['date'] <=
                 (self.at.astimezone(MADRID).date() + timedelta(days=14)).isoformat()]
        # Reuse only actual, individually attributable evidence; a statistics
        # timestamp or a successful workflow is not calendar evidence.
        if games and (self.kind != 'official' or not any(m.get('schedule_provider') for m in games)) and all(evidence(m) and m.get('schedule_status') != 'unconfirmed' for m in games) and all(
                any(p['id'] in m.get('player_ids', []) for m in games) for p in owners):
            stamp = min(evidence(m) for m in games)
            if stamp <= self.at + timedelta(minutes=5):
                return dict(members=self.members(owners), last_success_at=stamp.isoformat(),
                            next_check_at=(stamp + interval(games, self.at)).isoformat(), failures=0)
        failed = (any(p.get('team') == e.get('team') for p in owners for e in self.meta.get('fixtures_backup_errors', []))
                  if self.kind == 'backup' else
                  str(owners[0].get('group_id') if self.kind == 'official' else owners[0].get('team_id')) in
                  {str(value) for value in self.meta.get('fixtures_failed_groups', [])})
        attempted = timestamp(self.meta.get('fixtures_checked_at'))
        if failed and attempted and attempted <= self.at:
            return dict(members=self.members(owners), last_attempt_at=attempted.isoformat(), failures=1,
                        next_check_at=(attempted + timedelta(minutes=30)).isoformat())
        return None

    def due(self, owners):
        key = self.key(owners)
        record = self.records.get(key)
        if not record:
            record = self.bootstrap(owners)
            if record:
                self.records[key] = record
        members = self.members(owners)
        if record and all(record.get('members', {}).get(pid) == revision for pid, revision in members.items()):
            next_at = timestamp(record.get('next_check_at'))
            if not record.get('failures') and timestamp(record.get('last_success_at')):
                # Increase frequency as kickoff approaches, even if an earlier
                # plan was made when the fixture was further away.
                next_at = min(next_at, timestamp(record['last_success_at']) + interval(self.matches(owners), self.at)) if next_at else None
                if next_at:
                    record['next_check_at'] = next_at.isoformat()
            if next_at and self.at < next_at:
                self.reused += 1
                if not record.get('failures'):
                    self.healthy += 1
                return False
        self.reads += 1
        return True

    def success(self, owners, matches, stamp):
        at = timestamp(stamp)
        self.records[self.key(owners)] = dict(members=self.members(owners), failures=0,
            last_attempt_at=at.isoformat(), last_success_at=at.isoformat(),
            next_check_at=(at + interval(matches, at)).isoformat())

    def failure(self, owners, stamp, pause=None):
        at = timestamp(stamp)
        previous = self.records.get(self.key(owners), {})
        count = min(previous.get('failures', 0) + 1, 5)
        wait = min(timedelta(minutes=30 * 2 ** (count - 1)), timedelta(hours=6))
        # Failed calendars close to kickoff still get a retry at least hourly,
        # unless the publisher explicitly requires a longer pause.
        if interval(self.matches(owners), at) == timedelta(minutes=30):
            wait = min(wait, timedelta(hours=1))
        next_at = max(at + wait, timestamp(pause) or at)
        self.records[self.key(owners)] = dict(previous, members=self.members(owners), failures=count,
            last_attempt_at=at.isoformat(), next_check_at=next_at.isoformat())

    def finish(self):
        self.meta.setdefault('fixtures_refresh_plan', {})[self.kind] = self.records
        future = [timestamp(r.get('next_check_at')) for r in self.records.values()]
        future = [stamp for stamp in future if stamp and stamp > self.at]
        self.meta.setdefault('fixtures_refresh_schedule', {})[self.kind] = dict(
            planned_at=self.at.isoformat(), calendars_read=self.reads, calendars_reused=self.reused,
            next_check_at=min(future).isoformat() if future else None)
        print(self.meta['id'] + ' calendarios ' + self.kind + ': ' + str(self.reads) +
              ' consultas previstas; ' + str(self.reused) + ' conservados sin releer', flush=True)
