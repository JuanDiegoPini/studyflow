import {CONFIG} from './config.js';
const KEY='studyflow.session.v1';
let session=null, refreshing=null, epoch=0;
try {session=JSON.parse(sessionStorage.getItem(KEY)||'null')} catch {}
function save(value){session=value;try{value?sessionStorage.setItem(KEY,JSON.stringify(value)):sessionStorage.removeItem(KEY)}catch{}}
export function current(){return session}
export function clear(){epoch++;save(null)}
async function call(action,body){
 const r=await fetch(`https://cognito-idp.${CONFIG.region}.amazonaws.com/`,{method:'POST',headers:{'Content-Type':'application/x-amz-json-1.1','X-Amz-Target':`AWSCognitoIdentityProviderService.${action}`},body:JSON.stringify(body)});
 const data=await r.json();if(!r.ok){const e=new Error(data.message||'No se pudo completar la solicitud');e.code=(data.__type||'').split('#').pop();throw e}return data;
}
export const register=(email,password)=>call('SignUp',{ClientId:CONFIG.clientId,Username:email,Password:password,UserAttributes:[{Name:'email',Value:email}]});
export const confirm=(email,code)=>call('ConfirmSignUp',{ClientId:CONFIG.clientId,Username:email,ConfirmationCode:code});
export const resend=email=>call('ResendConfirmationCode',{ClientId:CONFIG.clientId,Username:email});
export const forgot=email=>call('ForgotPassword',{ClientId:CONFIG.clientId,Username:email});
export const reset=(email,code,password)=>call('ConfirmForgotPassword',{ClientId:CONFIG.clientId,Username:email,ConfirmationCode:code,Password:password});
export async function login(email,password){const d=await call('InitiateAuth',{ClientId:CONFIG.clientId,AuthFlow:'USER_PASSWORD_AUTH',AuthParameters:{USERNAME:email,PASSWORD:password}});if(!d.AuthenticationResult)throw new Error('La cuenta requiere un paso de autenticación adicional.');epoch++;const a=d.AuthenticationResult;save({email,idToken:a.IdToken,accessToken:a.AccessToken,refreshToken:a.RefreshToken,expiresAt:Date.now()+a.ExpiresIn*1000});}
export async function token(force=false){if(!session)throw new Error('Inicia sesión para continuar.');if(!force&&session.expiresAt>Date.now()+60000)return session.idToken;if(!refreshing){const old=session,version=epoch;refreshing=(async()=>{try{const d=await call('InitiateAuth',{ClientId:CONFIG.clientId,AuthFlow:'REFRESH_TOKEN_AUTH',AuthParameters:{REFRESH_TOKEN:old.refreshToken}});const a=d.AuthenticationResult;if(version!==epoch)throw new Error('La sesión ha cambiado.');save({...old,idToken:a.IdToken,accessToken:a.AccessToken,refreshToken:a.RefreshToken||old.refreshToken,expiresAt:Date.now()+a.ExpiresIn*1000});return a.IdToken}catch(e){if(version===epoch&&['NotAuthorizedException','UserNotFoundException','InvalidParameterException'].includes(e.code))clear();throw e}finally{refreshing=null}})()}return refreshing;}
export async function logout(){const old=session;clear();if(old?.refreshToken){try{await call('RevokeToken',{ClientId:CONFIG.clientId,Token:old.refreshToken})}catch{}}}
export function friendly(e){return ({UsernameExistsException:'Este correo ya tiene una cuenta. Inicia sesión.',NotAuthorizedException:'Correo o contraseña incorrectos, o sesión vencida.',UserNotConfirmedException:'Verifica tu correo antes de iniciar sesión.',CodeMismatchException:'El código no coincide. Revisa tu correo.',ExpiredCodeException:'El código venció. Solicita uno nuevo.',InvalidPasswordException:'Usa al menos 8 caracteres, mayúscula, minúscula, número y símbolo.',LimitExceededException:'Demasiados intentos. Inténtalo más tarde.',TooManyRequestsException:'Demasiadas solicitudes. Inténtalo más tarde.',UserNotFoundException:'No encontramos la cuenta.'})[e.code]||e.message||'Ocurrió un error.'}
