// Pure reconciliation. OS identifiers and linkage state stay private to the server.
export const ZONES=['madrid','catalunya','murcia','valencia'];
const clean=s=>String(s??'').normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
const nameKey=s=>clean(s).split(' ').sort().join(' ');
export function regionForTerritory(value){
  return ({madrid:'madrid',catalunya:'catalunya',cataluna:'catalunya',barcelona:'catalunya',murcia:'murcia',valencia:'valencia',alicante:'valencia',fede:'valencia','comunitat valenciana':'valencia','comunidad valenciana':'valencia'})[clean(value)]??null;
}
function label(value,required=false){
  if(value==null&&!required)return '';
  if(typeof value!=='string'||value.trim().length>(required?100:160)||/[\x00-\x1f\x7f]/.test(value)||required&&value.trim().length<2)throw Error('Dato deportivo no válido.');
  return value.trim();
}
const teamKey=p=>JSON.stringify([clean(p.club),clean(p.team),clean(p.league)]);
const reported=p=>[p.club,p.team,p.league].filter(Boolean).join(' · ').slice(0,100);
const teamHints=p=>({reported_club:p.club,reported_squad:p.team,reported_league:p.league});
const sporting=['source','player_source','competition_source','besoccer_team_source','besoccer_player_source','additional_team_sources'];
export function validateSnapshot(input,season,at=new Date()){
  if(!input||input.schema_version!==1||input.complete!==true||input.season!==season||!Array.isArray(input.players)||input.players.length>2000)throw Error('Exportación de Hundra OS incompleta o de otra temporada.');
  const generated=Date.parse(input.generated_at);
  if(!Number.isFinite(generated)||Math.abs(at.getTime()-generated)>5*60_000)throw Error('La exportación de Hundra OS ha caducado.');
  if(!Array.isArray(input.scope)||input.scope.length!==4||new Set(input.scope).size!==4||ZONES.some(z=>!input.scope.includes(z)))throw Error('Ámbito territorial incorrecto.');
  const ids=new Set();
  const players=input.players.map(p=>{
    if(!p||typeof p.id!=='string'||!/^[a-zA-Z0-9_-]{2,100}$/.test(p.id)||['__proto__','constructor','prototype'].includes(p.id)||ids.has(p.id)||!['active','inactive'].includes(p.state))throw Error('Identidad repetida o estado de Hundra OS no válido.');
    ids.add(p.id);
    if(p.state==='inactive')return {id:p.id,state:p.state};
    const region=regionForTerritory(p.territory);
    if(!region)throw Error('Jugador activo fuera de las zonas autorizadas.');
    if(p.age_category!=null&&!['senior','juvenil','cadete','infantil'].includes(p.age_category))throw Error('Categoría de edad no válida.');
    // Explicit projection: no contacts, medical data, contracts, finances or DOB.
    return {id:p.id,state:p.state,name:label(p.name,true),federation:region,collaborator:label(p.collaborator,true),club:label(p.club),team:label(p.team),league:label(p.league),...(p.age_category?{age_category:p.age_category}:{})};
  });
  return {generated_at:input.generated_at,season,players};
}
// Received snapshots are always validated against the current clock. Antonio
// can approve an identity against the last private, already validated reading.
export function selectSyncSnapshot(privateState,received,season,now=new Date()){
  if(received!==undefined){validateSnapshot(received,season,now);return {input:received,at:now};}
  const input=privateState.source_snapshot,generated=Date.parse(input?.generated_at??'');
  if(!Number.isFinite(generated)||now.getTime()-generated>20*60_000||generated-now.getTime()>5*60_000)throw Error('Todavía no hay una lectura reciente de Hundra OS. La conexión se comprueba cada 15 minutos.');
  const at=new Date(generated);validateSnapshot(input,season,at);return {input,at};
}
/** @param {any} portfolio @param {any} privateState @param {any} input @param {{newId?:()=>string,at?:Date,revision?:number}} options */
export function reconcileHundra(portfolio,privateState,input,{newId,at=new Date(),revision=1}={}){
  const snapshot=validateSnapshot(input,portfolio.season,at);
  const state=structuredClone(privateState??{version:1,links:{}});
  if(state.version!==1||!state.links||typeof state.links!=='object')throw Error('Estado privado de integración no válido.');
  if(state.generated_at&&Date.parse(snapshot.generated_at)<=Date.parse(state.generated_at))return {portfolio:structuredClone(portfolio),state,changed:false,counts:{unchanged:true}};
  if(typeof newId!=='function')throw Error('Falta el generador de identificadores públicos.');
  const next=structuredClone(portfolio),reviews=[],counts={added:0,assigned:0,inactive:0,team_changed:0,linked:0,review:0};
  const linked=new Map(Object.entries(state.links).map(([id,b])=>[b.rfhf_id,id]));
  if(linked.size!==Object.keys(state.links).length)throw Error('Dos jugadores de OS están vinculados al mismo registro.');
  const previousJSON=JSON.stringify(next);
  for(const entry of snapshot.players){
    let binding=state.links[entry.id],player=binding&&next.players.find(p=>p.id===binding.rfhf_id);
    if(binding&&!player){reviews.push({os_id:entry.id,reason:'missing_linked_player'});continue;}
    // An explicit RFHF exclusion belongs to Antonio. Receiving an active OS
    // entry must never silently undo it; reactivation clears this flag.
    if(player?.tracking_excluded===true){player.active=false;player.inactive_reason='excluded';continue;}
    if(entry.state==='inactive'){
      // Only an explicit OS inactive state removes an OS-linked player.
      // Missing entries, failed reads and incomplete exports never mean a baja.
      if(player&&player.active!==false){player.active=false;counts.inactive++;}
      if(player){player.inactive_reason='hundra_inactive';delete player.replaced_by;}
      continue;
    }
    if(!binding){
      const approvedNew=(state.approved_new??[]).includes(entry.id);
      const candidates=approvedNew?[]:next.players.filter(p=>p.federation===entry.federation&&nameKey(p.name)===nameKey(entry.name));
      if(candidates.length>1||candidates.some(p=>linked.has(p.id))){reviews.push({os_id:entry.id,name:entry.name,reason:'ambiguous_identity'});continue;}
      if(candidates.length===1){
        player=candidates[0];
        // Initial matching is deliberately a proposal, not authority to replace
        // a previously corrected team. Antonio approves links in the private UI.
        reviews.push({os_id:entry.id,name:entry.name,rfhf_id:player.id,reason:'initial_link',club:entry.club,team:entry.team,league:entry.league});
        continue;
      }
      const tokens=new Set(nameKey(entry.name).split(' '));
      const possible=!approvedNew&&next.players.some(p=>{
        if(p.federation!==entry.federation)return false;
        const existing=new Set(nameKey(p.name).split(' '));
        return [...existing].every(t=>tokens.has(t))||[...tokens].every(t=>existing.has(t));
      });
      if(possible){reviews.push({os_id:entry.id,name:entry.name,reason:'possible_abbreviated_identity'});continue;}
      const id=newId();
      if(typeof id!=='string'||next.players.some(p=>p.id===id)||next.players.length>=2000)throw Error('No se puede crear un registro público único.');
      player={id,name:entry.name,federation:entry.federation,collaborator:entry.collaborator,active:true,reported_team:reported(entry),...teamHints(entry),awaiting_team_source:true,...(entry.age_category?{age_category:entry.age_category}:{}),_verification_revision:revision};
      next.players.push(player);
      binding=state.links[entry.id]={rfhf_id:id,team_key:teamKey(entry),name_key:nameKey(entry.name),age_category:entry.age_category??null};
      state.approved_new=(state.approved_new??[]).filter(id=>id!==entry.id);
      linked.set(id,entry.id);counts.added++;
    }
    if(player.collaborator!==entry.collaborator){player.collaborator=entry.collaborator;counts.assigned++;}
    const changedTeam=binding.team_key!==teamKey(entry)||player.federation!==entry.federation;
    if(changedTeam){
      for(const field of sporting)delete player[field];
      player.reported_team=reported(entry);player.awaiting_team_source=true;player._identity_revision=revision;player._verification_revision=revision;
      binding.team_key=teamKey(entry);counts.team_changed++;
    }
    if(binding.name_key!==undefined&&binding.name_key!==nameKey(entry.name)&&nameKey(player.name)!==nameKey(entry.name)){player.name=entry.name;player._identity_revision=revision;player._verification_revision=revision;}
    if(player.awaiting_team_source)Object.assign(player,teamHints(entry));
    binding.name_key=nameKey(entry.name);
    player.federation=entry.federation;
    if(entry.age_category&&player.age_category!==entry.age_category&&(!player.age_category||binding.age_category!==undefined&&binding.age_category!==entry.age_category)){player.age_category=entry.age_category;player._verification_revision=revision;}
    binding.age_category=entry.age_category??null;
    if(player.active===false){player.active=true;player._activation_revision=revision;player._verification_revision=revision;}
    delete player.inactive_reason;delete player.replaced_by;
  }
  counts.review=reviews.length;
  state.generated_at=snapshot.generated_at;state.reviews=reviews;
  return {portfolio:next,state,changed:JSON.stringify(next)!==previousJSON,counts};
}
export function approveLink(state,portfolio,snapshot,{os_id,rfhf_id},at=new Date()){
  const parsed=validateSnapshot(snapshot,portfolio.season,at),entry=parsed.players.find(p=>p.id===os_id&&p.state==='active');
  if(!entry)throw Error('No se puede aprobar esta vinculación.');
  if(rfhf_id==='new'){
    if(state.links[os_id]&&portfolio.players.some(p=>p.id===state.links[os_id].rfhf_id))throw Error('Este jugador ya está vinculado.');
    const next=structuredClone(state);delete next.links[os_id];next.approved_new=[...new Set([...(next.approved_new??[]),os_id])];delete next.generated_at;return next;
  }
  if(!portfolio.players.some(p=>p.id===rfhf_id))throw Error('No se puede aprobar esta vinculación.');
  if(Object.entries(state.links).some(([id,b])=>id!==os_id&&b.rfhf_id===rfhf_id))throw Error('El registro de RFHF ya está vinculado a otro jugador.');
  const next=structuredClone(state);next.links[os_id]={rfhf_id,team_key:teamKey(entry),name_key:nameKey(entry.name),age_category:entry.age_category??null};
  // Linking preserves existing RFHF sporting sources. Future OS club changes
  // are detected relative to the explicitly accepted initial OS team tuple.
  delete next.generated_at;
  return next;
}

export function approveExactLinks(state,portfolio,snapshot,at=new Date()){
 const parsed=validateSnapshot(snapshot,portfolio.season,at);
 let next=structuredClone(state);
 for(const entry of parsed.players){
  if(entry.state!=='active'||next.links[entry.id])continue;
  const candidates=portfolio.players.filter(p=>p.federation===entry.federation&&nameKey(p.name)===nameKey(entry.name));
  if(candidates.length!==1||Object.values(next.links).some(b=>b.rfhf_id===candidates[0].id))continue;
  next=approveLink(next,portfolio,snapshot,{os_id:entry.id,rfhf_id:candidates[0].id},at);
 }
 return next;
}

// Explicit, owner-reviewed pairs. No fuzzy or partial-name matching is used.
export function approveNamedLinks(state,portfolio,snapshot,pairs,at=new Date()){
 if(!Array.isArray(pairs)||!pairs.length||pairs.length>200)throw Error('Revisa la lista de vínculos.');
 const input=validateSnapshot(snapshot,portfolio.season,at),nextPortfolio=structuredClone(portfolio);
 let next=structuredClone(state);const seen=new Set();
 for(const pair of pairs){
  if(!pair||typeof pair.os_name!=='string'||typeof pair.rfhf_name!=='string'||pair.os_name.length>160||pair.rfhf_name.length>160)throw Error('Revisa los nombres de la lista.');
  const sources=input.players.filter(p=>p.state==='active'&&nameKey(p.name)===nameKey(pair.os_name));
  const targets=nextPortfolio.players.filter(p=>nameKey(p.name)===nameKey(pair.rfhf_name));
  if(sources.length!==1||targets.length!==1||sources[0].federation!==targets[0].federation||seen.has(sources[0].id))throw Error('La lista contiene una identidad ambigua o repetida.');
  const source=sources[0],target=targets[0];seen.add(source.id);
  const previous=next.links[source.id]?.rfhf_id;
  next=approveLink(next,nextPortfolio,snapshot,{os_id:source.id,rfhf_id:target.id},at);
  // Correcting a placeholder/obsolete record retires it, preserving its ID,
  // sporting sources and history. Only an explicit owner pair can do this.
  if(previous&&previous!==target.id){const old=nextPortfolio.players.find(p=>p.id===previous);if(old){old.active=false;old.inactive_reason='superseded';old.replaced_by=target.id;}}
 }
 return {state:next,portfolio:nextPortfolio};
}

// Owner-only diagnostic projection. Never return private OS IDs or the raw
// source snapshot. Missing source entries are reported, never made into bajas.
export function auditHundra(portfolio,state){
 const links=state?.links??{},source=state?.source_snapshot?.players??[];
 const entries=new Map(source.map(p=>[p.id,p])),byPublic=new Map(Object.entries(links).map(([id,b])=>[b.rfhf_id,entries.get(id)]));
 const rows=portfolio.players.map(p=>{
  const entry=byPublic.get(p.id),linked=byPublic.has(p.id);
  let state=entry?.state??(linked?'absent':'unlinked');
  const mismatch=!p.tracking_excluded&&entry?.state==='active'&&(p.active===false||p.collaborator!==entry.collaborator||p.federation!==regionForTerritory(entry.territory));
  return {id:p.id,name:p.name,active:p.active!==false,source_state:state,mismatch:Boolean(mismatch),
   excluded:p.tracking_excluded===true,
   ...(entry?.state==='active'?{source_team:reported(entry),source_collaborator:entry.collaborator}:{}),
   ...(p.inactive_reason?{inactive_reason:p.inactive_reason}:{}),...(p.replaced_by?{replaced_by:p.replaced_by}:{})};
 });
 return {source_active:source.filter(p=>p.state==='active').length,linked_active:rows.filter(p=>p.source_state==='active').length,
  unlinked_source:source.filter(p=>p.state==='active'&&!links[p.id]).length,rows};
}
