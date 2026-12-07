"""Reglas de dependencia de la arquitectura hexagonal (Tarea 1; crece sola con cada archivo nuevo)."""
import ast
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

STDLIB_DOMINIO = {"dataclasses", "datetime", "enum", "abc", "typing", "copy", "collections", "itertools", "__future__"}
PERMITIDOS = {
    "dominio": STDLIB_DOMINIO | {"dominio"},
    "casos_de_uso": STDLIB_DOMINIO | {"dominio", "casos_de_uso", "hashlib", "json"},
}


def importaciones(arbol: ast.AST) -> set[str]:
    nombres = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            nombres |= {a.name.split(".")[0] for a in nodo.names}
        elif isinstance(nodo, ast.ImportFrom) and nodo.level == 0:
            nombres.add(nodo.module.split(".")[0])
    return nombres


def llamadas_prohibidas(arbol: ast.AST) -> list[str]:
    malas = []
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Call):
            f = nodo.func
            if isinstance(f, ast.Name) and f.id == "print":
                malas.append("print")
            if isinstance(f, ast.Attribute) and f.attr == "now":
                malas.append("now")
        if isinstance(nodo, ast.Name) and nodo.id == "random":
            malas.append("random")
    return malas


class PruebasCapas(unittest.TestCase):
    def test_importaciones_y_llamadas(self):
        revisados = 0
        for capa, permitidos in PERMITIDOS.items():
            for archivo in sorted((RAIZ / capa).glob("*.py")):
                arbol = ast.parse(archivo.read_text(encoding="utf-8"))
                with self.subTest(archivo=archivo.name):
                    self.assertLessEqual(importaciones(arbol), permitidos, f"{capa}/{archivo.name}")
                    self.assertEqual(llamadas_prohibidas(arbol), [], f"{capa}/{archivo.name}")
                revisados += 1
        self.assertGreater(revisados, 2)

    def test_reservas_no_conoce_a_pagos(self):
        """M-3 y C-7: Reservas pide el cobro por el puerto ServicioDePagos (POST /v2/pagos) y nunca ve una Garantia."""
        for archivo in sorted((RAIZ / "casos_de_uso").glob("*.py")):
            if archivo.name in ("pagos.py", "puertos.py"):
                continue
            arbol = ast.parse(archivo.read_text(encoding="utf-8"))
            modulos = {n.module for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module}
            with self.subTest(archivo=archivo.name):
                self.assertFalse(modulos & {"casos_de_uso.pagos", "dominio.pagos"}, archivo.name)


if __name__ == "__main__":
    unittest.main()
