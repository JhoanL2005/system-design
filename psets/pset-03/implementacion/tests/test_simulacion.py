"""Simulación de los 11 escenarios por HTTP simulado y contenedor (Tarea 13)."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def correr():
    return subprocess.run([sys.executable, "simulacion.py"], cwd=RAIZ, capture_output=True, text=True, timeout=120)


class PruebasSimulacion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = correr()

    def test_simulacion_completa(self):
        r = self.r
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr, "")
        out = r.stdout
        pos = [out.index(f"=== Escenario {n}:") for n in range(1, 12)]
        self.assertEqual(pos, sorted(pos))
        self.assertIn("Salidas idénticas: sí", out)
        self.assertIn("límite diario alcanzado", out)
        e3 = out[pos[2]:pos[3]]
        self.assertIn('← 409 {"error": "límite diario alcanzado"}', e3)
        e7 = out[pos[6]:pos[7]]
        self.assertEqual(e7.count("[red] la respuesta se perdió; el cliente reenvía la misma solicitud"), 2)
        self.assertEqual(e7.count("clave pago-e7: se devuelve la respuesta guardada"), 2)
        self.assertEqual(e7.count("cargo de USD 5.00"), 1)
        self.assertNotIn("la pasarela no respondió", e7)
        self.assertIn("cargos en la tarjeta: 1", e7)
        self.assertIn("422", e7)
        e6 = out[pos[5]:pos[6]]
        self.assertIn("cola de mensajes muertos", e6)
        e4 = out[pos[3]:pos[4]]
        self.assertLess(e4.index("Venció tu oferta"), e4.index("E-CAMI acepta"))
        self.assertNotRegex(e4, r"E-CAMI.*Ya no está disponible")
        e10 = out[pos[9]:pos[10]]
        self.assertIn("cargos en la tarjeta: 1", e10)
        self.assertIn("retirada del balanceo", e10)

    def test_escenarios_clave(self):
        out = self.r.stdout
        pos = [out.index(f"=== Escenario {n}:") for n in range(1, 12)] + [len(out)]
        e = {n: out[pos[n - 1]:pos[n]] for n in range(1, 12)}
        self.assertIn('"libres": ["sala-201"]', e[1])
        self.assertNotIn("proyector-201", e[1].split("disponibilidad?nodo=sala-201")[1])
        self.assertIn('← 409 {"error": "no disponible"}', e[2])
        self.assertIn("lecturas del repositorio en 50 consultas: 2", e[5])
        self.assertIn('"resultado": "no_show"', e[8])
        self.assertIn('"estado": "retenida"', e[8])
        self.assertIn('"estado": "reembolsada"', e[8])
        self.assertRegex(e[9], r'"hora": 18, "inicio": "18:30", "duracion_min": 90')
        self.assertIn("=== PSet 2:", out)
        pset2 = out[out.index("=== PSet 2:"):]
        for marca in ("CU-03", "CU-08", "CU-07", "CU-05", "CU-09", "CU-06", "CU-16", "CU-19", "CU-20",
                      "solicitante suspendido", "fuera del horario de la sede"):
            self.assertIn(marca, pset2)

    def test_avisos_justo_despues_de_cada_paso(self):
        out = self.r.stdout
        e4 = out[out.index("=== Escenario 4:"):out.index("=== Escenario 5:")]
        self.assertNotIn("el trabajador de avisos procesa la cola", e4)
        self.assertLess(e4.index("[aviso a E-ANA por correo] Tu reserva R-0001"), e4.index("# E-ANA cancela"))
        self.assertLess(e4.index("Tienes 15 minutos para aceptar"), e4.index("# E-BETO no responde"))
        pset2 = out[out.index("=== PSet 2:"):]
        self.assertNotIn("el trabajador de avisos procesa la cola", pset2)
        self.assertLess(pset2.index("está confirmada"), pset2.index("/v2/admin/bloqueos"))
        self.assertLess(pset2.index("fue anulada por Mantenimiento"), pset2.index("# CU-07"))
        self.assertLess(pset2.index("Acumulaste 3 No-Shows"), pset2.index("solicitante suspendido"))

    def test_determinista(self):
        self.assertEqual(self.r.stdout, correr().stdout)

    def test_dockerfile(self):
        texto = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
        for linea in ("FROM python:3.12-slim", "WORKDIR /app", "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1",
                      "COPY . .", 'CMD ["python", "simulacion.py"]'):
            self.assertIn(linea, texto)
        ignorar = (RAIZ / ".dockerignore").read_text(encoding="utf-8").split()
        self.assertTrue({"__pycache__", "*.pyc", "tests/"} <= set(ignorar))

    def test_solo_bitacora_y_simulacion_imprimen(self):
        for archivo in RAIZ.rglob("*.py"):
            if "tests" in archivo.parts or archivo.name in ("bitacora.py", "simulacion.py"):
                continue
            self.assertIsNone(re.search(r"\bprint\(", archivo.read_text(encoding="utf-8")), archivo)


if __name__ == "__main__":
    unittest.main()
