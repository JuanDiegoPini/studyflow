from datetime import date, datetime, timezone, timedelta

if __package__:
    from . import crud as crud
else:
    import crud as crud


def validar_sesion(datos):

    permitidos = {
        "materia_id",
        "fecha",
        "duracion_minutos",
        "descripcion"
    }

    if not isinstance(datos, dict):
        raise ValueError("Formato invalido")

    if set(datos) - permitidos:
        raise ValueError("Existen campos no permitidos")

    materia_id = crud.validar_texto(
        datos.get("materia_id", ""),
        "Materia",
        100
    )

    descripcion = crud.validar_texto(
        datos.get("descripcion", ""),
        "Descripcion",
        1000,
        obligatorio=False
    )

    fecha = crud.validar_fecha(
        datos.get("fecha", "")
    )

    zona_colombia = timezone(timedelta(hours=-5))

    hoy = datetime.now(zona_colombia).date()

    if date.fromisoformat(fecha) > hoy:
        raise ValueError(
            "No se pueden registrar sesiones futuras"
        )

    duracion = crud.validar_entero(
        datos.get("duracion_minutos"),
        "Duracion",
        1,
        1440
    )

    return {
        "materia_id": materia_id,
        "fecha": fecha,
        "duracion_minutos": duracion,
        "descripcion": descripcion
    }


def lambda_handler(event, context):

    return crud.procesar_crud(
        event=event,
        variable_tabla="TABLA_SESIONES",
        campo_id="sesion_id",
        nombre_coleccion="sesiones",
        validar=validar_sesion
    )