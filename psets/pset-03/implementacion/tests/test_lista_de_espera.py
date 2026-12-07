"""Lista de espera, oferta con plazo y el servicio ListaDeEsperaConPlazo (Tarea 5)."""
import json
import unittest
from datetime import date, datetime, time, timedelta

from dominio.comun import Franja, IdRecurso, IdReserva, IdSolicitante, NoEncontrado, NORTE, Rechazado
from dominio.configuracion import Configuracion
from dominio.lista_de_espera import EstadoOferta, ListaDeEspera, ListaDeEsperaConPlazo
from dominio.reservas import (CalendarioDelRecurso, CreadorReservaRegular, FranjaLiberada, PlantillaDeBloqueo)
from dominio.solicitantes import Estudiante

MARTES = date(2026, 12, 8)
F18 = Franja(MARTES, time(18), 60)
CAL = IdRecurso("cancha-principal")
MITAD_A = IdRecurso("cancha-principal-a")
MITAD_B = IdRecurso("cancha-principal-b")
ANA, BETO, CAMI, DANI = (IdSolicitante(x) for x in ("E-ANA", "E-BETO", "E-CAMI", "E-DANI"))
T0 = datetime(2026, 12, 8, 9)
PLAZO = Configuracion().plazo_oferta
REG = CreadorReservaRegular(True)


def lista_con(ids, unidades=("A",), recurso_reservado=MITAD_A):
    l = ListaDeEspera(CAL, unidades, F18, recurso_reservado)
    for i in ids:
        l.anotar(IdSolicitante(i), franja_libre=False)
    return l


class ListasFalsas:
    def __init__(self, *listas):
        self.listas = {l.clave: l for l in listas}
        self.guardadas = 0

    def de_calendario(self, recurso, fecha):
        return [l for l in self.listas.values() if l.recurso == recurso and l.franja.fecha == fecha]

    def con_oferta_abierta(self):
        return [l for l in self.listas.values() if l.oferta_abierta is not None]

    def guardar(self, lista):
        self.listas[lista.clave] = lista
        self.guardadas += 1


class CalendariosFalsos:
    def __init__(self, cal):
        self.cal = cal

    def obtener(self, recurso, fecha):
        return self.cal


class SolicitantesFalsos:
    def __init__(self, suspendidos=()):
        self.suspendidos = {str(s) for s in suspendidos}

    def obtener(self, id):
        e = Estudiante(id, str(id))
        if str(id) in self.suspendidos:
            for d in (1, 2, 3):
                e.registrar_no_show(datetime(2026, 12, d, 10))
        return e


class PublicadorFalso:
    def __init__(self):
        self.mensajes = []

    def publicar(self, cola, cuerpo):
        self.mensajes.append((cola, cuerpo))

    def avisos(self, destinatario=None):
        return [c for cola, c in self.mensajes
                if cola == "avisos" and (destinatario is None or c["id_destinatario"] == str(destinatario))]


class RelojFalso:
    def __init__(self, t):
        self.t = t

    def ahora(self):
        return self.t


class BitacoraFalsa:
    def __init__(self):
        self.lineas = []

    def registrar(self, texto):
        self.lineas.append(texto)


def cal_cancha():
    c = Configuracion()
    return CalendarioDelRecurso(CAL, MARTES, ("A", "B"), c.bloques_horas, c.horario_de(NORTE))


def sistema(cal, *listas, suspendidos=()):
    pub, reloj = PublicadorFalso(), RelojFalso(T0)
    servicio = ListaDeEsperaConPlazo(ListasFalsas(*listas), CalendariosFalsos(cal), SolicitantesFalsos(suspendidos),
                                     pub, lambda r: NORTE, reloj, BitacoraFalsa())
    cal.suscribir("ocupada", servicio)
    cal.suscribir("liberada", servicio)
    return servicio, pub, reloj


class PruebasListaDeEspera(unittest.TestCase):
    def test_transiciones_y_finales(self):
        l = lista_con(["E-ANA", "E-BETO"])
        o = l.ofrecer(T0, PLAZO, lambda s: True)
        self.assertEqual((str(o.titular), o.estado, o.vence_en), ("E-ANA", EstadoOferta.ABIERTA, T0 + PLAZO))
        self.assertEqual(l.fila, (BETO,))
        self.assertIsNone(l.ofrecer(T0, PLAZO, lambda s: True))      # ya hay una abierta
        self.assertFalse(l.expirar_si_vencio(T0 + PLAZO - timedelta(seconds=1)))
        self.assertTrue(l.expirar_si_vencio(T0 + PLAZO))
        self.assertEqual(l.oferta.estado, EstadoOferta.EXPIRADA)
        self.assertIsNone(l.oferta_abierta)
        self.assertFalse(l.perder("x"))
        self.assertFalse(l.expirar_si_vencio(T0 + PLAZO * 2))       # un estado final no cambia
        self.assertEqual(l.oferta.estado, EstadoOferta.EXPIRADA)
        with self.assertRaisesRegex(Rechazado, "no tienes una oferta"):
            l.aceptar(ANA, T0)

    def test_aceptar_y_perder(self):
        l = lista_con(["E-ANA", "E-BETO"])
        l.ofrecer(T0, PLAZO, lambda s: True)
        with self.assertRaisesRegex(Rechazado, "no tienes una oferta"):
            l.aceptar(BETO, T0)
        with self.assertRaisesRegex(Rechazado, "oferta vencida"):
            l.aceptar(ANA, T0 + PLAZO)
        self.assertEqual(l.oferta.estado, EstadoOferta.ABIERTA)      # aceptar no cambia el estado al rechazar
        l.aceptar(ANA, T0 + PLAZO - timedelta(seconds=1))
        self.assertEqual(l.oferta.estado, EstadoOferta.ACEPTADA)
        self.assertFalse(l.perder("ocupada"))
        m = lista_con(["E-ANA"])
        m.ofrecer(T0, PLAZO, lambda s: True)
        self.assertTrue(m.perder("ocupada"))
        self.assertEqual(m.oferta.estado, EstadoOferta.PERDIDA)

    def test_anotar_rechazos(self):
        l = ListaDeEspera(CAL, ("A",), F18, MITAD_A)
        with self.assertRaisesRegex(Rechazado, "puede reservarla directamente"):
            l.anotar(ANA, franja_libre=True)
        self.assertEqual(l.anotar(ANA, franja_libre=False), 1)
        self.assertEqual(l.anotar(BETO, franja_libre=False), 2)
        with self.assertRaisesRegex(Rechazado, "ya está en la fila"):
            l.anotar(ANA, franja_libre=False)
        l.ofrecer(T0, PLAZO, lambda s: True)
        with self.assertRaisesRegex(Rechazado, "ya está en la fila"):
            l.anotar(ANA, franja_libre=True)                         # titular de la oferta abierta
        self.assertEqual(l.anotar(CAMI, franja_libre=True), 2)       # libre, pero con oferta abierta para otro

    def test_ofrecer_salta_a_quien_no_tiene_cupo(self):  # A-16
        l = lista_con(["E-ANA", "E-BETO"])
        o = l.ofrecer(T0, PLAZO, lambda s: str(s) != "E-ANA")
        self.assertEqual(str(o.titular), "E-BETO")
        self.assertEqual(l.fila, ())
        vacia = lista_con(["E-ANA"])
        self.assertIsNone(vacia.ofrecer(T0, PLAZO, lambda s: False))
        self.assertEqual((vacia.fila, vacia.oferta), ((), None))

    def test_clave_e_instantanea(self):
        l = lista_con(["E-ANA", "E-BETO"])
        self.assertEqual(l.clave, "cancha-principal|A|2026-12-08 18:00–19:00")
        l.ofrecer(T0, PLAZO, lambda s: True)
        datos = l.instantanea()
        json.dumps(datos)
        copia = ListaDeEspera.restaurar(datos)
        self.assertEqual(copia.instantanea(), datos)
        self.assertEqual((copia.fila, copia.oferta, copia.recurso_reservado), (l.fila, l.oferta, MITAD_A))
        self.assertEqual(ListaDeEspera.restaurar(ListaDeEspera(CAL, ("A", "B"), F18, CAL).instantanea()).oferta, None)


class PruebasListaDeEsperaConPlazo(unittest.TestCase):
    def test_media_cancha_no_dispara_lista_de_completa(self):  # A-14, Foco de revisión 3
        cal = cal_cancha()
        cal.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        cal.reservar(IdReserva("R-2"), MITAD_B, BETO, F18, ("B",), REG)
        completa = lista_con(["E-CAMI"], ("A", "B"), CAL)
        mitad = lista_con(["E-DANI"])
        servicio, pub, _ = sistema(cal, completa, mitad)
        cal.avisar_pendientes()
        cal.cancelar(IdReserva("R-1"), ANA, datetime(2026, 12, 7, 9))
        cal.avisar_pendientes()                                      # FranjaLiberada(A)
        self.assertIsNone(completa.oferta)
        self.assertEqual(completa.fila, (CAMI,))
        self.assertEqual(mitad.oferta_abierta.titular, DANI)
        self.assertEqual(len(pub.avisos(DANI)), 1)
        self.assertIn("Tienes 15 minutos para aceptar", pub.avisos(DANI)[0]["mensaje"])
        self.assertEqual(pub.avisos(CAMI), [])

    def test_liberada_sin_fila_o_con_oferta_abierta_no_ofrece(self):
        cal = cal_cancha()
        abierta = lista_con(["E-ANA", "E-BETO"])
        servicio, pub, _ = sistema(cal, abierta)
        servicio.ofrecer_franja(abierta, T0)
        servicio.al_liberarse(FranjaLiberada(CAL, ("A",), F18))
        self.assertEqual(abierta.oferta_abierta.titular, ANA)
        self.assertEqual(abierta.fila, (BETO,))
        self.assertEqual(len(pub.avisos()), 1)

    def test_ofrecer_franja_descarta_sin_cupo_y_avisa(self):
        cal = cal_cancha()
        for i, h in enumerate((8, 10)):
            cal.reservar(IdReserva(f"R-{i}"), MITAD_A, ANA, Franja(MARTES, time(h), 60), ("A",), REG)
        l = lista_con(["E-ANA", "E-BETO"])
        servicio, pub, _ = sistema(cal, l)
        o = servicio.ofrecer_franja(l, T0)
        self.assertEqual(o.titular, BETO)
        self.assertIn("No puedes tomar esta franja", pub.avisos(ANA)[0]["mensaje"])
        self.assertIn("Tienes 15 minutos para aceptar", pub.avisos(BETO)[0]["mensaje"])
        self.assertEqual(pub.avisos(BETO)[0]["sede"], "Norte")
        self.assertGreaterEqual(servicio._listas.guardadas, 1)

    def test_ofrecer_franja_salta_al_suspendido(self):  # CU-14 paso 4
        cal = cal_cancha()
        l = lista_con(["E-ANA", "E-BETO"])
        servicio, pub, _ = sistema(cal, l, suspendidos=[ANA])
        self.assertEqual(servicio.ofrecer_franja(l, T0).titular, BETO)
        self.assertIn("estás suspendido", pub.avisos(ANA)[0]["mensaje"])
        self.assertEqual(l.fila, ())

    def test_ofrecer_franja_no_ofrece_si_esta_ocupada(self):
        cal = cal_cancha()
        cal.reservar(IdReserva("R-1"), MITAD_A, CAMI, F18, ("A",), REG)
        l = lista_con(["E-ANA"])
        servicio, pub, _ = sistema(cal, l)
        self.assertIsNone(servicio.ofrecer_franja(l, T0))
        self.assertEqual((l.fila, l.oferta, pub.avisos()), ((ANA,), None, []))

    def test_no_ofrece_una_franja_que_ya_empezo(self):  # revisión final
        cal = cal_cancha()
        l = lista_con(["E-ANA"])
        servicio, pub, _ = sistema(cal, l)
        self.assertIsNone(servicio.ofrecer_franja(l, datetime(2026, 12, 8, 18)))
        self.assertEqual((l.fila, l.oferta, pub.avisos()), ((ANA,), None, []))

    def test_ocupada_por_titular_acepta_sin_aviso(self):
        cal = cal_cancha()
        l = lista_con(["E-ANA", "E-BETO"])
        servicio, pub, _ = sistema(cal, l)
        servicio.ofrecer_franja(l, T0)
        cal.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        cal.avisar_pendientes()
        self.assertEqual(l.oferta.estado, EstadoOferta.ACEPTADA)
        self.assertFalse(any("Ya no está disponible" in a["mensaje"] for a in pub.avisos()))
        self.assertEqual(len(pub.avisos()), 1)
        self.assertEqual(l.fila, (BETO,))

    def test_ocupada_por_otro_o_bloqueo_pierde(self):
        cal = cal_cancha()
        l = lista_con(["E-ANA", "E-BETO"])
        servicio, pub, _ = sistema(cal, l)
        servicio.ofrecer_franja(l, T0)
        cal.reservar(IdReserva("R-1"), MITAD_A, CAMI, F18, ("A",), REG)
        cal.avisar_pendientes()
        self.assertEqual(l.oferta.estado, EstadoOferta.PERDIDA)
        self.assertIn("Ya no está disponible", pub.avisos(ANA)[-1]["mensaje"])
        self.assertEqual(l.fila, (BETO,))
        # bloqueo: FranjaOcupada sin solicitante
        cal2 = cal_cancha()
        m = lista_con(["E-DANI"], ("A", "B"), CAL)
        servicio2, pub2, _ = sistema(cal2, m)
        servicio2.ofrecer_franja(m, T0)
        cal2.aplicar_bloqueo(PlantillaDeBloqueo("Torneo", time(18), 60, ()).clonar(MARTES, ("B",)))
        cal2.avisar_pendientes()
        self.assertEqual(m.oferta.estado, EstadoOferta.PERDIDA)
        self.assertIn("Ya no está disponible", pub2.avisos(DANI)[-1]["mensaje"])

    def test_ocupada_por_titular_con_otras_unidades_pierde(self):
        cal = cal_cancha()
        l = lista_con(["E-ANA"], ("A", "B"), CAL)
        servicio, pub, _ = sistema(cal, l)
        servicio.ofrecer_franja(l, T0)
        cal.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)   # el titular reservó solo una mitad
        cal.avisar_pendientes()
        self.assertEqual(l.oferta.estado, EstadoOferta.PERDIDA)

    def test_ocupada_en_otra_franja_o_unidad_no_afecta(self):
        cal = cal_cancha()
        l = lista_con(["E-ANA"])
        servicio, pub, _ = sistema(cal, l)
        servicio.ofrecer_franja(l, T0)
        cal.reservar(IdReserva("R-1"), MITAD_B, CAMI, F18, ("B",), REG)
        cal.reservar(IdReserva("R-2"), MITAD_A, CAMI, Franja(MARTES, time(19), 60), ("A",), REG)
        cal.avisar_pendientes()
        self.assertEqual(l.oferta.estado, EstadoOferta.ABIERTA)

    def test_ocupada_con_oferta_vencida_expira(self):
        cal = cal_cancha()
        l = lista_con(["E-ANA", "E-BETO"])
        servicio, pub, reloj = sistema(cal, l)
        servicio.ofrecer_franja(l, T0)
        reloj.t = T0 + PLAZO
        cal.reservar(IdReserva("R-1"), MITAD_A, CAMI, F18, ("A",), REG)
        cal.avisar_pendientes()
        self.assertEqual(l.oferta.estado, EstadoOferta.EXPIRADA)
        self.assertIn("Venció tu oferta", pub.avisos(ANA)[-1]["mensaje"])
        self.assertEqual(pub.avisos(BETO), [])                          # la franja quedó ocupada
        self.assertEqual(l.fila, (BETO,))

    def test_revisar_vencidas_ofrece_al_siguiente(self):
        cal = cal_cancha()
        l = lista_con(["E-ANA", "E-BETO"])
        servicio, pub, _ = sistema(cal, l)
        servicio.ofrecer_franja(l, T0)
        antes = len(pub.avisos())
        self.assertEqual(servicio.revisar_vencidas(T0 + PLAZO - timedelta(seconds=1)), 0)
        self.assertEqual(servicio.revisar_vencidas(T0 + PLAZO), 1)
        self.assertEqual((l.oferta.titular, l.oferta.estado), (BETO, EstadoOferta.ABIERTA))
        nuevos = pub.avisos()[antes:]
        self.assertEqual(len(nuevos), 2)
        self.assertIn("Venció tu oferta", nuevos[0]["mensaje"])
        self.assertEqual(nuevos[0]["id_destinatario"], "E-ANA")
        self.assertIn("Tienes 15 minutos para aceptar", nuevos[1]["mensaje"])

    def test_revisar_vencidas_no_ofrece_si_ya_no_esta_libre(self):
        cal = cal_cancha()
        l = lista_con(["E-ANA", "E-BETO"])
        servicio, pub, _ = sistema(cal, l)
        servicio.ofrecer_franja(l, T0)
        cal.aplicar_bloqueo(PlantillaDeBloqueo("Torneo", time(18), 60, ()).clonar(MARTES, ("A",)))
        self.assertEqual(servicio.revisar_vencidas(T0 + PLAZO), 1)      # sin avisar_pendientes: sigue abierta
        self.assertEqual(l.oferta.estado, EstadoOferta.EXPIRADA)
        self.assertEqual(pub.avisos(BETO), [])


if __name__ == "__main__":
    unittest.main()
