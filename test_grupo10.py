"""Suite automatizada end-to-end para los 5 ejercicios del Grupo 10."""

from pathlib import Path
import unittest

from archivos_fuente import leer_fuente
from compilador import compilar_codigo
from emisor_tm import OPCODES_RM, OPCODES_RO
from simulador_tm import (
    ESTADO_DETENIDO,
    ESTADO_ESPERANDO_ENTRADA,
    SimuladorTM,
)

BASE = Path(__file__).resolve().parent
DIR_G10 = BASE / "ejercicios_grupo10"


class Grupo10Tests(unittest.TestCase):
    def _compilar_archivo_g10(self, nombre_archivo):
        ruta = DIR_G10 / nombre_archivo
        fuente = leer_fuente(ruta)
        nombre_tm = ruta.with_suffix(".tm").name
        comp = compilar_codigo("intermedio", fuente, nombre_archivo=nombre_tm)
        self.assertEqual(comp["errores"], [], f"Errores en {nombre_archivo}: {comp['errores']}")
        self.assertTrue(comp["tm_generado"])
        self.assertTrue(comp["ci_generado"])

        # Verificar encabezado, prólogo y epílogo fieles a CGEN.C / CODE.C
        codigo_tm = comp["codigo_tm"]
        self.assertIn("* TINY Compilation to TM Code", codigo_tm)
        self.assertIn(f"* File: {nombre_tm}", codigo_tm)
        self.assertIn("* Standard prelude:", codigo_tm)
        self.assertIn("  0:     LD  6,0(0) \tload maxaddress from location 0", codigo_tm)
        self.assertIn("  1:     ST  0,0(0) \tclear location 0", codigo_tm)
        self.assertIn("* End of standard prelude.", codigo_tm)
        self.assertIn("* End of execution.", codigo_tm)
        self.assertIn("HALT  0,0,0 ", codigo_tm)

        # Verificar integridad de etiquetas en .ci
        definidas = {i["res"] for i in comp["instrucciones_ci"] if i["op"] == "label"}
        for inst in comp["instrucciones_ci"]:
            if inst["op"] in ("goto", "if_false", "if_true"):
                self.assertIn(inst["res"], definidas)

        return comp

    def _ejecutar_lote(self, comp, entradas):
        sim = SimuladorTM()
        sim.cargar_texto(comp["codigo_tm"], entradas=entradas)
        snap = sim.ejecutar()
        self.assertEqual(snap["estado"], ESTADO_DETENIDO, f"Error runtime: {snap.get('error')}")
        return snap

    def test_g10_ej1_rectangulo(self):
        comp = self._compilar_archivo_g10("g10_ej1_rectangulo.txt")
        self.assertTrue(comp["usa_extension_float"])

        s1 = self._ejecutar_lote(comp, [5.0, 3.0])
        self.assertAlmostEqual(s1["salidas"][0], 16.0)
        self.assertAlmostEqual(s1["salidas"][1], 15.0)

        s2 = self._ejecutar_lote(comp, [7.5, 4.2])
        self.assertAlmostEqual(s2["salidas"][0], 23.4)
        self.assertAlmostEqual(s2["salidas"][1], 31.5)

    def test_g10_ej2_aumento_categoria(self):
        comp = self._compilar_archivo_g10("g10_ej2_aumento_categoria.txt")
        self.assertTrue(comp["usa_extension_float"])

        casos = [
            (1, 1000.0, 1150.0),
            (2, 1000.0, 1100.0),
            (3, 2500.0, 2700.0),
            (4, 1000.0, 1070.0),
            (9, 1000.0, 1000.0),
        ]
        for cat, sueldo, esperado in casos:
            with self.subTest(categoria=cat):
                snap = self._ejecutar_lote(comp, [cat, sueldo])
                self.assertEqual(snap["salidas"][0], cat)
                self.assertAlmostEqual(snap["salidas"][1], esperado)

    def test_g10_ej3_mayor_tres_reales(self):
        comp = self._compilar_archivo_g10("g10_ej3_mayor_tres_reales.txt")
        self.assertTrue(comp["usa_extension_float"])

        casos = [
            ([4.5, 9.75, 2.1], 9.75),
            ([8.25, 8.25, 3.0], 8.25),
            ([-5.0, -5.0, -5.0], -5.0),
            ([1.1, 2.2, 3.3], 3.3),
        ]
        for entradas, esperado in casos:
            with self.subTest(entradas=entradas):
                snap = self._ejecutar_lote(comp, entradas)
                self.assertAlmostEqual(snap["salidas"][0], esperado)

    def test_g10_ej4_numeros_perfectos_compatible_tm_c(self):
        comp = self._compilar_archivo_g10("g10_ej4_numeros_perfectos.txt")

        # Compatibilidad estricta con TM.C (IADDR_SIZE=1024, LINESIZE=121, 17 opcodes)
        self.assertFalse(comp["usa_extension_float"])
        self.assertLess(len(comp["instrucciones_tm"]), 1024)
        opcodes = {inst["opcode"] for inst in comp["instrucciones_tm"]}
        self.assertTrue(opcodes.issubset(OPCODES_RO | OPCODES_RM))
        for linea in comp["codigo_tm"].splitlines():
            self.assertLess(len(linea), 119)
            if not linea.startswith("*"):
                self.assertNotIn("\t*", linea)

        s1 = self._ejecutar_lote(comp, [30])
        self.assertEqual(s1["salidas"], [6, 28])

        s2 = self._ejecutar_lote(comp, [500])
        self.assertEqual(s2["salidas"], [6, 28, 496])

    def test_g10_ej5_estadio_localidades_batch_e_interactivo(self):
        comp = self._compilar_archivo_g10("g10_ej5_estadio_localidades.txt")
        self.assertTrue(comp["usa_extension_float"])

        # Juego 1 en modo interactivo paso a paso
        entradas_1 = [100.0, 200.0, 300.0, 400.0, 500.0, 1, 2, 3, 4, 1, 3, -1, -1]
        tipos_1 = ["float"] * 5 + ["int"] * 8
        sim = SimuladorTM()
        sim.cargar_texto(comp["codigo_tm"])
        snap = sim.ejecutar()
        idx = 0
        while snap["estado"] == ESTADO_ESPERANDO_ENTRADA:
            self.assertEqual(snap["esperando_tipo"], tipos_1[idx])
            sim.proporcionar_entrada(entradas_1[idx])
            idx += 1
            snap = sim.ejecutar()

        self.assertEqual(idx, len(entradas_1))
        self.assertEqual(snap["estado"], ESTADO_DETENIDO)
        self.assertEqual(snap["salidas"][:2], [1, 2])
        self.assertAlmostEqual(snap["salidas"][2], 200.0)
        self.assertEqual(snap["salidas"][3:5], [3, 4])
        self.assertAlmostEqual(snap["salidas"][5], 1200.0)
        self.assertEqual(snap["salidas"][6:8], [1, 3])
        self.assertAlmostEqual(snap["salidas"][8], 300.0)
        self.assertEqual(snap["salidas"][9:14], [5, 0, 4, 0, 0])
        self.assertAlmostEqual(snap["salidas"][14], 1700.0)

        # Juego 2 en modo batch
        entradas_2 = [50.5, 75.0, 120.0, 180.5, 250.0, 2, 3, 4, 2, 5, 1, -1, -1]
        s2 = self._ejecutar_lote(comp, entradas_2)
        self.assertEqual(s2["salidas"][:2], [2, 3])
        self.assertAlmostEqual(s2["salidas"][2], 225.0)
        self.assertEqual(s2["salidas"][3:5], [4, 2])
        self.assertAlmostEqual(s2["salidas"][5], 361.0)
        self.assertEqual(s2["salidas"][6:8], [5, 1])
        self.assertAlmostEqual(s2["salidas"][8], 250.0)
        self.assertEqual(s2["salidas"][9:14], [0, 3, 0, 2, 1])
        self.assertAlmostEqual(s2["salidas"][14], 836.0)


if __name__ == "__main__":
    unittest.main()
