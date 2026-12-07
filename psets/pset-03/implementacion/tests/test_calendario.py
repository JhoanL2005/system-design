"""Agregado CalendarioDelRecurso, reservas, políticas y eventos (Tarea 3)."""
import json
import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import date, datetime, time

from dominio.comun import (DatosInvalidos, Franja, IdRecurso, IdReserva, IdSolicitante, NoEncontrado, NORTE,
                           Rechazado)
from dominio.configuracion import Configuracion
from dominio.politicas import (AnulacionAdministrativa, CancelacionCapitan, CancelacionEstudiante,
                               PrioridadAntesDeHoraLimite, ResultadoCancelacion, SinPrioridad)
from dominio.reservas import (AvisoSolicitado, BloqueoAplicado, CalendarioDelRecurso, CreadorReservaEquipoOficial,
                              CreadorReservaRegular, Desenlace, DesenlaceDeReserva, EstadoReserva, FranjaLiberada,
                              FranjaOcupada, ObservadorDeCalendario, PlantillaDeBloqueo)

MARTES = date(2026, 12, 8)
F18 = Franja(MARTES, time(18), 60)
F17 = Franja(MARTES, time(17), 60)
CANCHA = IdRecurso("cancha-principal")
MITAD_A, MITAD_B = IdRecurso("cancha-principal-a"), IdRecurso("cancha-principal-b")
SALA = IdRecurso("sala-201")
ANA, BETO, LUIS = IdSolicitante("E-ANA"), IdSolicitante("E-BETO"), IdSolicitante("C-LUIS")
REG = CreadorReservaRegular(True)
OFICIAL = CreadorReservaEquipoOficial()


def cal_cancha():
    c = Configuracion()
    return CalendarioDelRecurso(CANCHA, MARTES, ("A", "B"), c.bloques_horas, c.horario_de(NORTE))


def cal_sala():
    c = Configuracion()
    return CalendarioDelRecurso(SALA, MARTES, ("U",), c.bloques_sala, c.horario_de(NORTE))


class Grabadora(ObservadorDeCalendario):
    def __init__(self):
        self.eventos = []

    def al_ocuparse(self, e):
        self.eventos.append(e)

    def al_liberarse(self, e):
        self.eventos.append(e)


class PruebasPoliticas(unittest.TestCase):
    def test_ventanas(self):
        inicio = datetime(2026, 12, 8, 18)
        self.assertIs(CancelacionEstudiante().evaluar_penalidad(datetime(2026, 12, 8, 16), inicio), ResultadoCancelacion.ESTANDAR)
        self.assertIs(CancelacionEstudiante().evaluar_penalidad(datetime(2026, 12, 8, 16, 1), inicio), ResultadoCancelacion.NO_SHOW)
        self.assertIs(CancelacionCapitan().evaluar_penalidad(datetime(2026, 12, 7, 19), inicio), ResultadoCancelacion.NO_SHOW)
        self.assertIs(AnulacionAdministrativa().evaluar_penalidad(datetime(2026, 12, 8, 17, 59), inicio), ResultadoCancelacion.ESTANDAR)

    def test_prioridad(self):
        self.assertTrue(PrioridadAntesDeHoraLimite().tiene_prioridad(datetime(2026, 12, 8, 17)))
        self.assertFalse(PrioridadAntesDeHoraLimite().tiene_prioridad(datetime(2026, 12, 8, 18)))
        self.assertFalse(SinPrioridad().tiene_prioridad(datetime(2026, 12, 8, 7)))


class PruebasCalendario(unittest.TestCase):
    def test_tercera_reserva_rechazada_sin_cambios(self):
        c = cal_sala()
        reg = CreadorReservaRegular(False)
        for i, h in enumerate((9, 11)):
            c.reservar(IdReserva(f"R-{i}"), SALA, ANA, Franja(MARTES, time(h), 60), ("U",), reg)
        antes = c.instantanea()
        with self.assertRaisesRegex(Rechazado, "límite diario alcanzado"):
            c.reservar(IdReserva("R-9"), SALA, ANA, Franja(MARTES, time(15), 60), ("U",), reg)
        self.assertEqual(c.instantanea(), antes)

    def test_completa_rechazada_si_una_mitad_ocupada(self):
        c = cal_cancha()
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        antes = c.instantanea()
        with self.assertRaisesRegex(Rechazado, "no disponible"):
            c.reservar(IdReserva("R-2"), CANCHA, BETO, F18, ("A", "B"), REG)
        self.assertEqual(c.instantanea(), antes)
        c.reservar(IdReserva("R-3"), MITAD_B, BETO, F18, ("B",), REG)
        self.assertFalse(c.esta_libre(F18, ("B",)))

    def test_completa_cuenta_en_cada_mitad(self):
        c = cal_cancha()
        c.reservar(IdReserva("R-1"), CANCHA, ANA, Franja(MARTES, time(8), 60), ("A", "B"), REG)
        c.reservar(IdReserva("R-2"), MITAD_A, ANA, Franja(MARTES, time(10), 60), ("A",), REG)
        self.assertFalse(c.cupo_disponible(ANA, ("A",)))
        self.assertTrue(c.cupo_disponible(ANA, ("B",)))
        with self.assertRaisesRegex(Rechazado, "límite diario alcanzado"):
            c.reservar(IdReserva("R-3"), MITAD_A, ANA, Franja(MARTES, time(12), 60), ("A",), REG)

    def test_solape_y_contiguas(self):
        c = cal_sala()
        reg = CreadorReservaRegular(False)
        c.reservar(IdReserva("R-1"), SALA, ANA, Franja(MARTES, time(18), 60), ("U",), reg)
        with self.assertRaisesRegex(Rechazado, "no disponible"):
            c.reservar(IdReserva("R-2"), SALA, BETO, Franja(MARTES, time(18, 30), 60), ("U",), reg)
        c.reservar(IdReserva("R-3"), SALA, BETO, Franja(MARTES, time(19), 60), ("U",), reg)

    def test_bloques_y_horario(self):
        c = cal_sala()
        reg = CreadorReservaRegular(False)
        c.reservar(IdReserva("R-1"), SALA, ANA, Franja(MARTES, time(18, 30), 90), ("U",), reg)
        for franja in (Franja(MARTES, time(15, 15), 60), Franja(MARTES, time(15), 45)):
            with self.assertRaisesRegex(DatosInvalidos, "bloque no permitido"):
                c.reservar(IdReserva("R-2"), SALA, BETO, franja, ("U",), reg)
        with self.assertRaisesRegex(DatosInvalidos, "fuera del horario de la sede"):
            cal_cancha().reservar(IdReserva("R-3"), CANCHA, ANA, Franja(MARTES, time(22), 60), ("A", "B"), REG)
        with self.assertRaises(DatosInvalidos):
            c.reservar(IdReserva("R-4"), SALA, ANA, Franja(date(2026, 12, 9), time(9), 60), ("U",), reg)
        with self.assertRaises(DatosInvalidos):
            c.reservar(IdReserva("R-5"), SALA, ANA, Franja(MARTES, time(9), 60), ("A",), reg)

    def test_eventos_solo_al_avisar_y_nunca_al_rechazar(self):
        c = cal_cancha()
        obs = Grabadora()
        c.suscribir("ocupada", obs)
        c.suscribir("liberada", obs)
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        self.assertEqual(obs.eventos, [])
        c.avisar_pendientes()
        self.assertEqual(obs.eventos, [FranjaOcupada(CANCHA, ("A",), F18, ANA)])
        with self.assertRaises(Rechazado):
            c.reservar(IdReserva("R-2"), MITAD_A, BETO, F18, ("A",), REG)
        c.avisar_pendientes()
        self.assertEqual(len(obs.eventos), 1)

    def test_suscripcion_por_evento(self):
        c = cal_cancha()
        solo_liberada = Grabadora()
        c.suscribir("liberada", solo_liberada)
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        c.avisar_pendientes()
        self.assertEqual(solo_liberada.eventos, [])
        with self.assertRaises(DatosInvalidos):
            c.suscribir("otra", solo_liberada)

    def test_cancelar_no_show_y_borde_de_dos_horas(self):
        c = cal_cancha()
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        c.reservar(IdReserva("R-2"), MITAD_B, ANA, F18, ("B",), REG)
        self.assertIs(c.cancelar(IdReserva("R-1"), ANA, datetime(2026, 12, 8, 16)), Desenlace.CANCELACION_A_TIEMPO)
        self.assertIs(c.cancelar(IdReserva("R-2"), ANA, datetime(2026, 12, 8, 16, 1)), Desenlace.NO_SHOW)
        self.assertEqual([r.estado for r in c.reservas], [EstadoReserva.CANCELADA, EstadoReserva.NO_SHOW])
        self.assertTrue(c.esta_libre(F18, ("A", "B")))

    def test_cancelar_emite_liberada(self):
        c = cal_cancha()
        obs = Grabadora()
        c.suscribir("liberada", obs)
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        c.avisar_pendientes()
        c.cancelar(IdReserva("R-1"), ANA, datetime(2026, 12, 7, 9))
        c.avisar_pendientes()
        self.assertEqual(obs.eventos, [FranjaLiberada(CANCHA, ("A",), F18)])

    def test_cancelar_ajena_o_dos_veces(self):
        c = cal_cancha()
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        with self.assertRaisesRegex(NoEncontrado, "reserva inexistente o ajena"):
            c.cancelar(IdReserva("R-1"), BETO, datetime(2026, 12, 7, 9))
        with self.assertRaisesRegex(NoEncontrado, "reserva inexistente o ajena"):
            c.cancelar(IdReserva("R-9"), ANA, datetime(2026, 12, 7, 9))
        c.cancelar(IdReserva("R-1"), ANA, datetime(2026, 12, 7, 9))
        antes = c.instantanea()
        with self.assertRaisesRegex(Rechazado, "reserva ya cancelada, completada o iniciada"):
            c.cancelar(IdReserva("R-1"), ANA, datetime(2026, 12, 7, 9))
        self.assertEqual(c.instantanea(), antes)

    def test_cancelar_ya_iniciada(self):
        c = cal_cancha()
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        with self.assertRaisesRegex(Rechazado, "reserva ya cancelada, completada o iniciada"):
            c.cancelar(IdReserva("R-1"), ANA, datetime(2026, 12, 8, 18, 5))

    def test_vistas_inmutables(self):
        c = cal_cancha()
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        v = c.reservas[0]
        with self.assertRaises(FrozenInstanceError):
            v.estado = EstadoReserva.CANCELADA
        self.assertIsInstance(c.reservas, tuple)
        self.assertEqual(c.reserva(IdReserva("R-1")), v)
        self.assertEqual(c.reservas_de(ANA), [v])
        self.assertTrue(v.requiere_garantia)
        self.assertEqual((v.tipo, v.recurso, v.calendario), ("regular", MITAD_A, CANCHA))

    def test_instantanea_ida_y_vuelta(self):
        c = cal_cancha()
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        c.reservar(IdReserva("R-2"), CANCHA, LUIS, Franja(MARTES, time(8), 120), ("A", "B"), OFICIAL)
        c.aplicar_bloqueo(PlantillaDeBloqueo("Torneo", time(20), 60, ("redes",)).clonar(MARTES, ("A", "B")))
        datos = c.instantanea()
        json.dumps(datos)
        copia = CalendarioDelRecurso.restaurar(datos)
        self.assertEqual(copia.instantanea(), datos)
        self.assertEqual(copia.reservas, c.reservas)
        self.assertEqual(CalendarioDelRecurso.restaurar({**datos, "version": 4}).version, 4)

    def test_capitan_reserva_equipo_oficial(self):
        c = cal_cancha()
        v = c.reservar(IdReserva("R-1"), CANCHA, LUIS, F18, ("A", "B"), OFICIAL)
        self.assertEqual((v.tipo, v.requiere_garantia), ("equipo oficial", False))
        self.assertIs(c.cancelar(IdReserva("R-1"), LUIS, datetime(2026, 12, 7, 19)), Desenlace.NO_SHOW)

    def test_bloqueo_anula_sin_liberar(self):
        c = cal_cancha()
        obs = Grabadora()
        c.suscribir("ocupada", obs)
        c.suscribir("liberada", obs)
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        c.avisar_pendientes()
        obs.eventos.clear()
        anuladas = c.aplicar_bloqueo(PlantillaDeBloqueo("Torneo", time(18), 60, ("redes",)).clonar(MARTES, ("A", "B")))
        self.assertEqual([str(v.id) for v in anuladas], ["R-1"])
        self.assertIs(c.reserva(IdReserva("R-1")).estado, EstadoReserva.ANULADA)
        c.avisar_pendientes()
        self.assertEqual(obs.eventos, [FranjaOcupada(CANCHA, ("A", "B"), F18, None)])
        with self.assertRaisesRegex(Rechazado, "no disponible"):
            c.reservar(IdReserva("R-2"), MITAD_B, BETO, F18, ("B",), REG)

    def test_anular_libera(self):
        c = cal_cancha()
        obs = Grabadora()
        c.suscribir("liberada", obs)
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F18, ("A",), REG)
        self.assertIs(c.anular(IdReserva("R-1"), "mantenimiento"), Desenlace.ANULACION)
        c.avisar_pendientes()
        self.assertEqual(obs.eventos, [FranjaLiberada(CANCHA, ("A",), F18)])
        with self.assertRaises(Rechazado):
            c.anular(IdReserva("R-1"), "otra vez")

    def test_completar_sin_eventos(self):
        c = cal_cancha()
        obs = Grabadora()
        c.suscribir("ocupada", obs)
        c.suscribir("liberada", obs)
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F17, ("A",), REG)
        c.reservar(IdReserva("R-2"), MITAD_A, BETO, F18, ("A",), REG)
        c.avisar_pendientes()
        obs.eventos.clear()
        completadas = c.completar_finalizadas(datetime(2026, 12, 8, 18))
        self.assertEqual([str(v.id) for v in completadas], ["R-1"])
        c.avisar_pendientes()
        self.assertEqual(obs.eventos, [])

    def test_conflicto_de_prioridad(self):
        c = cal_cancha()
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F17, ("A",), REG)
        v = c.registrar_conflicto(IdReserva("R-2"), MITAD_A, LUIS, F17, ("A",), OFICIAL)
        self.assertIs(v.estado, EstadoReserva.EN_CONFLICTO)
        self.assertFalse(c.esta_libre(F17, ("A",)))
        anuladas = c.resolver_conflicto(IdReserva("R-2"))
        self.assertEqual([str(x.id) for x in anuladas], ["R-1"])
        self.assertIs(c.reserva(IdReserva("R-1")).estado, EstadoReserva.ANULADA)
        self.assertIs(c.reserva(IdReserva("R-2")).estado, EstadoReserva.PENDIENTE)

    def test_conflicto_completa_con_una_mitad_ocupada(self):
        c = cal_cancha()
        obs = Grabadora()
        c.suscribir("ocupada", obs)
        c.reservar(IdReserva("R-1"), MITAD_A, ANA, F17, ("A",), REG)
        c.avisar_pendientes()
        obs.eventos.clear()
        c.registrar_conflicto(IdReserva("R-2"), CANCHA, LUIS, F17, ("A", "B"), OFICIAL)
        c.avisar_pendientes()
        self.assertEqual(obs.eventos, [])
        self.assertTrue(c.esta_libre(F17, ("B",)))
        c.resolver_conflicto(IdReserva("R-2"))
        self.assertFalse(c.esta_libre(F17, ("B",)))
        c.avisar_pendientes()
        self.assertEqual(obs.eventos, [FranjaOcupada(CANCHA, ("A", "B"), F17, LUIS)])

    def test_conflicto_contra_bloqueo_rechazado(self):
        c = cal_cancha()
        c.aplicar_bloqueo(PlantillaDeBloqueo("Mantenimiento", time(17), 60, ()).clonar(MARTES, ("A",)))
        antes = c.instantanea()
        with self.assertRaisesRegex(Rechazado, "no disponible"):
            c.registrar_conflicto(IdReserva("R-2"), CANCHA, LUIS, F17, ("A", "B"), OFICIAL)
        self.assertEqual(c.instantanea(), antes)

    def test_limite_cuenta_no_show_y_no_cancelada(self):
        c = cal_sala()
        reg = CreadorReservaRegular(False)
        c.reservar(IdReserva("R-1"), SALA, ANA, Franja(MARTES, time(9), 60), ("U",), reg)
        c.reservar(IdReserva("R-2"), SALA, ANA, Franja(MARTES, time(11), 60), ("U",), reg)
        c.cancelar(IdReserva("R-1"), ANA, datetime(2026, 12, 8, 8, 30))   # No-Show: sigue contando
        self.assertFalse(c.cupo_disponible(ANA, ("U",)))
        c.cancelar(IdReserva("R-2"), ANA, datetime(2026, 12, 8, 6))       # a tiempo: deja de contar
        self.assertTrue(c.cupo_disponible(ANA, ("U",)))

    def test_plantilla_no_cambia_al_modificar_bloqueo(self):
        p = PlantillaDeBloqueo("Torneo", time(18), 60, ("redes",))
        b = p.clonar(MARTES, ("A", "B"))
        self.assertEqual(b, BloqueoAplicado("Torneo", F18, ("A", "B"), ("redes",)))
        replace(b, equipo=("conos",))
        self.assertEqual(p.equipo, ("redes",))
        self.assertEqual(b.equipo, ("redes",))


class PruebasLenguajePublicado(unittest.TestCase):
    def test_mensajes(self):
        d = DesenlaceDeReserva(IdReserva("R-0001"), Desenlace.NO_SHOW)
        self.assertEqual(d.a_mensaje(), {"id_reserva": "R-0001", "desenlace": "NO_SHOW"})
        self.assertEqual(DesenlaceDeReserva.desde_mensaje(d.a_mensaje()), d)
        a = AvisoSolicitado(ANA, NORTE, "hola")
        self.assertEqual(a.a_mensaje(), {"id_destinatario": "E-ANA", "sede": "Norte", "mensaje": "hola"})
        self.assertEqual(AvisoSolicitado.desde_mensaje(a.a_mensaje()), a)


if __name__ == "__main__":
    unittest.main()
