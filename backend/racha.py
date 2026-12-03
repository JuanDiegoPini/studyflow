import os
import logging

from datetime import date, datetime, timezone, timedelta

import boto3
from botocore.exceptions import ClientError

if __package__:
    from . import crud as crud
else:
    import crud as crud


logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

ZONA_COLOMBIA = timezone(timedelta(hours=-5))


def obtener_tabla():

    db = boto3.resource("dynamodb")

    return db.Table(os.environ["TABLA_SESIONES"])


def calcular_racha(sesiones, hoy):

    sesiones_validas = [
        sesion for sesion in sesiones
        if date.fromisoformat(sesion["fecha"]) <= hoy
    ]

    fechas = {
        date.fromisoformat(sesion["fecha"])
        for sesion in sesiones_validas
    }

    # CALCULAR RACHA ACTUAL

    racha_actual = 0

    fecha_actual = hoy

    if hoy not in fechas:
        fecha_actual = hoy - timedelta(days=1)

    while fecha_actual in fechas:

        racha_actual += 1

        fecha_actual -= timedelta(days=1)

    # CALCULAR MEJOR RACHA HISTORICA

    mejor_racha = 0
    consecutivos = 0
    fecha_anterior = None

    for fecha in sorted(fechas):

        if (
            fecha_anterior is not None
            and fecha == fecha_anterior + timedelta(days=1)
        ):

            consecutivos += 1

        else:

            consecutivos = 1

        mejor_racha = max(
            mejor_racha, consecutivos
        )

        fecha_anterior = fecha

    # CALCULAR TIEMPO TOTAL

    minutos_totales = sum(
        int(sesion["duracion_minutos"])
        for sesion in sesiones_validas
    )

    # CONSTRUIR HISTORIAL DE LOS ULTIMOS 7 DIAS

    historial = []

    for dias in range(6, -1, -1):

        fecha = hoy - timedelta(days=dias)

        historial.append({
            "fecha": fecha.isoformat(),
            "estudiado": fecha in fechas
        })

    return {
        "racha_actual": racha_actual,
        "mejor_racha": mejor_racha,
        "dias_estudiados": len(fechas),
        "total_sesiones": len(sesiones_validas),
        "minutos_totales": minutos_totales,
        "horas_totales": round(
            minutos_totales / 60, 2
        ),
        "estudio_hoy": hoy in fechas,
        "ultima_sesion": (
            max(fechas).isoformat()
            if fechas else None
        ),
        "historial": historial
    }


def lambda_handler(event, context):

    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("claims", {})
    )

    usuario_id = claims.get("sub")

    if not usuario_id:

        return crud.responder(401, {
            "mensaje": "Usuario no autenticado"
        })

    if event.get("httpMethod") != "GET":

        return crud.responder(405, {
            "mensaje": "Operacion no permitida"
        })

    try:

        tabla = obtener_tabla()

        sesiones = crud.consultar_registros(
            tabla, usuario_id
        )

        hoy = datetime.now(ZONA_COLOMBIA).date()

        resultado = calcular_racha(
            sesiones, hoy
        )

        return crud.responder(200, resultado)

    except ClientError as error:

        logger.error(
            "Error DynamoDB: %s",
            error.response["Error"]["Code"]
        )

        return crud.responder(500, {
            "mensaje": "Error interno del servidor"
        })