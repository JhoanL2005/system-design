"""Datos con los que arranca ReservaU en la simulación: el árbol de espacios, los usuarios y sus tarjetas."""
from dominio.comun import NORTE, SUR, IdRecurso, IdSolicitante, IdTitular
from dominio.pagos import TarjetaRegistrada, Titular
from dominio.solicitantes import Capitan, Estudiante, Solicitante
from dominio.espacios import (Agrupacion, ArbolDeEspacios, Cancha, CanchaDivisible, Equipo, ImagenesDelEspacio,
                              NivelEspacial, Proyector, SalaDeEstudio)

CDN = "https://imagenes.reservau.edu.ec"


def _imagenes(codigo: str) -> ImagenesDelEspacio:
    return ImagenesDelEspacio(f"{CDN}/{codigo}/foto.jpg", f"{CDN}/{codigo}/mapa.png")


def _sala(codigo: str, nombre: str, proyector: str | None = None) -> SalaDeEstudio:
    sala = SalaDeEstudio(IdRecurso(codigo), nombre, NORTE, _imagenes(codigo))
    if proyector:
        sala.agregar(Proyector(IdRecurso(proyector), f"Proyector de la {nombre}", NORTE))
    return sala


def _agrupacion(codigo: str, nombre: str, nivel: NivelEspacial, sede, *hijos) -> Agrupacion:
    nodo = Agrupacion(IdRecurso(codigo), nombre, nivel, sede)
    for hijo in hijos:
        nodo.agregar(hijo)
    return nodo


def crear_arbol_inicial() -> ArbolDeEspacios:
    biblioteca = _agrupacion(
        "biblioteca", "Biblioteca", NivelEspacial.EDIFICIO, NORTE,
        _agrupacion("piso-1", "Piso 1", NivelEspacial.PISO, NORTE, _sala("sala-101", "Sala 101", "proyector-101")),
        _agrupacion("piso-2", "Piso 2", NivelEspacial.PISO, NORTE,
                    _sala("sala-201", "Sala 201", "proyector-201"), _sala("sala-202", "Sala 202")))
    complejo_norte = _agrupacion(
        "complejo-norte", "Complejo deportivo Norte", NivelEspacial.EDIFICIO, NORTE,
        CanchaDivisible(IdRecurso("cancha-principal"), "Cancha principal", NORTE, _imagenes("cancha-principal")),
        Cancha(IdRecurso("cancha-2"), "Cancha 2", NORTE, _imagenes("cancha-2")),
        Equipo(IdRecurso("balon-1"), "Balón 1", NORTE),
        Equipo(IdRecurso("red-1"), "Red 1", NORTE))
    campus_norte = _agrupacion("campus-norte", "Campus Norte", NivelEspacial.CAMPUS, NORTE, biblioteca, complejo_norte)
    campus_sur = _agrupacion(
        "campus-sur", "Campus Sur", NivelEspacial.CAMPUS, SUR,
        _agrupacion("complejo-sur", "Complejo deportivo Sur", NivelEspacial.EDIFICIO, SUR,
                    Cancha(IdRecurso("cancha-sur-1"), "Cancha Sur 1", SUR, _imagenes("cancha-sur-1"))))
    return ArbolDeEspacios([campus_norte, campus_sur])


ESTUDIANTES = {"E-ANA": "Ana", "E-BETO": "Beto", "E-CAMI": "Camila", "E-DANI": "Daniel", "E-EMA": "Emilia"}
CAPITANES = {"C-LUIS": "Luis"}

# Directorio de la autenticación simulada (RF-01): id del usuario -> rol.
DIRECTORIO = {**{id: "estudiante" for id in ESTUDIANTES}, **{id: "capitan" for id in CAPITANES},
              "A-ROSA": "administrador", "K-MARIO": "coordinador"}


def crear_solicitantes() -> list[Solicitante]:
    return ([Estudiante(IdSolicitante(id), nombre) for id, nombre in ESTUDIANTES.items()]
            + [Capitan(IdSolicitante(id), nombre) for id, nombre in CAPITANES.items()])


def crear_titulares() -> list[Titular]:
    return [Titular(IdTitular(id), TarjetaRegistrada(f"tok-{id}", "4242")) for id in (*ESTUDIANTES, *CAPITANES)]
