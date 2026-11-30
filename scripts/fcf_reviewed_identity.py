"""Exact, short-lived official identity evidence reviewed for requested additions.

This does not add anyone to the portfolio, grant editor access, infer an assignment
or mark a federation query as successful. Only the owner registry initiates intake.
"""
import json
from datetime import date,timedelta
from sync import ROOT,normalized


def reviewed(request,season,today=None):
    if request.get('federation')!='catalunya':return None
    data=json.loads((ROOT/'data/reviewed-fcf-identities.json').read_text())
    if data['season']!=season:return None
    today=today or date.today()
    names=lambda s:sorted(normalized(s).split())
    candidates=[x for x in data['identities'] if request.get('source') in x['sources'] and names(request.get('name'))==names(x['name'])]
    if len(candidates)!=1:return None
    row=candidates[0];checked=date.fromisoformat(row['reviewed_on'])
    if checked>today or today-checked>timedelta(days=30):return None
    result={k:row[k] for k in ('team_id','player_id','club_id','group_id','team','official_name','competition_label','team_age_category')}
    result.update(source=row['sources'][0],reviewed_identity={'reviewed_on':row['reviewed_on'],'source':row['evidence'],'method':'official_public_browser_review'})
    return result
