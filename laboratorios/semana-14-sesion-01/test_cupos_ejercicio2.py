"""Pruebas del Ejercicio 2. La primera ya esta escrita. Escribe las demas
una a la vez, en este orden, y antes de cada una haz pasar la anterior:

1. Un estudiante sin reservas puede reservar.
2. Con 2 reservas en la semana, todavia puede.
3. Con 3 reservas en la semana, ya no puede.
4. Las reservas de otra semana no cuentan (2026-11-16 y 2026-11-23 son
   lunes de semanas distintas; 2026-11-22 es el domingo de la semana del 16).
5. Cancelar una reserva libera su lugar.
6. Un equipo oficial puede tener 6 reservas en la semana, pero no 7.
7. Registrar la cuarta reserva lanza ValueError (usa pytest.raises), y
   despues de intentarlo el estudiante sigue con 3.

Anota en la bitacora del README, por cada prueba: con que mensaje fallo,
que cambiaste para que pase, y que refactorizaste.
"""

import pytest

from cupos_ejercicio2 import CupoSemanal


def test_sin_reservas_puede_reservar():
   cupo = CupoSemanal()
   assert cupo.puede_reservar("ana", "2026-11-16")


def test_con_dos_reservas_en_la_semana_puede_reservar():
   cupo = CupoSemanal()
   cupo.registrar("23145", "Ana", "2026-12-05")
   cupo.registrar("23143", "Ana", "2026-12-05")
   assert cupo.puede_reservar("Ana", "2026-12-05")

def test_con_tres_reservas_en_la_semana_no_se_reserva():
   cupo = CupoSemanal()
   cupo.registrar("23145", "Ana", "2026-12-05")
   cupo.registrar("23143", "Ana", "2026-12-05")
   cupo.registrar("23144", "Ana", "2026-12-05")
   assert cupo.puede_reservar("Ana", "2026-12-05") == False

def test_reservas_de_otra_semana_son_diferentes():
   cupo = CupoSemanal()
   cupo.registrar("23145", "Ana", "2026-11-16")
   cupo.registrar("23143", "Ana", "2026-11-23")
   cupo.registrar("23144", "Ana", "2026-11-22")
   assert cupo.puede_reservar("Ana", "2026-11-22")

def test_cancelar_una_reserva_libera_el_lugar():
   cupo = CupoSemanal()
   cupo.registrar("23145", "Ana", "2026-12-05")
   cupo.registrar("23143", "Ana", "2026-12-05")
   cupo.registrar("23144", "Ana", "2026-12-05")
   assert cupo.puede_reservar("Ana", "2026-12-05") == False
   cupo.cancelar("23145")
   assert cupo.puede_reservar("Ana", "2026-12-05")
   cupo.registrar("23145", "Jose", "2026-12-05")
   assert cupo.puede_reservar("Jose", "2026-12-05")

def test_equipo_oficial_puede_tener_seis_reservas_en_la_semana_pero_no_siete():
   cupo = CupoSemanal()
   cupo.registrar_equipo_oficial("Futbol")
   for i in range(6):
      assert cupo.puede_reservar("Futbol", "2026-12-05")
      cupo.registrar("f" + str(i), "Futbol", "2026-12-05")
   assert cupo.puede_reservar("Futbol", "2026-12-05") == False

def test_registrar_la_cuarta_reserva_lanza_y_el_estudiante_sigue_con_tres():
   cupo = CupoSemanal()
   cupo.registrar("23145", "Ana", "2026-12-05")
   cupo.registrar("23143", "Ana", "2026-12-05")
   cupo.registrar("23144", "Ana", "2026-12-05")
   with pytest.raises(ValueError, match="cupo semanal agotado"):
      cupo.registrar("23146", "Ana", "2026-12-05")
   # si la cuarta se hubiera registrado, despues de cancelar una seguiria sin cupo
   cupo.cancelar("23145")
   assert cupo.puede_reservar("Ana", "2026-12-05")

# Pruebas 8 y 9: casos que mi lista no tenia (el 8 lo mostro test_aceptacion_cupos.py)
def test_cancelar_una_reserva_desconocida_lanza():
   cupo = CupoSemanal()
   with pytest.raises(ValueError, match="reserva desconocida"):
      cupo.cancelar("no-existe")

def test_registrar_un_id_repetido_lanza_y_no_gasta_cupo():
   cupo = CupoSemanal()
   cupo.registrar("23145", "Ana", "2026-12-05")
   with pytest.raises(ValueError, match="id repetido"):
      cupo.registrar("23145", "Beto", "2026-12-05")
   assert cupo.puede_reservar("Beto", "2026-12-05")
   cupo.cancelar("23145")
   assert cupo.puede_reservar("Ana", "2026-12-05")

# Prueba 10: otro caso que mi lista no tenia
def test_un_equipo_registrado_como_oficial_despues_de_reservar_tiene_cupo_de_seis():
   cupo = CupoSemanal()
   for i in range(3):
      cupo.registrar("f" + str(i), "Futbol", "2026-12-05")
   assert cupo.puede_reservar("Futbol", "2026-12-05") == False
   cupo.registrar_equipo_oficial("Futbol")
   assert cupo.puede_reservar("Futbol", "2026-12-05")


