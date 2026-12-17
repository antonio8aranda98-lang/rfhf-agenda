import test from 'node:test';
import assert from 'node:assert/strict';
import { weekend, madridToday, filterMatches, calendarICS, overlaps, matchups, applyPublicRegistry, applyScheduleFreshness,validFeed,matchScore, displayStat, escapeHTML, safeURL, clubLogoURL } from '../docs/model.mjs';

test('outdated schedules and future closed fixtures with no result require reconfirmation and cannot be exported',()=>{
  const at=new Date('2026-12-02T12:00:00Z');
  const a={id:'a',home:'A',away:'B',date:'2026-12-05',time:'18:00',status:'scheduled',updated_at:'2026-11-29T12:00:00Z'};
  const b={...a,id:'b',schedule_provider:'Calendaris.cat',schedule_upstream_checked_at:'2026-12-02T10:00:00Z'};
  const c={...a,id:'c',status:'finished',score_home:null,score_away:null,updated_at:'2026-12-02T10:00:00Z'};
  const result=applyScheduleFreshness({matches:[a,b,c]},at);
  assert.equal(result.matches[0].schedule_status,'unconfirmed');assert.equal(result.matches[1].schedule_status,undefined);assert.equal(result.matches[2].schedule_status,'unconfirmed');
  assert.equal(matchScore(c),null);assert.equal(matchScore({...c,score_home:0,score_away:0}),'0 – 0');
  assert(!calendarICS(result.matches,at).includes('UID:a@'));
  assert.equal(a.schedule_status,undefined);
});
test('invalid replacement feeds cannot replace the last valid data',()=>{
  const f={schema_version:1,season:'2026-2027',federations:['madrid','catalunya','murcia','valencia'].map(id=>({id})),players:[{id:'p',name:'Name',team:'Club',collaborator:'Person'}],matches:[]};
  assert(validFeed(f));assert(!validFeed({error:'Unavailable'}));assert(!validFeed({...f,players:[...f.players,...f.players]}));
  assert(!validFeed({...f,matches:[{id:'m',home:'A',away:'B',date:null,player_ids:['missing']}]}));
});

test('legacy RFFM crests use the federation image host without redirecting other images or unsafe URLs',()=>{
  assert.equal(clubLogoURL('https://www.rffm.es/pnfg/pimg/Clubes/escudo.png'),'https://appweb.rffm.es/pnfg/pimg/Clubes/escudo.png');
  for(const url of ['https://files.fcf.cat/escudos/club.png','https://www.ffrm.es/pnfg/club.png','https://www.rffm.es/actual/image.png'])assert.equal(clubLogoURL(url),url);
  for(const url of [null,'','javascript:alert(1)','https://www.rffm.es/'])assert.equal(clubLogoURL(url),null);
});

test('the weekend contains Saturday and Sunday only, including while browsing on Sunday',()=>{
  for(const day of ['2026-11-17','2026-11-20','2026-11-21','2026-11-22'])assert.deepEqual(weekend(day),['2026-11-21','2026-11-22']);
  assert.deepEqual(weekend('2026-11-23'),['2026-11-28','2026-11-29']);
  assert.deepEqual(weekend('2026-12-31'),['2027-01-02','2027-01-03']);
});
test('Madrid date is independent of browser or runner timezone',()=>{
  assert.equal(madridToday(new Date('2026-11-21T23:30:00Z')),'2026-11-22');
  assert.equal(madridToday(new Date('2026-07-01T22:30:00Z')),'2026-07-02');
});
test('collaborator agenda includes only assigned players and deduplicates upstream',()=>{
  const games=[{id:'a',player_ids:['jorge'],date:'2026-11-21',home:'Daganzo',away:'Getafe'},{id:'b',player_ids:['daniel'],date:'2026-11-21',home:'Buñol',away:'EAF'}];
  assert.deepEqual(filterMatches(games,['jorge'],['2026-11-21']).map(m=>m.id),['a']);
  assert.equal(filterMatches(games,['daniel'],null,'bunol').length,1);
  assert.equal(filterMatches(games,['jorge'],null,'',new Set(['b'])).length,0);
});
test('missing stats stay distinct from a confirmed zero',()=>{assert.equal(displayStat(null),'—');assert.equal(displayStat(undefined),'—');assert.equal(displayStat(0),'0')});
test('pending and cancelled games are never exported as appointments',()=>{
  const m={id:'1',home:'Getafe, B',away:'Daganzo',date:'2026-11-21',time:'16:00',status:'scheduled',source:'https://www.rffm.es/'};
  const ics=calendarICS([m,{...m,id:'2',time:null,status:'time_pending'},{...m,id:'3',status:'cancelled'}],new Date('2026-11-17T12:00:00Z'));
  assert.equal((ics.match(/BEGIN:VEVENT/g)||[]).length,1);
  assert.ok(ics.includes('DTSTART;TZID=Europe/Madrid:20261121T160000'));
  assert.ok(ics.includes('SUMMARY:Getafe\\, B'));
  assert.ok(ics.includes('BEGIN:VTIMEZONE'));
  for(const line of ics.split('\r\n'))assert.ok(Buffer.byteLength(line)<=75);
});
test('overlap warning ignores the same fixture, unknown times and completed matches',()=>{
  const a={id:'a',date:'2026-11-21',time:'16:00',status:'scheduled'};
  assert.equal(overlaps(a,{...a,id:'b',time:'17:30'}),true);
  assert.equal(overlaps(a,{...a,id:'b',time:'18:00'}),false);
  assert.equal(overlaps(a,a),false);
  assert.equal(overlaps(a,{...a,id:'b',time:null}),false);
});
test('federation text and links cannot inject markup or script schemes',()=>{
  assert.equal(escapeHTML('<script>"'), '&lt;script&gt;&quot;');
  assert.equal(safeURL('javascript:alert(1)'), '');
  assert.equal(safeURL('https://www.fcf.cat/'),'https://www.fcf.cat/');
});
test('opponent alert ignores collaborator filter, while excluding inactive and postponed players',()=>{
  const players=[{id:'a',collaborator:'Uno'},{id:'b',collaborator:'Dos'}];
  const m={id:'fixture',federation:'madrid',date:'2026-11-21',home:'Club A',away:'Club B',home_player_ids:['a'],away_player_ids:['b'],status:'scheduled'};
  const found=matchups([m,{...m,id:'duplicate'}],players,['2026-11-21']);
  assert.equal(found.length,1);assert.equal(found[0].away_players[0].collaborator,'Dos');
  assert.equal(matchups([m],players.map(p=>({...p,active:p.id!=='b'})),['2026-11-21']).length,0);
  assert.equal(matchups([{...m,status:'postponed'}],players,['2026-11-21']).length,0);
  assert.equal(matchups([{...m,away_player_ids:[]}],players,['2026-11-21']).length,0);
});
test('public registry removes players and crossings immediately without publishing unverified additions',()=>{
  const feed={season:'2026-2027',registry_revision:1,players:[{id:'a',collaborator:'Uno'},{id:'b',collaborator:'Dos'}],matches:[{id:'m',player_ids:['a','b'],home_player_ids:['a'],away_player_ids:['b'],participation:{a:{minutes:90},b:{minutes:20}}}]};
  const registry={initialized:true,season:feed.season,revision:2,players:[{id:'a',collaborator:'Nuevo'},{id:'b',collaborator:'Dos',active:false},{id:'new',name:'Unverified'}]};
  const next=applyPublicRegistry(feed,registry);assert.deepEqual(next.players,[{id:'a',collaborator:'Nuevo'}]);assert.deepEqual(next.matches[0].away_player_ids,[]);assert.equal(next.matches[0].participation.b,undefined);assert.equal(feed.players.length,2);
  registry.players[1]={id:'b',active:true,_activation_revision:3};assert.equal(applyPublicRegistry(feed,registry).players.length,1);
});

test('two teams belonging to the same followed player never create a self matchup',()=>{
 const player={id:'one',name:'Jugador Uno',active:true};
 const games=[{id:'same',date:'2026-11-21',home:'A',away:'B',federation:'madrid',home_player_ids:['one'],away_player_ids:['one'],status:'scheduled'}];
 assert.equal(matchups(games,[player],['2026-11-21']).length,0);
});

test('partial evidence shows a confirmed zero and coverage without becoming a full season total',async()=>{
  const {statEvidence}=await import('../docs/model.mjs');
  const player={stats:{minutes:null},coverage:{team_played:8,confirmed:{minutes:0},field_checked:{minutes:6}}};
  assert.deepEqual(statEvidence(player,'minutes'),{value:0,partial:true,checked:6,total:8});
  player.coverage.field_checked.minutes=0;
  assert.equal(statEvidence(player,'minutes').value,null);
  player.stats.minutes=500;
  assert.deepEqual(statEvidence(player,'minutes'),{value:500,partial:false});
});

test('a first calendar cannot present a few known games as a season total',async()=>{
  const {statEvidence}=await import('../docs/model.mjs');
  const player={calendar_complete:false,stats:{team_played:1},coverage:{confirmed:{team_played:1},field_checked:{},team_played:1}};
  assert.deepEqual(statEvidence(player,'team_played'),{value:1,partial:true,calendarIncomplete:true});
});

test('unconfirmed old fixture times are not exported or used for overlaps',()=>{
 const m={id:'a',date:'2026-11-28',time:'16:00',status:'scheduled',schedule_status:'unconfirmed',home:'A',away:'B'};
 assert.equal(overlaps(m,{...m,id:'b',schedule_status:'ok'}),false);
 assert.equal(calendarICS([m],new Date('2026-11-26T12:00:00Z')).includes('BEGIN:VEVENT'),false);
});

test('independent publisher read time is distinct from upstream sync and expires after 24 hours',()=>{
 const m={id:'fallback',date:'2026-12-12',status:'scheduled',time:'17:00',schedule_status:'ok',schedule_provider:'Public publisher',schedule_evidence_kind:'public_page',schedule_evidence_at:'2026-12-10T12:00:00Z'};
 const f={matches:[m]};
 assert.notEqual(applyScheduleFreshness(f,new Date('2026-12-10T13:00:00Z')).matches[0].schedule_status,'unconfirmed');
 assert.equal(applyScheduleFreshness(f,new Date('2026-12-11T13:00:00Z')).matches[0].schedule_status,'unconfirmed');
 assert.equal(applyScheduleFreshness({matches:[{...m,schedule_evidence_at:undefined}]},new Date('2026-12-10T13:00:00Z')).matches[0].schedule_status,'unconfirmed');
});

test('a recent statistics read cannot refresh an old or undated schedule',()=>{
  const at=new Date('2026-12-15T12:00:00Z');
  const base={id:'m',date:'2026-12-19',time:'17:00',status:'scheduled',updated_at:at.toISOString()};
  for(const entry of [base,{...base,schedule_provider:'Calendaris.cat',schedule_upstream_checked_at:'2026-12-09T12:00:00Z'}, {...base,schedule_checked_at:'2026-12-15T13:00:00Z'}])
    assert.equal(applyScheduleFreshness({matches:[entry]},at).matches[0].schedule_status,'unconfirmed');
  assert.notEqual(applyScheduleFreshness({matches:[{...base,schedule_checked_at:'2026-12-15T11:45:00Z'}]},at).matches[0].schedule_status,'unconfirmed');
});

test('una suscripción pública usa su lectura explícita y nunca el DTSTAMP del archivo',()=>{
 const m={date:'2026-12-20',time:'12:30',status:'scheduled',schedule_provider:'WanaFutbol',schedule_evidence_kind:'public_subscription',schedule_evidence_at:'2026-12-17T10:00:00Z'};
 assert.notEqual(applyScheduleFreshness({matches:[m]},new Date('2026-12-17T11:00:00Z')).matches[0].schedule_status,'unconfirmed');
 assert.equal(applyScheduleFreshness({matches:[{...m,schedule_evidence_at:undefined,updated_at:'2026-12-17T10:30:00Z'}]},new Date('2026-12-17T11:00:00Z')).matches[0].schedule_status,'unconfirmed');
});
