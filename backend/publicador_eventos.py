"""Publica cambios confirmados de DynamoDB como eventos de StudyFlow."""
import hashlib
import json
import os
from datetime import datetime, timezone

TABLAS = {
    "studyflow-tareas": ("TAREA", "tarea_id"),
    "studyflow-objetivos": ("OBJETIVO", "objetivo_id"),
    "studyflow-sesiones": ("SESION", "sesion_id"),
}
ACCIONES = {"INSERT": "CREADA", "MODIFY": "ACTUALIZADA", "REMOVE": "ELIMINADA"}


def construir_evento(registro):
    arn = registro["eventSourceARN"]
    tabla = arn.split(":table/", 1)[1].split("/", 1)[0]
    entidad, campo_id = TABLAS[tabla]
    datos = registro["dynamodb"]
    claves = datos["Keys"]
    operacion = registro["eventName"]
    accion = ACCIONES[operacion]
    if entidad == "OBJETIVO":
        accion = {"INSERT": "CREADO", "MODIFY": "ACTUALIZADO", "REMOVE": "ELIMINADO"}[operacion]
    anterior = datos.get("OldImage", {}).get("estado", {}).get("S")
    nuevo = datos.get("NewImage", {}).get("estado", {}).get("S")
    if operacion == "MODIFY" and anterior != nuevo:
        if entidad == "TAREA" and nuevo == "completada":
            accion = "COMPLETADA"
        elif entidad == "OBJETIVO" and nuevo == "completado":
            accion = "COMPLETADO"
    evento = {
        "version": 1,
        "evento_id": hashlib.sha256(f"{arn}|{registro['eventID']}".encode()).hexdigest(),
        "tipo": f"{entidad}_{accion}",
        "operacion": operacion,
        "usuario_id": claves["usuario_id"]["S"],
        "entidad_id": claves[campo_id]["S"],
        "tabla": tabla,
        "fecha": datetime.fromtimestamp(datos["ApproximateCreationDateTime"], tz=timezone.utc).isoformat(),
    }
    return evento


def procesar(event, sns, topic_arn):
    for registro in event["Records"]:
        try:
            mensaje = construir_evento(registro)
            sns.publish(TopicArn=topic_arn, Message=json.dumps(mensaje, ensure_ascii=True))
            print(json.dumps({"accion": "publicado", "evento_id": mensaje["evento_id"], "tipo": mensaje["tipo"]}))
        except Exception as error:
            # No registrar contenido de tablas, correos ni credenciales.
            secuencia = registro["dynamodb"]["SequenceNumber"]
            print(json.dumps({"accion": "error_publicacion", "error": type(error).__name__, "secuencia": secuencia}))
            # Detenerse en el primer fallo para conservar el orden del shard.
            return {"batchItemFailures": [{"itemIdentifier": secuencia}]}
    return {"batchItemFailures": []}


def lambda_handler(event, context):
    import boto3
    return procesar(event, boto3.client("sns"), os.environ["EVENTOS_TOPIC_ARN"])
