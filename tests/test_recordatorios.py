import json
from datetime import datetime, date, timezone
from unittest.mock import MagicMock
import pytest
from botocore.exceptions import ClientError
from backend.recordatorios import (reconciliar, enviar, instante, procesar, plantilla, clave_envio)

AHORA = datetime(2026, 11, 25, 9, tzinfo=timezone.utc)
EV = {'version':1,'tabla':'studyflow-tareas','usuario_id':'u','entidad_id':'t'}
ENTREGA = {'usuario_id':'u','tarea_id':'t','fecha_entrega':'2026-11-28'}
TAREA = {'titulo':'<Trabajo>','fecha_entrega':'2026-11-28','estado':'pendiente','materia_id':'m','prioridad':'alta'}
CFG = {'GRUPO':'g','ENVIO_ARN':'lambda','SCHEDULER_ROLE_ARN':'role','DLQ_ARN':'dlq','POOL':'pool','REMITENTE':'sender@example.com'}

def error(c):
    return ClientError({'Error':{'Code':c}},'test')

def gestor(item=TAREA):
    t,e,s = MagicMock(),MagicMock(),MagicMock()
    t.get_item.return_value = {'Item':item} if item else {}
    e.get_item.return_value = {}
    s.get_schedule.side_effect = error('ResourceNotFoundException')
    return t,e,s

def envio(item=TAREA):
    t,m,e,c,s = [MagicMock() for _ in range(5)]
    t.get_item.return_value = {'Item':item} if item else {}
    m.get_item.return_value = {'Item':{'nombre':'Cloud'}}
    c.admin_get_user.return_value = {'Enabled':True,'UserAttributes':[{'Name':'sub','Value':'u'},{'Name':'email','Value':'student@example.com'},{'Name':'email_verified','Value':'true'}]}
    s.send_email.return_value = {'MessageId':'mid'}
    return t,m,e,c,s

ENVIO_HORA = datetime(2026,11,27,13,tzinfo=timezone.utc)

def test_hora_colombia():
    assert instante(date(2026,11,28),AHORA).isoformat() == '2026-11-27T13:00:00+00:00'

def test_recordatorio_inmediato():
    assert instante(date(2026,11,25),AHORA).isoformat() == '2026-11-25T09:02:00+00:00'

def test_crear_programacion():
    t,e,s = gestor()
    reconciliar(EV,t,e,s,CFG,AHORA)
    a=s.create_schedule.call_args.kwargs
    assert a['ScheduleExpression']=='at(2026-11-27T13:00:00)' and a['ActionAfterCompletion']=='DELETE'
    assert json.loads(a['Target']['Input']) == ENTREGA

def test_reprogramar_fecha():
    t,e,s = gestor()
    s.get_schedule.side_effect=None
    s.get_schedule.return_value={'State':'ENABLED','Target':{'Input':json.dumps({**ENTREGA,'fecha_entrega':'2026-11-29'})}}
    reconciliar(EV,t,e,s,CFG,AHORA)
    s.update_schedule.assert_called_once()

def test_evento_duplicado_no_reprograma():
    t,e,s = gestor()
    s.get_schedule.side_effect=None
    s.get_schedule.return_value={'State':'ENABLED','Target':{'Input':json.dumps(ENTREGA)}}
    reconciliar(EV,t,e,s,CFG,AHORA)
    s.update_schedule.assert_not_called();s.create_schedule.assert_not_called()

@pytest.mark.parametrize('item',[None,{**TAREA,'estado':'completada'}])
def test_cancelar(item):
    t,e,s = gestor(item)
    s.get_schedule.side_effect=None
    s.get_schedule.return_value={'Target':{'Input':json.dumps(ENTREGA)}}
    reconciliar(EV,t,e,s,CFG,AHORA)
    s.delete_schedule.assert_called_once()

def test_ignorar_sesiones():
    t,e,s=gestor()
    reconciliar({**EV,'tabla':'studyflow-sesiones'},t,e,s,CFG,AHORA)
    t.get_item.assert_not_called()

def test_reintento_parcial():
    t,e,s=gestor(); s.get_schedule.side_effect=error('AccessDeniedException')
    result=procesar({'Records':[{'messageId':'1','body':json.dumps(EV)}]},t,e,s,CFG)
    assert result=={'batchItemFailures':[{'itemIdentifier':'1'}]}

def test_envio_real_con_correo_cognito():
    t,m,e,c,s=envio()
    enviar(ENTREGA,t,m,e,c,s,CFG,ENVIO_HORA)
    assert s.send_email.call_args.kwargs['Destination']=={'ToAddresses':['student@example.com']}
    assert '&lt;Trabajo&gt;' in s.send_email.call_args.kwargs['Content']['Simple']['Body']['Html']['Data']
    assert e.put_item.call_args.kwargs['Item']['id']==clave_envio('u','t','2026-11-28')
    e.update_item.assert_called_once()

@pytest.mark.parametrize('item',[None,{**TAREA,'estado':'completada'},{**TAREA,'fecha_entrega':'2026-11-29'}])
def test_no_enviar_tarea_obsoleta(item):
    t,m,e,c,s=envio(item)
    enviar(ENTREGA,t,m,e,c,s,CFG,ENVIO_HORA)
    s.send_email.assert_not_called();e.put_item.assert_not_called()

def test_no_enviar_antes_de_hora():
    t,m,e,c,s=envio()
    enviar(ENTREGA,t,m,e,c,s,CFG,AHORA)
    s.send_email.assert_not_called()

def test_no_enviar_a_sub_distinto():
    t,m,e,c,s=envio()
    c.admin_get_user.return_value={'Enabled':True,'UserAttributes':[{'Name':'sub','Value':'otro'},{'Name':'email_verified','Value':'true'},{'Name':'email','Value':'otro@example.com'}]}
    enviar(ENTREGA,t,m,e,c,s,CFG,ENVIO_HORA)
    s.send_email.assert_not_called()

def test_no_duplicar_envio():
    t,m,e,c,s=envio();e.put_item.side_effect=error('ConditionalCheckFailedException');e.get_item.return_value={'Item':{'estado':'ENVIADO'}}
    enviar(ENTREGA,t,m,e,c,s,CFG,ENVIO_HORA)
    s.send_email.assert_not_called()

def test_reintento_rechazo_explicito():
    t,m,e,c,s=envio();s.send_email.side_effect=error('TooManyRequestsException')
    with pytest.raises(RuntimeError): enviar(ENTREGA,t,m,e,c,s,CFG,ENVIO_HORA)
    e.delete_item.assert_called_once()

def test_fallo_incierto_no_reenviar():
    t,m,e,c,s=envio();s.send_email.side_effect=TimeoutError()
    with pytest.raises(RuntimeError): enviar(ENTREGA,t,m,e,c,s,CFG,ENVIO_HORA)
    e.delete_item.assert_not_called()
    e.put_item.side_effect=error('ConditionalCheckFailedException');e.get_item.return_value={'Item':{'estado':'EN_PROCESO'}}
    with pytest.raises(RuntimeError): enviar(ENTREGA,t,m,e,c,s,CFG,ENVIO_HORA)
    assert s.send_email.call_count==1
