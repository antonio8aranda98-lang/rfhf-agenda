import test from 'node:test';
import assert from 'node:assert/strict';
import {regionForTerritory,validateSnapshot,reconcileHundra,approveLink,approveExactLinks,approveNamedLinks,selectSyncSnapshot,auditHundra} from '../scripts/hundraos/portfolio.mjs';
const at=new Date('2026-12-07T10:00:00Z'),season='2026-2027';
const person={id:'os-01',state:'active',name:'Persona Ficticia Ejemplo',territory:'Alicante',collaborator:'Colaborador Demo',club:'Club Demo',team:'Juvenil A',league:'Primera',age_category:'juvenil'};
const snap=(players=[person],extra={})=>({schema_version:1,complete:true,scope:['madrid','catalunya','murcia','valencia'],season,generated_at:at.toISOString(),players,...extra});
const base={season,players:[]};let serial=0;
const options={at,revision:9,newId:()=>`p-test-${++serial}`};
const sync=(p,s,x=snap())=>reconcileHundra(p,s,x,options);
test('Valencia y Alicante comparten vista; Barcelona es Cataluña; no se incorporan otras zonas',()=>{
 for(const t of ['Valencia','Alicante','COMUNITAT VALENCIANA','Comunidad Valenciana'])assert.equal(regionForTerritory(t),'valencia');
 assert.equal(regionForTerritory('Barcelona'),'catalunya');assert.equal(regionForTerritory('Mallorca'),null);
});
test('alta sin enlace queda en cartera pendiente sin inventar fuente o duración',()=>{
 const r=sync(base);assert.equal(r.counts.added,1);const p=r.portfolio.players[0];
 assert.equal(p.federation,'valencia');assert.equal(p._verification_revision,9);assert.equal(p.source,undefined);assert.equal(p.match_duration,undefined);
 assert.equal(p.collaborator,'Colaborador Demo');assert.equal(p.active,true);
 assert.equal(JSON.stringify(r.portfolio).includes('os-01'),false);
});
test('solo se proyectan campos deportivos autorizados',()=>{
 const s=validateSnapshot(snap([{...person,email:'privado@example.invalid',medical:'private',birth_date:'2009-01-01',fee:500}]),season,at);
 for(const field of ['email','medical','birth_date','fee'])assert.equal(field in s.players[0],false);
});
test('cambio de colaborador conserva identidad, fuente, duración y verificación',()=>{
 const initial=sync(base),p=initial.portfolio.players[0];p.source='https://ffcv.es/competiciones/equipos/equipo.php?cod_equipo=123';p.match_duration=90;
 const r=sync(initial.portfolio,initial.state,snap([{...person,collaborator:'Otro Demo'}],{generated_at:'2026-12-07T10:00:01Z'}));
 assert.equal(r.counts.assigned,1);assert.equal(r.portfolio.players[0].source,p.source);assert.equal(r.portfolio.players[0]._verification_revision,9);assert.equal(r.portfolio.players[0]._identity_revision,undefined);
});
test('cambio de club elimina fuentes del club anterior y solo invalida al afectado',()=>{
 const initial=sync(base),p=initial.portfolio.players[0];Object.assign(p,{source:'old',player_source:'old-player',additional_team_sources:['old-2'],besoccer_team_source:'old-bs'});
 initial.portfolio.players.push({id:'other',name:'Otro Ficticio',federation:'madrid',collaborator:'Demo',source:'keep',_verification_revision:2});
 const r=sync(initial.portfolio,initial.state,snap([{...person,club:'Nuevo Club'}],{generated_at:'2026-12-07T10:00:01Z'}));
 assert.equal(r.counts.team_changed,1);const changed=r.portfolio.players[0];
 for(const f of ['source','player_source','additional_team_sources','besoccer_team_source'])assert.equal(changed[f],undefined);
 assert.equal(changed._identity_revision,9);assert.deepEqual(r.portfolio.players[1],initial.portfolio.players[1]);
});
test('baja explícita solo retira el jugador vinculado, sin borrar historial ni otros registros',()=>{
 const initial=sync(base);initial.portfolio.players.push({id:'manual',name:'Manual Demo',active:true});
 const r=sync(initial.portfolio,initial.state,snap([{id:'os-01',state:'inactive'},{id:'os-unlinked',state:'inactive'}],{generated_at:'2026-12-07T10:00:01Z'}));
 assert.equal(r.counts.inactive,1);assert.equal(r.portfolio.players[0].active,false);assert.equal(r.portfolio.players[1].active,true);assert.equal(r.portfolio.players.length,2);
});
test('una omisión no equivale a baja y la repetición no duplica jugadores',()=>{
 const initial=sync(base);const replay=sync(initial.portfolio,initial.state);assert.equal(replay.changed,false);
 const empty=sync(initial.portfolio,initial.state,snap([],{generated_at:'2026-12-07T10:00:01Z'}));assert.equal(empty.portfolio.players[0].active,true);
});
test('exportación incompleta, caducada, fuera de ámbito o con identidades repetidas se rechaza íntegra',()=>{
 for(const s of [snap([],{complete:false}),snap([],{season:'2025-2026'}),snap([],{generated_at:'2026-12-06T00:00:00Z'}),snap([person,person]),snap([{...person,territory:'Mallorca'}]),snap([],{scope:['madrid']})])assert.throws(()=>sync(base,null,s));
 assert.deepEqual(base,{season,players:[]});
});
test('el registro existente conserva su ID; la vinculación inicial requiere revisión y preserva el equipo corregido',()=>{
 const p={id:'existing',name:person.name,federation:'valencia',collaborator:'Anterior Demo',source:'current-source',reported_team:'Equipo corregido'};
 const preview=sync({season,players:[p]});assert.equal(preview.counts.review,1);assert.equal(preview.counts.added,0);assert.deepEqual(preview.portfolio.players[0],p);
 const approved=approveLink(preview.state,preview.portfolio,snap(),{os_id:'os-01',rfhf_id:'existing'},at);
 const result=sync(preview.portfolio,approved);assert.equal(result.portfolio.players[0].id,'existing');assert.equal(result.portfolio.players[0].source,'current-source');assert.equal(result.portfolio.players[0].collaborator,person.collaborator);
});
test('no se vincula ni duplica una identidad abreviada por coincidencia parcial',()=>{
 const p={id:'existing',name:'Persona Ejemplo',federation:'valencia',collaborator:'Demo'};
 const r=sync({season,players:[p]});assert.equal(r.counts.added,0);assert.equal(r.state.reviews[0].reason,'possible_abbreviated_identity');assert.deepEqual(r.portfolio.players,[p]);
});
test('el nombre abreviado de OS tampoco duplica un nombre completo de RFHF; solo Antonio puede confirmar un alta separada',()=>{
 const portfolio={season,players:[{id:'existing',name:person.name+' Apellido',federation:'valencia'}]};
 const r=sync(portfolio);assert.equal(r.counts.added,0);assert.equal(r.counts.review,1);
 const approved=approveLink(r.state,r.portfolio,snap(),{os_id:'os-01',rfhf_id:'new'},at);
 const created=sync(r.portfolio,approved);assert.equal(created.portfolio.players.length,2);assert.equal(created.counts.added,1);
});
test('Valencia a Alicante conserva la vista, el equipo y las verificaciones',()=>{
 const first=sync(base);first.portfolio.players[0].source='same-team';
 const result=sync(first.portfolio,first.state,snap([{...person,territory:'Valencia'}],{generated_at:'2026-12-07T10:00:01Z'}));
 assert.equal(result.changed,false);assert.equal(result.portfolio.players[0].source,'same-team');assert.equal(result.counts.team_changed,0);
});
test('la vinculación inicial conserva la grafía y categoría oficial ya corregidas',()=>{
 const portfolio={season,players:[{id:'existing',name:person.name.toUpperCase(),federation:'valencia',collaborator:person.collaborator,source:'official',age_category:'cadete',_verification_revision:3}]};
 const preview=sync(portfolio);const approved=approveLink(preview.state,preview.portfolio,snap(),{os_id:'os-01',rfhf_id:'existing'},at);
 const result=sync(portfolio,approved);assert.equal(result.changed,false);assert.equal(result.portfolio.players[0]._verification_revision,3);assert.equal(result.portfolio.players[0].age_category,'cadete');
});
test('una abreviatura de OS no sobrescribe al vincular el nombre oficial completo de RFHF',()=>{
 const portfolio={season,players:[{id:'existing',name:person.name+' Apellido',federation:'valencia',collaborator:person.collaborator,source:'official',age_category:'juvenil'}]};
 const preview=sync(portfolio);const approved=approveLink(preview.state,preview.portfolio,snap(),{os_id:'os-01',rfhf_id:'existing'},at);
 const result=sync(portfolio,approved);assert.equal(result.changed,false);assert.equal(result.portfolio.players[0].name,person.name+' Apellido');
});

test('la entrega nueva exige frescura; la aprobación usa solo una lectura privada reciente',()=>{
 const input=snap();
 assert.equal(selectSyncSnapshot({},input,season,at).input,input);
 assert.throws(()=>selectSyncSnapshot({},input,season,new Date(at.getTime()+6*60_000)));
 assert.equal(selectSyncSnapshot({source_snapshot:input},undefined,season,new Date(at.getTime()+16*60_000)).input,input);
 assert.throws(()=>selectSyncSnapshot({source_snapshot:input},undefined,season,new Date(at.getTime()+21*60_000)));
 assert.throws(()=>selectSyncSnapshot({},undefined,season,at));
 assert.throws(()=>selectSyncSnapshot({source_snapshot:{...input,complete:false}},undefined,season,at));
});

test('la vinculación conjunta solo acepta nombre completo único y territorio, conservando fuentes',()=>{
 const p={id:'p-existing',name:person.name,federation:'valencia',source:'official-source'};
 const input=snap([person,{...person,id:'os-partial',name:'Persona Ejemplo'},{...person,id:'os-other-zone',territory:'Madrid'}]);
 const state=approveExactLinks({version:1,links:{}},{season,players:[p]},input,at);
 assert.equal(state.links['os-01'].rfhf_id,p.id);assert.equal(Object.keys(state.links).length,1);
 assert.equal(p.source,'official-source');
 const ambiguous=approveExactLinks({version:1,links:{}},{season,players:[p,{...p,id:'p-duplicate'}]},snap(),at);
 assert.equal(Object.keys(ambiguous.links).length,0);
});

test('una pareja explícita del propietario corrige un vínculo sin borrar historial ni mezclar otras identidades',()=>{
 const old={id:'p-placeholder',name:'Persona Ejemplo',federation:'valencia',active:true,source:'old-history'};
 const target={id:'p-official',name:person.name,federation:'valencia',active:true,source:'official-source'};
 const state={version:1,links:{'os-01':{rfhf_id:old.id,team_key:'old'}}};
 const result=approveNamedLinks(state,{season,players:[old,target]},snap(),[{os_name:person.name,rfhf_name:target.name}],at);
 assert.equal(result.state.links['os-01'].rfhf_id,target.id);assert.equal(result.portfolio.players[0].active,false);
 assert.equal(result.portfolio.players[0].source,'old-history');assert.equal(result.portfolio.players[1].source,'official-source');assert.equal(old.active,true);
 assert.throws(()=>approveNamedLinks(state,{season,players:[old,target]},snap(),[{os_name:'Persona Ejemplo',rfhf_name:target.name}],at));
 assert.throws(()=>approveNamedLinks(state,{season,players:[old,target]},snap(),[{os_name:person.name,rfhf_name:target.name},{os_name:person.name,rfhf_name:target.name}],at));
 assert.throws(()=>approveNamedLinks(state,{season,players:[old,{...target,federation:'madrid'}]},snap(),[{os_name:person.name,rfhf_name:target.name}],at));
});

test('la búsqueda recibe club, filial y liga sin enlaces ni datos privados y solo cambia al afectado',()=>{
 const initial=sync(base),p=initial.portfolio.players[0];
 assert.equal(p.reported_club,person.club);assert.equal(p.reported_squad,person.team);assert.equal(p.reported_league,person.league);
 const next=sync(initial.portfolio,initial.state,snap([{...person,club:'Club Nuevo',team:'Juvenil B'}],{generated_at:'2026-12-07T10:00:01Z'}));
 assert.equal(next.portfolio.players[0].reported_club,'Club Nuevo');assert.equal(next.portfolio.players[0].reported_squad,'Juvenil B');assert.equal(next.portfolio.players[0].awaiting_team_source,true);
});


test('la baja tiene motivo, se conserva en omisiones y desaparece al reactivar desde OS',()=>{
 const initial=sync(base),off=snap([{id:person.id,state:'inactive'}],{generated_at:'2026-12-07T10:00:01Z'});
 const inactive=sync(initial.portfolio,initial.state,off);
 assert.equal(inactive.portfolio.players[0].inactive_reason,'hundra_inactive');
 const active=sync(inactive.portfolio,inactive.state,snap([person],{generated_at:'2026-12-07T10:00:02Z'}));
 assert.equal(active.portfolio.players[0].active,true);assert.equal(active.portfolio.players[0].inactive_reason,undefined);
});
test('auditoría separa baja explícita, ausencia y registro sin vínculo sin filtrar IDs de OS',()=>{
 const initial=sync(base);initial.portfolio.players.push({id:'manual',name:'Manual Demo',active:false});
 const state={...initial.state,source_snapshot:snap([{id:person.id,state:'inactive'}])};
 const audit=auditHundra(initial.portfolio,state);
 assert.equal(audit.rows[0].source_state,'inactive');assert.equal(audit.rows[1].source_state,'unlinked');
 assert.equal(JSON.stringify(audit).includes(person.id),false);
 assert.equal(auditHundra(initial.portfolio,{...state,source_snapshot:snap([])}).rows[0].source_state,'absent');
 assert.equal(regionForTerritory('FEDE'),'valencia');
});
test('la baja manual de Antonio no se deshace con un jugador activo de OS',()=>{
 const initial=sync(base);Object.assign(initial.portfolio.players[0],{active:false,tracking_excluded:true,inactive_reason:'excluded'});
 const result=sync(initial.portfolio,initial.state,snap([person],{generated_at:'2026-12-07T10:00:01Z'}));
 assert.equal(result.portfolio.players[0].active,false);assert.equal(result.portfolio.players[0].inactive_reason,'excluded');
 const audit=auditHundra(result.portfolio,{...result.state,source_snapshot:snap()});assert.equal(audit.rows[0].mismatch,false);assert.equal(audit.rows[0].excluded,true);
});
