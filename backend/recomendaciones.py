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


def obtener_tablas():

    db = boto3.resource("dynamodb")

    return {
        "materias": db.Table(os.environ["TABLA_MATERIAS"]),
        "tareas": db.Table(os.environ["TABLA_TAREAS"]),
        "objetivos": db.Table(os.environ["TABLA_OBJETIVOS"]),
        "sesiones": db.Table(os.environ["TABLA_SESIONES"])
    }


def calcular_recomendaciones(
    materias, tareas, objetivos, sesiones, hoy
):

    recomendaciones = []

    for materia in materias:

        materia_id = materia["materia_id"]

        puntos_tareas = 0
        puntos_objetivos = 0
        motivos = []

        # ANALIZAR TAREAS PENDIENTES

        tareas_materia = [
            tarea for tarea in tareas
            if tarea["materia_id"] == materia_id
            and tarea["estado"] != "completada"
        ]

        for tarea in tareas_materia:

            fecha_entrega = date.fromisoformat(
                tarea["fecha_entrega"]
            )

            dias = (fecha_entrega - hoy).days

            if dias < 0:
                puntos_tareas += 50
                motivos.append(
                    f"Tarea vencida: {tarea['titulo']}"
                )

            elif dias <= 1:
                puntos_tareas += 40
                motivos.append(
                    f"Entrega proxima: {tarea['titulo']}"
                )

            elif dias <= 3:
                puntos_tareas += 30
                motivos.append(
                    f"Entrega en {dias} dias: {tarea['titulo']}"
                )

            elif dias <= 7:
                puntos_tareas += 15
                motivos.append(
                    f"Tarea de esta semana: {tarea['titulo']}"
                )

            prioridad = tarea.get("prioridad", "media")

            puntos_tareas += {
                "alta": 20,
                "media": 10,
                "baja": 5
            }.get(prioridad, 0)

        puntos_tareas = min(puntos_tareas, 80)

        # ANALIZAR OBJETIVOS

        objetivos_pendientes = [
            objetivo for objetivo in objetivos
            if objetivo["materia_id"] == materia_id
            and objetivo["estado"] != "completado"
        ]

        for objetivo in objetivos_pendientes:

            puntos_objetivos += 15

            motivos.append(
                f"Objetivo pendiente: {objetivo['titulo']}"
            )

        puntos_objetivos = min(puntos_objetivos, 30)

        # ANALIZAR SESIONES DE ESTUDIO

        fechas = [
            date.fromisoformat(sesion["fecha"])
            for sesion in sesiones
            if sesion["materia_id"] == materia_id
            and date.fromisoformat(sesion["fecha"]) <= hoy
        ]

        if fechas:

            ultima_sesion = max(fechas)

            dias_sin_estudiar = (
                hoy - ultima_sesion
            ).days

            puntos_estudio = min(
                dias_sin_estudiar * 5, 35
            )

            if dias_sin_estudiar > 0:

                motivos.append(
                    f"{dias_sin_estudiar} dias sin estudiar"
                )

        else:

            dias_sin_estudiar = None
            puntos_estudio = 25

            motivos.append(
                "Todavia no has estudiado esta materia"
            )

        # CALCULAR PUNTUACION FINAL

        puntuacion = (
            puntos_tareas
            + puntos_objetivos
            + puntos_estudio
        )

        if puntuacion >= 60:
            prioridad = "alta"

        elif puntuacion >= 30:
            prioridad = "media"

        else:
            prioridad = "baja"

        recomendaciones.append({
            "materia_id": materia_id,
            "nombre": materia["nombre"],
            "color": materia.get("color", "#2563EB"),
            "puntuacion": puntuacion,
            "prioridad": prioridad,
            "dias_sin_estudiar": dias_sin_estudiar,
            "tareas_pendientes": len(tareas_materia),
            "objetivos_pendientes": len(
                objetivos_pendientes
            ),
            "motivos": motivos or [
                "Materia al dia. Puedes realizar un repaso"
            ]
        })

    recomendaciones.sort(
        key=lambda item: (
            -item["puntuacion"],
            item["nombre"].casefold()
        )
    )

    return recomendaciones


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

        tablas = obtener_tablas()

        datos = {
            nombre: crud.consultar_registros(
                tabla, usuario_id
            )
            for nombre, tabla in tablas.items()
        }

        hoy = datetime.now(ZONA_COLOMBIA).date()

        recomendaciones = calcular_recomendaciones(
            materias=datos["materias"],
            tareas=datos["tareas"],
            objetivos=datos["objetivos"],
            sesiones=datos["sesiones"],
            hoy=hoy
        )

        return crud.responder(200, {
            "fecha": hoy.isoformat(),
            "recomendaciones": recomendaciones
        })

    except ClientError as error:

        logger.error(
            "Error DynamoDB: %s",
            error.response["Error"]["Code"]
        )

        return crud.responder(500, {
            "mensaje": "Error interno del servidor"
        })