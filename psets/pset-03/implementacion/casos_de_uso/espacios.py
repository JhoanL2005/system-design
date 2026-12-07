"""Casos de uso del contexto Espacios: buscar disponibles con caché (CU-10) y administrar el árbol (CU-06)."""
from __future__ import annotations

from datetime import timedelta

from casos_de_uso.puertos import (Bitacora, CacheDeDisponibilidad, Reloj, RepositorioDeEspacios, RepositorioDeReservas,
                                  clave_cache)
from dominio.comun import DatosInvalidos, Franja, IdRecurso, Rechazado
from dominio.configuracion import Configuracion
from dominio.espacios import (Agrupacion, Cancha, ConsultaDeDisponibilidad, Equipo, EstadoOperativo, NivelEspacial,
                              Proyector, SalaDeEstudio, TipoRecurso)
from dominio.reservas import EstadoReserva

OCUPAN = (EstadoReserva.PENDIENTE, EstadoReserva.COMPLETADA)


class DisponibilidadEnCache(ConsultaDeDisponibilidad):
    """Cache-aside: la búsqueda lee la ocupación del calendario desde la caché y, si no está, desde el repositorio.
    Reservar nunca usa esta clase: siempre verifica contra la primaria (RNF-18)."""

    def __init__(self, espacios: RepositorioDeEspacios, reservas: RepositorioDeReservas,
                 cache: CacheDeDisponibilidad, bitacora: Bitacora):
        self._espacios = espacios
        self._reservas = reservas
        self._cache = cache
        self._bitacora = bitacora

    def _ocupacion(self, calendario: IdRecurso, fecha) -> list:
        clave = clave_cache(calendario, fecha)
        ocupadas = self._cache.obtener(clave)
        if ocupadas is None:
            cal = self._reservas.obtener(calendario, fecha)
            ocupadas = [] if cal is None else (
                [(v.unidades, v.franja) for v in cal.reservas if v.estado in OCUPAN]
                + [(b.unidades, b.franja) for b in cal.bloqueos])
            self._cache.guardar(clave, ocupadas)
        return ocupadas

    def esta_libre(self, recurso: IdRecurso, franja: Franja) -> bool:
        nodo = self._espacios.arbol().recurso(recurso)
        if not nodo.regla_de_bloques().permite(franja) or not Configuracion().horario_de(nodo.sede).contiene(franja):
            return False
        ubicacion = nodo.ubicacion()
        return not any(set(unidades) & set(ubicacion.unidades) and ocupada.se_solapa_con(franja)
                       for unidades, ocupada in self._ocupacion(ubicacion.calendario, franja.fecha))


class BuscarEspaciosDisponibles:
    """CU-10: la misma llamada sirve para un campus, un edificio, un piso, un ala o un recurso (Composite)."""

    def __init__(self, espacios: RepositorioDeEspacios, consulta: ConsultaDeDisponibilidad):
        self._espacios = espacios
        self._consulta = consulta

    def ejecutar(self, nodo: IdRecurso, franja: Franja) -> list[IdRecurso]:
        return self._espacios.arbol().buscar_libres(nodo, franja, self._consulta)


class GestionarEspacios:
    """CU-06: agregar agrupaciones y recursos, cambiar su estado y darlos de baja."""
    CLASES = {TipoRecurso.SALA: SalaDeEstudio, TipoRecurso.PROYECTOR: Proyector, TipoRecurso.EQUIPO: Equipo,
              TipoRecurso.CANCHA: Cancha}

    def __init__(self, espacios: RepositorioDeEspacios, reservas: RepositorioDeReservas, reloj: Reloj,
                 bitacora: Bitacora):
        self._espacios = espacios
        self._reservas = reservas
        self._reloj = reloj
        self._bitacora = bitacora

    def agregar_agrupacion(self, padre: IdRecurso, codigo: IdRecurso, nombre: str, nivel: NivelEspacial) -> None:
        arbol = self._espacios.arbol()
        arbol.agregar(padre, Agrupacion(codigo, nombre, nivel, arbol.sede_de(padre)))
        self._espacios.guardar(arbol)
        self._bitacora.registrar(f"    CU-06 agrega {codigo} ({nivel.value}) dentro de {padre}")

    def agregar_recurso(self, padre: IdRecurso, codigo: IdRecurso, nombre: str, tipo: TipoRecurso) -> None:
        if tipo not in self.CLASES:
            raise DatosInvalidos(f"no se puede crear un recurso de tipo {tipo.value}")
        arbol = self._espacios.arbol()
        arbol.agregar(padre, self.CLASES[tipo](codigo, nombre, arbol.sede_de(padre)))
        self._espacios.guardar(arbol)
        self._bitacora.registrar(f"    CU-06 agrega {codigo} ({tipo.value}) dentro de {padre}")

    def cambiar_estado(self, codigo: IdRecurso, estado: EstadoOperativo) -> None:
        arbol = self._espacios.arbol()
        arbol.recurso(codigo).cambiar_estado(estado)
        self._espacios.guardar(arbol)
        self._bitacora.registrar(f"    CU-06 {codigo} pasa a {estado.name}")

    def tipo_de(self, codigo: IdRecurso) -> TipoRecurso:
        return self._espacios.arbol().recurso(codigo).tipo

    def dar_de_baja(self, codigo: IdRecurso) -> None:
        """Paso 2b de CU-06: no se retira un nodo mientras alguno de sus recursos tenga reservas pendientes."""
        arbol = self._espacios.arbol()
        ubicaciones = [r.ubicacion() for r in arbol.nodo(codigo).recursos()]
        hoy = self._reloj.ahora().date()
        for cal in self._reservas.calendarios_entre(hoy, hoy + timedelta(days=365)):
            for v in cal.reservas:
                if v.estado in (EstadoReserva.PENDIENTE, EstadoReserva.EN_CONFLICTO) and any(
                        u.calendario == cal.recurso and set(u.unidades) & set(v.unidades) for u in ubicaciones):
                    raise Rechazado("primero hay que anular esas reservas")
        arbol.retirar(codigo)
        self._espacios.guardar(arbol)
        self._bitacora.registrar(f"    CU-06 da de baja {codigo}")
