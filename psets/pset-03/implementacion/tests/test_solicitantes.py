"""Solicitante con No-Show y suspensión, y Builder de la reserva recurrente (Tarea 4)."""
import json
import unittest
from datetime import date, datetime, time, timedelta

from dominio.comun import DatosInvalidos, Franja, IdRecurso, IdSolicitante
from dominio.recurrente import ReservaRecurrente, ReservaRecurrenteBuilder
from dominio.reservas import CreadorReservaEquipoOficial, CreadorReservaRegular
from dominio.solicitantes import Capitan, Estudiante, Solicitante

ANA_ID = IdSolicitante("E-ANA")
CANCHA = IdRecurso("cancha-2")
MARTES = date(2026, 12, 8)


class PruebasSolicitante(unittest.TestCase):
    def test_tercer_no_show_suspende_siete_dias(self):
        s = Estudiante(ANA_ID, "Ana")
        self.assertFalse(s.registrar_no_show(datetime(2026, 12, 1, 10)))
        self.assertFalse(s.registrar_no_show(datetime(2026, 12, 3, 10)))
        self.assertTrue(s.registrar_no_show(datetime(2026, 12, 7, 10)))
        self.assertTrue(s.esta_suspendido(datetime(2026, 12, 14, 9)))
        self.assertFalse(s.esta_suspendido(datetime(2026, 12, 14, 10, 1)))
        self.assertEqual(s.no_shows_del_mes(datetime(2026, 12, 20)), 3)

    def test_conteo_reinicia_cada_mes(self):
        s = Estudiante(ANA_ID, "Ana")
        s.registrar_no_show(datetime(2026, 11, 20, 10))
        s.registrar_no_show(datetime(2026, 11, 28, 10))
        self.assertFalse(s.registrar_no_show(datetime(2026, 12, 2, 10)))
        self.assertFalse(s.esta_suspendido(datetime(2026, 12, 2, 11)))
        self.assertEqual(s.no_shows_del_mes(datetime(2026, 12, 2)), 1)

    def test_prioridad_y_creador(self):
        c = Capitan(IdSolicitante("C-LUIS"), "Luis")
        self.assertTrue(c.tiene_prioridad(datetime(2026, 12, 8, 17)))
        self.assertFalse(c.tiene_prioridad(datetime(2026, 12, 8, 18)))
        self.assertIsInstance(c.creador_de_reservas(), CreadorReservaEquipoOficial)
        self.assertTrue(c.puede_reservar_recurrente())
        e = Estudiante(ANA_ID, "Ana")
        self.assertIsInstance(e.creador_de_reservas(), CreadorReservaRegular)
        self.assertTrue(e.creador_de_reservas().requiere_garantia)
        self.assertFalse(e.tiene_prioridad(datetime(2026, 12, 8, 7)))
        self.assertFalse(e.puede_reservar_recurrente())

    def test_capitan_hereda_del_estudiante(self):  # como en el modelo de dominio (PDF 2)
        self.assertTrue(issubclass(Capitan, Estudiante))
        self.assertNotIsInstance(Estudiante(ANA_ID, "Ana"), Capitan)

    def test_instantanea_conserva_el_rol(self):
        c = Capitan(IdSolicitante("C-LUIS"), "Luis")
        c.registrar_no_show(datetime(2026, 12, 1, 10))
        datos = c.instantanea()
        json.dumps(datos)
        copia = Solicitante.restaurar(datos)
        self.assertIsInstance(copia, Capitan)
        self.assertEqual(copia.instantanea(), datos)
        s = Estudiante(ANA_ID, "Ana")
        for d in (1, 2, 3):
            s.registrar_no_show(datetime(2026, 12, d, 10))
        copia = Solicitante.restaurar(s.instantanea())
        self.assertIsInstance(copia, Estudiante)
        self.assertTrue(copia.esta_suspendido(datetime(2026, 12, 5)))


class PruebasRecurrente(unittest.TestCase):
    def test_builder_valida_semanas(self):
        for n in (1, 9):
            with self.assertRaises(DatosInvalidos):
                ReservaRecurrenteBuilder(CANCHA, MARTES, time(16), 60).semanas(n).build()
        with self.assertRaises(DatosInvalidos):
            ReservaRecurrenteBuilder(CANCHA, MARTES, time(16), 60).build()
        r = ReservaRecurrenteBuilder(CANCHA, MARTES, time(16), 60).semanas(3).build()
        self.assertEqual([f.fecha for f in r.franjas()], [MARTES, MARTES + timedelta(7), MARTES + timedelta(14)])
        self.assertEqual(r.franjas()[0], Franja(MARTES, time(16), 60))

    def test_datos_opcionales(self):
        r = (ReservaRecurrenteBuilder(CANCHA, MARTES, time(16), 60).semanas(2)
             .equipo(IdRecurso("balon-1")).notas("dejar redes armadas").build())
        self.assertIsInstance(r, ReservaRecurrente)
        self.assertEqual((r.equipo, r.notas), (IdRecurso("balon-1"), "dejar redes armadas"))
        sin = ReservaRecurrenteBuilder(CANCHA, MARTES, time(16), 60).semanas(2).build()
        self.assertEqual((sin.equipo, sin.notas), (None, ""))


if __name__ == "__main__":
    unittest.main()
