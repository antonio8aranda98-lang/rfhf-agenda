"""Secondary act recovery must never overwrite the priority calendar publication."""
import copy
import json
from datetime import datetime
import sync
from registry_remote import atomic_json


def preserve_upcoming(previous, refreshed, today=None):
    today=today or datetime.now(sync.MADRID).date().isoformat()
    result=copy.deepcopy(refreshed)
    protected={m['id']:m for m in previous['matches'] if not m.get('date') or m['date']>=today}
    result['matches']=[m for m in result['matches'] if m['id'] not in protected and m.get('date') and m['date']<today]
    result['matches'].extend(copy.deepcopy(list(protected.values())))
    old_meta={f['id']:f for f in previous['federations']}
    for f in result['federations']:
        for key in list(f):
            if key.startswith('fixtures_'):f.pop(key)
        f.update({k:v for k,v in old_meta[f['id']].items() if k.startswith('fixtures_')})
    old_players={p['id']:p for p in previous['players']}
    for p in result['players']:
        p.pop('fixtures_checked_at',None)
        if p['id'] in old_players and 'fixtures_checked_at' in old_players[p['id']]:
            p['fixtures_checked_at']=old_players[p['id']]['fixtures_checked_at']
    return result


def main():
    path=sync.ROOT/'docs/data/feed.json';before=json.loads(path.read_text())
    try:sync.sync(due_only=True,watch_intake=True)
    finally:
        after=json.loads(path.read_text())
        roster=json.loads((sync.ROOT/'data/roster.json').read_text())
        atomic_json(path,sync.apply_roster(preserve_upcoming(before,after),roster))


if __name__=='__main__':main()
