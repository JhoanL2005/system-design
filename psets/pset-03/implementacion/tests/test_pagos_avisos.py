"""Garantía (contexto Pagos) y aviso (contexto Notificaciones) (Tarea 6)."""
import json
import unittest
from dataclasses import FrozenInstanceError

from dominio.comun import DatosInvalidos, Dinero, IdGarantia, IdReserva, IdSolicitante, IdTitular, NORTE, SUR
from dominio.notificaciones import Aviso, Canal, Destinatario, EstadoAviso
from dominio.pagos import (EstadoGarantia, Garantia, Movimiento, TarjetaRegistrada, TipoMovimiento, Titular)
from dominio.reservas import Desenlace, DesenlaceDeReserva

R1 = IdReserva("R-0001")


def garantia():
    return Garantia.cobrada(IdGarantia("G-R-0001"), R1, IdTitular("E-ANA"), Dinero(500), "ch_1")


class PruebasGarantia(unittest.TestCase):
    def test_garantia_un_cargo_y_una_resolucion(self):
        g = garantia()
        self.assertEqual(g.estado, EstadoGarantia.COBRADA)
        self.assertEqual([(m.tipo, m.monto) for m in g.movimientos], [(TipoMovimiento.CARGO, Dinero(500))])
        d = DesenlaceDeReserva(R1, Desenlace.CANCELACION_A_TIEMPO)
        self.assertEqual(g.resolver(d, "re_1"), Dinero(500))
        self.assertEqual(g.estado, EstadoGarantia.REEMBOLSADA)
        self.assertEqual(g.movimientos[-1], Movimiento(TipoMovimiento.REEMBOLSO, Dinero(500), "re_1"))
        self.assertEqual(g.resolver(d, "re_2"), Dinero(0))
        self.assertEqual(len(g.movimientos), 2)

    def test_no_show_retiene(self):
        g = garantia()
        self.assertEqual(g.resolver(DesenlaceDeReserva(R1, Desenlace.NO_SHOW)), Dinero(0))
        self.assertEqual(g.estado, EstadoGarantia.RETENIDA)
        self.assertEqual([m.tipo for m in g.movimientos], [TipoMovimiento.CARGO])
        self.assertEqual(g.resolver(DesenlaceDeReserva(R1, Desenlace.ANULACION), "re_9"), Dinero(0))
        self.assertEqual(g.estado, EstadoGarantia.RETENIDA)

    def test_debe_reembolsar_por_desenlace(self):
        g = garantia()
        esperado = {Desenlace.CANCELACION_A_TIEMPO: True, Desenlace.ANULACION: True, Desenlace.COMPLETADA: True,
                    Desenlace.NO_SHOW: False}
        self.assertEqual({d: g.debe_reembolsar(DesenlaceDeReserva(R1, d)) for d in Desenlace}, esperado)

    def test_desenlace_de_otra_reserva(self):
        with self.assertRaises(DatosInvalidos):
            garantia().resolver(DesenlaceDeReserva(IdReserva("R-0002"), Desenlace.COMPLETADA), "re_1")

    def test_instantanea_y_movimientos_inmutables(self):
        g = garantia()
        g.resolver(DesenlaceDeReserva(R1, Desenlace.COMPLETADA), "re_1")
        datos = g.instantanea()
        json.dumps(datos)
        copia = Garantia.restaurar(datos)
        self.assertEqual(copia.instantanea(), datos)
        self.assertEqual((copia.id, copia.reserva, copia.titular, copia.monto),
                         (IdGarantia("G-R-0001"), R1, IdTitular("E-ANA"), Dinero(500)))
        self.assertIsInstance(g.movimientos, tuple)
        with self.assertRaises(FrozenInstanceError):
            g.movimientos[0].monto = Dinero(1)

    def test_titular(self):
        self.assertTrue(Titular(IdTitular("E-ANA"), TarjetaRegistrada("tok-E-ANA", "4242")).puede_pagar())
        self.assertFalse(Titular(IdTitular("E-EMA"), None).puede_pagar())


class PruebasAviso(unittest.TestCase):
    def test_aviso_tercer_fallo(self):
        a = Aviso("1", Destinatario.para(IdSolicitante("E-DANI"), SUR), "hola")
        self.assertEqual(a.destinatario, Destinatario("E-DANI", Canal.SMS, "+593-E-DANI"))
        self.assertEqual(a.estado, EstadoAviso.EN_COLA)
        self.assertEqual([a.registrar_fallo() for _ in range(3)], [False, False, True])
        a.mover_a_cola_muerta()
        self.assertEqual(a.estado, EstadoAviso.EN_COLA_MUERTA)

    def test_aviso_con_intentos_previos_y_entrega(self):
        a = Aviso("2", Destinatario.para(IdSolicitante("E-ANA"), NORTE), "hola", intentos=2)
        self.assertEqual(a.destinatario, Destinatario("E-ANA", Canal.CORREO, "e-ana@estud.usfq.edu.ec"))
        a.marcar_entregado()
        self.assertEqual(a.estado, EstadoAviso.ENTREGADO)
        b = Aviso("3", a.destinatario, "hola", intentos=2)
        self.assertTrue(b.registrar_fallo())


if __name__ == "__main__":
    unittest.main()
