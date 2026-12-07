"""Casos de uso de Pagos (CU-17, CU-18, CU-19), Notificaciones (CU-21) e idempotencia (Tarea 9)."""
import unittest

from adaptadores.almacen import AlmacenCompartido
from adaptadores.bitacora import BitacoraEnMemoria
from adaptadores.cola import ColaEnMemoria
from adaptadores.notificadores import NotificadorPorCorreo, NotificadorPorSMS, ProveedorSimulado
from adaptadores.pasarela import PasarelaSimulada
from adaptadores.repositorio_memoria import GarantiasEnMemoria, TitularesEnMemoria
from casos_de_uso.idempotencia import ProcesadorIdempotente
from casos_de_uso.notificaciones import EntregarAviso
from casos_de_uso.pagos import CobrarGarantia, ConsultarGarantia, ReembolsarORetenerGarantia
from casos_de_uso.puertos import RespuestaPerdida
from dominio.comun import (Dinero, IdGarantia, IdReserva, IdSolicitante, IdTitular, NoEncontrado, NORTE,
                           PagoRechazado, SUR)
from dominio.notificaciones import Canal, EstadoAviso
from dominio.pagos import EstadoGarantia, TarjetaRegistrada, TipoMovimiento, Titular
from dominio.reservas import AvisoSolicitado, Desenlace, DesenlaceDeReserva

R1 = IdReserva("R-0001")
ANA, EMA = IdTitular("E-ANA"), IdTitular("E-EMA")


class Base(unittest.TestCase):
    def setUp(self):
        self.bit = BitacoraEnMemoria()
        self.gar = GarantiasEnMemoria()
        self.tit = TitularesEnMemoria([Titular(ANA, TarjetaRegistrada("tok-E-ANA", "4242")), Titular(EMA, None)])
        self.pas = PasarelaSimulada()
        self.cola = ColaEnMemoria(self.bit)
        self.cobrar = CobrarGarantia(self.gar, self.tit, self.pas, self.bit)
        self.proc = ReembolsarORetenerGarantia(self.gar, self.tit, self.pas, self.cola, self.bit)

    def procesar_desenlaces(self):
        while (m := self.cola.recibir("desenlaces")) is not None:
            self.proc.ejecutar(m)


class PruebasCobro(Base):
    def test_cobro_con_respuestas_perdidas_un_solo_cargo(self):
        self.pas.perder_respuestas(2)
        g = self.cobrar.ejecutar(R1, ANA, Dinero(500))
        self.assertEqual((g.id, g.estado), (IdGarantia("G-R-0001"), EstadoGarantia.COBRADA))
        self.assertEqual(len(self.pas.cargos_de("tok-E-ANA")), 1)
        self.assertIs(self.cobrar.ejecutar(R1, ANA, Dinero(500)).estado, EstadoGarantia.COBRADA)
        self.assertEqual(len(self.pas.cargos_de("tok-E-ANA")), 1)
        self.assertEqual(self.gar.por_reserva(R1).movimientos[0].referencia_pasarela, self.pas.cargos_de("tok-E-ANA")[0][0])

    def test_respuestas_perdidas_siempre(self):
        self.pas.perder_respuestas(3)
        with self.assertRaises(RespuestaPerdida):
            self.cobrar.ejecutar(R1, ANA, Dinero(500))
        self.assertIsNone(self.gar.por_reserva(R1))
        g = self.cobrar.ejecutar(R1, ANA, Dinero(500))                   # reintento posterior: mismo cargo
        self.assertEqual(len(self.pas.cargos_de("tok-E-ANA")), 1)
        self.assertIs(g.estado, EstadoGarantia.COBRADA)

    def test_sin_tarjeta(self):
        for titular in (EMA, IdTitular("E-NADIE")):
            with self.assertRaisesRegex(PagoRechazado, "sin medio de pago"):
                self.cobrar.ejecutar(R1, titular, Dinero(500))
        self.assertIsNone(self.gar.por_reserva(R1))

    def test_cobro_rechazado(self):
        self.pas.rechazar_token("tok-E-ANA")
        with self.assertRaisesRegex(PagoRechazado, "cobro rechazado"):
            self.cobrar.ejecutar(R1, ANA, Dinero(500))
        self.assertIsNone(self.gar.por_reserva(R1))

    def test_consultar(self):
        consultar = ConsultarGarantia(self.gar)
        with self.assertRaises(NoEncontrado):
            consultar.de_reserva(R1)
        self.cobrar.ejecutar(R1, ANA, Dinero(500))
        self.assertEqual(consultar.de_reserva(R1).id, IdGarantia("G-R-0001"))
        self.assertEqual(consultar.cargos_de(ANA), [(R1, Dinero(500))])
        self.assertEqual(consultar.cargos_de(EMA), [])


class PruebasResolucion(Base):
    def test_reembolso_una_vez(self):  # RNF-13
        self.cobrar.ejecutar(R1, ANA, Dinero(500))
        for _ in range(2):
            self.cola.publicar("desenlaces", DesenlaceDeReserva(R1, Desenlace.CANCELACION_A_TIEMPO).a_mensaje())
        self.procesar_desenlaces()
        g = self.gar.por_reserva(R1)
        self.assertEqual(sum(1 for mv in g.movimientos if mv.tipo is TipoMovimiento.REEMBOLSO), 1)
        self.assertIs(g.estado, EstadoGarantia.REEMBOLSADA)
        self.assertEqual(len(self.pas.reembolsos_de("tok-E-ANA")), 1)
        self.assertEqual(self.cola.pendientes("desenlaces"), 0)

    def test_no_show_retiene(self):
        self.cobrar.ejecutar(R1, ANA, Dinero(500))
        self.cola.publicar("desenlaces", DesenlaceDeReserva(R1, Desenlace.NO_SHOW).a_mensaje())
        self.cola.publicar("desenlaces", DesenlaceDeReserva(R1, Desenlace.COMPLETADA).a_mensaje())
        self.procesar_desenlaces()
        self.assertIs(self.gar.por_reserva(R1).estado, EstadoGarantia.RETENIDA)
        self.assertEqual(self.pas.reembolsos_de("tok-E-ANA"), [])

    def test_sin_garantia_confirma(self):
        self.cola.publicar("desenlaces", DesenlaceDeReserva(R1, Desenlace.COMPLETADA).a_mensaje())
        self.procesar_desenlaces()
        self.assertEqual(self.cola.pendientes("desenlaces"), 0)

    def test_reembolso_con_respuesta_perdida_se_reintenta(self):
        self.cobrar.ejecutar(R1, ANA, Dinero(500))
        self.cola.publicar("desenlaces", DesenlaceDeReserva(R1, Desenlace.ANULACION).a_mensaje())
        self.pas.perder_respuestas(1)
        m = self.cola.recibir("desenlaces")
        self.proc.ejecutar(m)
        self.assertIs(self.gar.por_reserva(R1).estado, EstadoGarantia.COBRADA)
        self.assertEqual(self.cola.pendientes("desenlaces"), 1)
        self.procesar_desenlaces()
        self.assertIs(self.gar.por_reserva(R1).estado, EstadoGarantia.REEMBOLSADA)
        self.assertEqual(len(self.pas.reembolsos_de("tok-E-ANA")), 1)


class PruebasAvisos(unittest.TestCase):
    def setUp(self):
        self.bit = BitacoraEnMemoria()
        self.cola = ColaEnMemoria(self.bit)
        self.norte, self.sur = ProveedorSimulado("correo"), ProveedorSimulado("sms")
        self.entregar = EntregarAviso(self.cola, {Canal.CORREO: NotificadorPorCorreo(self.norte),
                                                  Canal.SMS: NotificadorPorSMS(self.sur)}, self.bit)

    def test_aviso_norte_por_correo(self):
        self.cola.publicar("avisos", AvisoSolicitado(IdSolicitante("E-ANA"), NORTE, "hola").a_mensaje())
        self.assertIs(self.entregar.ejecutar(self.cola.recibir("avisos")), EstadoAviso.ENTREGADO)
        self.assertEqual([(d.canal, m) for d, m in self.norte.entregados], [(Canal.CORREO, "hola")])
        self.assertEqual(self.cola.pendientes("avisos"), 0)
        self.assertIn("E-ANA", self.bit.lineas[self.bit.indice("hola")])

    def test_aviso_sur_caido_y_cola_muerta(self):
        self.sur.caer()
        self.cola.publicar("avisos", AvisoSolicitado(IdSolicitante("E-DANI"), SUR, "hola").a_mensaje())
        estados = [self.entregar.ejecutar(self.cola.recibir("avisos")) for _ in range(3)]
        self.assertEqual(estados, [EstadoAviso.EN_COLA, EstadoAviso.EN_COLA, EstadoAviso.EN_COLA_MUERTA])
        self.assertIsNone(self.cola.recibir("avisos"))
        muertos = self.cola.muertos("avisos")
        self.assertEqual([m.cuerpo["mensaje"] for m in muertos], ["hola"])
        self.assertEqual(self.sur.entregados, [])

    def test_proveedor_vuelve_antes_del_tercer_intento(self):
        self.sur.caer()
        self.cola.publicar("avisos", AvisoSolicitado(IdSolicitante("E-DANI"), SUR, "hola").a_mensaje())
        for _ in range(2):
            self.entregar.ejecutar(self.cola.recibir("avisos"))
        self.sur.levantar()
        self.assertIs(self.entregar.ejecutar(self.cola.recibir("avisos")), EstadoAviso.ENTREGADO)
        self.assertEqual(self.cola.muertos("avisos"), [])


class PruebasIdempotencia(unittest.TestCase):
    def test_idempotencia(self):
        p = ProcesadorIdempotente(AlmacenCompartido(), BitacoraEnMemoria())
        llamadas = []

        def op():
            llamadas.append(1)
            return 201, {"ok": 1}

        self.assertEqual(p.ejecutar("POST /v2/pagos", "k1", {"a": 1}, op), (201, {"ok": 1}))
        self.assertEqual(p.ejecutar("POST /v2/pagos", "k1", {"a": 1}, op), (201, {"ok": 1}))
        self.assertEqual(len(llamadas), 1)
        self.assertEqual(p.ejecutar("POST /v2/pagos", "k1", {"a": 2}, op),
                         (422, {"error": "Idempotency-Key reutilizada con otro cuerpo"}))
        self.assertEqual(p.ejecutar("POST /v2/reservas", "k1", {"a": 2}, op)[0], 201)  # Foco de revisión 5
        self.assertEqual(len(llamadas), 2)

    def test_orden_de_claves_no_importa_y_no_guarda_5xx(self):
        almacen = AlmacenCompartido()
        p = ProcesadorIdempotente(almacen, BitacoraEnMemoria())
        self.assertEqual(p.ejecutar("POST /x", "k", {"a": 1, "b": "ñ"}, lambda: (409, {"error": "no disponible"}))[0], 409)
        self.assertEqual(p.ejecutar("POST /x", "k", {"b": "ñ", "a": 1}, lambda: (201, {}))[0], 409)
        self.assertEqual(p.ejecutar("POST /y", "k", {}, lambda: (503, {}))[0], 503)
        self.assertIsNone(almacen.obtener("POST /y", "k"))

    def test_respuesta_guardada_no_se_comparte_mutable(self):
        p = ProcesadorIdempotente(AlmacenCompartido(), BitacoraEnMemoria())
        primera = p.ejecutar("POST /x", "k", {}, lambda: (201, {"lista": [1]}))[1]
        primera["lista"].append(2)
        self.assertEqual(p.ejecutar("POST /x", "k", {}, lambda: (201, {}))[1], {"lista": [1]})


if __name__ == "__main__":
    unittest.main()
