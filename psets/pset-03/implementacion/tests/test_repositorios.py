"""Puertos y repositorios: el mismo contrato para el repositorio en memoria y el de SQLite (Tarea 7)."""
import os
import tempfile
import threading
import unittest
from datetime import date, datetime, time

from adaptadores.datos_iniciales import crear_arbol_inicial
from adaptadores.repositorio_memoria import (EspaciosEnMemoria, GarantiasEnMemoria, ListasDeEsperaEnMemoria,
                                             RepositorioEnMemoria, SolicitantesEnMemoria, TitularesEnMemoria)
from adaptadores.repositorio_sqlite import RepositorioSQLite
from casos_de_uso.puertos import ConflictoDeVersion, RepositorioDeReservas
from dominio.comun import (Dinero, Franja, IdGarantia, IdRecurso, IdReserva, IdSolicitante, IdTitular, NoEncontrado,
                           NORTE)
from dominio.configuracion import Configuracion
from dominio.espacios import EstadoOperativo
from dominio.lista_de_espera import ListaDeEspera
from dominio.pagos import Garantia, TarjetaRegistrada, Titular
from dominio.reservas import (CalendarioDelRecurso, CreadorReservaRegular, FranjaOcupada, ObservadorDeCalendario)
from dominio.solicitantes import Capitan, Estudiante

MARTES, MIERCOLES = date(2026, 12, 8), date(2026, 12, 9)
CAL = IdRecurso("cancha-2")
OTRO = IdRecurso("cancha-sur-1")
ANA, BETO = IdSolicitante("E-ANA"), IdSolicitante("E-BETO")
F18 = Franja(MARTES, time(18), 60)
REG = CreadorReservaRegular(True)


def calendario_vacio(recurso=CAL, fecha=MARTES):
    c = Configuracion()
    return CalendarioDelRecurso(recurso, fecha, ("U",), c.bloques_horas, c.horario_de(NORTE))


class Grabadora(ObservadorDeCalendario):
    def __init__(self):
        self.eventos = []

    def al_ocuparse(self, e):
        self.eventos.append(e)

    def al_liberarse(self, e):
        self.eventos.append(e)


class ContratoRepositorio:
    def nuevo(self) -> RepositorioDeReservas:
        raise NotImplementedError

    def con_calendario(self):
        r = self.nuevo()
        r.guardar(calendario_vacio())
        return r

    def reservar(self, cal, id, solicitante, franja=F18):
        return cal.reservar(IdReserva(id), cal.recurso, solicitante, franja, ("U",), REG)

    def test_guardar_y_version(self):
        r = self.nuevo()
        self.assertIsNone(r.obtener(CAL, MARTES))
        c = calendario_vacio()
        self.assertEqual(r.guardar(c), 1)
        leido = r.obtener(CAL, MARTES)
        self.assertEqual(leido.version, 1)
        self.reservar(leido, "R-0001", ANA)
        self.assertEqual(r.guardar(leido), 2)
        self.assertEqual(r.obtener(CAL, MARTES).version, 2)
        self.assertEqual(len(r.obtener(CAL, MARTES).reservas), 1)

    def test_lectura_es_copia(self):
        r = self.con_calendario()
        a = r.obtener(CAL, MARTES)
        self.assertIsNot(a, r.obtener(CAL, MARTES))
        self.reservar(a, "R-0001", ANA)
        self.assertEqual(r.obtener(CAL, MARTES).reservas, ())

    def test_conflicto_de_version(self):
        r = self.con_calendario()
        a, b = r.obtener(CAL, MARTES), r.obtener(CAL, MARTES)
        self.reservar(a, "R-0001", ANA)
        r.guardar(a)
        self.reservar(b, "R-0002", BETO)
        with self.assertRaises(ConflictoDeVersion):
            r.guardar(b)
        self.assertEqual([str(v.solicitante) for v in r.obtener(CAL, MARTES).reservas], ["E-ANA"])
        with self.assertRaises(ConflictoDeVersion):
            r.guardar(calendario_vacio())                                    # versión 0 sobre uno existente

    def test_guardar_todos_es_atomico(self):
        r = self.con_calendario()
        viejo = r.obtener(CAL, MARTES)
        actual = r.obtener(CAL, MARTES)
        self.reservar(actual, "R-0001", ANA)
        r.guardar(actual)
        self.reservar(viejo, "R-0002", BETO)
        nuevo = calendario_vacio(CAL, MIERCOLES)
        self.reservar(nuevo, "R-0003", BETO, Franja(MIERCOLES, time(18), 60))
        with self.assertRaises(ConflictoDeVersion):
            r.guardar_todos([nuevo, viejo])
        self.assertIsNone(r.obtener(CAL, MIERCOLES))
        self.assertIsNone(r.calendario_de_reserva(IdReserva("R-0003")))
        self.assertEqual(len(r.obtener(CAL, MARTES).reservas), 1)
        otro = calendario_vacio(OTRO, MARTES)
        r.guardar_todos([nuevo, otro])
        self.assertEqual((r.obtener(CAL, MIERCOLES).version, r.obtener(OTRO, MARTES).version), (1, 1))

    def test_indices_y_secuencia(self):
        r = self.con_calendario()
        self.assertEqual([str(r.nuevo_id()) for _ in range(2)], ["R-0001", "R-0002"])
        c = r.obtener(CAL, MARTES)
        self.reservar(c, "R-0001", ANA)
        self.reservar(c, "R-0002", BETO, Franja(MARTES, time(9), 60))
        r.guardar(c)
        d = calendario_vacio(OTRO, MIERCOLES)
        d.reservar(IdReserva("R-0003"), OTRO, ANA, Franja(MIERCOLES, time(9), 60), ("U",), REG)
        r.guardar(d)
        self.assertEqual(r.calendario_de_reserva(IdReserva("R-0002")).recurso, CAL)
        self.assertEqual(r.calendario_de_reserva(IdReserva("R-0003")).fecha, MIERCOLES)
        self.assertIsNone(r.calendario_de_reserva(IdReserva("R-0099")))
        self.assertEqual([str(v.id) for v in r.reservas_de(ANA)], ["R-0001", "R-0003"])
        self.assertEqual([str(v.id) for v in r.reservas_de(IdSolicitante("E-EMA"))], [])
        self.assertEqual(str(r.nuevo_id()), "R-0003")

    def test_observadores_y_lecturas(self):
        r = self.con_calendario()
        g = Grabadora()
        r.suscribir("ocupada", g)
        antes = r.lecturas
        c = r.obtener(CAL, MARTES)
        self.reservar(c, "R-0001", ANA)
        r.guardar(c)
        self.assertEqual(g.eventos, [])
        c.avisar_pendientes()
        self.assertEqual(g.eventos, [FranjaOcupada(CAL, ("U",), F18, ANA)])
        r.calendario_de_reserva(IdReserva("R-0001")).avisar_pendientes()     # sin pendientes en una lectura
        self.assertEqual(len(g.eventos), 1)
        self.assertEqual(r.lecturas - antes, 2)

    def test_calendarios_entre(self):
        r = self.con_calendario()
        r.guardar(calendario_vacio(OTRO, MIERCOLES))
        r.guardar(calendario_vacio(CAL, date(2026, 12, 20)))
        self.assertEqual([(str(c.recurso), c.fecha) for c in r.calendarios_entre(MARTES, MIERCOLES)],
                         [("cancha-2", MARTES), ("cancha-sur-1", MIERCOLES)])

    def test_un_solo_guardado_gana_entre_hilos(self):
        r = self.con_calendario()
        cals = [r.obtener(CAL, MARTES) for _ in range(8)]
        for i, c in enumerate(cals):
            self.reservar(c, f"R-{i:04d}", IdSolicitante(f"E-{i}"))
        resultados = []

        def guardar(c):
            try:
                r.guardar(c)
                resultados.append("ok")
            except ConflictoDeVersion:
                resultados.append("conflicto")

        hilos = [threading.Thread(target=guardar, args=(c,)) for c in cals]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        self.assertEqual(sorted(resultados), ["conflicto"] * 7 + ["ok"])
        self.assertEqual(len(r.obtener(CAL, MARTES).reservas), 1)


class PruebasRepositorioEnMemoria(ContratoRepositorio, unittest.TestCase):
    def nuevo(self):
        return RepositorioEnMemoria()


class PruebasRepositorioSQLite(ContratoRepositorio, unittest.TestCase):
    def nuevo(self):
        return RepositorioSQLite()

    def test_no_crea_archivos(self):
        antes = set(os.listdir("."))
        RepositorioSQLite().guardar(calendario_vacio())
        self.assertEqual(set(os.listdir(".")), antes)

    def test_persistencia_en_archivo(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "reservas.db")
            r = RepositorioSQLite(ruta)
            c = calendario_vacio()
            self.reservar(c, "R-0001", ANA)
            r.guardar(c)
            r.nuevo_id()
            r.cerrar()
            otra = RepositorioSQLite(ruta)
            self.assertEqual(otra.obtener(CAL, MARTES).version, 1)
            self.assertEqual(str(otra.nuevo_id()), "R-0002")
            otra.cerrar()


class PruebasOtrosRepositorios(unittest.TestCase):
    def test_espacios_devuelve_copias(self):
        r = EspaciosEnMemoria(crear_arbol_inicial())
        a = r.arbol()
        a.recurso(IdRecurso("sala-201")).cambiar_estado(EstadoOperativo.MANTENIMIENTO)
        self.assertIs(r.arbol().recurso(IdRecurso("sala-201")).estado, EstadoOperativo.DISPONIBLE)
        r.guardar(a)
        self.assertIs(r.arbol().recurso(IdRecurso("sala-201")).estado, EstadoOperativo.MANTENIMIENTO)

    def test_listas_de_espera(self):
        r = ListasDeEsperaEnMemoria()
        self.assertIsNone(r.obtener(CAL, ("U",), F18))
        l = ListaDeEspera(CAL, ("U",), F18, CAL)
        l.anotar(ANA, franja_libre=False)
        r.guardar(l)
        leida = r.obtener(CAL, ("U",), F18)
        self.assertIsNot(leida, l)
        leida.anotar(BETO, franja_libre=False)
        self.assertEqual(r.obtener(CAL, ("U",), F18).fila, (ANA,))
        self.assertEqual([x.clave for x in r.de_calendario(CAL, MARTES)], [l.clave])
        self.assertEqual(r.de_calendario(CAL, MIERCOLES), [])
        self.assertEqual(r.con_oferta_abierta(), [])
        leida.ofrecer(datetime(2026, 12, 8, 9), Configuracion().plazo_oferta, lambda s: True)
        r.guardar(leida)
        self.assertEqual([x.oferta_abierta.titular for x in r.con_oferta_abierta()], [ANA])

    def test_solicitantes(self):
        r = SolicitantesEnMemoria([Estudiante(ANA, "Ana"), Capitan(IdSolicitante("C-LUIS"), "Luis")])
        a = r.obtener(ANA)
        a.registrar_no_show(datetime(2026, 12, 1, 10))
        self.assertEqual(r.obtener(ANA).fechas_no_show, ())
        r.guardar(a)
        self.assertEqual(len(r.obtener(ANA).fechas_no_show), 1)
        self.assertIsInstance(r.obtener(IdSolicitante("C-LUIS")), Capitan)
        with self.assertRaises(NoEncontrado):
            r.obtener(IdSolicitante("E-NADIE"))

    def test_garantias_y_titulares(self):
        r = GarantiasEnMemoria()
        self.assertIsNone(r.por_reserva(IdReserva("R-0001")))
        g = Garantia.cobrada(IdGarantia("G-R-0001"), IdReserva("R-0001"), IdTitular("E-ANA"), Dinero(500), "ch_1")
        r.guardar(g)
        self.assertIsNot(r.por_reserva(IdReserva("R-0001")), g)
        self.assertEqual(r.por_reserva(IdReserva("R-0001")).instantanea(), g.instantanea())
        self.assertEqual([x.id for x in r.de_titular(IdTitular("E-ANA"))], [IdGarantia("G-R-0001")])
        self.assertEqual(r.de_titular(IdTitular("E-BETO")), [])
        t = TitularesEnMemoria([Titular(IdTitular("E-ANA"), TarjetaRegistrada("tok-E-ANA", "4242"))])
        self.assertTrue(t.obtener(IdTitular("E-ANA")).puede_pagar())
        self.assertIsNone(t.obtener(IdTitular("E-EMA")))


if __name__ == "__main__":
    unittest.main()
