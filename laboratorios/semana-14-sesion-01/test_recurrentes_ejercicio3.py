"""Pruebas del Ejercicio 3: reservas recurrentes, escritas una a la vez.

Lista de pruebas, en el orden en que se escribieron (la misma del README):

1. calendario(fecha) es el CalendarioDeCancha de esa cancha y esa fecha.
2. La misma fecha da el mismo calendario; otra fecha, otro.
3. Con 1 semana reserva solo la fecha inicial, con id "entreno-1".
4. Con 3 semanas reserva fecha, +7 y +14 dias, con ids entreno-1..3.
5. La serie cruza el fin de mes y de anio.
6. Una semana ocupada se salta ("ocupada") y las demas siguen.
7. Si pasaria el maximo de horas del dia, "limite".
8. semanas fuera de 1..12 lanza ValueError sin reservar nada.
9. Una franja invalida lanza ValueError sin reservar nada.
"""

import pytest

from recurrentes_ejercicio3 import AgendaDeCancha
from reservas import CalendarioDeCancha


def ids_del_dia(agenda, fecha):
    return [id_reserva for id_reserva, _, _ in agenda.calendario(fecha).reservas()]


def test_el_calendario_de_una_fecha_es_de_esa_cancha_y_esa_fecha():
    agenda = AgendaDeCancha("cancha-1")

    calendario = agenda.calendario("2026-12-07")

    assert isinstance(calendario, CalendarioDeCancha)
    assert calendario.cancha == "cancha-1"
    assert calendario.fecha == "2026-12-07"


def test_la_misma_fecha_da_el_mismo_calendario_y_otra_fecha_otro():
    agenda = AgendaDeCancha("cancha-1")

    assert agenda.calendario("2026-12-07") is agenda.calendario("2026-12-07")
    assert agenda.calendario("2026-12-07") is not agenda.calendario("2026-12-14")


def test_con_una_semana_reserva_solo_la_fecha_inicial():
    agenda = AgendaDeCancha("cancha-1")

    resultados = agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", 18, 20, 1)

    assert resultados == [("2026-12-07", "reservada")]
    assert ids_del_dia(agenda, "2026-12-07") == ["entreno-1"]


def test_con_tres_semanas_reserva_la_misma_franja_cada_siete_dias():
    agenda = AgendaDeCancha("cancha-1")

    resultados = agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", 18, 20, 3)

    assert resultados == [
        ("2026-12-07", "reservada"),
        ("2026-12-14", "reservada"),
        ("2026-12-21", "reservada"),
    ]
    assert ids_del_dia(agenda, "2026-12-07") == ["entreno-1"]
    assert ids_del_dia(agenda, "2026-12-14") == ["entreno-2"]
    assert ids_del_dia(agenda, "2026-12-21") == ["entreno-3"]


def test_la_serie_cruza_el_fin_de_mes_y_de_anio():
    agenda = AgendaDeCancha("cancha-1")

    resultados = agenda.reservar_cada_semana("entreno", "ana", "2026-12-28", 18, 20, 3)

    assert [fecha for fecha, _ in resultados] == ["2026-12-28", "2027-01-04", "2027-01-11"]


def test_una_semana_ocupada_se_salta_y_las_demas_siguen():
    agenda = AgendaDeCancha("cancha-1")
    agenda.calendario("2026-12-14").reservar("beto-1", "beto", 19, 21)

    resultados = agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", 18, 20, 3)

    assert resultados == [
        ("2026-12-07", "reservada"),
        ("2026-12-14", "ocupada"),
        ("2026-12-21", "reservada"),
    ]
    assert ids_del_dia(agenda, "2026-12-14") == ["beto-1"]
    assert ids_del_dia(agenda, "2026-12-21") == ["entreno-3"]


def test_repetir_la_misma_serie_da_ocupada_en_todas_las_semanas():
    agenda = AgendaDeCancha("cancha-1")
    agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", 18, 20, 2)

    resultados = agenda.reservar_cada_semana("otro", "beto", "2026-12-07", 18, 20, 2)

    assert resultados == [("2026-12-07", "ocupada"), ("2026-12-14", "ocupada")]


def test_si_pasaria_el_maximo_de_horas_del_dia_da_limite_y_las_demas_semanas_siguen():
    agenda = AgendaDeCancha("cancha-1")
    agenda.calendario("2026-12-14").reservar("previa", "ana", 8, 9)

    resultados = agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", 18, 20, 3)

    assert resultados == [
        ("2026-12-07", "reservada"),
        ("2026-12-14", "limite"),
        ("2026-12-21", "reservada"),
    ]
    assert ids_del_dia(agenda, "2026-12-14") == ["previa"]


def test_una_franja_mas_larga_que_el_maximo_da_limite_en_todas_las_semanas():
    agenda = AgendaDeCancha("cancha-1")

    resultados = agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", 8, 11, 2)

    assert resultados == [("2026-12-07", "limite"), ("2026-12-14", "limite")]


def test_si_la_franja_esta_ocupada_y_ademas_pasaria_el_limite_gana_ocupada():
    agenda = AgendaDeCancha("cancha-1")
    agenda.calendario("2026-12-14").reservar("previa", "ana", 18, 20)

    resultados = agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", 18, 20, 2)

    assert resultados == [("2026-12-07", "reservada"), ("2026-12-14", "ocupada")]


@pytest.mark.parametrize("semanas", [-1, 0, 13])
def test_semanas_fuera_de_1_a_12_lanza_y_no_reserva_nada(semanas):
    agenda = AgendaDeCancha("cancha-1")

    with pytest.raises(ValueError):
        agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", 18, 20, semanas)

    assert agenda.calendario("2026-12-07").reservas() == []


def test_con_doce_semanas_reserva_las_doce():
    agenda = AgendaDeCancha("cancha-1")

    resultados = agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", 18, 20, 12)

    assert len(resultados) == 12
    assert all(resultado == "reservada" for _, resultado in resultados)
    assert resultados[-1][1] == "reservada"
    assert ids_del_dia(agenda, resultados[-1][0]) == ["entreno-12"]


@pytest.mark.parametrize("inicio, fin", [(6, 8), (20, 22), (19, 18)])
def test_una_franja_invalida_lanza_y_no_reserva_nada(inicio, fin):
    agenda = AgendaDeCancha("cancha-1")

    with pytest.raises(ValueError):
        agenda.reservar_cada_semana("entreno", "ana", "2026-12-07", inicio, fin, 3)

    assert agenda.calendario("2026-12-07").reservas() == []