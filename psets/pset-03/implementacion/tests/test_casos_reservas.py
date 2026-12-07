"""Reservar, cancelar, anular e historial (CU-01, CU-02, CU-05, CU-09, CU-11) (Tarea 10)."""
import unittest
from datetime import date, datetime, time, timedelta
from threading import Thread

from adaptadores.datos_iniciales import DIRECTORIO, crear_solicitantes, crear_titulares
from adaptadores.repositorio_memoria import RepositorioEnMemoria
from casos_de_uso.puertos import ConflictoDeVersion
from dominio.comun import (DatosInvalidos, Franja, IdRecurso, IdReserva, NoEncontrado, PagoRechazado, Rechazado)
from dominio.configuracion import Configuracion
from dominio.espacios import EstadoOperativo
from dominio.lista_de_espera import ListaDeEspera
from dominio.reservas import CalendarioDelRecurso, CreadorReservaRegular, Desenlace, EstadoReserva
from tests.sistema_prueba import (ANA, BETO, CAL_PRINCIPAL, CAMI, CANCHA_2, EMA, F17, F18, LUIS, MARTES, MITAD_A,
                                  MITAD_B, SALA, mensajes, sistema_nuevo)


def orden_unico(pasos):
    vistos = []
    for p in pasos:
        if p not in vistos:
            vistos.append(p)
    return vistos


class RepositorioQueIntercala(RepositorioEnMemoria):
    """En el primer guardar() otra instancia se adelanta y guarda una reserva de BETO en la misma franja."""

    def __init__(self):
        super().__init__()
        self.intercalado = False

    def guardar(self, cal):
        if not self.intercalado:
            self.intercalado = True
            otro = super().obtener(cal.recurso, cal.fecha) or calendario_vacio_como(cal)
            otro.reservar(IdReserva("R-9999"), MITAD_A, BETO, F18, ("A",), CreadorReservaRegular(False))
            super().guardar(otro)
        return super().guardar(cal)


def calendario_vacio_como(cal):
    datos = cal.instantanea()
    datos["reservas"], datos["bloqueos"] = [], []
    return CalendarioDelRecurso.restaurar(datos)


class PruebasDatosIniciales(unittest.TestCase):
    def test_usuarios_y_titulares(self):
        self.assertEqual([str(s.id) for s in crear_solicitantes()],
                         ["E-ANA", "E-BETO", "E-CAMI", "E-DANI", "E-EMA", "C-LUIS"])
        self.assertEqual({str(t.id): t.tarjeta.token for t in crear_titulares()}["C-LUIS"], "tok-C-LUIS")
        self.assertEqual((DIRECTORIO["A-ROSA"], DIRECTORIO["K-MARIO"], DIRECTORIO["C-LUIS"]),
                         ("administrador", "coordinador", "capitan"))


class PruebasReservar(unittest.TestCase):
    def test_reservar_cancha_estudiante_cobra_y_avisa_despues_de_guardar(self):
        s = sistema_nuevo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        self.assertEqual((str(v.id), v.estado, v.recurso, v.unidades), ("R-0001", EstadoReserva.PENDIENTE, MITAD_A, ("A",)))
        self.assertEqual(len(s.pasarela.cargos_de("tok-E-ANA")), 1)
        self.assertEqual(s.cola.pendientes("avisos"), 1)
        self.assertLess(s.bitacora.indice("(7)"), s.bitacora.indice("invalida"))  # evento después de guardar
        self.assertLess(s.bitacora.indice("(6)"), s.bitacora.indice("(7)"))
        self.assertEqual(s.repo.obtener(CAL_PRINCIPAL, MARTES).version, 1)
        aviso = mensajes(s, "avisos")[0]
        self.assertEqual((aviso["id_destinatario"], aviso["sede"]), ("E-ANA", "Norte"))
        self.assertIn("R-0001", aviso["mensaje"])

    def test_cobro_fallido_no_deja_nada(self):
        s = sistema_nuevo()
        s.pasarela.rechazar_token("tok-E-ANA")
        with self.assertRaisesRegex(PagoRechazado, "cobro rechazado"):
            s.cancha.ejecutar(ANA, MITAD_A, F18)
        self.assertIsNone(s.repo.obtener(CAL_PRINCIPAL, MARTES))
        self.assertEqual(s.cache.invalidaciones, 0)
        self.assertEqual(s.cola.pendientes("avisos"), 0)

    def test_tercera_reserva_rechazada(self):
        s = sistema_nuevo()
        for h in (9, 11):
            s.recurso.ejecutar(ANA, SALA, Franja(MARTES, time(h), 60))
        with self.assertRaisesRegex(Rechazado, "límite diario alcanzado"):
            s.recurso.ejecutar(ANA, SALA, Franja(MARTES, time(15), 60))
        self.assertEqual(len(s.repo.obtener(SALA, MARTES).reservas), 2)
        self.assertEqual(s.repo.obtener(SALA, MARTES).version, 2)

    def test_conflicto_al_guardar_compensa_el_cobro(self):
        s = sistema_nuevo(RepositorioQueIntercala())
        with self.assertRaisesRegex(Rechazado, "no disponible"):
            s.cancha.ejecutar(ANA, MITAD_A, F18)
        desenlaces = mensajes(s, "desenlaces")
        self.assertEqual(len(desenlaces), 1)
        self.assertEqual(desenlaces[0]["desenlace"], "ANULACION")
        self.assertEqual(len(s.pasarela.cargos_de("tok-E-ANA")), 1)
        self.assertEqual(s.cola.pendientes("avisos"), 0)
        self.assertEqual([str(v.solicitante) for v in s.repo.obtener(CAL_PRINCIPAL, MARTES).reservas], ["E-BETO"])

    def test_conflicto_al_guardar_y_sigue_libre(self):
        s = sistema_nuevo(RepositorioQueIntercala())
        v = s.cancha.ejecutar(ANA, MITAD_B, F18)                      # BETO tomó la mitad A: B sigue libre
        self.assertEqual(v.estado, EstadoReserva.PENDIENTE)
        self.assertEqual(mensajes(s, "desenlaces"), [])
        self.assertEqual(len(s.repo.obtener(CAL_PRINCIPAL, MARTES).reservas), 2)

    def test_capitan_con_prioridad_registra_conflicto(self):
        s = sistema_nuevo()
        s.cancha.ejecutar(ANA, CANCHA_2, F17)
        v = s.cancha.ejecutar(LUIS, CANCHA_2, F17)
        self.assertEqual((v.estado, v.tipo, v.requiere_garantia), (EstadoReserva.EN_CONFLICTO, "equipo oficial", False))
        self.assertEqual(len(s.pasarela.cargos_de("tok-C-LUIS")), 0)
        s.cancha.ejecutar(ANA, CANCHA_2, F18)
        with self.assertRaisesRegex(Rechazado, "no disponible"):        # 18:00: sin prioridad
            s.cancha.ejecutar(LUIS, CANCHA_2, F18)
        with self.assertRaisesRegex(Rechazado, "no disponible"):        # un estudiante no tiene prioridad
            s.cancha.ejecutar(BETO, CANCHA_2, F17)

    def test_reservar_sala_90_sin_garantia(self):
        s = sistema_nuevo()
        v = s.recurso.ejecutar(BETO, SALA, Franja(MARTES, time(18, 30), 90))
        self.assertEqual((v.requiere_garantia, v.franja.fin()), (False, time(20)))
        self.assertEqual(s.pasarela.cargos_de("tok-E-BETO"), [])
        with self.assertRaisesRegex(DatosInvalidos, "bloque no permitido"):
            s.recurso.ejecutar(BETO, SALA, Franja(MARTES, time(9, 15), 60))

    def test_tipos_y_estados_de_recurso(self):
        s = sistema_nuevo()
        with self.assertRaises(DatosInvalidos):
            s.cancha.ejecutar(ANA, SALA, F18)
        with self.assertRaises(DatosInvalidos):
            s.recurso.ejecutar(ANA, CANCHA_2, F18)
        with self.assertRaises(NoEncontrado):
            s.recurso.ejecutar(ANA, IdRecurso("sala-999"), F18)
        arbol = s.espacios.arbol()
        arbol.recurso(SALA).cambiar_estado(EstadoOperativo.MANTENIMIENTO)
        s.espacios.guardar(arbol)
        with self.assertRaisesRegex(Rechazado, "no disponible"):
            s.recurso.ejecutar(ANA, SALA, F18)

    def test_suspendido_no_reserva(self):
        s = sistema_nuevo()
        ema = s.solicitantes.obtener(EMA)
        for d in (1, 2, 3):
            ema.registrar_no_show(datetime(2026, 12, d, 10))
        s.solicitantes.guardar(ema)
        with self.assertRaisesRegex(Rechazado, "solicitante suspendido"):
            s.recurso.ejecutar(EMA, SALA, F18)
        with self.assertRaisesRegex(Rechazado, "solicitante suspendido"):
            s.cancha.ejecutar(EMA, CANCHA_2, F18)

    def test_no_se_reserva_una_franja_que_ya_empezo(self):  # revisión final
        s = sistema_nuevo()
        s.reloj.ajustar(datetime(2026, 12, 8, 18, 30))
        for caso, recurso in ((s.cancha, MITAD_A), (s.recurso, SALA)):
            with self.assertRaisesRegex(DatosInvalidos, "la franja ya empezó"):
                caso.ejecutar(ANA, recurso, F18)
        with self.assertRaisesRegex(DatosInvalidos, "la franja ya empezó"):
            s.cancha.ejecutar(ANA, CANCHA_2, Franja(date(2026, 12, 7), time(18), 60))
        self.assertEqual(s.pasarela.cargos_de("tok-E-ANA"), [])
        self.assertIsNone(s.repo.obtener(CAL_PRINCIPAL, MARTES))
        s.cancha.ejecutar(ANA, MITAD_A, Franja(MARTES, time(19), 60))   # la siguiente sí

    def test_completa_ocupa_las_dos_mitades(self):
        s = sistema_nuevo()
        s.cancha.ejecutar(CAMI, CAL_PRINCIPAL, F18)
        with self.assertRaisesRegex(Rechazado, "no disponible"):
            s.cancha.ejecutar(ANA, MITAD_B, F18)

    def test_concurrencia_una_sola_confirmacion(self):  # RNF-03/RNF-10, Foco de revisión 1
        def intentar(s, e):
            try:
                s.cancha.ejecutar(e, CANCHA_2, F18)
                return "ok"
            except Rechazado as error:
                return str(error)

        for _ in range(100):
            s = sistema_nuevo()
            resultados = []
            hilos = [Thread(target=lambda e=e: resultados.append(intentar(s, e))) for e in (ANA, BETO)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()
            self.assertEqual(sorted(resultados), ["no disponible", "ok"])
            self.assertEqual(len(s.repo.obtener(CANCHA_2, MARTES).reservas), 1)
            cobros = len(s.pasarela.cargos_de("tok-E-ANA")) + len(s.pasarela.cargos_de("tok-E-BETO"))
            self.assertEqual(cobros - len(mensajes(s, "desenlaces")), 1)   # todo cobro extra se compensa


class PruebasCancelar(unittest.TestCase):
    def test_cancelar_sigue_el_orden_del_diagrama(self):
        s = sistema_nuevo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        s.bitacora.lineas.clear()
        s.reloj.ajustar(datetime(2026, 12, 8, 16, 10))
        self.assertIs(s.cancelar.ejecutar(v.id, ANA), Desenlace.NO_SHOW)
        pasos = [l.lstrip()[:3] for l in s.bitacora.lineas if l.lstrip().startswith("(")]
        self.assertEqual(orden_unico(pasos), ["(1)", "(2)", "(3)", "(4)", "(5)", "(6)", "(7)", "(8)"])
        self.assertLess(s.bitacora.indice("(5)"), s.bitacora.indice("invalida"))
        self.assertLess(s.bitacora.indice("invalida"), s.bitacora.indice("(6)"))

    def test_cancelar_a_tiempo_publica_desenlace_y_aviso(self):
        s = sistema_nuevo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        mensajes(s, "avisos")
        self.assertIs(s.cancelar.ejecutar(v.id, ANA), Desenlace.CANCELACION_A_TIEMPO)
        self.assertEqual(mensajes(s, "desenlaces"), [{"id_reserva": "R-0001", "desenlace": "CANCELACION_A_TIEMPO"}])
        self.assertEqual(len(mensajes(s, "avisos")), 1)
        self.assertEqual(s.solicitantes.obtener(ANA).fechas_no_show, ())
        self.assertIs(s.repo.calendario_de_reserva(v.id).reserva(v.id).estado, EstadoReserva.CANCELADA)

    def test_cancelar_ajena_inexistente_o_dos_veces(self):
        s = sistema_nuevo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        with self.assertRaisesRegex(NoEncontrado, "reserva inexistente o ajena"):
            s.cancelar.ejecutar(v.id, BETO)
        with self.assertRaisesRegex(NoEncontrado, "reserva inexistente o ajena"):
            s.cancelar.ejecutar(IdReserva("R-0099"), ANA)
        s.cancelar.ejecutar(v.id, ANA)
        with self.assertRaisesRegex(Rechazado, "reserva ya cancelada, completada o iniciada"):
            s.cancelar.ejecutar(v.id, ANA)

    def test_cancelar_reintenta_ante_conflicto_de_version(self):
        s = sistema_nuevo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        original = s.repo.guardar
        llamadas = []

        def guardar_con_un_conflicto(cal):
            llamadas.append(1)
            if len(llamadas) == 1:
                otro = s.repo.obtener(cal.recurso, cal.fecha)          # otra instancia reserva la mitad B
                otro.reservar(IdReserva("R-0500"), MITAD_B, BETO, F18, ("B",), CreadorReservaRegular(False))
                original(otro)
            return original(cal)

        s.repo.guardar = guardar_con_un_conflicto
        self.assertIs(s.cancelar.ejecutar(v.id, ANA), Desenlace.CANCELACION_A_TIEMPO)
        cal = s.repo.obtener(CAL_PRINCIPAL, MARTES)
        self.assertEqual({str(r.id): r.estado for r in cal.reservas},
                         {"R-0001": EstadoReserva.CANCELADA, "R-0500": EstadoReserva.PENDIENTE})
        self.assertEqual(len(mensajes(s, "desenlaces")), 1)

    def test_no_show_registra_falta_y_suspende(self):
        s = sistema_nuevo()
        s.reloj.ajustar(datetime(2026, 12, 8, 8))
        for i, h in enumerate((9, 11, 13)):
            franja = Franja(MARTES, time(h), 60)
            recurso = (SALA, IdRecurso("sala-202"), IdRecurso("sala-101"))[i]
            v = s.recurso.ejecutar(EMA, recurso, franja)
            s.reloj.ajustar(datetime(2026, 12, 8, h - 1, 30))
            self.assertIs(s.cancelar.ejecutar(v.id, EMA), Desenlace.NO_SHOW)
        ema = s.solicitantes.obtener(EMA)
        self.assertEqual(len(ema.fechas_no_show), 3)
        self.assertTrue(ema.esta_suspendido(s.reloj.ahora()))
        self.assertTrue(any("suspendid" in a["mensaje"] for a in mensajes(s, "avisos")))

    def test_cancelar_ofrece_a_la_lista_de_espera(self):
        s = sistema_nuevo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        lista = ListaDeEspera(CAL_PRINCIPAL, ("A",), F18, MITAD_A)
        lista.anotar(BETO, franja_libre=False)
        s.listas.guardar(lista)
        s.cancelar.ejecutar(v.id, ANA)
        self.assertEqual(s.listas.obtener(CAL_PRINCIPAL, ("A",), F18).oferta_abierta.titular, BETO)


class PruebasAnularEHistorial(unittest.TestCase):
    def test_anular_y_historial(self):
        s = sistema_nuevo()
        a = s.cancha.ejecutar(ANA, MITAD_A, F18)
        b = s.recurso.ejecutar(ANA, SALA, Franja(MARTES, time(9), 60))
        c = s.recurso.ejecutar(ANA, SALA, Franja(MARTES, time(11), 60))
        mensajes(s, "avisos")
        self.assertIs(s.anular.ejecutar(a.id, "mantenimiento de la cancha"), Desenlace.ANULACION)
        self.assertEqual(mensajes(s, "desenlaces"), [{"id_reserva": "R-0001", "desenlace": "ANULACION"}])
        aviso = mensajes(s, "avisos")[0]
        self.assertIn("fue anulada por mantenimiento de la cancha", aviso["mensaje"])
        with self.assertRaises(Rechazado):
            s.anular.ejecutar(a.id, "otra vez")
        with self.assertRaises(NoEncontrado):
            s.anular.ejecutar(IdReserva("R-0099"), "x")
        s.cancelar.ejecutar(b.id, ANA)
        h = s.historial.ejecutar(ANA)
        self.assertEqual(set(h), {"pendientes", "completadas", "no_show", "anuladas", "canceladas", "en_conflicto"})
        self.assertEqual([str(v.id) for v in h["anuladas"]], ["R-0001"])
        self.assertEqual([str(v.id) for v in h["canceladas"]], [str(b.id)])
        self.assertEqual([str(v.id) for v in h["pendientes"]], [str(c.id)])
        self.assertEqual(s.historial.ejecutar(LUIS)["pendientes"], [])

    def test_consultar_una_reserva(self):
        s = sistema_nuevo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        self.assertEqual(s.historial.reserva(v.id, ANA), v)
        self.assertEqual(s.historial.reserva(v.id), v)                    # administración: sin dueño
        for quien, id in ((BETO, v.id), (ANA, IdReserva("R-0099"))):
            with self.assertRaisesRegex(NoEncontrado, "reserva inexistente o ajena"):
                s.historial.reserva(id, quien)

    def test_registrar_anulacion_publica_y_avisa(self):
        s = sistema_nuevo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        mensajes(s, "avisos")
        s.anular.registrar_anulacion(v, "torneo")
        self.assertEqual(mensajes(s, "desenlaces")[0]["desenlace"], "ANULACION")
        self.assertIn("fue anulada por torneo", mensajes(s, "avisos")[0]["mensaje"])


if __name__ == "__main__":
    unittest.main()
