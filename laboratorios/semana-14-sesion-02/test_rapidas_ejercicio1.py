"""Ejercicio 1: la misma cobertura, en la base de la piramide. Empieza
vacio: se escribe en vivo.

Por cada prueba de punta a punta de test_suite_heredada.py que se pueda
bajar de nivel, una prueba unitaria del servicio (con RepositorioEnMemoria)
o una de integracion (con RepositorioSQLite o con la API), y una sola
prueba de punta a punta que recorra el camino completo.

    pytest test_rapidas_ejercicio1.py --durations=0
"""

import pytest
from repositorio import RepositorioEnMemoria, RepositorioSQLite
from servicio import ServicioDeReservas
from api import ApiDeReservas
from entorno_e2e import NavegadorSimulado
from dominio import puntos_por_cancelar, semana_de


@pytest.fixture
def servicio():
    return ServicioDeReservas(repositorio=RepositorioEnMemoria())


@pytest.fixture
def api():
    repositorio = RepositorioSQLite(":memory:")
    yield ApiDeReservas(ServicioDeReservas(repositorio))
    repositorio.cerrar()


def llenar_el_cupo_de_la_semana(servicio, estudiante):
    """Tres reservas en la semana del 23 al 29 de noviembre: el cupo completo."""
    servicio.reservar("r1", estudiante, "2026-11-26")
    servicio.reservar("r2", estudiante, "2026-11-27")
    servicio.reservar("r3", estudiante, "2026-11-28")


def reservar_por_api(api, id_reserva, estudiante, fecha):
    return api.manejar({"metodo": "POST", "ruta": "/reservas",
                        "cuerpo": {"id": id_reserva, "estudiante": estudiante, "fecha": fecha}})



def test_la_cuarta_reserva_de_la_semana_se_rechaza(servicio):
    llenar_el_cupo_de_la_semana(servicio, "Pedro")

    assert servicio.motivo_de_rechazo("Pedro", "2026-11-29") == "cupo semanal agotado"
    with pytest.raises(ValueError, match="cupo semanal agotado"):
        servicio.reservar("r4", "Pedro", "2026-11-29")


def test_otra_semana_tiene_cupo_nuevo(servicio):
    llenar_el_cupo_de_la_semana(servicio, "Pedro")

    assert servicio.motivo_de_rechazo("Pedro", "2026-11-30") is None


def test_el_cupo_es_de_cada_estudiante(servicio):
    llenar_el_cupo_de_la_semana(servicio, "Pedro")

    assert servicio.motivo_de_rechazo("Ana", "2026-11-28") is None


def test_cancelar_tarde_suma_puntos(servicio):
    servicio.reservar("r1", "Pedro", "2026-11-26")

    servicio.cancelar("r1", 30)

    assert servicio.repositorio.puntos_de("Pedro") == 2


def test_cancelar_con_tiempo_no_suma_puntos(servicio):
    servicio.reservar("r1", "Pedro", "2026-11-26")

    servicio.cancelar("r1", 3000)

    assert servicio.repositorio.puntos_de("Pedro") == 0


def test_tres_puntos_bloquean_al_estudiante(servicio):
    servicio.reservar("r1", "Pedro", "2026-11-26")
    servicio.cancelar("r1", 30)    # 2 puntos
    servicio.reservar("r2", "Pedro", "2026-11-27")
    servicio.cancelar("r2", 600)   # 1 punto

    assert servicio.motivo_de_rechazo("Pedro", "2026-11-28") == "estudiante bloqueado"
    with pytest.raises(ValueError, match="estudiante bloqueado"):
        servicio.reservar("r3", "Pedro", "2026-11-28")


def test_cancelar_libera_el_cupo(servicio):
    llenar_el_cupo_de_la_semana(servicio, "Pedro")

    servicio.cancelar("r3", 3000)

    servicio.reservar("r4", "Pedro", "2026-11-29")
    assert servicio.repositorio.buscar("r4") == ("Pedro", "2026-11-29")


def test_la_semana_va_de_lunes_a_domingo():
    assert semana_de("2026-11-16") == semana_de("2026-11-22")
    assert semana_de("2026-11-22") != semana_de("2026-11-23")


def test_los_tramos_de_puntos():
    assert puntos_por_cancelar(1440) == 0
    assert puntos_por_cancelar(120) == 1
    assert puntos_por_cancelar(119) == 2



def test_api_reservar_responde_201_y_guarda_la_reserva(api):
    respuesta = reservar_por_api(api, "r1", "Pedro", "2026-11-26")

    assert respuesta["estado"] == 201
    assert api.servicio.repositorio.buscar("r1") == ("Pedro", "2026-11-26")


def test_api_la_cuarta_reserva_responde_409_con_el_motivo(api):
    reservar_por_api(api, "r1", "Pedro", "2026-11-26")
    reservar_por_api(api, "r2", "Pedro", "2026-11-27")
    reservar_por_api(api, "r3", "Pedro", "2026-11-28")

    respuesta = reservar_por_api(api, "r4", "Pedro", "2026-11-29")

    assert respuesta["estado"] == 409
    assert respuesta["cuerpo"]["error"] == "cupo semanal agotado"


def test_api_cancelar_tarde_responde_200_y_suma_puntos(api):
    reservar_por_api(api, "r1", "Pedro", "2026-11-26")

    respuesta = api.manejar({"metodo": "DELETE", "ruta": "/reservas/r1",
                             "cuerpo": {"minutos_de_anticipacion": 30}})
    puntos = api.manejar({"metodo": "GET", "ruta": "/estudiantes/Pedro/puntos"})

    assert respuesta["estado"] == 200
    assert puntos["cuerpo"]["puntos"] == 2


def test_api_cancelar_una_reserva_desconocida_responde_404(api):
    respuesta = api.manejar({"metodo": "DELETE", "ruta": "/reservas/reserva-inexistente",
                             "cuerpo": {"minutos_de_anticipacion": 90}})

    assert respuesta["estado"] == 404
    assert respuesta["cuerpo"]["error"] == "reserva desconocida"


def test_reservar_cancelar_ver_puntos():
    navegador = NavegadorSimulado()

    navegador.iniciar_sesion("Pedro")

    assert navegador.reservar("r1", "2026-11-26")["estado"] == 201
    assert navegador.cancelar("r1", 30)["estado"] == 200
    assert navegador.ver_puntos() == 2