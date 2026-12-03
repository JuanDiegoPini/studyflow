"""Consulta autenticada de la proyeccion academica de StudyFlow."""
import json
import os
from datetime import datetime, timezone
from decimal import Decimal

try:
    from .estadisticas_eventos import actualizar, ZONA
except ImportError:
    from estadisticas_eventos import actualizar, ZONA


def serializar(valor):
    if isinstance(valor, Decimal):
        return int(valor) if valor == valor.to_integral_value() else float(valor)
    raise TypeError(type(valor).__name__)


def responder(status, datos):
    return {"statusCode": status, "headers": {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Content-Type,Authorization", "Access-Control-Allow-Methods": "GET,OPTIONS", "Cache-Control": "no-store"}, "body": json.dumps(datos, default=serializar, ensure_ascii=False)}


def consultar(event, origenes, destino, ahora=None):
    usuario = ((event.get("requestContext") or {}).get("authorizer") or {}).get("claims") or {}
    usuario = usuario.get("sub")
    if not isinstance(usuario, str) or not usuario:
        return responder(401, {"mensaje": "Inicia sesion para consultar tus estadisticas"})
    if event.get("httpMethod") != "GET":
        return responder(405, {"mensaje": "Metodo no permitido"})
    ahora = ahora or datetime.now(timezone.utc)
    try:
        item = destino.get_item(Key={"usuario_id": usuario}, ConsistentRead=True).get("Item")
        if not item or item["estadisticas"].get("fecha_corte") != ahora.astimezone(ZONA).date().isoformat():
            item = actualizar(usuario, origenes, destino, ahora)
        return responder(200, {k: item[k] for k in ("estadisticas", "logros", "actualizado_en")})
    except Exception as error:
        print(json.dumps({"accion": "error_consulta_estadisticas", "error": type(error).__name__, "codigo": getattr(error, "response", {}).get("Error", {}).get("Code")}))
        return responder(500, {"mensaje": "No pudimos consultar tus estadisticas"})


def lambda_handler(event, context):
    import boto3
    db = boto3.resource("dynamodb")
    return consultar(event, [db.Table(os.environ[k]) for k in ("TABLA_TAREAS", "TABLA_OBJETIVOS", "TABLA_SESIONES")], db.Table(os.environ["TABLA_ESTADISTICAS"]))
