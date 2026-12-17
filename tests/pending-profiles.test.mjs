import test from 'node:test';
import assert from 'node:assert/strict';
import {applyPublicRegistry,pendingProfiles,publicPortfolio} from '../docs/model.mjs';

const old={id:'one',name:'Jugador Uno',team:'Club anterior',collaborator:'Persona Uno',federation:'madrid',stats:{minutes:300}};
const feed={season:'2026-2027',registry_revision:1,players:[old],matches:[{id:'m',player_ids:['one'],participation:{one:{minutes:90}}}]};
const registry=players=>({initialized:true,season:feed.season,revision:2,players});

test('a saved new player is visible as pending without borrowed statistics or fixtures',()=>{
  const desired=registry([old,{id:'new',name:'Jugador Nuevo',federation:'murcia',collaborator:'Otra persona',reported_club:'Club nuevo',active:true}]);
  const visible=applyPublicRegistry(feed,desired),pending=pendingProfiles(visible,desired);
  assert.deepEqual(pending.map(p=>p.id),['new']);
  assert.equal(pending[0].stats,undefined);
  assert.equal(visible.matches.some(m=>m.player_ids.includes('new')),false);
  assert.equal(publicPortfolio(visible,desired).length,2);
});

test('a club change hides the old team and keeps the requested identity pending',()=>{
  const desired=registry([{...old,stats:undefined,team:undefined,reported_club:'Club nuevo',_identity_revision:2}]);
  const visible=applyPublicRegistry(feed,desired);
  assert.equal(visible.players.length,0);assert.equal(visible.matches.length,0);
  assert.equal(pendingProfiles(visible,desired)[0].reported_club,'Club nuevo');
});

test('inactive or explicitly excluded players do not reappear as pending cards',()=>{
  const desired=registry([{...old,active:false},{id:'excluded',name:'Excluido',active:false,tracking_excluded:true}]);
  const visible=applyPublicRegistry(feed,desired);
  assert.deepEqual(publicPortfolio(visible,desired),[]);
  assert.deepEqual(pendingProfiles(visible,desired),[]);
});

test('an older registry cannot resurrect removed players or old clubs',()=>{
  const current={...feed,registry_revision:3,players:[],matches:[]};
  assert.deepEqual(publicPortfolio(current,registry([old])),[]);
  assert.deepEqual(pendingProfiles(current,registry([old])),[]);
});

test('assignment-only changes keep the verified profile and do not create duplicates',()=>{
  const desired=registry([{...old,collaborator:'Persona Dos'}]);
  const visible=applyPublicRegistry(feed,desired);
  assert.equal(visible.players[0].collaborator,'Persona Dos');
  assert.deepEqual(pendingProfiles(visible,desired),[]);
});
