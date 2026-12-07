"""Value objects, errores y configuración centralizada (Tarea 1)."""
import unittest
from dataclasses import FrozenInstanceError
from datetime import date, time

from dominio.comun import (NORTE, SUR, DatosInvalidos, Dinero, Franja, IdRecurso, IdReserva, IdSolicitante)
from dominio.configuracion import Configuracion

MARTES = date(2026, 12, 8)
MIERCOLES = date(2026, 12, 9)


class PruebasFranja(unittest.TestCase):
    def test_franja_invalida(self):
        for args in [(MARTES, time(18), 0), (MARTES, time(23, 30), 60), (MARTES, time(18), 30.5)]:
            with self.assertRaises(DatosInvalidos):
                Franja(*args)

    def test_franja_fin_y_solape(self):
        f = Franja(MARTES, time(18), 60)
        self.assertEqual(f.fin(), time(19))
        self.assertTrue(f.se_solapa_con(Franja(MARTES, time(18, 30), 60)))
        self.assertFalse(f.se_solapa_con(Franja(MARTES, time(19), 60)))
        self.assertFalse(f.se_solapa_con(Franja(MIERCOLES, time(18), 60)))
        with self.assertRaises(FrozenInstanceError):
            f.duracion_min = 90

    def test_franja_texto(self):
        self.assertEqual(Franja(MARTES, time(18), 60).texto(), "2026-12-08 18:00–19:00")

    def test_franja_hasta_medianoche(self):
        self.assertEqual(Franja(MARTES, time(23), 60).fin(), time(0))


class PruebasDinero(unittest.TestCase):
    def test_dinero(self):
        self.assertEqual(str(Dinero(500)), "USD 5.00")
        self.assertEqual(Dinero.desde_texto("6.00"), Dinero(600))
        for mal in [(-1,), (500, "usd"), (500, "DOLAR")]:
            with self.assertRaises(DatosInvalidos):
                Dinero(*mal)
        with self.assertRaises(DatosInvalidos):
            Dinero(100).restar(Dinero(200))

    def test_sumar_y_restar(self):
        self.assertEqual(Dinero(500).sumar(Dinero(250)), Dinero(750))
        self.assertEqual(Dinero(500).restar(Dinero(500)), Dinero(0))
        with self.assertRaises(DatosInvalidos):
            Dinero(500).sumar(Dinero(1, "EUR"))


class PruebasIds(unittest.TestCase):
    def test_ids(self):
        self.assertEqual(str(IdReserva("R-0001")), "R-0001")
        self.assertEqual(IdRecurso("sala-201"), IdRecurso("sala-201"))
        for clase in (IdRecurso, IdReserva, IdSolicitante):
            with self.assertRaises(DatosInvalidos):
                clase("")


class PruebasConfiguracion(unittest.TestCase):
    def test_bloques_y_horarios(self):
        c = Configuracion()
        self.assertTrue(c.bloques_sala.permite(Franja(MARTES, time(18, 30), 90)))
        self.assertFalse(c.bloques_sala.permite(Franja(MARTES, time(18, 15), 60)))
        self.assertFalse(c.bloques_sala.permite(Franja(MARTES, time(18), 45)))
        self.assertTrue(c.bloques_horas.permite(Franja(MARTES, time(18), 60)))
        self.assertFalse(c.bloques_horas.permite(Franja(MARTES, time(18, 30), 60)))
        self.assertFalse(c.horario_de(NORTE).contiene(Franja(MARTES, time(22), 60)))
        self.assertTrue(c.horario_de(SUR).contiene(Franja(MARTES, time(22), 60)))

    def test_configuracion_singleton(self):
        self.assertIs(Configuracion(), Configuracion())
        self.assertEqual(Configuracion().monto_garantia, Dinero(500))
        self.assertEqual(Configuracion().limite_diario, 2)


if __name__ == "__main__":
    unittest.main()
