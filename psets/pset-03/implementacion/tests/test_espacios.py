"""Árbol de espacios como Composite y datos iniciales (Tarea 2)."""
import inspect
import unittest
from datetime import date, time

from adaptadores.datos_iniciales import crear_arbol_inicial
from dominio.comun import NORTE, SUR, DatosInvalidos, Franja, IdRecurso, NoEncontrado
from dominio.espacios import (Agrupacion, ConsultaDeDisponibilidad, EstadoOperativo, NivelEspacial, Proyector,
                              RecursoReservable, SalaDeEstudio, TipoRecurso, UbicacionEnCalendario)

MARTES = date(2026, 12, 8)
F = Franja(MARTES, time(18), 60)


class ConsultaFalsa(ConsultaDeDisponibilidad):
    def __init__(self, ocupados):
        self.ocupados = set(ocupados)

    def esta_libre(self, recurso, franja):
        return str(recurso) not in self.ocupados


def textos(ids):
    return [str(x) for x in ids]


class PruebasArbol(unittest.TestCase):
    def test_busqueda_distinta_por_nivel(self):
        a = crear_arbol_inicial()
        c = ConsultaFalsa({"proyector-201"})
        sala = a.buscar_libres(IdRecurso("sala-201"), F, c)
        piso = a.buscar_libres(IdRecurso("piso-2"), F, c)
        bib = a.buscar_libres(IdRecurso("biblioteca"), F, c)
        campus = a.buscar_libres(IdRecurso("campus-norte"), F, c)
        self.assertEqual(textos(sala), ["sala-201"])
        self.assertEqual(textos(piso), ["sala-201", "sala-202"])
        self.assertEqual(textos(bib), ["proyector-101", "sala-101", "sala-201", "sala-202"])
        self.assertEqual(len({len(sala), len(piso), len(bib), len(campus)}), 4)
        self.assertIn("cancha-principal-a", textos(campus))
        self.assertNotIn("cancha-sur-1", textos(campus))

    def test_cancha_divisible_completa_solo_si_ambas_mitades(self):
        a = crear_arbol_inicial()
        libres = textos(a.buscar_libres(IdRecurso("complejo-norte"), F, ConsultaFalsa({"cancha-principal"})))
        self.assertNotIn("cancha-principal", libres)
        self.assertIn("cancha-principal-b", libres)

    def test_mantenimiento_nunca_libre(self):
        a = crear_arbol_inicial()
        a.recurso(IdRecurso("sala-202")).cambiar_estado(EstadoOperativo.MANTENIMIENTO)
        self.assertNotIn("sala-202", textos(a.buscar_libres(IdRecurso("piso-2"), F, ConsultaFalsa(set()))))

    def test_ala_sin_cambiar_busqueda(self):
        a = crear_arbol_inicial()
        a.agregar(IdRecurso("piso-2"), Agrupacion(IdRecurso("ala-2a"), "Ala A", NivelEspacial.ALA, NORTE))
        a.agregar(IdRecurso("ala-2a"), SalaDeEstudio(IdRecurso("sala-203"), "Sala 203", NORTE))
        self.assertIn("sala-203", textos(a.buscar_libres(IdRecurso("biblioteca"), F, ConsultaFalsa(set()))))

    def test_cancha_divisible_y_ubicaciones(self):
        a = crear_arbol_inicial()
        self.assertEqual(a.recurso(IdRecurso("cancha-principal-a")).ubicacion(),
                         UbicacionEnCalendario(IdRecurso("cancha-principal"), ("A",)))
        self.assertEqual(a.recurso(IdRecurso("cancha-principal")).ubicacion().unidades, ("A", "B"))
        self.assertEqual(a.recurso(IdRecurso("sala-201")).ubicacion(),
                         UbicacionEnCalendario(IdRecurso("sala-201"), ("U",)))
        self.assertEqual(a.recurso(IdRecurso("cancha-principal-b")).tipo, TipoRecurso.MEDIA_CANCHA)

    def test_reglas_de_bloques(self):
        a = crear_arbol_inicial()
        sala = a.recurso(IdRecurso("sala-201")).regla_de_bloques()
        cancha = a.recurso(IdRecurso("cancha-2")).regla_de_bloques()
        self.assertTrue(sala.permite(Franja(MARTES, time(18, 30), 90)))
        self.assertFalse(cancha.permite(Franja(MARTES, time(18, 30), 60)))

    def test_codigo_repetido_y_padre_unico(self):
        a = crear_arbol_inicial()
        with self.assertRaisesRegex(DatosInvalidos, "código repetido"):
            a.agregar(IdRecurso("piso-2"), SalaDeEstudio(IdRecurso("sala-201"), "Otra", NORTE))
        sala = a.recurso(IdRecurso("sala-202"))
        with self.assertRaises(DatosInvalidos):
            a.nodo(IdRecurso("piso-1")).agregar(sala)

    def test_hijos_permitidos(self):
        a = crear_arbol_inicial()
        with self.assertRaises(DatosInvalidos):
            a.agregar(IdRecurso("cancha-2"), Proyector(IdRecurso("proyector-x"), "P", NORTE))
        a.agregar(IdRecurso("sala-202"), Proyector(IdRecurso("proyector-202"), "P", NORTE))

    def test_busquedas_y_errores(self):
        a = crear_arbol_inicial()
        with self.assertRaises(NoEncontrado):
            a.nodo(IdRecurso("no-existe"))
        with self.assertRaises(NoEncontrado):
            a.recurso(IdRecurso("biblioteca"))
        self.assertEqual(a.sede_de(IdRecurso("cancha-sur-1")), SUR)
        self.assertEqual(a.sede_de(IdRecurso("cancha-principal")), NORTE)
        self.assertEqual(sorted(textos(r.codigo for r in a.recursos_de_sede(SUR))), ["cancha-sur-1"])

    def test_retirar(self):
        a = crear_arbol_inicial()
        a.retirar(IdRecurso("piso-2"))
        with self.assertRaises(NoEncontrado):
            a.recurso(IdRecurso("sala-201"))
        self.assertEqual(textos(a.buscar_libres(IdRecurso("biblioteca"), F, ConsultaFalsa(set()))),
                         ["proyector-101", "sala-101"])
        for codigo in ("campus-norte", "cancha-principal-a"):
            with self.assertRaises(DatosInvalidos):
                a.retirar(IdRecurso(codigo))

    def test_busqueda_no_pregunta_la_clase(self):
        for f in (Agrupacion.buscar_libres, RecursoReservable.buscar_libres):
            fuente = inspect.getsource(f)
            self.assertNotIn("isinstance", fuente)
            self.assertNotIn("type(", fuente)


if __name__ == "__main__":
    unittest.main()
