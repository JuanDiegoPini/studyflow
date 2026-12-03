"""Proyeccion de estadisticas a partir de eventos SQS de StudyFlow."""
import json
import os
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

ZONA = timezone(timedelta(hours=-5))
TABLAS = {"studyflow-tareas", "studyflow-objetivos", "studyflow-sesiones"}
LOGROS = {
    "primera_sesion": "Primera sesion de estudio",
    "cinco_horas": "Cinco horas de estudio",
    "tres_tareas": "Tres tareas completadas",
    "primer_objetivo": "Primer objetivo completado",
    "racha_tres": "Tres dias consecutivos de estudio",
}


def consultar(tabla, usuario):
    parametros = {"KeyConditionExpression": Key("usuario_id").eq(usuario), "ConsistentRead": True}
    registros = []
    while True:
        pagina = tabla.query(**parametros)
        registros.extend(pagina.get("Items", []))
        if not pagina.get("LastEvaluatedKey"):
            return registros
        parametros["ExclusiveStartKey"] = pagina["LastEvaluatedKey"]


def calcular(tareas, objetivos, sesiones, hoy):
    por_materia = defaultdict(lambda: {"minutos": 0, "sesiones": 0, "tareas": 0, "tareas_completadas": 0, "objetivos": 0, "objetivos_completados": 0})
    por_dia = defaultdict(int)
    for s in sesiones:
        minutos = int(s["duracion_minutos"])
        materia = por_materia[s["materia_id"]]
        materia["minutos"] += minutos
        materia["sesiones"] += 1
        por_dia[date.fromisoformat(s["fecha"])] += minutos
    for t in tareas:
        materia = por_materia[t["materia_id"]]
        materia["tareas"] += 1
        materia["tareas_completadas"] += int(t.get("estado") == "completada")
    for o in objetivos:
        materia = por_materia[o["materia_id"]]
        materia["objetivos"] += 1
        materia["objetivos_completados"] += int(o.get("estado") == "completado")
    completadas = sum(t.get("estado") == "completada" for t in tareas)
    alcanzados = sum(o.get("estado") == "completado" for o in objetivos)
    mejor = racha = 0
    anterior = None
    for dia in sorted(d for d, m in por_dia.items() if m > 0):
        racha = racha + 1 if anterior and dia == anterior + timedelta(days=1) else 1
        mejor = max(mejor, racha)
        anterior = dia
    semana = [{"fecha": (hoy - timedelta(days=i)).isoformat(), "minutos": por_dia[hoy - timedelta(days=i)]} for i in range(6, -1, -1)]
    minutos = sum(por_dia.values())
    metricas = {
        "fecha_corte": hoy.isoformat(), "minutos_totales": minutos,
        "total_sesiones": len(sesiones), "total_tareas": len(tareas),
        "tareas_completadas": completadas, "tareas_pendientes": len(tareas) - completadas,
        "porcentaje_tareas": round(100 * completadas / len(tareas)) if tareas else 0,
        "total_objetivos": len(objetivos), "objetivos_completados": alcanzados,
        "porcentaje_objetivos": round(100 * alcanzados / len(objetivos)) if objetivos else 0,
        "mejor_racha": mejor, "ultimos_7_dias": semana,
        "por_materia": [{"materia_id": k, **v} for k, v in sorted(por_materia.items())],
    }
    condiciones = [bool(sesiones), minutos >= 300, completadas >= 3, alcanzados >= 1, mejor >= 3]
    return metricas, [codigo for codigo, activo in zip(LOGROS, condiciones) if activo]


def actualizar(usuario, origenes, destino, ahora):
    # Control optimista por usuario: nunca sobrescribir una proyeccion concurrente
    # sin volver a leer las tablas. Recalcular evita sumar un evento duplicado.
    for _ in range(5):
        anterior = destino.get_item(Key={"usuario_id": usuario}, ConsistentRead=True).get("Item")
        metricas, ganados = calcular(*(consultar(t, usuario) for t in origenes), ahora.astimezone(ZONA).date())
        logros = dict((anterior or {}).get("logros", {}))
        for codigo in ganados:
            logros.setdefault(codigo, ahora.isoformat())
        item = {"usuario_id": usuario, "revision": uuid4().hex, "actualizado_en": ahora.isoformat(), "estadisticas": metricas, "logros": logros}
        params = {"Item": item}
        if anterior:
            params.update(ConditionExpression="#r = :r", ExpressionAttributeNames={"#r": "revision"}, ExpressionAttributeValues={":r": anterior["revision"]})
        else:
            params.update(ConditionExpression="attribute_not_exists(usuario_id)")
        try:
            destino.put_item(**params)
            return item
        except ClientError as error:
            if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
    raise RuntimeError("Conflicto de actualizacion; reintentar evento")


def procesar(event, origenes, destino, ahora=None):
    ahora = ahora or datetime.now(timezone.utc)
    fallos = []
    for registro in event["Records"]:
        try:
            mensaje = json.loads(registro["body"])
            if (mensaje["version"] != 1 or mensaje["tabla"] not in TABLAS or
                    not isinstance(mensaje["usuario_id"], str) or not mensaje["usuario_id"] or
                    not isinstance(mensaje["evento_id"], str) or not mensaje["evento_id"]):
                raise ValueError("Evento invalido")
            actualizar(mensaje["usuario_id"], origenes, destino, ahora)
            print(json.dumps({"accion": "estadisticas_actualizadas", "evento_id": mensaje["evento_id"], "tipo": mensaje["tipo"]}))
        except Exception as error:
            print(json.dumps({"accion": "error_estadisticas", "error": type(error).__name__, "message_id": registro["messageId"]}))
            fallos.append({"itemIdentifier": registro["messageId"]})
    return {"batchItemFailures": fallos}


def lambda_handler(event, context):
    import boto3
    db = boto3.resource("dynamodb")
    origenes = [db.Table(os.environ[k]) for k in ("TABLA_TAREAS", "TABLA_OBJETIVOS", "TABLA_SESIONES")]
    return procesar(event, origenes, db.Table(os.environ["TABLA_ESTADISTICAS"]))
