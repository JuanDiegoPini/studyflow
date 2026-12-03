import pytest

from datetime import date

from backend import recomendaciones, racha


HOY = date(2026, 11, 25)


def materia(identificador, nombre):

    return {
        "materia_id": identificador,
        "nombre": nombre
    }


def sesion(fecha, minutos=60, materia_id="m1"):

    return {
        "materia_id": materia_id,
        "fecha": fecha,
        "duracion_minutos": minutos
    }


def tarea(
    fecha,
    estado="pendiente",
    prioridad="alta",
    materia_id="m1"
):

    return {
        "materia_id": materia_id,
        "titulo": "Parcial",
        "fecha_entrega": fecha,
        "estado": estado,
        "prioridad": prioridad
    }


# PRUEBAS DE RECOMENDACIONES

def test_priorizar_tarea_urgente():

    resultado = recomendaciones.calcular_recomendaciones(
        materias=[
            materia("m1", "Matematicas"),
            materia("m2", "Ingles")
        ],
        tareas=[
            tarea("2026-11-26")
        ],
        objetivos=[],
        sesiones=[],
        hoy=HOY
    )

    assert resultado[0]["materia_id"] == "m1"
    assert resultado[0]["puntuacion"] == 85
    assert resultado[0]["prioridad"] == "alta"


def test_ignorar_tareas_completadas():

    resultado = recomendaciones.calcular_recomendaciones(
        materias=[materia("m1", "Matematicas")],
        tareas=[
            tarea(
                "2026-11-26",
                estado="completada"
            )
        ],
        objetivos=[],
        sesiones=[],
        hoy=HOY
    )

    assert resultado[0]["tareas_pendientes"] == 0
    assert resultado[0]["puntuacion"] == 25


def test_materia_nunca_estudiada():

    resultado = recomendaciones.calcular_recomendaciones(
        materias=[materia("m1", "Ingles")],
        tareas=[],
        objetivos=[],
        sesiones=[],
        hoy=HOY
    )

    assert resultado[0]["puntuacion"] == 25
    assert resultado[0]["dias_sin_estudiar"] is None


def test_objetivo_pendiente():

    resultado = recomendaciones.calcular_recomendaciones(
        materias=[materia("m1", "Ingles")],
        tareas=[],
        objetivos=[{
            "materia_id": "m1",
            "titulo": "Estudiar 10 horas",
            "estado": "pendiente"
        }],
        sesiones=[],
        hoy=HOY
    )

    assert resultado[0]["puntuacion"] == 40
    assert resultado[0]["objetivos_pendientes"] == 1


def test_limite_puntuacion():

    resultado = recomendaciones.calcular_recomendaciones(
        materias=[materia("m1", "Matematicas")],
        tareas=[
            tarea("2026-11-20")
            for _ in range(10)
        ],
        objetivos=[],
        sesiones=[
            sesion("2026-11-01")
        ],
        hoy=HOY
    )

    assert resultado[0]["puntuacion"] == 115


# PRUEBAS DE RACHA

def test_racha_consecutiva():

    resultado = racha.calcular_racha([
        sesion("2026-11-23"),
        sesion("2026-11-24"),
        sesion("2026-11-25")
    ], HOY)

    assert resultado["racha_actual"] == 3
    assert resultado["mejor_racha"] == 3
    assert resultado["estudio_hoy"] is True


def test_conservar_racha_hasta_fin_del_dia():

    resultado = racha.calcular_racha([
        sesion("2026-11-23"),
        sesion("2026-11-24")
    ], HOY)

    assert resultado["racha_actual"] == 2
    assert resultado["estudio_hoy"] is False


def test_racha_perdida():

    resultado = racha.calcular_racha([
        sesion("2026-11-20"),
        sesion("2026-11-21"),
        sesion("2026-11-22")
    ], HOY)

    assert resultado["racha_actual"] == 0
    assert resultado["mejor_racha"] == 3


def test_sesiones_mismo_dia():

    resultado = racha.calcular_racha([
        sesion("2026-11-25", 30),
        sesion("2026-11-25", 60)
    ], HOY)

    assert resultado["racha_actual"] == 1
    assert resultado["dias_estudiados"] == 1
    assert resultado["total_sesiones"] == 2
    assert resultado["minutos_totales"] == 90
    assert resultado["horas_totales"] == 1.5


def test_sin_sesiones():

    resultado = racha.calcular_racha([], HOY)

    assert resultado["racha_actual"] == 0
    assert resultado["mejor_racha"] == 0
    assert resultado["minutos_totales"] == 0
    assert resultado["ultima_sesion"] is None


# PRUEBAS DE SEGURIDAD

@pytest.mark.parametrize(
    "modulo",
    [recomendaciones, racha]
)
def test_usuario_no_autenticado(modulo):

    resultado = modulo.lambda_handler({}, None)

    assert resultado["statusCode"] == 401