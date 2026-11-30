"""Ejercicio 3: las pruebas de cancelar. Sin pruebas de partida: las
escribes tu, decidiendo de que tipo es cada una.

    pytest test_cancelar_ejercicio3.py --durations=0
"""

import pytest

from repositorio import RepositorioEnMemoria, RepositorioSQLite
from servicio import ServicioDeReservas


@pytest.fixture
def servicio():
    """Para las unitarias: el servicio sobre el doble en memoria."""
    return ServicioDeReservas(RepositorioEnMemoria())


@pytest.fixture
def servicio_sqlite():
    """Para las de integracion: el servicio sobre SQLite de verdad (base en memoria)."""
    repositorio = RepositorioSQLite(":memory:")
    yield ServicioDeReservas(repositorio)
    repositorio.cerrar()


def reservar_tres(servicio, estudiante):
    """El cupo completo de la semana del 23 al 29 de noviembre."""
    servicio.reservar("r1", estudiante, "2026-11-26")
    servicio.reservar("r2", estudiante, "2026-11-27")
    servicio.reservar("r3", estudiante, "2026-11-28")



def test_cancelar_borra_la_reserva(servicio):
    servicio.reservar("r1", "Pedro", "2026-11-26")

    servicio.cancelar("r1", 3000)

    assert servicio.repositorio.buscar("r1") is None


@pytest.mark.parametrize("minutos, puntos", [(30, 2), (600, 1), (3000, 0)])
def test_cancelar_suma_los_puntos_segun_la_anticipacion(servicio, minutos, puntos):
    servicio.reservar("r1", "Pedro", "2026-11-26")

    servicio.cancelar("r1", minutos)

    assert servicio.repositorio.puntos_de("Pedro") == puntos


def test_cancelar_acumula_los_puntos_de_varias_cancelaciones(servicio):
    servicio.reservar("r1", "Pedro", "2026-11-26")
    servicio.reservar("r2", "Pedro", "2026-11-27")

    servicio.cancelar("r1", 30)    
    servicio.cancelar("r2", 600)   

    assert servicio.repositorio.puntos_de("Pedro") == 3


def test_cancelar_una_reserva_desconocida_lanza_error_y_no_suma_puntos(servicio):
    servicio.reservar("r1", "Pedro", "2026-11-26")

    with pytest.raises(ValueError, match="reserva desconocida"):
        servicio.cancelar("no-existe", 30)

    assert servicio.repositorio.puntos_de("Pedro") == 0
    assert servicio.repositorio.buscar("r1") is not None


def test_cancelar_dos_veces_la_misma_reserva_no_suma_puntos_otra_vez(servicio):
    servicio.reservar("r1", "Pedro", "2026-11-26")
    servicio.cancelar("r1", 30)

    with pytest.raises(ValueError, match="reserva desconocida"):
        servicio.cancelar("r1", 30)

    assert servicio.repositorio.puntos_de("Pedro") == 2


def test_cancelar_solo_borra_la_reserva_indicada(servicio):
    reservar_tres(servicio, "Pedro")

    servicio.cancelar("r2", 3000)

    assert servicio.repositorio.buscar("r1") == ("Pedro", "2026-11-26")
    assert servicio.repositorio.buscar("r2") is None
    assert servicio.repositorio.buscar("r3") == ("Pedro", "2026-11-28")



def test_sqlite_cancelar_borra_la_reserva_y_suma_los_puntos(servicio_sqlite):
    servicio_sqlite.reservar("r1", "Pedro", "2026-11-26")

    servicio_sqlite.cancelar("r1", 30)

    assert servicio_sqlite.repositorio.buscar("r1") is None
    assert servicio_sqlite.repositorio.puntos_de("Pedro") == 2


def test_sqlite_cancelar_solo_borra_la_reserva_indicada(servicio_sqlite):
    reservar_tres(servicio_sqlite, "Pedro")

    servicio_sqlite.cancelar("r2", 3000)

    assert servicio_sqlite.repositorio.buscar("r1") == ("Pedro", "2026-11-26")
    assert servicio_sqlite.repositorio.buscar("r2") is None
    assert servicio_sqlite.repositorio.buscar("r3") == ("Pedro", "2026-11-28")


def test_sqlite_cancelar_una_reserva_libera_un_solo_cupo(servicio_sqlite):
    reservar_tres(servicio_sqlite, "Pedro")

    servicio_sqlite.cancelar("r3", 3000)

    servicio_sqlite.reservar("r4", "Pedro", "2026-11-29")      
    with pytest.raises(ValueError, match="cupo semanal agotado"):
        servicio_sqlite.reservar("r5", "Pedro", "2026-11-29")   

