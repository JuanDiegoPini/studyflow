import {CONFIG} from './config.js';
import {token,current} from './auth.js';
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export async function api(path,method='GET',body){
  const owner=current();
  async function request(force=false){
    const jwt=await token(force);
    if(!owner||current()?.email!==owner.email)throw new Error('La sesión cambió.');
    return fetch(`${CONFIG.apiUrl}/${path}`,{method,cache:'no-store',headers:{Authorization:jwt,...(body!==undefined?{'Content-Type':'application/json'}:{})},...(body!==undefined?{body:JSON.stringify(body)}:{})});
  }
  let r=await request();
  if(r.status===401)r=await request(true);
  if(method==='GET'&&[429,500,502,503,504].includes(r.status)){
    await pause(700);r=await request();
    if(r.status===401)r=await request(true);
  }
  const d=await r.json().catch(()=>({}));
  if(!r.ok){const e=new Error(r.status>=500?'El servicio no está disponible por ahora. Intenta nuevamente.':d.mensaje||d.message||`No pudimos completar la operación (${r.status}).`);e.status=r.status;throw e;}
  return d;
}
