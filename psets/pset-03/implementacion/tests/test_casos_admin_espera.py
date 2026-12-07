"""Búsqueda, espacios, lista de espera, administración y procesos periódicos (Tarea 11)."""
import unittest
from datetime import date, datetime, time, timedelta

from casos_de_uso.administracion import (BloquearRecursos, CompletarReservasFinalizadas, GenerarReporteSemanal,
                                         GestionarConflictos, ReservarDeFormaRecurrente)
from casos_de_uso.espacios import BuscarEspaciosDisponibles, DisponibilidadEnCache, GestionarEspacios
from casos_de_uso.lista_de_espera import AceptarOferta, ExpirarOfertasVencidas, UnirseAListaDeEspera
from dominio.comun import (DatosInvalidos, Franja, IdRecurso, NoEncontrado, PagoRechazado, Rechazado, SinPermiso, SUR)
from dominio.configuracion import Configuracion
from dominio.espacios import EstadoOperativo, NivelEspacial, TipoRecurso
from dominio.lista_de_espera import EstadoOferta
from dominio.recurrente import ReservaRecurrenteBuilder
from dominio.reservas import Desenlace, EstadoReserva, PlantillaDeBloqueo
from tests.sistema_prueba import (ANA, BETO, CAL_PRINCIPAL, CAMI, CANCHA_2, DANI, F17, F18, LUIS, MARTES, MITAD_A,
                                  SALA, mensajes, sistema_nuevo)

PROYECTOR = IdRecurso("proyector-201")
LUNES = date(2026, 12, 7)


def sistema_completo(repo=None):
    s = sistema_nuevo(repo)
    s.consulta = DisponibilidadEnCache(s.espacios, s.repo, s.cache, s.bitacora)
    s.buscar = BuscarEspaciosDisponibles(s.espacios, s.consulta)
    s.gestionar = GestionarEspacios(s.espacios, s.repo, s.reloj, s.bitacora)
    s.unirse = UnirseAListaDeEspera(s.deps, s.listas)
    s.aceptar = AceptarOferta(s.deps, s.listas, s.lista_con_plazo, s.registro)
    s.expirar = ExpirarOfertasVencidas(s.lista_con_plazo, s.reloj)
    s.recurrente = ReservarDeFormaRecurrente(s.deps)
    s.bloquear = BloquearRecursos(s.deps, s.anular)
    s.conflictos = GestionarConflictos(s.deps)
    s.reporte = GenerarReporteSemanal(s.deps)
    s.completar = CompletarReservasFinalizadas(s.deps)
    return s


def avisos_de(cuerpos, quien):
    return [a["mensaje"] for a in cuerpos if a["id_destinatario"] == str(quien)]


class PruebasBusqueda(unittest.TestCase):
    def test_busqueda_por_niveles(self):
        s = sistema_completo()
        s.recurso.ejecutar(BETO, PROYECTOR, F18)
        nombres = lambda nodo, f=F18: [str(x) for x in s.buscar.ejecutar(IdRecurso(nodo), f)]
        self.assertEqual(nombres("sala-201"), ["sala-201"])
        self.assertEqual(nombres("piso-2"), ["sala-201", "sala-202"])
        self.assertEqual(nombres("biblioteca"), ["proyector-101", "sala-101", "sala-201", "sala-202"])
        campus = nombres("campus-norte")
        self.assertIn("cancha-principal-a", campus)
        self.assertNotIn("proyector-201", campus)
        self.assertNotIn("cancha-sur-1", campus)
        with self.assertRaises(NoEncontrado):
            s.buscar.ejecutar(IdRecurso("piso-9"), F18)

    def test_busqueda_respeta_horario_y_bloques(self):
        s = sistema_completo()
        a_las_22 = Franja(MARTES, time(22), 60)
        self.assertEqual(s.buscar.ejecutar(IdRecurso("campus-norte"), a_las_22), [])
        self.assertEqual(s.buscar.ejecutar(IdRecurso("campus-sur"), a_las_22), [IdRecurso("cancha-sur-1")])
        media_hora = [str(x) for x in s.buscar.ejecutar(IdRecurso("campus-norte"), Franja(MARTES, time(18, 30), 90))]
        self.assertIn("sala-201", media_hora)
        self.assertNotIn("cancha-2", media_hora)

    def test_media_cancha_ocupada_y_completa(self):
        s = sistema_completo()
        s.cancha.ejecutar(ANA, MITAD_A, F18)
        libres = [str(x) for x in s.buscar.ejecutar(IdRecurso("complejo-norte"), F18)]
        self.assertEqual(libres, ["balon-1", "cancha-2", "cancha-principal-b", "red-1"])

    def test_cache_50_consultas(self):
        s = sistema_completo()
        antes = s.repo.lecturas
        for _ in range(50):
            s.buscar.ejecutar(SALA, F18)
        self.assertEqual(s.repo.lecturas - antes, 2)  # sala-201 y proyector-201
        s.recurso.ejecutar(BETO, SALA, F18)
        self.assertNotIn(SALA, s.buscar.ejecutar(SALA, F18))
        s.reloj.avanzar(Configuracion().ttl_cache)
        antes = s.repo.lecturas
        s.buscar.ejecutar(SALA, F18)
        self.assertEqual(s.repo.lecturas - antes, 2)                  # venció el TTL: vuelve a leer


class PruebasEspacios(unittest.TestCase):
    def test_agregar_ala_y_buscar_sin_cambiar_codigo(self):  # CU-06, RNF-11
        s = sistema_completo()
        s.gestionar.agregar_agrupacion(IdRecurso("piso-2"), IdRecurso("ala-este"), "Ala este", NivelEspacial.ALA)
        s.gestionar.agregar_recurso(IdRecurso("ala-este"), IdRecurso("sala-210"), "Sala 210", TipoRecurso.SALA)
        s.gestionar.agregar_recurso(IdRecurso("sala-210"), IdRecurso("proyector-210"), "Proyector 210",
                                    TipoRecurso.PROYECTOR)
        self.assertEqual([str(x) for x in s.buscar.ejecutar(IdRecurso("ala-este"), F18)], ["proyector-210", "sala-210"])
        self.assertIs(s.gestionar.tipo_de(IdRecurso("sala-210")), TipoRecurso.SALA)
        self.assertIs(s.gestionar.tipo_de(IdRecurso("cancha-2")), TipoRecurso.CANCHA)
        s.recurso.ejecutar(ANA, IdRecurso("sala-210"), F18)
        with self.assertRaises(DatosInvalidos):
            s.gestionar.agregar_recurso(IdRecurso("piso-2"), IdRecurso("sala-201"), "Repetida", TipoRecurso.SALA)
        with self.assertRaises(DatosInvalidos):
            s.gestionar.agregar_recurso(IdRecurso("piso-2"), IdRecurso("media-x"), "Media", TipoRecurso.MEDIA_CANCHA)

    def test_mantenimiento(self):
        s = sistema_completo()
        s.gestionar.cambiar_estado(SALA, EstadoOperativo.MANTENIMIENTO)
        self.assertEqual([str(x) for x in s.buscar.ejecutar(IdRecurso("piso-2"), F18)], ["proyector-201", "sala-202"])
        with self.assertRaisesRegex(Rechazado, "no disponible"):
            s.recurso.ejecutar(ANA, SALA, F18)
        s.gestionar.cambiar_estado(SALA, EstadoOperativo.DISPONIBLE)
        s.recurso.ejecutar(ANA, SALA, F18)

    def test_baja_con_reservas_pendientes(self):
        s = sistema_completo()
        v = s.recurso.ejecutar(ANA, PROYECTOR, F18)
        with self.assertRaisesRegex(Rechazado, "primero hay que anular esas reservas"):
            s.gestionar.dar_de_baja(IdRecurso("piso-2"))
        s.cancelar.ejecutar(v.id, ANA)
        s.gestionar.dar_de_baja(IdRecurso("piso-2"))
        with self.assertRaises(NoEncontrado):
            s.espacios.arbol().nodo(IdRecurso("piso-2"))
        self.assertEqual([str(x) for x in s.buscar.ejecutar(IdRecurso("biblioteca"), F18)], ["proyector-101", "sala-101"])

    def test_baja_de_mitad_y_media_cancha_reservada(self):
        s = sistema_completo()
        s.cancha.ejecutar(ANA, MITAD_A, F18)
        with self.assertRaisesRegex(Rechazado, "primero hay que anular esas reservas"):
            s.gestionar.dar_de_baja(CAL_PRINCIPAL)
        with self.assertRaises(DatosInvalidos):
            s.gestionar.dar_de_baja(IdRecurso("cancha-principal-b"))
        s.gestionar.dar_de_baja(CANCHA_2)


class PruebasListaDeEspera(unittest.TestCase):
    def preparar(self):
        s = sistema_completo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        self.assertEqual(s.unirse.ejecutar(BETO, MITAD_A, F18), 1)
        self.assertEqual(s.unirse.ejecutar(CAMI, MITAD_A, F18), 2)
        s.cancelar.ejecutar(v.id, ANA)
        return s

    def test_unirse_rechazos(self):
        s = sistema_completo()
        with self.assertRaisesRegex(Rechazado, "puede reservarla directamente"):
            s.unirse.ejecutar(BETO, MITAD_A, F18)
        s.cancha.ejecutar(ANA, MITAD_A, F18)
        s.unirse.ejecutar(BETO, MITAD_A, F18)
        with self.assertRaisesRegex(Rechazado, "ya está en la fila"):
            s.unirse.ejecutar(BETO, MITAD_A, F18)
        self.assertEqual(s.unirse.ejecutar(CAMI, CAL_PRINCIPAL, F18), 1)   # completa: una mitad ocupada basta
        with self.assertRaisesRegex(Rechazado, "puede reservarla directamente"):
            s.unirse.ejecutar(CAMI, IdRecurso("cancha-principal-b"), F18)
        with self.assertRaisesRegex(DatosInvalidos, "bloque no permitido"):
            s.unirse.ejecutar(CAMI, MITAD_A, Franja(MARTES, time(18, 30), 60))

    def test_franjas_que_ya_empezaron(self):  # revisión final
        s = sistema_completo()
        s.cancha.ejecutar(ANA, MITAD_A, F18)
        s.reloj.ajustar(datetime(2026, 12, 8, 18, 5))
        with self.assertRaisesRegex(DatosInvalidos, "la franja ya empezó"):
            s.unirse.ejecutar(BETO, MITAD_A, F18)
        plan = ReservaRecurrenteBuilder(CANCHA_2, MARTES, time(16), 60).semanas(2).build()
        with self.assertRaisesRegex(DatosInvalidos, "la franja ya empezó"):
            s.recurrente.ejecutar(LUIS, plan)

    def test_lista_de_espera_completa(self):  # escenario 4 a nivel de casos de uso
        s = self.preparar()
        lista = s.listas.obtener(CAL_PRINCIPAL, ("A",), F18)
        self.assertEqual(lista.oferta_abierta.titular, BETO)
        s.reloj.avanzar(Configuracion().plazo_oferta)
        self.assertEqual(s.expirar.ejecutar(), 1)
        self.assertEqual(s.listas.obtener(CAL_PRINCIPAL, ("A",), F18).oferta_abierta.titular, CAMI)
        v = s.aceptar.ejecutar(CAMI, MITAD_A, F18)
        self.assertEqual((v.solicitante, v.estado), (CAMI, EstadoReserva.PENDIENTE))
        lista = s.listas.obtener(CAL_PRINCIPAL, ("A",), F18)
        self.assertEqual(lista.oferta.estado, EstadoOferta.ACEPTADA)
        avisos = mensajes(s, "avisos")
        self.assertFalse(any("Ya no está disponible" in a for a in avisos_de(avisos, CAMI)))
        self.assertTrue(any("Venció tu oferta" in a for a in avisos_de(avisos, BETO)))
        self.assertEqual(len(s.pasarela.cargos_de("tok-E-CAMI")), 1)

    def test_aceptar_minuto_16_sin_temporizador(self):  # Foco de revisión 4
        s = self.preparar()
        s.reloj.avanzar(timedelta(minutes=16))
        with self.assertRaisesRegex(Rechazado, "oferta vencida"):
            s.aceptar.ejecutar(BETO, MITAD_A, F18)
        lista = s.listas.obtener(CAL_PRINCIPAL, ("A",), F18)
        self.assertEqual((lista.oferta.titular, lista.oferta.estado), (CAMI, EstadoOferta.ABIERTA))
        self.assertTrue(any("Venció tu oferta" in a for a in avisos_de(mensajes(s, "avisos"), BETO)))
        self.assertEqual(s.pasarela.cargos_de("tok-E-BETO"), [])

    def test_aceptar_minuto_16_sin_siguiente_queda_expirada(self):
        s = sistema_completo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        s.unirse.ejecutar(BETO, MITAD_A, F18)
        s.cancelar.ejecutar(v.id, ANA)
        s.reloj.avanzar(timedelta(minutes=16))
        with self.assertRaisesRegex(Rechazado, "oferta vencida"):
            s.aceptar.ejecutar(BETO, MITAD_A, F18)
        lista = s.listas.obtener(CAL_PRINCIPAL, ("A",), F18)
        self.assertEqual((lista.oferta.titular, lista.oferta.estado), (BETO, EstadoOferta.EXPIRADA))

    def test_aceptar_sin_oferta(self):
        s = self.preparar()
        with self.assertRaisesRegex(Rechazado, "no tienes una oferta"):
            s.aceptar.ejecutar(CAMI, MITAD_A, F18)
        with self.assertRaisesRegex(Rechazado, "no tienes una oferta"):
            s.aceptar.ejecutar(BETO, CAL_PRINCIPAL, F18)

    def test_aceptar_sin_cupo_pierde_y_ofrece_al_siguiente(self):
        s = self.preparar()
        for h in (8, 10):
            s.cancha.ejecutar(BETO, MITAD_A, Franja(MARTES, time(h), 60))
        with self.assertRaisesRegex(Rechazado, "límite diario alcanzado"):
            s.aceptar.ejecutar(BETO, MITAD_A, F18)
        lista = s.listas.obtener(CAL_PRINCIPAL, ("A",), F18)
        self.assertEqual((lista.oferta.titular, lista.oferta.estado), (CAMI, EstadoOferta.ABIERTA))

    def test_aceptar_con_rechazo_al_registrar(self):
        s = self.preparar()
        original = s.registro.registrar

        def llenar_cupo_y_registrar(quien, recurso, franja, creador, caso="CU-01"):
            if caso == "CU-13":
                for h in (8, 10):
                    original(quien, recurso, Franja(MARTES, time(h), 60), creador, "CU-01")
            return original(quien, recurso, franja, creador, caso)

        s.registro.registrar = llenar_cupo_y_registrar
        with self.assertRaisesRegex(Rechazado, "límite diario alcanzado"):
            s.aceptar.ejecutar(BETO, MITAD_A, F18)
        lista = s.listas.obtener(CAL_PRINCIPAL, ("A",), F18)
        self.assertEqual((lista.oferta.titular, lista.oferta.estado), (CAMI, EstadoOferta.ABIERTA))

    def test_aceptar_con_cobro_rechazado_pierde_y_ofrece_al_siguiente(self):  # CU-13 5a
        s = self.preparar()
        s.pasarela.rechazar_token("tok-E-BETO")
        with self.assertRaisesRegex(PagoRechazado, "cobro rechazado"):
            s.aceptar.ejecutar(BETO, MITAD_A, F18)
        lista = s.listas.obtener(CAL_PRINCIPAL, ("A",), F18)
        self.assertEqual((lista.oferta.titular, lista.oferta.estado), (CAMI, EstadoOferta.ABIERTA))
        self.assertEqual([v for v in s.repo.obtener(CAL_PRINCIPAL, MARTES).reservas if v.solicitante == BETO], [])

    def test_suspendido_en_la_fila_no_recibe_la_oferta(self):  # CU-14 paso 4
        s = sistema_completo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        s.unirse.ejecutar(BETO, MITAD_A, F18)
        s.unirse.ejecutar(CAMI, MITAD_A, F18)
        beto = s.solicitantes.obtener(BETO)
        for d in (1, 2, 3):
            beto.registrar_no_show(datetime(2026, 12, d, 10))
        s.solicitantes.guardar(beto)
        s.cancelar.ejecutar(v.id, ANA)
        self.assertEqual(s.listas.obtener(CAL_PRINCIPAL, ("A",), F18).oferta_abierta.titular, CAMI)
        self.assertTrue(any("estás suspendido" in a for a in avisos_de(mensajes(s, "avisos"), BETO)))

    def test_aceptar_suspendido_pierde(self):
        s = self.preparar()
        beto = s.solicitantes.obtener(BETO)
        for d in (1, 2, 3):
            beto.registrar_no_show(datetime(2026, 12, d, 10))
        s.solicitantes.guardar(beto)
        with self.assertRaisesRegex(Rechazado, "solicitante suspendido"):
            s.aceptar.ejecutar(BETO, MITAD_A, F18)
        self.assertEqual(s.listas.obtener(CAL_PRINCIPAL, ("A",), F18).oferta_abierta.titular, CAMI)


class PruebasAdministracion(unittest.TestCase):
    def test_bloqueo_anula_avisa_y_no_ofrece(self):
        s = sistema_completo()
        llamadas = []
        original = s.anular.registrar_anulacion
        s.anular.registrar_anulacion = lambda v, m: (llamadas.append((v.id, m)), original(v, m))
        v = s.cancha.ejecutar(ANA, MITAD_A, F18)
        s.unirse.ejecutar(BETO, MITAD_A, F18)
        mensajes(s, "avisos")
        plantilla = PlantillaDeBloqueo("Torneo interfacultades", time(18), 60, ("redes",))
        anuladas = s.bloquear.ejecutar(plantilla, [CAL_PRINCIPAL, CANCHA_2], [MARTES])
        self.assertEqual([(str(x.id), x.estado) for x in anuladas], [(str(v.id), EstadoReserva.ANULADA)])
        self.assertEqual(llamadas, [(v.id, "Torneo interfacultades")])
        self.assertEqual(mensajes(s, "desenlaces"), [{"id_reserva": str(v.id), "desenlace": "ANULACION"}])
        avisos = mensajes(s, "avisos")
        self.assertEqual(len(avisos), 1)
        self.assertIn("fue anulada por Torneo interfacultades", avisos[0]["mensaje"])
        self.assertIsNone(s.listas.obtener(CAL_PRINCIPAL, ("A",), F18).oferta)
        self.assertEqual(s.buscar.ejecutar(IdRecurso("complejo-norte"), F18),
                         [IdRecurso("balon-1"), IdRecurso("red-1")])
        self.assertEqual(len(s.repo.obtener(CANCHA_2, MARTES).bloqueos), 1)

    def test_recurrente_todo_o_nada(self):
        s = sistema_completo()
        tercera = MARTES + timedelta(weeks=2)
        s.cancha.ejecutar(CAMI, CANCHA_2, Franja(tercera, time(16), 60))
        plan = ReservaRecurrenteBuilder(CANCHA_2, MARTES, time(16), 60).semanas(3).equipo(IdRecurso("balon-1")).build()
        with self.assertRaisesRegex(Rechazado, "semana 3: no disponible"):
            s.recurrente.ejecutar(LUIS, plan)
        self.assertEqual(s.repo.reservas_de(LUIS), [])
        self.assertIsNone(s.repo.obtener(CANCHA_2, MARTES))
        with self.assertRaises(SinPermiso):
            s.recurrente.ejecutar(ANA, plan)

    def test_recurrente_con_equipo(self):
        s = sistema_completo()
        plan = (ReservaRecurrenteBuilder(CANCHA_2, MARTES, time(16), 60).semanas(3)
                .equipo(IdRecurso("balon-1")).notas("entrenamiento").build())
        vistas = s.recurrente.ejecutar(LUIS, plan)
        self.assertEqual([(str(v.recurso), v.franja.fecha) for v in vistas],
                         [(r, MARTES + timedelta(weeks=k)) for k in range(3) for r in ("cancha-2", "balon-1")])
        self.assertTrue(all(v.tipo == "equipo oficial" and v.estado is EstadoReserva.PENDIENTE for v in vistas))
        self.assertEqual(len(s.repo.reservas_de(LUIS)), 6)
        self.assertEqual(len(avisos_de(mensajes(s, "avisos"), LUIS)), 1)
        self.assertNotIn(CANCHA_2, s.buscar.ejecutar(IdRecurso("complejo-norte"), Franja(MARTES, time(16), 60)))

    def test_conflicto_resuelto(self):
        s = sistema_completo()
        a = s.cancha.ejecutar(ANA, CANCHA_2, F17)
        c = s.cancha.ejecutar(LUIS, CANCHA_2, F17)
        mensajes(s, "avisos")
        self.assertEqual([x.id for x in s.conflictos.pendientes(MARTES, MARTES)], [c.id])
        anuladas = s.conflictos.resolver(c.id)
        self.assertEqual([x.id for x in anuladas], [a.id])
        cal = s.repo.obtener(CANCHA_2, MARTES)
        self.assertEqual((cal.reserva(a.id).estado, cal.reserva(c.id).estado),
                         (EstadoReserva.ANULADA, EstadoReserva.PENDIENTE))
        self.assertEqual(mensajes(s, "desenlaces"), [{"id_reserva": str(a.id), "desenlace": "ANULACION"}])
        avisos = mensajes(s, "avisos")
        self.assertEqual((len(avisos_de(avisos, ANA)), len(avisos_de(avisos, LUIS))), (1, 1))
        self.assertEqual(s.conflictos.pendientes(MARTES, MARTES), [])
        with self.assertRaises(NoEncontrado):
            s.conflictos.resolver(c.id)

    def test_reporte_semanal(self):
        s = sistema_completo()
        s.cancha.ejecutar(DANI, IdRecurso("cancha-sur-1"), Franja(MARTES, time(16), 60))
        r = s.reporte.ejecutar(SUR, LUNES)
        self.assertEqual((r["sede"], r["desde"], r["hasta"]), ("Sur", "2026-12-07", "2026-12-13"))
        self.assertEqual(r["por_tipo"], {"cancha": {"horas_ocupadas": 1.0, "horas_disponibles": 112,
                                                    "porcentaje": round(1 / (16 * 7) * 100, 1)}})
        fuera = s.reporte.ejecutar(SUR, LUNES + timedelta(weeks=1))
        self.assertEqual(fuera["por_tipo"]["cancha"]["horas_ocupadas"], 0)

    def test_reporte_no_cuenta_la_franja_que_libero_un_no_show(self):
        s = sistema_completo()
        sur, f16 = IdRecurso("cancha-sur-1"), Franja(MARTES, time(16), 60)
        horas = lambda: s.reporte.ejecutar(SUR, LUNES)["por_tipo"]["cancha"]["horas_ocupadas"]
        v = s.cancha.ejecutar(DANI, sur, f16)
        s.reloj.ajustar(datetime(2026, 12, 8, 15))
        self.assertIs(s.cancelar.ejecutar(v.id, DANI), Desenlace.NO_SHOW)
        self.assertEqual(horas(), 0)
        s.cancha.ejecutar(ANA, sur, f16)
        self.assertEqual(horas(), 1.0)

    def test_completar_no_libera(self):
        s = sistema_completo()
        v = s.cancha.ejecutar(ANA, MITAD_A, F17)
        s.unirse.ejecutar(BETO, MITAD_A, F17)
        invalidaciones = s.cache.invalidaciones
        s.reloj.ajustar(datetime(2026, 12, 8, 18))
        self.assertEqual(s.completar.ejecutar(), 1)
        self.assertEqual(s.completar.ejecutar(), 0)
        self.assertIs(s.repo.calendario_de_reserva(v.id).reserva(v.id).estado, EstadoReserva.COMPLETADA)
        self.assertEqual(mensajes(s, "desenlaces"), [{"id_reserva": str(v.id), "desenlace": "COMPLETADA"}])
        self.assertIsNone(s.listas.obtener(CAL_PRINCIPAL, ("A",), F17).oferta)
        self.assertEqual(s.cache.invalidaciones, invalidaciones)


if __name__ == "__main__":
    unittest.main()
