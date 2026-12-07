"""Los nombres de clases y métodos que aparecen en los PDF 5, 6 y 7 existen en el código (Tarea 14)."""
import ast
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

CLASES = ["CancelarReserva", "RepositorioDeReservas", "CalendarioDelRecurso", "PoliticaCancelacion",
          "CacheEnMemoriaConTTL", "ListaDeEsperaConPlazo", "ColaEnMemoria", "PasarelaSimulada", "NotificadorPorCorreo",
          "NotificadorPorSMS", "RelojSimulado", "AlmacenCompartido", "ProcesadorIdempotente", "BalanceadorSimulado",
          "ApiReservaU", "TemporizadorSimulado", "TrabajadorDePagos", "TrabajadorDeAvisos", "RepositorioSQLite",
          "RepositorioEnMemoria", "Bitacora", "DisponibilidadEnCache", "GestionarEspacios", "ServicioDePagos",
          "PagosPorHttp", "PagosEnProceso"]
METODOS = ["avisar_pendientes", "evaluar_penalidad", "registrar_no_show", "ofrecer", "aceptar", "expirar_si_vencio",
           "perder", "resolver", "calendario_de_reserva"]


def nombres_definidos() -> tuple[set[str], set[str]]:
    clases, funciones = set(), set()
    for archivo in RAIZ.rglob("*.py"):
        if "tests" in archivo.parts:
            continue
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if isinstance(nodo, ast.ClassDef):
                clases.add(nodo.name)
            elif isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funciones.add(nodo.name)
    return clases, funciones


class PruebasNombresDocumentados(unittest.TestCase):
    def test_clases_y_metodos_de_los_diagramas(self):
        clases, funciones = nombres_definidos()
        self.assertEqual([c for c in CLASES if c not in clases], [])
        self.assertEqual([m for m in METODOS if m not in funciones], [])


if __name__ == "__main__":
    unittest.main()
