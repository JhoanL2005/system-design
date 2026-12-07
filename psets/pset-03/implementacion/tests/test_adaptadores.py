"""Adaptadores de infraestructura simulada (Tarea 8)."""
import io
import threading
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, time, timedelta

from adaptadores.almacen import AlmacenCompartido
from adaptadores.bitacora import BitacoraDoble, BitacoraEnConsola, BitacoraEnMemoria
from adaptadores.cache import CacheEnMemoriaConTTL, clave_cache
from adaptadores.cola import ColaEnMemoria
from adaptadores.notificadores import NotificadorPorCorreo, NotificadorPorSMS, ProveedorSimulado
from adaptadores.pasarela import PasarelaSimulada
from adaptadores.reloj import RelojDelSistema, RelojSimulado
from casos_de_uso.puertos import CobroRechazado, ProveedorNoDisponible, RegistroIdempotente, RespuestaPerdida
from dominio.comun import Dinero, Franja, IdRecurso, IdSolicitante, NORTE, SUR
from dominio.notificaciones import Destinatario
from dominio.reservas import FranjaLiberada, FranjaOcupada

LUNES_8 = datetime(2026, 12, 7, 8)
MARTES = date(2026, 12, 8)
CAL = IdRecurso("cancha-principal")
F18 = Franja(MARTES, time(18), 60)


class PruebasReloj(unittest.TestCase):
    def test_reloj_simulado(self):
        r = RelojSimulado(LUNES_8)
        r.avanzar(timedelta(minutes=15))
        self.assertEqual(r.ahora(), datetime(2026, 12, 7, 8, 15))
        r.ajustar(datetime(2026, 12, 8, 17))
        self.assertEqual(r.ahora(), datetime(2026, 12, 8, 17))
        self.assertIsInstance(RelojDelSistema().ahora(), datetime)


class PruebasCache(unittest.TestCase):
    def test_cache_ttl_e_invalidacion(self):
        reloj = RelojSimulado(LUNES_8)
        bit = BitacoraEnMemoria()
        c = CacheEnMemoriaConTTL(reloj, timedelta(seconds=30), bit)
        c.guardar("cal|2026-12-08", [1])
        reloj.avanzar(timedelta(seconds=29))
        self.assertEqual(c.obtener("cal|2026-12-08"), [1])
        reloj.avanzar(timedelta(seconds=1))
        self.assertIsNone(c.obtener("cal|2026-12-08"))
        self.assertEqual((c.aciertos, c.fallos), (1, 1))
        self.assertEqual(clave_cache(CAL, MARTES), "cancha-principal|2026-12-08")
        c.guardar(clave_cache(CAL, MARTES), [1])
        c.al_liberarse(FranjaLiberada(CAL, ("A",), F18))
        self.assertIsNone(c.obtener(clave_cache(CAL, MARTES)))
        c.guardar(clave_cache(CAL, MARTES), [2])
        c.al_ocuparse(FranjaOcupada(CAL, ("A",), F18, None))
        self.assertIsNone(c.obtener(clave_cache(CAL, MARTES)))
        self.assertEqual(c.invalidaciones, 2)
        self.assertGreaterEqual(bit.indice("cancha-principal|2026-12-08"), 0)

    def test_invalidar_otra_clave_no_afecta(self):
        c = CacheEnMemoriaConTTL(RelojSimulado(LUNES_8), timedelta(seconds=30), BitacoraEnMemoria())
        c.guardar("a", 1)
        c.invalidar("b")
        self.assertEqual(c.obtener("a"), 1)


class PruebasCola(unittest.TestCase):
    def test_cola_reintento_y_muertos(self):
        q = ColaEnMemoria(BitacoraEnMemoria())
        self.assertIsNone(q.recibir("avisos"))
        q.publicar("avisos", {"m": 1})
        self.assertEqual(q.pendientes("avisos"), 1)
        m = q.recibir("avisos")
        q.devolver(m)
        m2 = q.recibir("avisos")
        self.assertEqual((m2.id, m2.intentos), (m.id, 1))
        q.mover_a_muertos(m2)
        self.assertEqual(q.pendientes("avisos"), 0)
        self.assertEqual(q.muertos("avisos")[0].cuerpo, {"m": 1})
        self.assertEqual(q.muertos("pagos"), [])

    def test_orden_ids_colas_separadas_y_copia(self):
        q = ColaEnMemoria(BitacoraEnMemoria())
        cuerpo = {"m": 1}
        q.publicar("avisos", cuerpo)
        q.publicar("desenlaces", {"d": 1})
        q.publicar("avisos", {"m": 2})
        cuerpo["m"] = 99
        a, b = q.recibir("avisos"), q.recibir("avisos")
        self.assertEqual((a.cuerpo, b.cuerpo), ({"m": 1}, {"m": 2}))
        self.assertLess(a.id, b.id)
        q.confirmar(a)
        q.confirmar(b)
        self.assertEqual((q.pendientes("avisos"), q.pendientes("desenlaces")), (0, 1))


class PruebasAlmacen(unittest.TestCase):
    def test_candado(self):
        a = AlmacenCompartido()
        self.assertTrue(a.tomar_candado("temporizador", "r1"))
        self.assertFalse(a.tomar_candado("temporizador", "r2"))
        self.assertTrue(a.tomar_candado("temporizador", "r1"))

    def test_registros_por_alcance(self):
        a = AlmacenCompartido()
        reg = RegistroIdempotente("h", 201, {"id": "R-0001"})
        a.guardar("POST /v2/reservas", "k1", reg)
        self.assertEqual(a.obtener("POST /v2/reservas", "k1"), reg)
        self.assertIsNone(a.obtener("POST /v2/pagos", "k1"))


class PruebasPasarela(unittest.TestCase):
    def test_pasarela_misma_clave_un_cargo(self):
        p = PasarelaSimulada()
        p.perder_respuestas(2)
        for _ in range(2):
            with self.assertRaises(RespuestaPerdida):
                p.cobrar("tok-E-ANA", Dinero(500), "G-R-0001")
        ref = p.cobrar("tok-E-ANA", Dinero(500), "G-R-0001")
        self.assertEqual(p.cargos_de("tok-E-ANA"), [(ref, Dinero(500))])
        self.assertEqual(p.cobrar("tok-E-ANA", Dinero(500), "G-R-0001"), ref)
        otro = p.cobrar("tok-E-ANA", Dinero(500), "G-R-0002")
        self.assertNotEqual(otro, ref)
        self.assertEqual(len(p.cargos_de("tok-E-ANA")), 2)

    def test_rechazo_y_reembolso(self):
        p = PasarelaSimulada()
        p.rechazar_token("tok-E-EMA")
        with self.assertRaises(CobroRechazado):
            p.cobrar("tok-E-EMA", Dinero(500), "G-R-0001")
        self.assertEqual(p.cargos_de("tok-E-EMA"), [])
        ref = p.cobrar("tok-E-ANA", Dinero(500), "G-R-0002")
        re1 = p.reembolsar(ref, Dinero(500), "re-G-R-0002")
        self.assertEqual(p.reembolsar(ref, Dinero(500), "re-G-R-0002"), re1)
        self.assertEqual(p.reembolsos_de("tok-E-ANA"), [(re1, Dinero(500))])
        with self.assertRaises(CobroRechazado):
            p.reembolsar("ch_inexistente", Dinero(500), "re-x")


class PruebasNotificadores(unittest.TestCase):
    def test_proveedor_caido(self):
        sur = ProveedorSimulado("sms-sur")
        sms = NotificadorPorSMS(sur)
        dest = Destinatario.para(IdSolicitante("E-DANI"), SUR)
        sur.caer()
        with self.assertRaises(ProveedorNoDisponible):
            sms.enviar(dest, "hola")
        self.assertEqual(sur.entregados, [])
        sur.levantar()
        sms.enviar(dest, "hola")
        self.assertEqual(sur.entregados, [(dest, "hola")])
        norte = ProveedorSimulado("correo-norte")
        NotificadorPorCorreo(norte).enviar(Destinatario.para(IdSolicitante("E-ANA"), NORTE), "hola")
        self.assertEqual(len(norte.entregados), 1)


class PruebasBitacora(unittest.TestCase):
    def test_bitacoras(self):
        m1, m2 = BitacoraEnMemoria(), BitacoraEnMemoria()
        salida = io.StringIO()
        with redirect_stdout(salida):
            BitacoraDoble(BitacoraEnConsola(), m1).registrar("uno")
            BitacoraDoble(m1, m2).registrar("dos")
        self.assertEqual(salida.getvalue(), "uno\n")
        self.assertEqual((m1.lineas, m2.lineas), (["uno", "dos"], ["dos"]))
        self.assertEqual(m1.indice("do"), 1)
        with self.assertRaises(ValueError):
            m1.indice("tres")

    def test_cola_y_almacen_entre_hilos(self):
        q = ColaEnMemoria(BitacoraEnMemoria())
        hilos = [threading.Thread(target=lambda i=i: q.publicar("avisos", {"i": i})) for i in range(20)]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        ids = []
        while (m := q.recibir("avisos")) is not None:
            ids.append(m.id)
        self.assertEqual(sorted(ids), list(range(1, 21)))


if __name__ == "__main__":
    unittest.main()
