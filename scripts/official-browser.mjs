// Ordinary public Chrome navigation for public calendars. No stealth,
// proxies, credentials, fingerprint overrides or challenge interaction.
import {chromium} from 'playwright';
import readline from 'node:readline';
const hosts=new Set(['rfef.es','resultados.rfef.es','www.ffcm.es','www.rfcylf.es','www.frfutbol.com','www.fcf.cat','www.ffrm.es']);
let browser;const pages=new Map();
async function read(value){
  const u=new URL(value);
  const fcf=u.hostname==='www.fcf.cat'&&/^\/ca\/clubs\/[a-z0-9-]+\/categories\/[a-z0-9-]+$/.test(u.pathname)&&!u.search;
  if(u.protocol!=='https:'||!hosts.has(u.hostname)||u.username||u.password||u.port||u.hash||u.href.length>700||(!fcf&&!['/es/resultados','/pnfg/NPcd/NFG_VisCalendario_Vis','/pnfg/NPcd/NFG_CmpJornada','/pnfg/NPcd/NFG_CmpPartido','/pnfg/NPcd/NFG_VisEquipos','/pnfg/NPcd/NFG_LstEquipos','/pnfg/NPcd/NFG_VisCompeticiones_Equipo','/pnfg/NPcd/NFG_VisCompeticiones_Grupo'].includes(u.pathname)))throw Error('Fuente fuera de la consulta pública permitida');
  browser ||= await chromium.launch({channel:'chrome',headless:true});
  let page=pages.get(u.hostname);
  if(!page){
    page=await browser.newPage();pages.set(u.hostname,page);
    if(u.hostname==='www.ffrm.es'){
      const landing=await page.goto('https://www.ffrm.es/pnfg/',{waitUntil:'domcontentloaded',timeout:40000});
      if(!landing||landing.status()>=400)throw Error('Respuesta HTTP '+(landing?.status()||'sin respuesta'));
      if(new URL(page.url()).hostname!==u.hostname||page.url().includes('/NLogin'))throw Error('La fuente requiere sesión o redirige fuera de su host');
    }
  }
  const response=await page.goto(u.href,{waitUntil:'domcontentloaded',timeout:40000});
  if(!response||response.status()>=400)throw Error('Respuesta HTTP '+(response?.status()||'sin respuesta'));
  if(new URL(page.url()).hostname!==u.hostname)throw Error('Redirección fuera del host: '+new URL(page.url()).hostname);
  if(page.url().includes('/NLogin'))throw Error('La fuente requiere sesión');
  if(/challenge|access denied|forbidden|request could not be satisfied/i.test(await page.title()))throw Error('La fuente solicita una verificación');
  const initial=await page.content();
  if(/Request blocked\.|403 ERROR|Access Denied|cf-chl-|\/cdn-cgi\/challenge-platform\//i.test(initial))throw Error('La fuente solicita una verificación o ha denegado el acceso');
  if(fcf)await page.waitForSelector('h1',{timeout:10000});
  else await page.waitForSelector('h1,h2,h3,h4,h5,h6,table',{state:'attached',timeout:10000}).catch(()=>{});
  if(new URL(page.url()).hostname!==u.hostname||page.url().includes('/NLogin'))throw Error('La fuente requiere sesión o redirige fuera de su host');
  const html=await page.content();
  if(/Request blocked\.|403 ERROR|Access Denied|cf-chl-|\/cdn-cgi\/challenge-platform\//i.test(html))throw Error('Respuesta HTTP 403: acceso denegado o verificación');
  if(Buffer.byteLength(html)>8000000||!/<(?:h[1-6]|table)\b/i.test(html))throw Error('La fuente no entrega contenido deportivo tras esperar el documento público ('+Buffer.byteLength(html)+' bytes)');
  return html;
}
try{
  for await(const line of readline.createInterface({input:process.stdin,crlfDelay:Infinity})){
    try{const input=JSON.parse(line);process.stdout.write(JSON.stringify({html:await read(input.url)})+'\n');}
    catch(error){process.stdout.write(JSON.stringify({error:'La fuente no permite completar la consulta pública de navegador',reason:String(error.message).slice(0,300)})+'\n');}
  }
}finally{await browser?.close();}
