"""Reconciliación de recordatorios y envío seguro de correo StudyFlow."""
import hashlib
import html
import json
import os
from datetime import date, datetime, time, timedelta, timezone
from botocore.exceptions import ClientError

BOGOTA = timezone(timedelta(hours=-5))

def codigo(error):
    return error.response['Error']['Code']

def log(accion, **campos):
    print(json.dumps({'accion': accion, **campos}))

def nombre(usuario, tarea):
    return 'sf-' + hashlib.sha256(f'{usuario}|{tarea}'.encode()).hexdigest()[:48]

def clave_envio(usuario, tarea, fecha):
    return f'{nombre(usuario, tarea)}#{fecha}'

def tarea_actual(tabla, usuario, tarea):
    return tabla.get_item(Key={'usuario_id': usuario, 'tarea_id': tarea}, ConsistentRead=True).get('Item')

def elegible(tarea, ahora):
    if not tarea or tarea.get('estado') == 'completada':
        return None
    fecha = date.fromisoformat(tarea['fecha_entrega'])
    return fecha if fecha >= ahora.astimezone(BOGOTA).date() else None

def instante(fecha, ahora):
    objetivo = datetime.combine(fecha - timedelta(days=1), time(8), BOGOTA)
    # Entregas próximas cuyo aviso normal ya pasó: primera oportunidad futura.
    minimo = ahora + timedelta(minutes=2)
    return max(objetivo, minimo).astimezone(timezone.utc).replace(microsecond=0)

def obtener_schedule(scheduler, grupo, n):
    try:
        return scheduler.get_schedule(GroupName=grupo, Name=n)
    except ClientError as e:
        if codigo(e) != 'ResourceNotFoundException':
            raise
        return None

def cancelar(scheduler, grupo, n):
    try:
        scheduler.delete_schedule(GroupName=grupo, Name=n)
    except ClientError as e:
        if codigo(e) != 'ResourceNotFoundException':
            raise

def reconciliar(evento, tareas, envios, scheduler, cfg, ahora=None):
    if evento.get('tabla') != 'studyflow-tareas':
        return
    if evento.get('version') != 1:
        raise ValueError('Version de evento no soportada')
    usuario, tarea = evento['usuario_id'], evento['entidad_id']
    n = nombre(usuario, tarea)
    grupo = cfg['GRUPO']
    ahora = ahora or datetime.now(timezone.utc)
    for _ in range(4):
        item = tarea_actual(tareas, usuario, tarea)
        fecha = elegible(item, ahora)
        actual = obtener_schedule(scheduler, grupo, n)
        envio = envios.get_item(Key={'id': clave_envio(usuario, tarea, fecha.isoformat())}, ConsistentRead=True).get('Item') if fecha else None
        if not fecha or envio:
            if actual:
                cancelar(scheduler, grupo, n)
                log('recordatorio_cancelado', recordatorio=n)
        else:
            payload = {'usuario_id': usuario, 'tarea_id': tarea, 'fecha_entrega': fecha.isoformat()}
            anterior = json.loads(actual['Target']['Input']) if actual else None
            if anterior != payload or (actual and actual.get('State') != 'ENABLED'):
                hora = instante(fecha, ahora)
                args = dict(Name=n, GroupName=grupo, ScheduleExpression=f'at({hora:%Y-%m-%dT%H:%M:%S})',
                    ScheduleExpressionTimezone='UTC', FlexibleTimeWindow={'Mode':'OFF'}, State='ENABLED',
                    ActionAfterCompletion='DELETE', Target={'Arn':cfg['ENVIO_ARN'], 'RoleArn':cfg['SCHEDULER_ROLE_ARN'],
                    'Input':json.dumps(payload), 'DeadLetterConfig':{'Arn':cfg['DLQ_ARN']},
                    'RetryPolicy':{'MaximumEventAgeInSeconds':3600,'MaximumRetryAttempts':3}})
                if actual:
                    scheduler.update_schedule(**args)
                else:
                    scheduler.create_schedule(**args)
                log('recordatorio_programado', recordatorio=n, fecha_utc=hora.isoformat())
        # Si otro evento cambió la tarea mientras se programaba, reconciliar otra vez.
        if elegible(tarea_actual(tareas, usuario, tarea), ahora) == fecha:
            return
    raise RuntimeError('Cambios concurrentes en tarea; reintentar')

def procesar(event, tareas, envios, scheduler, cfg):
    fallos = []
    for registro in event['Records']:
        try:
            reconciliar(json.loads(registro['body']), tareas, envios, scheduler, cfg)
        except Exception as e:
            log('error_recordatorio', error=codigo(e) if isinstance(e, ClientError) else type(e).__name__)
            fallos.append({'itemIdentifier': registro['messageId']})
    return {'batchItemFailures': fallos}

def correo(usuario, cognito, pool):
    try:
        cuenta = cognito.admin_get_user(UserPoolId=pool, Username=usuario)
    except ClientError as e:
        if codigo(e) == 'UserNotFoundException':
            return None
        raise
    atributos = {a['Name']:a['Value'] for a in cuenta.get('UserAttributes', [])}
    if cuenta.get('Enabled') and atributos.get('sub') == usuario and atributos.get('email_verified') == 'true':
        return atributos.get('email')
    return None

def plantilla(tarea, materia, fecha, hoy, url=''):
    titulo = str(tarea.get('titulo', 'Actividad pendiente'))
    prioridad = str(tarea.get('prioridad', 'media'))
    fecha_texto = fecha.strftime('%d/%m/%Y')
    cuando = 'hoy' if fecha == hoy else 'mañana' if fecha == hoy + timedelta(days=1) else f'el {fecha_texto}'
    texto = f'StudyFlow\nTienes una entrega {cuando}: {titulo}\nMateria: {materia}\nFecha: {fecha_texto}\nPrioridad: {prioridad}\nOrganiza tu tiempo y sigue avanzando.'
    enlace = ''
    if url.startswith('https://'):
        enlace = f'<p><a href="{html.escape(url, quote=True)}" style="display:inline-block;background:#195d4c;color:white;padding:13px 20px;border-radius:8px;text-decoration:none">Abrir StudyFlow</a></p>'
        texto += '\n' + url
    cuerpo = f'''<html lang="es"><body style="margin:0;background:#f6f7f3;font-family:Arial,sans-serif;color:#1b2b27"><div style="max-width:580px;margin:24px auto;background:white;padding:24px;border-radius:16px"><div style="background:#195d4c;color:white;padding:24px;border-radius:12px"><h1 style="margin:0">StudyFlow</h1><p style="color:#d9f4ac;margin-bottom:0">Menos estrés. Más progreso.</p></div><h2>¡Tienes una entrega {html.escape(cuando)}!</h2><p>Organiza tu tiempo y completa tu actividad con tranquilidad.</p><div style="background:#eef4e9;padding:20px;border-radius:12px"><small>PRÓXIMA ENTREGA</small><h3>{html.escape(titulo)}</h3><p>Materia: {html.escape(str(materia))}</p><p>Fecha: {fecha_texto}</p><p>Prioridad: {html.escape(prioridad)}</p></div>{enlace}<p style="color:#52645b;font-size:13px">Recordatorio automático de tus tareas pendientes en StudyFlow.</p></div></body></html>'''
    return {'Simple':{'Subject':{'Data':f'StudyFlow · Entrega {cuando}', 'Charset':'UTF-8'},'Body':{'Text':{'Data':texto,'Charset':'UTF-8'},'Html':{'Data':cuerpo,'Charset':'UTF-8'}}}}

def enviar(evento, tareas, materias, envios, cognito, ses, cfg, ahora=None):
    ahora = ahora or datetime.now(timezone.utc)
    usuario, tarea = evento['usuario_id'], evento['tarea_id']
    fecha = date.fromisoformat(evento['fecha_entrega'])
    item = tarea_actual(tareas, usuario, tarea)
    if elegible(item, ahora) != fecha or ahora.astimezone(BOGOTA) < datetime.combine(fecha-timedelta(days=1),time(8),BOGOTA):
        log('envio_omitido_tarea_no_vigente'); return
    destino = correo(usuario, cognito, cfg['POOL'])
    if not destino:
        log('envio_omitido_cuenta_no_verificada'); return
    materia = materias.get_item(Key={'usuario_id':usuario,'materia_id':item['materia_id']}, ConsistentRead=True).get('Item', {})
    contenido = plantilla(item, materia.get('nombre','Materia'), fecha, ahora.astimezone(BOGOTA).date(), cfg.get('APP_URL',''))
    k = clave_envio(usuario,tarea,fecha.isoformat())
    try:
        envios.put_item(Item={'id':k,'estado':'EN_PROCESO','creado_en':ahora.isoformat()},ConditionExpression='attribute_not_exists(id)')
    except ClientError as e:
        if codigo(e) != 'ConditionalCheckFailedException': raise
        anterior = envios.get_item(Key={'id':k},ConsistentRead=True).get('Item',{})
        if anterior.get('estado') == 'ENVIADO':
            log('envio_duplicado_omitido'); return
        # Resultado anterior incierto: no reenviar automáticamente.
        raise RuntimeError('Envio anterior en proceso o incierto; revisar DLQ')
    # Última comprobación antes de enviar; no elimina la pequeña carrera con SES.
    if elegible(tarea_actual(tareas,usuario,tarea),ahora) != fecha:
        envios.delete_item(Key={'id':k}); log('envio_cancelado'); return
    try:
        respuesta = ses.send_email(FromEmailAddress=cfg['REMITENTE'], Destination={'ToAddresses':[destino]},Content=contenido)
    except ClientError as e:
        # Rechazos explícitos: SES no aceptó el mensaje. Permitir reintento.
        if codigo(e) in {'TooManyRequestsException','LimitExceededException','MessageRejected','MailFromDomainNotVerifiedException','SendingPausedException','AccountSuspendedException','BadRequestException','NotFoundException','AccessDeniedException'}:
            envios.delete_item(Key={'id':k})
        log('error_ses',error=codigo(e)); raise RuntimeError('SES no confirmó envío') from None
    except Exception:
        log('envio_incierto'); raise RuntimeError('Resultado SES incierto') from None
    envios.update_item(Key={'id':k},UpdateExpression='SET estado = :e, mensaje_id = :m, enviado_en = :f',ExpressionAttributeValues={':e':'ENVIADO',':m':respuesta['MessageId'],':f':ahora.isoformat()})
    log('correo_aceptado_ses', mensaje_id=respuesta['MessageId'])

def lambda_gestor(event, context):
    import boto3
    db = boto3.resource('dynamodb')
    return procesar(event,db.Table(os.environ['TABLA_TAREAS']),db.Table(os.environ['TABLA_ENVIOS']),boto3.client('scheduler'),os.environ)

def lambda_envio(event, context):
    import boto3
    from botocore.config import Config
    db = boto3.resource('dynamodb')
    return enviar(event,db.Table(os.environ['TABLA_TAREAS']),db.Table(os.environ['TABLA_MATERIAS']),db.Table(os.environ['TABLA_ENVIOS']),boto3.client('cognito-idp'),boto3.client('sesv2',config=Config(retries={'total_max_attempts':1})),os.environ)
