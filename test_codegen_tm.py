"""Pruebas unitarias para Emisor TM, Simulador TM, Generador TM y Generador CI."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import analizador_semantico
from archivos_fuente import leer_fuente
import emisor_tm
from emisor_tm import AC, AC1, EmisorTM, GP, MP, OPCODES_RM, OPCODES_RO, PC
import generador_ci
from generador_ci import ErrorGeneracionCI, generar_codigo_intermedio, generarCodigoIntermedio
import generador_tm
from generador_tm import ErrorGeneracionTM, generar_codigo_tm
import lexer
from parser_sintactico import Parser
import simulador_tm
from simulador_tm import (
    ESTADO_DETENIDO,
    ESTADO_ERROR,
    ESTADO_ESPERANDO_ENTRADA,
    ESTADO_LISTO,
    ErrorCargaTM,
    SimuladorTM,
    ejecutar_tm,
)

BASE = Path(__file__).resolve().parent


def construir_programa_factorial_tiny():
    """Construye mediante EmisorTM el programa factorial de referencia TINY."""
    em = EmisorTM(trace_code=True)
    # Prólogo estándar de TINY: mp = dMem[0]; dMem[0] = 0
    em.emitComment("Prólogo estándar TINY")
    em.emitRM("LD", MP, 0, 0, "cargar maxaddress desde posición 0")
    em.emitRM("ST", AC, 0, 0, "limpiar posición 0")

    # x = offset 0(gp), fact = offset 1(gp)
    em.emitRO("IN", AC, 0, 0, "leer x")
    em.emitRM("ST", AC, 0, GP, "guardar x")

    # Condición 0 < x (calcula 0 - x y salta si < 0)
    em.emitRM("LDC", AC, 0, 0, "cargar 0")
    em.emitRM("ST", AC, 0, MP, "guardar 0 en temporal")
    em.emitRM("LD", AC, 0, GP, "cargar x")
    em.emitRM("LD", AC1, 0, MP, "recuperar 0 en ac1")
    em.emitRO("SUB", AC, AC1, AC, "0 - x")
    em.emitRM("JLT", AC, 2, PC, "si 0 < x ir a verdadero")
    em.emitRM("LDC", AC, 0, 0, "falso")
    em.emitRM("LDA", PC, 1, PC, "saltar verdadero")
    em.emitRM("LDC", AC, 1, 0, "verdadero")

    salto_if = em.emitSkip(1)
    # fact = 1
    em.emitRM("LDC", AC, 1, 0, "cargar 1")
    em.emitRM("ST", AC, 1, GP, "fact = 1")

    inicio_repeat = em.emitSkip(0)
    # fact = fact * x (bloque de referencia del PDF 1 Sec. 8)
    em.emitRM("LD", AC, 1, GP, "cargar fact en ac")
    em.emitRM("ST", AC, 0, MP, "conservar fact temporalmente respecto de mp")
    em.emitRM("LD", AC, 0, GP, "cargar x en ac")
    em.emitRM("LD", AC1, 0, MP, "recuperar fact en ac1")
    em.emitRO("MUL", AC, AC1, AC, "calcular fact * x en ac")
    em.emitRM("ST", AC, 1, GP, "escribir el nuevo valor de fact")

    # x = x - 1
    em.emitRM("LD", AC, 0, GP, "cargar x")
    em.emitRM("ST", AC, 0, MP, "guardar x temporalmente")
    em.emitRM("LDC", AC, 1, 0, "cargar 1")
    em.emitRM("LD", AC1, 0, MP, "recuperar x")
    em.emitRO("SUB", AC, AC1, AC, "x - 1")
    em.emitRM("ST", AC, 0, GP, "guardar nuevo x")

    # until x == 0
    em.emitRM("LD", AC, 0, GP, "cargar x")
    em.emitRM("ST", AC, 0, MP, "guardar x temporalmente")
    em.emitRM("LDC", AC, 0, 0, "cargar 0")
    em.emitRM("LD", AC1, 0, MP, "recuperar x")
    em.emitRO("SUB", AC, AC1, AC, "x - 0")
    em.emitRM("JEQ", AC, 2, PC, "si x == 0 verdadero")
    em.emitRM("LDC", AC, 0, 0, "falso")
    em.emitRM("LDA", PC, 1, PC, "saltar verdadero")
    em.emitRM("LDC", AC, 1, 0, "verdadero")
    em.emitRM_Abs("JEQ", AC, inicio_repeat, "repeat: volver si condición es falsa")

    # OUT fact
    em.emitRM("LD", AC, 1, GP, "cargar fact para salida")
    em.emitRO("OUT", AC, 0, 0, "escribir fact")

    fin_if = em.emitSkip(0)
    em.emitBackup(salto_if)
    em.emitRM_Abs("JEQ", AC, fin_if, "if: saltar al final si 0 < x es falso")
    em.emitRestore()

    em.emitRO("HALT", 0, 0, 0, "fin del programa")
    return em


class EmisorTMTests(unittest.TestCase):
    def test_convenciones_de_registros(self):
        self.assertEqual((AC, AC1, GP, MP, PC), (0, 1, 5, 6, 7))
        self.assertEqual((emisor_tm.ac, emisor_tm.ac1, emisor_tm.gp, emisor_tm.mp, emisor_tm.pc), (0, 1, 5, 6, 7))

    def test_ejemplo_referencia_pdf_y_trace_code(self):
        em = EmisorTM(trace_code=True)
        em.emitSkip(16)
        em.emitRM("LD", AC, 1, GP, "cargar fact en ac (registro 0)")
        em.emitRM("ST", AC, 0, MP, "conservar fact temporalmente respecto de mp")
        em.emitRM("LD", AC, 0, GP, "cargar x en ac")
        em.emitRM("LD", AC1, 0, MP, "recuperar fact en ac1 (registro 1)")
        em.emitRO("MUL", AC, AC1, AC, "calcular fact * x en ac")
        em.emitRM("ST", AC, 1, GP, "escribir el nuevo valor de fact")

        lineas = em.renderizar().splitlines()
        self.assertEqual(len(lineas), 6)
        self.assertIn("16:     LD  0,1(5) \tcargar fact en ac (registro 0)", lineas[0])
        self.assertIn("20:    MUL  0,1,0 \tcalcular fact * x en ac", lineas[4])
        self.assertIn("21:     ST  0,1(5) \tescribir el nuevo valor de fact", lineas[5])

        sin_com = em.renderizar(incluir_comentarios=False)
        self.assertNotIn("cargar fact", sin_com)
        self.assertNotIn("*", sin_com)

    def test_compatibilidad_sample_tm_de_referencia(self):
        ruta_sample = BASE.parent / "Entrega Final" / "Tiny" / "Tiny" / "SAMPLE.TM"
        if not ruta_sample.exists():
            self.skipTest("No se encontró SAMPLE.TM de referencia.")
        sim = SimuladorTM()
        sim.cargar_archivo(ruta_sample, entradas=[5])
        res = sim.ejecutar()
        self.assertEqual(res["estado"], ESTADO_DETENIDO)
        self.assertEqual(res["salidas"], [120])

    def test_skip_backup_restore_y_emit_rm_abs(self):
        em = EmisorTM(trace_code=True)
        em.emitComment("Inicio")
        inicio = em.emitSkip(0)
        self.assertEqual(inicio, 0)
        em.emitRM("LDC", AC, 5, 0, "cargar 5")
        salto = em.emitSkip(1)
        self.assertEqual(salto, 1)
        em.emitRM("LDC", AC, 99, 0, "omitida")
        destino = em.emitSkip(0)
        self.assertEqual(destino, 3)

        em.emitBackup(salto)
        # a=3, emitLoc=1 => desplazamiento = 3 - (1 + 1) = 1
        em.emitRM_Abs("LDA", PC, destino, "salto adelante")
        em.emitRestore()
        self.assertEqual(em.emitLoc, 3)
        em.emitRO("OUT", AC, 0, 0)
        em.emitRO("HALT", 0, 0, 0)

        estruct = em.instrucciones_estructuradas()
        self.assertEqual([i["direccion"] for i in estruct], [0, 1, 2, 3, 4])
        self.assertEqual(estruct[1]["opcode"], "LDA")
        self.assertEqual(estruct[1]["operandos"], "7,1(7)")

        res = ejecutar_tm(em.renderizar())
        self.assertEqual(res["estado"], ESTADO_DETENIDO)
        self.assertEqual(res["salidas"], [5])

    def test_validaciones_de_emision_y_archivo(self):
        em = EmisorTM(trace_code=False)
        em.emitComment("no se guarda porque trace_code=False")
        with self.assertRaises(ValueError):
            em.emitRO("NOOP", 0, 0, 0)
        with self.assertRaises(ValueError):
            em.emitRM("LD", 8, 0, GP)
        with self.assertRaises(ValueError):
            em.emitRM("LDC", AC, 1.5, 0)
        with self.assertRaises(ValueError):
            em.emitRM("LDC", AC, True, 0)
        with self.assertRaises(ValueError):
            em.emitBackup(10)
        with self.assertRaises(ValueError):
            em.emitSkip(-1)

        em.emitRM("LDC", AC, 42, 0)
        em.emitRO("OUT", AC, 0, 0)
        em.emitRO("HALT", 0, 0, 0)

        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "salida.tm"
            em.escribir_archivo(ruta)
            sim = SimuladorTM()
            sim.cargar_archivo(ruta)
            res = sim.ejecutar()
            self.assertEqual(res["salidas"], [42])


class SimuladorTMTests(unittest.TestCase):
    def test_programa_factorial_tiny_completo(self):
        em = construir_programa_factorial_tiny()
        codigo_tm = em.renderizar()

        res5 = ejecutar_tm(codigo_tm, entradas=[5])
        self.assertEqual(res5["estado"], ESTADO_DETENIDO)
        self.assertEqual(res5["salidas"], [120])
        self.assertEqual(res5["entradas_consumidas"], [5])
        self.assertIsNone(res5["error"])

        res1 = ejecutar_tm(codigo_tm, entradas=[1])
        self.assertEqual(res1["estado"], ESTADO_DETENIDO)
        self.assertEqual(res1["salidas"], [1])

        res0 = ejecutar_tm(codigo_tm, entradas=[0])
        self.assertEqual(res0["estado"], ESTADO_DETENIDO)
        self.assertEqual(res0["salidas"], [])

    def test_aritmetica_y_division_truncada_hacia_cero(self):
        em = EmisorTM()
        em.emitRM("LDC", AC, -7, 0)
        em.emitRM("LDC", AC1, 3, 0)
        em.emitRO("DIV", 2, AC, AC1)   # -7 / 3 == -2
        em.emitRO("OUT", 2, 0, 0)
        em.emitRM("LDC", AC, 7, 0)
        em.emitRM("LDC", AC1, -3, 0)
        em.emitRO("DIV", 2, AC, AC1)   # 7 / -3 == -2
        em.emitRO("OUT", 2, 0, 0)
        em.emitRM("LDC", AC, -7, 0)
        em.emitRO("DIV", 2, AC, AC1)   # -7 / -3 == 2
        em.emitRO("OUT", 2, 0, 0)
        em.emitRO("ADD", 3, AC, AC1)   # -7 + -3 == -10
        em.emitRO("OUT", 3, 0, 0)
        em.emitRO("SUB", 3, AC, AC1)   # -7 - (-3) == -4
        em.emitRO("OUT", 3, 0, 0)
        em.emitRO("MUL", 3, AC, AC1)   # -7 * -3 == 21
        em.emitRO("OUT", 3, 0, 0)
        em.emitRO("HALT", 0, 0, 0)

        res = ejecutar_tm(em.renderizar())
        self.assertEqual(res["estado"], ESTADO_DETENIDO)
        self.assertEqual(res["salidas"], [-2, -2, 2, -10, -4, 21])

    def test_todos_los_saltos_condicionales(self):
        # Para cada opcode de salto, verifica caso verdadero (emite 1) y falso (emite 0)
        casos = [
            ("JLT", -1, 1),
            ("JLT", 0, 0),
            ("JLE", 0, 1),
            ("JLE", 1, 0),
            ("JGT", 1, 1),
            ("JGT", 0, 0),
            ("JGE", 0, 1),
            ("JGE", -1, 0),
            ("JEQ", 0, 1),
            ("JEQ", 2, 0),
            ("JNE", -5, 1),
            ("JNE", 0, 0),
        ]
        for op, valor, esperado in casos:
            with self.subTest(op=op, valor=valor):
                em = EmisorTM()
                em.emitRM("LDC", AC, valor, 0)
                em.emitRM(op, AC, 2, PC)
                em.emitRM("LDC", AC1, 0, 0)
                em.emitRM("LDA", PC, 1, PC)
                em.emitRM("LDC", AC1, 1, 0)
                em.emitRO("OUT", AC1, 0, 0)
                em.emitRO("HALT", 0, 0, 0)
                res = ejecutar_tm(em.renderizar())
                self.assertEqual(res["salidas"], [esperado])

    def test_ejecucion_pausable_interactiva_y_paso_a_paso(self):
        em = EmisorTM()
        em.emitRO("IN", AC, 0, 0, "leer a")
        em.emitRM("ST", AC, 0, GP)
        em.emitRO("IN", AC, 0, 0, "leer b")
        em.emitRM("LD", AC1, 0, GP)
        em.emitRO("ADD", 2, AC1, AC)
        em.emitRO("OUT", 2, 0, 0)
        em.emitRO("SUB", 2, AC1, AC)
        em.emitRO("OUT", 2, 0, 0)
        em.emitRO("HALT", 0, 0, 0)

        sim = SimuladorTM()
        sim.cargar_texto(em.renderizar())
        self.assertEqual(sim.snapshot()["estado"], ESTADO_LISTO)
        self.assertEqual(sim.obtener_memoria_datos(0, 1), [1023])

        # Primer ejecutar sin entradas: se pausa justo tras el primer IN
        snap1 = sim.ejecutar()
        self.assertEqual(snap1["estado"], ESTADO_ESPERANDO_ENTRADA)
        self.assertTrue(snap1["esperando_entrada"])
        self.assertEqual(snap1["esperando_tipo"], "int")
        self.assertEqual(snap1["pc"], 1)

        # Llamar paso() mientras espera entrada no avanza ni altera PC
        snap_pausa = sim.paso()
        self.assertEqual(snap_pausa["estado"], ESTADO_ESPERANDO_ENTRADA)
        self.assertEqual(snap_pausa["pc"], 1)

        # Entradas inválidas no destruyen el estado en espera
        for invalida in ("abc", "3.14", True, None):
            with self.assertRaises(ValueError):
                sim.proporcionar_entrada(invalida)
            self.assertEqual(sim.estado, ESTADO_ESPERANDO_ENTRADA)

        # Proporciona primera entrada (15), ejecuta paso a paso hasta el segundo IN
        sim.proporcionar_entrada(" 15 ")
        snap_st = sim.paso()  # ST 0,0(5)
        self.assertEqual(snap_st["pc"], 2)
        snap2 = sim.ejecutar()  # Pausa en segundo IN (pc=3)
        self.assertEqual(snap2["estado"], ESTADO_ESPERANDO_ENTRADA)
        self.assertEqual(snap2["pc"], 3)

        # Proporciona segunda entrada (-4) y termina
        sim.proporcionar_entrada(-4)
        snap_fin = sim.ejecutar()
        self.assertEqual(snap_fin["estado"], ESTADO_DETENIDO)
        self.assertEqual(snap_fin["salidas"], [11, 19])
        self.assertEqual(snap_fin["entradas_consumidas"], [15, -4])

        # Proporcionar entrada cuando no está esperando falla
        with self.assertRaises(RuntimeError):
            sim.proporcionar_entrada(1)

    def test_detener_manual(self):
        em = EmisorTM()
        em.emitRO("IN", AC, 0, 0)
        em.emitRO("HALT", 0, 0, 0)
        sim = SimuladorTM()
        sim.cargar_texto(em.renderizar())
        sim.ejecutar()
        self.assertEqual(sim.estado, ESTADO_ESPERANDO_ENTRADA)
        snap = sim.detener()
        self.assertEqual(snap["estado"], ESTADO_DETENIDO)
        self.assertFalse(snap["esperando_entrada"])

    def test_errores_runtime_y_carga(self):
        # División por cero
        em_div = EmisorTM()
        em_div.emitRM("LDC", AC, 10, 0)
        em_div.emitRM("LDC", AC1, 0, 0)
        em_div.emitRO("DIV", AC, AC, AC1)
        em_div.emitRO("HALT", 0, 0, 0)
        res_div = ejecutar_tm(em_div.renderizar())
        self.assertEqual(res_div["estado"], ESTADO_ERROR)
        self.assertEqual(res_div["error"]["codigo"], "DIVISION_CERO")

        # Memoria de datos fuera de rango (lectura y escritura)
        em_dmem = EmisorTM()
        em_dmem.emitRM("LD", AC, -1, 0)
        res_dmem = ejecutar_tm(em_dmem.renderizar())
        self.assertEqual(res_dmem["error"]["codigo"], "DMEM_ERR")

        em_dmem2 = EmisorTM()
        em_dmem2.emitRM("ST", AC, 50, 0)
        res_dmem2 = ejecutar_tm(em_dmem2.renderizar(), daddr_size=16)
        self.assertEqual(res_dmem2["error"]["codigo"], "DMEM_ERR")

        # Memoria de instrucciones fuera de rango
        em_imem = EmisorTM()
        em_imem.emitRM("LDA", PC, 99, 0)
        res_imem = ejecutar_tm(em_imem.renderizar())
        self.assertEqual(res_imem["error"]["codigo"], "IMEM_ERR")

        # Límite de pasos en bucle infinito
        em_loop = EmisorTM()
        em_loop.emitRM("LDA", PC, -1, PC)
        res_loop = ejecutar_tm(em_loop.renderizar(), max_pasos=25)
        self.assertEqual(res_loop["estado"], ESTADO_ERROR)
        self.assertEqual(res_loop["error"]["codigo"], "LIMITE_PASOS")
        self.assertEqual(res_loop["pasos"], 25)

        # Errores de carga .tm
        for malo in (
            "0: BADOP 0,0,0",
            "0: LD 0,0,0",
            "0: ADD 0,0(0)",
            "0: LDC 9,1(0)",
            "linea sin formato",
        ):
            with self.subTest(malo=malo):
                with self.assertRaises(ErrorCargaTM):
                    simulador_tm.parsear_programa_tm(malo)


def compilar_y_ejecutar(fuente, entradas=None, max_pasos=1_000_000):
    """Ejecuta el pipeline completo: léxico -> sintáctico -> semántico -> TM -> simulador."""
    tokens, err_lex = lexer.analizar(fuente)
    assert not err_lex, f"Errores léxicos inesperados: {err_lex}"
    ast, err_sin = Parser(tokens, fuente).parse()
    assert not err_sin, f"Errores sintácticos inesperados: {err_sin}"
    sem = analizador_semantico.analizar(ast)
    assert not sem["errores_semanticos"], f"Errores semánticos inesperados: {sem['errores_semanticos']}"
    gen = generar_codigo_tm(sem["arbol_anotado"], sem["tabla_simbolos"])
    ej = ejecutar_tm(gen["codigo_tm"], entradas=entradas, max_pasos=max_pasos)
    return sem, gen, ej


class GeneradorTMEndToEndTests(unittest.TestCase):
    def test_aritmetica_precedencia_unarios_y_postfijos(self):
        fuente = """
        main {
            int a = 2 + 3 * 4, b;
            int c = (2 + 3) * 4;
            int d = -a + +5;
            b = a * 2 - 20 / (2 + 1);
            a++;
            c--;
            cout << a;
            cout << b;
            cout << c;
            cout << d;
        }
        """
        _, _, ej = compilar_y_ejecutar(fuente)
        self.assertEqual(ej["estado"], ESTADO_DETENIDO)
        # a: 14 -> 15; b: 28 - 6 = 22; c: 20 -> 19; d: -14 + 5 = -9
        self.assertEqual(ej["salidas"], [15, 22, 19, -9])

    def test_modulo_entero_positivos_y_negativos(self):
        fuente = """
        main {
            int x = 7, y = 3;
            cout << x % y;
            cout << -x % y;
            cout << x % -y;
            cout << -x % -y;
            cout << (17 % 5) + (19 % 4);
        }
        """
        _, _, ej = compilar_y_ejecutar(fuente)
        self.assertEqual(ej["estado"], ESTADO_DETENIDO)
        self.assertEqual(ej["salidas"], [1, -1, 1, -1, 5])

    def test_relacionales_y_logicos_con_cortocircuito(self):
        fuente = """
        main {
            int a = 10, b;
            cin >> b;
            bool ok = (a > 5) && !(b != 0) && (a == 10);
            bool cmp = (3 <= 3) && (4 >= 5 || 2 < 9);
            bool cc1 = (b != 0) && (a / b > 2);
            bool cc2 = (b == 0) || (a / b > 2);
            bool flag;
            cin >> flag;
            if ok && cmp && !cc1 && cc2 && flag then
                cout << 1;
            else
                cout << 0;
            end
            cout << flag;
        }
        """
        _, _, ej = compilar_y_ejecutar(fuente, entradas=[0, 7])
        self.assertEqual(ej["estado"], ESTADO_DETENIDO)
        self.assertEqual(ej["salidas"], [1, 1])

        _, _, ej_falso = compilar_y_ejecutar(fuente, entradas=[0, 0])
        self.assertEqual(ej_falso["estado"], ESTADO_DETENIDO)
        self.assertEqual(ej_falso["salidas"], [0, 0])

    def test_if_else_anidados_bloques_y_mapa_memoria(self):
        # G1.2 (positivo=0, negativo=1, nulo=2) + G1.3 (orden creciente) + bloques con llaves
        fuente = """
        main {
            int n, a, b, c;
            cin >> n;
            if n > 0 then
                cout << 0;
            else
                if n < 0 then
                    cout << 1;
                else
                    cout << 2;
                end
            end

            cin >> a;
            cin >> b;
            cin >> c;
            if a < b && b < c {
                int suma = a + b + c;
                cout << 1;
                cout << suma;
            } else {
                cout << 0;
            }
        }
        """
        sem, gen, ej1 = compilar_y_ejecutar(fuente, entradas=[-8, 2, 5, 9])
        self.assertEqual(ej1["salidas"], [1, 1, 16])

        # Verificar que direccion en bytes de Fase 3 no fue mutada y slot_tm es 0..N-1
        self.assertEqual([s["direccion"] for s in sem["tabla_simbolos"]], [0, 4, 8, 12, 16])
        self.assertEqual([m["slot_tm"] for m in gen["mapa_memoria"]], [0, 1, 2, 3, 4])

        _, _, ej2 = compilar_y_ejecutar(fuente, entradas=[0, 4, 4, 9])
        self.assertEqual(ej2["salidas"], [2, 0])

    def test_while_do_until_y_algoritmos_pdf2(self):
        # 1) do-until garantiza al menos una iteración aunque la condición sea verdadera desde el inicio
        fuente_do = """
        main {
            int x = 10;
            do
                cout << x;
                x++;
            until x > 5
        }
        """
        _, _, ej_do = compilar_y_ejecutar(fuente_do)
        self.assertEqual(ej_do["salidas"], [10])

        # 2) G1.4: término N de Fibonacci (0, 1, 1, 2, 3, 5, 8...)
        fuente_fib = """
        main {
            int n;
            cin >> n;
            if n <= 1 then
                cout << 0;
            else
                if n == 2 then
                    cout << 1;
                else
                    int a = 0, b = 1, c = 1, i = 3;
                    while i <= n
                        c = a + b;
                        a = b;
                        b = c;
                        i++;
                    end
                    cout << b;
                end
            end
        }
        """
        self.assertEqual(compilar_y_ejecutar(fuente_fib, entradas=[1])[2]["salidas"], [0])
        self.assertEqual(compilar_y_ejecutar(fuente_fib, entradas=[2])[2]["salidas"], [1])
        self.assertEqual(compilar_y_ejecutar(fuente_fib, entradas=[7])[2]["salidas"], [8])

        # 3) G11.4: Conjetura de ULAM
        fuente_ulam = """
        main {
            int n;
            cin >> n;
            cout << n;
            while n != 1
                if n % 2 == 0 then
                    n = n / 2;
                else
                    n = n * 3 + 1;
                end
                cout << n;
            end
        }
        """
        _, _, ej_ulam = compilar_y_ejecutar(fuente_ulam, entradas=[26])
        self.assertEqual(ej_ulam["salidas"], [26, 13, 40, 20, 10, 5, 16, 8, 4, 2, 1])

        # 4) G9.4: Primos menores a M con while anidados
        fuente_primos = """
        main {
            int m, num = 2, cuenta = 0;
            cin >> m;
            while num < m
                int div = 2;
                bool primo = true;
                while div * div <= num && primo
                    if num % div == 0 then
                        primo = false;
                    end
                    div++;
                end
                if primo then
                    cout << num;
                    cuenta++;
                end
                num++;
            end
            cout << cuenta;
        }
        """
        _, _, ej_primos = compilar_y_ejecutar(fuente_primos, entradas=[15])
        self.assertEqual(ej_primos["salidas"], [2, 3, 5, 7, 11, 13, 6])

    def test_multiples_in_y_centinela_negativo(self):
        # G8.4: Contar ceros hasta recibir centinela -1
        fuente_centinela = """
        main {
            int num, ceros = 0;
            cin >> num;
            while num != -1
                if num == 0 then
                    ceros++;
                end
                cin >> num;
            end
            cout << ceros;
        }
        """
        _, gen, ej = compilar_y_ejecutar(fuente_centinela, entradas=[0, 5, 0, -2, 0, -1])
        self.assertEqual(ej["estado"], ESTADO_DETENIDO)
        self.assertEqual(ej["salidas"], [3])

        # Verificar también en modo interactivo pausable sobre el mismo .tm
        sim = SimuladorTM()
        sim.cargar_texto(gen["codigo_tm"])
        for entrada in (0, 9, 0, -1):
            snap = sim.ejecutar()
            self.assertEqual(snap["estado"], ESTADO_ESPERANDO_ENTRADA)
            sim.proporcionar_entrada(entrada)
        snap_fin = sim.ejecutar()
        self.assertEqual(snap_fin["estado"], ESTADO_DETENIDO)
        self.assertEqual(snap_fin["salidas"], [2])

        # G1.1: 4 enteros en orden inverso
        fuente_inv = """
        main {
            int a, b, c, d;
            cin >> a;
            cin >> b;
            cin >> c;
            cin >> d;
            cout << d;
            cout << c;
            cout << b;
            cout << a;
        }
        """
        _, _, ej_inv = compilar_y_ejecutar(fuente_inv, entradas=[10, 20, 30, 40])
        self.assertEqual(ej_inv["salidas"], [40, 30, 20, 10])

    def test_bloqueo_semantico_y_opcodes_estandar_louden(self):
        # 1) Bloqueo ante AST con errores semánticos (prueba.txt tiene 6 errores)
        fuente_err = leer_fuente(BASE / "prueba.txt")
        tokens, _ = lexer.analizar(fuente_err)
        ast_err, _ = Parser(tokens, fuente_err).parse()
        sem_err = analizador_semantico.analizar(ast_err)
        with self.assertRaises(ErrorGeneracionTM):
            generar_codigo_tm(sem_err["arbol_anotado"], sem_err["tabla_simbolos"])

        # 2) Verificar que programas int/bool (incluyendo ^ entero) usan solo opcodes estándar Louden
        _, gen, ej = compilar_y_ejecutar("main { int x = 4, y = 2; cout << (x + y) % 5 + 2 ^ 3; }")
        self.assertEqual(ej["salidas"], [9])
        self.assertFalse(gen["usa_extension_float"])
        opcodes_usados = {inst["opcode"] for inst in gen["instrucciones_tm"]}
        self.assertTrue(opcodes_usados.issubset(OPCODES_RO | OPCODES_RM))


class Fase3FloatYPotenciaTests(unittest.TestCase):
    def test_aritmetica_float_precedencia_unarios_y_postfijos(self):
        fuente = """
        main {
            int ent = 7 / 2;
            float a = 7.0 / 2.0;
            float b = 2.0 + 3.0 * 4.5;
            float c = (2.0 + 3.0) * 4.5;
            float d = -a + +1.5;
            a++;
            d--;
            cout << ent;
            cout << a;
            cout << b;
            cout << c;
            cout << d;
        }
        """
        _, gen, ej = compilar_y_ejecutar(fuente)
        self.assertEqual(ej["estado"], ESTADO_DETENIDO)
        self.assertTrue(gen["usa_extension_float"])
        self.assertEqual(ej["salidas"][0], 3)
        self.assertIsInstance(ej["salidas"][0], int)
        self.assertAlmostEqual(ej["salidas"][1], 4.5)
        self.assertAlmostEqual(ej["salidas"][2], 15.5)
        self.assertAlmostEqual(ej["salidas"][3], 22.5)
        self.assertAlmostEqual(ej["salidas"][4], -3.0)

    def test_promociones_implicitas_int_a_float(self):
        fuente = """
        main {
            int x = 2;
            float y = 3.5;
            float z = x + y;
            float w = 2 + 3;
            bool c1 = x < 2.5;
            bool c2 = 3 == 3.0;
            bool c3 = 4 >= 4.1;
            cout << z;
            cout << w;
            cout << c1;
            cout << c2;
            cout << c3;
        }
        """
        _, gen, ej = compilar_y_ejecutar(fuente)
        self.assertEqual(ej["estado"], ESTADO_DETENIDO)
        self.assertTrue(any(i["opcode"] == "ITOF" for i in gen["instrucciones_tm"]))
        self.assertAlmostEqual(ej["salidas"][0], 5.5)
        self.assertAlmostEqual(ej["salidas"][1], 5.0)
        self.assertIsInstance(ej["salidas"][1], float)
        self.assertEqual(ej["salidas"][2:], [1, 1, 0])

    def test_cin_cout_float_batch_e_interactivo(self):
        fuente = """
        main {
            float precio, descuento;
            cin >> precio;
            cin >> descuento;
            cout << precio - descuento;
        }
        """
        _, gen, ej = compilar_y_ejecutar(fuente, entradas=[125.75, 25])
        self.assertEqual(ej["estado"], ESTADO_DETENIDO)
        self.assertAlmostEqual(ej["salidas"][0], 100.75)

        sim = SimuladorTM()
        sim.cargar_texto(gen["codigo_tm"])
        snap1 = sim.ejecutar()
        self.assertEqual(snap1["estado"], ESTADO_ESPERANDO_ENTRADA)
        self.assertEqual(snap1["esperando_tipo"], "float")

        for invalida in ("abc", "nan", "inf", True, None):
            with self.assertRaises(ValueError):
                sim.proporcionar_entrada(invalida)
            self.assertEqual(sim.estado, ESTADO_ESPERANDO_ENTRADA)

        sim.proporcionar_entrada("-2.5")
        snap2 = sim.ejecutar()
        self.assertEqual(snap2["estado"], ESTADO_ESPERANDO_ENTRADA)
        self.assertEqual(snap2["esperando_tipo"], "float")

        sim.proporcionar_entrada("4")
        snap_fin = sim.ejecutar()
        self.assertEqual(snap_fin["estado"], ESTADO_DETENIDO)
        self.assertAlmostEqual(snap_fin["salidas"][0], -6.5)

    def test_potencia_constante_variable_y_asociatividad(self):
        # 1) Potencia entera estándar: 2^3^2 == 512, -2^2 == -4, 5^0 == 1
        fuente_ent = """
        main {
            int p = 2 ^ 3 ^ 2;
            int neg = -2 ^ 2;
            int cero = 5 ^ 0;
            cout << p;
            cout << neg;
            cout << cero;
        }
        """
        _, gen_ent, ej_ent = compilar_y_ejecutar(fuente_ent)
        self.assertFalse(gen_ent["usa_extension_float"])
        self.assertEqual(ej_ent["salidas"], [512, -4, 1])

        # 2) Potencia real (exponentes negativos, fraccionarios, negativos a entero)
        fuente_real = """
        main {
            float a = 2 ^ -1;
            float b = 9.0 ^ 0.5;
            float c = (-2.0) ^ 3;
            cout << a;
            cout << b;
            cout << c;
        }
        """
        _, _, ej_real = compilar_y_ejecutar(fuente_real)
        self.assertAlmostEqual(ej_real["salidas"][0], 0.5)
        self.assertAlmostEqual(ej_real["salidas"][1], 3.0)
        self.assertAlmostEqual(ej_real["salidas"][2], -8.0)

        # 3) G3.4: Serie 1^1 + 2^2 + 3^3 + ... + N^N
        fuente_serie = """
        main {
            int n, i = 1;
            float suma = 0.0;
            cin >> n;
            while i <= n
                suma = suma + i ^ i;
                i++;
            end
            cout << suma;
        }
        """
        _, _, ej_serie = compilar_y_ejecutar(fuente_serie, entradas=[4])
        # 1 + 4 + 27 + 256 = 288.0
        self.assertAlmostEqual(ej_serie["salidas"][0], 288.0)

        # 4) G4.2: VAL = 100*V (NUM=1), 100^V (NUM=2), 100/V (NUM=3), 0 (otro)
        fuente_g42 = """
        main {
            int num, v;
            float val = 0.0;
            cin >> num;
            cin >> v;
            if num == 1 then
                val = 100 * v;
            else
                if num == 2 then
                    val = 100 ^ v;
                else
                    if num == 3 then
                        val = 100.0 / v;
                    else
                        val = 0;
                    end
                end
            end
            cout << val;
        }
        """
        self.assertAlmostEqual(compilar_y_ejecutar(fuente_g42, entradas=[1, 4])[2]["salidas"][0], 400.0)
        self.assertAlmostEqual(compilar_y_ejecutar(fuente_g42, entradas=[2, 3])[2]["salidas"][0], 1000000.0)
        self.assertAlmostEqual(compilar_y_ejecutar(fuente_g42, entradas=[3, 8])[2]["salidas"][0], 12.5)
        self.assertAlmostEqual(compilar_y_ejecutar(fuente_g42, entradas=[9, 5])[2]["salidas"][0], 0.0)

    def test_errores_runtime_float_y_dominio_potencia(self):
        # División entre 0.0 en runtime
        fuente_div0 = """
        main {
            float x = 10.0, d;
            cin >> d;
            cout << x / d;
        }
        """
        _, _, ej_div0 = compilar_y_ejecutar(fuente_div0, entradas=[0.0])
        self.assertEqual(ej_div0["estado"], ESTADO_ERROR)
        self.assertEqual(ej_div0["error"]["codigo"], "DIVISION_CERO")

        # Base negativa con exponente fraccionario en runtime
        fuente_dom1 = """
        main {
            float b, e;
            cin >> b;
            cin >> e;
            cout << b ^ e;
        }
        """
        _, _, ej_dom1 = compilar_y_ejecutar(fuente_dom1, entradas=[-4.0, 0.5])
        self.assertEqual(ej_dom1["estado"], ESTADO_ERROR)
        self.assertEqual(ej_dom1["error"]["codigo"], "DOMINIO_POTENCIA")

        # 0.0 elevado a exponente negativo en runtime
        _, _, ej_dom2 = compilar_y_ejecutar(fuente_dom1, entradas=[0.0, -2.0])
        self.assertEqual(ej_dom2["estado"], ESTADO_ERROR)
        self.assertEqual(ej_dom2["error"]["codigo"], "DOMINIO_POTENCIA")

    def test_ejercicios_pdf2_con_float(self):
        # 1) G2.3: Impuesto escalonado
        fuente_imp = """
        main {
            float prebas, imp = 0.0, pretot;
            cin >> prebas;
            if prebas > 500.0 then
                imp = 20.0 * 0.30 + (prebas - 40.0) * 0.50;
            else
                if prebas > 40.0 then
                    imp = 20.0 * 0.30 + (prebas - 40.0) * 0.40;
                else
                    if prebas > 20.0 then
                        imp = (prebas - 20.0) * 0.30;
                    end
                end
            end
            pretot = prebas + imp;
            cout << pretot;
        }
        """
        for entrada, esperado in ((15.0, 15.0), (30.0, 33.0), (100.0, 130.0), (600.0, 886.0)):
            with self.subTest(costo=entrada):
                _, _, ej = compilar_y_ejecutar(fuente_imp, entradas=[entrada])
                self.assertAlmostEqual(ej["salidas"][0], esperado)

        # 2) G5.1: Área y volumen de cilindro
        fuente_cil = """
        main {
            float r, h, pi = 3.14159265;
            cin >> r;
            cin >> h;
            float area = 2 * pi * r * h;
            float vol = pi * (r ^ 2) * h;
            cout << area;
            cout << vol;
        }
        """
        _, _, ej_cil = compilar_y_ejecutar(fuente_cil, entradas=[2.0, 5.0])
        self.assertAlmostEqual(ej_cil["salidas"][0], 62.831853, places=5)
        self.assertAlmostEqual(ej_cil["salidas"][1], 62.831853, places=5)

        # 3) G6.4: Serie alternante 1 - 1/2 + 1/3 - 1/4 ... +/- 1/N
        fuente_alt = """
        main {
            int n, i = 1;
            float suma = 0.0;
            cin >> n;
            while i <= n
                if i % 2 == 1 then
                    suma = suma + 1.0 / i;
                else
                    suma = suma - 1.0 / i;
                end
                i++;
            end
            cout << suma;
        }
        """
        _, _, ej_alt = compilar_y_ejecutar(fuente_alt, entradas=[4])
        self.assertAlmostEqual(ej_alt["salidas"][0], 1.0 - 0.5 + (1.0 / 3.0) - 0.25)

        # 4) G8.2: P^3 + Q^4 - 2*P^2 < 680 (100% opcodes estándar Louden)
        fuente_g82 = """
        main {
            int p, q;
            cin >> p;
            cin >> q;
            if p ^ 3 + q ^ 4 - 2 * (p ^ 2) < 680 then
                cout << 1;
            else
                cout << 0;
            end
        }
        """
        _, gen_g82, ej_g82_si = compilar_y_ejecutar(fuente_g82, entradas=[2, 3])
        self.assertFalse(gen_g82["usa_extension_float"])
        self.assertEqual(ej_g82_si["salidas"], [1])
        self.assertEqual(compilar_y_ejecutar(fuente_g82, entradas=[5, 5])[2]["salidas"], [0])


def compilar_a_ast_valido(fuente):
    tokens, err_lex = lexer.analizar(fuente)
    assert not err_lex, f"Errores léxicos inesperados: {err_lex}"
    ast, err_sin = Parser(tokens, fuente).parse()
    assert not err_sin, f"Errores sintácticos inesperados: {err_sin}"
    sem = analizador_semantico.analizar(ast)
    assert not sem["errores_semanticos"], f"Errores semánticos inesperados: {sem['errores_semanticos']}"
    return sem


class Fase4CodigoIntermedioTests(unittest.TestCase):
    def _verificar_integridad_etiquetas(self, res_ci):
        instrucciones = res_ci["instrucciones_ci"]
        definidas = {}
        for inst in instrucciones:
            if inst["op"] == "label":
                etiq = inst["res"]
                self.assertNotIn(etiq, definidas, f"Etiqueta duplicada: {etiq}")
                definidas[etiq] = inst["linea"]

        self.assertEqual(set(definidas), set(res_ci["etiquetas"]))
        saltos = []
        for inst in instrucciones:
            if inst["op"] in ("goto", "if_false", "if_true"):
                destino = inst["res"]
                self.assertIn(destino, definidas, f"Salto a etiqueta indefinida: {destino}")
                saltos.append((inst["linea"], definidas[destino]))
        return definidas, saltos

    def test_aritmetica_precedencia_modulo_potencia_y_conversion(self):
        fuente = """
        main {
            int a = 17 % 5, b = -a + +2;
            int p = 2 ^ 3 ^ 2;
            float r = a + 1.5 * b;
            a++;
            r--;
            cout << r;
        }
        """
        sem = compilar_a_ast_valido(fuente)
        res = generar_codigo_intermedio(sem["arbol_anotado"], sem["tabla_simbolos"])

        self.assertTrue(json.dumps(res))
        self.assertGreater(res["total_instrucciones"], 0)
        self.assertEqual(res["etiquetas"], [])

        ops = [i["op"] for i in res["instrucciones_ci"]]
        self.assertIn("%", ops)
        self.assertIn("u-", ops)
        self.assertIn("itof", ops)
        self.assertIn("write", ops)

        # Asociatividad derecha de ^: primero 3 ^ 2, luego 2 ^ t_pot
        potencias = [i for i in res["instrucciones_ci"] if i["op"] == "^"]
        self.assertEqual(len(potencias), 2)
        self.assertEqual((potencias[0]["arg1"], potencias[0]["arg2"]), ("3", "2"))
        self.assertEqual((potencias[1]["arg1"], potencias[1]["arg2"]), ("2", potencias[0]["res"]))

        # Postfijos: + 1 en int y - 1.0 en float
        textos = [i["texto"] for i in res["instrucciones_ci"]]
        self.assertTrue(any("= a + 1" in t for t in textos))
        self.assertTrue(any("= r - 1.0" in t for t in textos))

    def test_relacionales_y_logicos_cortocircuito(self):
        fuente = """
        main {
            int x = 3, y = 5;
            bool ok = !(x < y) || (x <= y && y > 0 && x >= 1 && x != y && !(x == y));
            cout << ok;
        }
        """
        sem = compilar_a_ast_valido(fuente)
        res = generarCodigoIntermedio(sem["arbol_anotado"], sem["tabla_simbolos"])
        self._verificar_integridad_etiquetas(res)

        ops = [i["op"] for i in res["instrucciones_ci"]]
        for op in ("<", "<=", ">", ">=", "!=", "==", "!", "if_false", "if_true", "goto", "label"):
            self.assertIn(op, ops)

    def test_estructuras_control_y_bloques(self):
        fuente = """
        main {
            int i = 0, suma = 0;
            if i == 0 then
                if suma == 0 then
                    suma = 1;
                else
                    suma = 2;
                end
            end
            while i < 3 {
                int local = i;
                suma = suma + local;
                i++;
            }
            do
                i--;
            until i == 0
            cout << suma;
        }
        """
        sem = compilar_a_ast_valido(fuente)
        res = generar_codigo_intermedio(sem["arbol_anotado"], sem["tabla_simbolos"])
        _, saltos = self._verificar_integridad_etiquetas(res)
        # Deben existir saltos hacia atrás (while y do-until) y hacia adelante (if/while)
        self.assertTrue(any(dest < origen for origen, dest in saltos))
        self.assertTrue(any(dest > origen for origen, dest in saltos))

    def test_paralelo_tm_y_ci_sobre_mismo_ast_con_ejercicios_pdf2(self):
        # 1) G8.4: entero con centinela -1
        fuente_g84 = """
        main {
            int num, ceros = 0;
            cin >> num;
            while num != -1
                if num == 0 then
                    ceros++;
                end
                cin >> num;
            end
            cout << ceros;
        }
        """
        # 2) G3.4: float + potencia variable i ^ i
        fuente_g34 = """
        main {
            int n, i = 1;
            float suma = 0.0;
            cin >> n;
            while i <= n
                suma = suma + i ^ i;
                i++;
            end
            cout << suma;
        }
        """
        with tempfile.TemporaryDirectory() as tmp:
            for idx, (fuente, entradas, esperado) in enumerate((
                (fuente_g84, [0, 7, 0, -1], 2),
                (fuente_g34, [4], 288.0),
            )):
                with self.subTest(caso=idx):
                    sem = compilar_a_ast_valido(fuente)
                    ast_original = deepcopy(sem["arbol_anotado"])
                    ruta_tm = Path(tmp) / f"prog_{idx}.tm"
                    ruta_ci = Path(tmp) / f"prog_{idx}.ci"

                    res_tm = generar_codigo_tm(sem["arbol_anotado"], sem["tabla_simbolos"], archivo_salida=ruta_tm)
                    res_ci = generar_codigo_intermedio(sem["arbol_anotado"], sem["tabla_simbolos"], archivo_salida=ruta_ci)

                    # El AST no fue mutado por ninguno de los dos generadores
                    self.assertEqual(sem["arbol_anotado"], ast_original)
                    self._verificar_integridad_etiquetas(res_ci)
                    self.assertTrue(ruta_tm.exists() and ruta_ci.exists())
                    self.assertEqual(ruta_ci.read_text(encoding="utf-8"), res_ci["codigo_ci"])
                    self.assertIn("read ", res_ci["codigo_ci"])
                    self.assertIn("write ", res_ci["codigo_ci"])
                    if idx == 1:
                        self.assertIn("itof(", res_ci["codigo_ci"])
                        self.assertIn("^", res_ci["codigo_ci"])

                    ej = ejecutar_tm(res_tm["codigo_tm"], entradas=entradas)
                    self.assertEqual(ej["estado"], ESTADO_DETENIDO)
                    self.assertAlmostEqual(ej["salidas"][0], esperado)

    def test_bloqueo_ci_ante_errores_semanticos(self):
        fuente_err = leer_fuente(BASE / "prueba.txt")
        tokens, _ = lexer.analizar(fuente_err)
        ast_err, _ = Parser(tokens, fuente_err).parse()
        sem_err = analizador_semantico.analizar(ast_err)
        with self.assertRaises(ErrorGeneracionCI):
            generar_codigo_intermedio(sem_err["arbol_anotado"], sem_err["tabla_simbolos"])


class Fase5IntegracionCLIEelTests(unittest.TestCase):
    def test_cli_intermedio_y_ejecucion_valido_y_bloqueado(self):
        fuente_ok = """
        main {
            int n, i = 1;
            float suma = 0.0;
            cin >> n;
            while i <= n
                suma = suma + i ^ i;
                i++;
            end
            cout << suma;
        }
        """
        with tempfile.TemporaryDirectory() as tmp:
            ruta_src = Path(tmp) / "serie.txt"
            carpeta_exp = Path(tmp) / "salida"
            ruta_src.write_text(fuente_ok, encoding="utf-8")

            proc_int = subprocess.run(
                [sys.executable, str(BASE / "compilador.py"), "intermedio", str(ruta_src), "--exportar", str(carpeta_exp)],
                capture_output=True, text=True, encoding="utf-8", check=True,
            )
            res_int = json.loads(proc_int.stdout)
            self.assertTrue(res_int["implementado"])
            self.assertTrue(res_int["tm_generado"])
            self.assertTrue(res_int["ci_generado"])
            self.assertEqual(res_int["errores"], [])
            self.assertTrue((carpeta_exp / "serie.tm").exists())
            self.assertTrue((carpeta_exp / "serie.ci").exists())
            self.assertTrue((carpeta_exp / "mapa_memoria.json").exists())

            # Ejecución vía --entradas
            proc_ej = subprocess.run(
                [sys.executable, str(BASE / "compilador.py"), "ejecucion", str(ruta_src), "--entradas", "4"],
                capture_output=True, text=True, encoding="utf-8", check=True,
            )
            res_ej = json.loads(proc_ej.stdout)
            self.assertTrue(res_ej["ejecucion_realizada"])
            self.assertEqual(res_ej["ejecucion"]["estado"], ESTADO_DETENIDO)
            self.assertAlmostEqual(res_ej["ejecucion"]["salidas"][0], 288.0)

            # Ejecución vía stdin piped
            proc_stdin = subprocess.run(
                [sys.executable, str(BASE / "compilador.py"), "ejecucion", str(ruta_src)],
                input="3\n", capture_output=True, text=True, encoding="utf-8", check=True,
            )
            res_stdin = json.loads(proc_stdin.stdout)
            self.assertAlmostEqual(res_stdin["ejecucion"]["salidas"][0], 32.0)

            # Ejecución sin entradas no bloquea: pausa limpiamente esperando entrada
            proc_pausa = subprocess.run(
                [sys.executable, str(BASE / "compilador.py"), "ejecucion", str(ruta_src)],
                input="", capture_output=True, text=True, encoding="utf-8", check=True,
            )
            res_pausa = json.loads(proc_pausa.stdout)
            self.assertEqual(res_pausa["ejecucion"]["estado"], ESTADO_ESPERANDO_ENTRADA)

        # Bloqueo sobre prueba.txt
        for fase in ("intermedio", "ejecucion"):
            with self.subTest(fase=fase):
                proc_err = subprocess.run(
                    [sys.executable, str(BASE / "compilador.py"), fase, str(BASE / "prueba.txt")],
                    capture_output=True, text=True, encoding="utf-8", check=True,
                )
                res_err = json.loads(proc_err.stdout)
                self.assertTrue(res_err["implementado"])
                self.assertFalse(res_err["tm_generado"])
                self.assertEqual(res_err["codigo_tm"], "")
                self.assertEqual(res_err["codigo_ci"], "")
                self.assertEqual(len(res_err["errores"]), 6)

    def test_ide_sesiones_interactivas_y_exportacion_tm_ci(self):
        fake_eel = types.SimpleNamespace(init=lambda _: None, expose=lambda f: f)
        with patch.dict(sys.modules, {"eel": fake_eel}):
            import importlib
            import main_ide
            importlib.reload(main_ide)

        fuente = """
        main {
            int num, ceros = 0;
            float factor;
            cin >> factor;
            cin >> num;
            while num != -1
                if num == 0 then
                    ceros++;
                end
                cin >> num;
            end
            cout << ceros * factor;
        }
        """
        inicio = main_ide.iniciar_ejecucion_tm(fuente)
        self.assertTrue(inicio["tm_generado"])
        self.assertIsNotNone(inicio["sesion_id"])
        self.assertEqual(inicio["ejecucion"]["estado"], ESTADO_ESPERANDO_ENTRADA)
        self.assertEqual(inicio["ejecucion"]["esperando_tipo"], "float")

        sid = inicio["sesion_id"]
        # Entrada inválida mantiene sesión activa
        bad = main_ide.enviar_entrada_tm(sid, "texto")
        self.assertIsNotNone(bad["error_entrada"])
        self.assertEqual(bad["sesion_id"], sid)

        # Enviar factor float y dos enteros antes de cancelar o terminar
        s1 = main_ide.enviar_entrada_tm(sid, "2.5")
        self.assertIsNone(s1["error_entrada"])
        self.assertEqual(s1["ejecucion"]["esperando_tipo"], "int")
        main_ide.enviar_entrada_tm(sid, "0")
        main_ide.enviar_entrada_tm(sid, "0")
        fin = main_ide.enviar_entrada_tm(sid, "-1")
        self.assertIsNone(fin["sesion_id"])
        self.assertEqual(fin["ejecucion"]["estado"], ESTADO_DETENIDO)
        self.assertAlmostEqual(fin["ejecucion"]["salidas"][0], 5.0)

        # Detener sesión activa
        inicio2 = main_ide.iniciar_ejecucion_tm(fuente)
        sid2 = inicio2["sesion_id"]
        det = main_ide.detener_ejecucion_tm(sid2)
        self.assertIsNone(det["sesion_id"])
        self.assertEqual(det["ejecucion"]["estado"], ESTADO_DETENIDO)
        self.assertNotIn(sid2, main_ide.SESIONES_TM)

        # Bloqueo con prueba.txt y exportación
        bloq = main_ide.iniciar_ejecucion_tm(leer_fuente(BASE / "prueba.txt"))
        self.assertFalse(bloq["tm_generado"])
        self.assertIsNone(bloq["sesion_id"])
        self.assertIsNone(bloq["ejecucion"])

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(main_ide, "Tk"), patch.object(main_ide.filedialog, "askdirectory", return_value=tmp):
                exp = main_ide.exportar_codigo_py(fuente)
            self.assertEqual(exp["ruta"], tmp)
            self.assertTrue((Path(tmp) / "programa.tm").exists())
            self.assertTrue((Path(tmp) / "programa.ci").exists())
            self.assertTrue((Path(tmp) / "mapa_memoria.json").exists())


if __name__ == "__main__":
    unittest.main()
