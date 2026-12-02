"""Generador de código objeto TM (Tiny Machine) a partir del AST anotado.

Equivalente en Python a cgen.h y cgen.c del proyecto de referencia de Louden,
adaptado al AST en diccionarios y a la tabla de símbolos del compilador UAA.
Soporta tipos `int`, `bool` y `float`, promociones implícitas `int -> float` y
el operador potencia `^`. Los programas `int`/`bool` usan únicamente opcodes estándar.
"""

from pathlib import Path

from emisor_tm import (
    AC,
    AC1,
    GP,
    MP,
    OPCODES_RM_EXT,
    OPCODES_RO_EXT,
    PC,
    EmisorTM,
)

SALTOS_RELACIONALES = {
    "<": "JLT",
    "<=": "JLE",
    ">": "JGT",
    ">=": "JGE",
    "==": "JEQ",
    "!=": "JNE",
}
_OPCODES_EXTENDIDOS = OPCODES_RO_EXT | OPCODES_RM_EXT
_CLASES_STMT = frozenset({
    "programa", "main", "bloque", "declaracion", "asignacion",
    "postfijo", "cin", "cout", "if", "while", "do_until",
})
_CLASES_EXP = frozenset({"identificador", "literal", "unario", "binario"})


class ErrorGeneracionTM(RuntimeError):
    """Se lanza cuando el AST o alguna construcción no puede traducirse a TM."""


class GeneradorTM:
    """Recorre el AST semánticamente validado y emite instrucciones TM."""

    def __init__(self, trace_code=True, emisor_factory=None):
        self.trace_code = bool(trace_code)
        self._emisor_factory = emisor_factory or (lambda: EmisorTM(trace_code=self.trace_code))
        self.emisor = None
        self.tmp_offset = 0
        self._mapa_slots = {}
        self._slots_info = {}

    def _construir_mapa_memoria(self, tabla_simbolos):
        """Asigna celdas TM consecutivas (0, 1, 2...) respecto a GP sin mutar la tabla."""
        self._mapa_slots = {}
        self._slots_info = {}
        if not tabla_simbolos:
            return
        for simbolo in sorted(tabla_simbolos, key=lambda s: s["id"]):
            sid = simbolo["id"]
            slot = len(self._mapa_slots)
            self._mapa_slots[sid] = slot
            self._slots_info[sid] = {
                "simbolo_id": sid,
                "nombre": simbolo["nombre"],
                "tipo": simbolo["tipo"],
                "ambito": simbolo.get("ambito", ""),
                "slot_tm": slot,
            }

    def _obtener_slot(self, nodo):
        sid = nodo.get("simbolo_id")
        if sid is None:
            raise ErrorGeneracionTM(
                f"El identificador '{nodo.get('value', '?')}' no tiene 'simbolo_id' asignado."
            )
        if sid not in self._mapa_slots:
            slot = len(self._mapa_slots)
            self._mapa_slots[sid] = slot
            self._slots_info[sid] = {
                "simbolo_id": sid,
                "nombre": nodo.get("value", f"sym_{sid}"),
                "tipo": nodo.get("tipo", "int"),
                "ambito": nodo.get("ambito", ""),
                "slot_tm": slot,
            }
        return self._mapa_slots[sid]

    def _reservar_temporal(self):
        offset = self.tmp_offset
        self.tmp_offset -= 1
        return offset

    def _liberar_temporal(self):
        self.tmp_offset += 1

    @staticmethod
    def _tipo_efectivo(nodo):
        return nodo.get("tipo_efectivo") or nodo.get("tipo")

    def _aplicar_conversion(self, nodo):
        conversion = nodo.get("conversion")
        if conversion == {"de": "int", "a": "float"}:
            self.emisor.emitRO("ITOF", AC, AC, 0, "promote int to float")

    def _emitir_prologo(self, codefile="programa.tm"):
        self.emisor.emitComment("TINY Compilation to TM Code")
        self.emisor.emitComment(f"File: {codefile}")
        self.emisor.emitComment("Standard prelude:")
        self.emisor.emitRM("LD", MP, 0, AC, "load maxaddress from location 0")
        self.emisor.emitRM("ST", AC, 0, AC, "clear location 0")
        self.emisor.emitComment("End of standard prelude.")

    def _emitir_epilogo(self):
        self.emisor.emitComment("End of execution.")
        self.emisor.emitRO("HALT", 0, 0, 0, "")

    def codeGen(self, syntax_tree, codefile="programa.tm", tabla_simbolos=None, archivo_salida=None):
        """Interfaz equivalente a codeGen(syntaxTree, codefile) de CGEN.H/CGEN.C."""
        if not isinstance(syntax_tree, dict) or not syntax_tree.get("valido"):
            raise ErrorGeneracionTM(
                "No se puede generar código TM: el AST contiene errores semánticos o es inválido."
            )

        nombre_archivo = Path(archivo_salida).name if archivo_salida is not None else (codefile or "programa.tm")
        self._construir_mapa_memoria(tabla_simbolos)
        self.emisor = self._emisor_factory()
        self.tmp_offset = 0

        self._emitir_prologo(nombre_archivo)
        self.cGen(syntax_tree)
        self._emitir_epilogo()

        if archivo_salida is not None:
            self.emisor.escribir_archivo(archivo_salida)

        instrucciones = self.emisor.instrucciones_estructuradas()
        return {
            "codigo_tm": self.emisor.renderizar(),
            "instrucciones_tm": instrucciones,
            "mapa_memoria": list(self._slots_info.values()),
            "total_instrucciones": self.emisor.highEmitLoc,
            "usa_extension_float": any(i["opcode"] in _OPCODES_EXTENDIDOS for i in instrucciones),
        }

    def generar(self, ast_anotado, tabla_simbolos=None, archivo_salida=None, codefile="programa.tm"):
        """Traduce un AST validado y devuelve el listado TM, metadatos y mapa de memoria."""
        return self.codeGen(
            ast_anotado,
            codefile=codefile,
            tabla_simbolos=tabla_simbolos,
            archivo_salida=archivo_salida,
        )

    def cGen(self, nodo):
        """Recorrido recursivo fiel a cGen(TreeNode * tree) de CGEN.C."""
        if nodo is None:
            return
        clase = nodo.get("clase")
        if clase in _CLASES_STMT:
            self.genStmt(nodo)
        elif clase in _CLASES_EXP:
            self.genExp(nodo)
        else:
            raise ErrorGeneracionTM(f"Clase de nodo AST no soportada para TM: {clase!r}.")

    _gen_nodo = cGen

    def genStmt(self, nodo):
        """Genera código para un nodo de sentencia (equivalente a genStmt en CGEN.C)."""
        clase = nodo.get("clase")
        if clase in ("programa", "main", "bloque"):
            for hijo in nodo.get("children", []):
                self.cGen(hijo)
        elif clase == "declaracion":
            self._gen_declaracion(nodo)
        elif clase == "asignacion":
            self._gen_asignacion(nodo)
        elif clase == "postfijo":
            self._gen_postfijo(nodo)
        elif clase == "cin":
            self._gen_cin(nodo)
        elif clase == "cout":
            self._gen_cout(nodo)
        elif clase == "if":
            self._gen_if(nodo)
        elif clase == "while":
            self._gen_while(nodo)
        elif clase == "do_until":
            self._gen_do_until(nodo)
        else:
            raise ErrorGeneracionTM(f"Sentencia AST no soportada para TM: {clase!r}.")

    def genExp(self, nodo):
        """Genera código para un nodo de expresión (equivalente a genExp en CGEN.C)."""
        clase = nodo.get("clase")
        if clase == "identificador":
            self._gen_identificador(nodo)
        elif clase == "literal":
            self._gen_literal(nodo)
        elif clase == "unario":
            self._gen_unario(nodo)
        elif clase == "binario":
            self._gen_binario(nodo)
        else:
            raise ErrorGeneracionTM(f"Expresión AST no soportada para TM: {clase!r}.")

    def _gen_declaracion(self, nodo):
        for var in nodo.get("children", []):
            slot = self._obtener_slot(var)
            inicializadores = var.get("children", [])
            if inicializadores:
                self.emisor.emitComment(f"-> init {var.get('value')}")
                self.cGen(inicializadores[0])
                self.emisor.emitRM("ST", AC, slot, GP, "assign: store value")
                self.emisor.emitComment("<- init")

    def _gen_identificador(self, nodo):
        self.emisor.emitComment("-> Id")
        slot = self._obtener_slot(nodo)
        self.emisor.emitRM("LD", AC, slot, GP, "load id value")
        self._aplicar_conversion(nodo)
        self.emisor.emitComment("<- Id")

    def _gen_literal(self, nodo):
        self.emisor.emitComment("-> Const")
        tipo = nodo.get("tipo")
        if tipo == "bool":
            val = 1 if nodo.get("value") == "true" else 0
            self.emisor.emitRM("LDC", AC, val, 0, "load const")
        elif tipo == "int":
            val = int(nodo.get("value"))
            self.emisor.emitRM("LDC", AC, val, 0, "load const")
        elif tipo == "float":
            val = float(nodo.get("value"))
            self.emisor.emitRM("LDCF", AC, val, 0, "load float const")
        else:
            raise ErrorGeneracionTM(f"Tipo de literal no soportado: {tipo!r}.")
        self._aplicar_conversion(nodo)
        self.emisor.emitComment("<- Const")

    def _gen_asignacion(self, nodo):
        destino, expr = nodo["children"]
        slot = self._obtener_slot(destino)
        self.emisor.emitComment("-> assign")
        self.cGen(expr)
        self.emisor.emitRM("ST", AC, slot, GP, "assign: store value")
        self.emisor.emitComment("<- assign")

    def _gen_postfijo(self, nodo):
        var = nodo["children"][0]
        slot = self._obtener_slot(var)
        op = nodo.get("operador")
        es_float = self._tipo_efectivo(var) == "float"
        self.emisor.emitComment(f"-> postfix {op}")
        self.emisor.emitRM("LD", AC, slot, GP, "load id value")
        if es_float:
            opcode = "ADDF" if op == "++" else "SUBF"
            self.emisor.emitRM("LDCF", AC1, 1.0, 0, "load float 1.0")
        else:
            opcode = "ADD" if op == "++" else "SUB"
            self.emisor.emitRM("LDC", AC1, 1, 0, "load const 1")
        self.emisor.emitRO(opcode, AC, AC, AC1, f"op {op}")
        self.emisor.emitRM("ST", AC, slot, GP, "assign: store value")
        self.emisor.emitComment("<- postfix")

    def _gen_cin(self, nodo):
        destino = nodo["children"][0]
        slot = self._obtener_slot(destino)
        tipo = destino.get("tipo")
        if tipo == "float":
            self.emisor.emitRO("INF", AC, 0, 0, "read float value")
        else:
            self.emisor.emitRO("IN", AC, 0, 0, "read integer value")
            if tipo == "bool":
                self.emisor.emitRM("JEQ", AC, 1, PC, "keep false if 0")
                self.emisor.emitRM("LDC", AC, 1, 0, "normalize bool true")
        self.emisor.emitRM("ST", AC, slot, GP, "read: store value")

    def _gen_cout(self, nodo):
        expr = nodo["children"][0]
        self.cGen(expr)
        if self._tipo_efectivo(expr) == "float":
            self.emisor.emitRO("OUTF", AC, 0, 0, "write ac float")
        else:
            self.emisor.emitRO("OUT", AC, 0, 0, "write ac")

    def _gen_unario(self, nodo):
        op = nodo.get("operador")
        operando = nodo["children"][0]
        self.emisor.emitComment(f"-> Unary {op}")
        self.cGen(operando)
        if op == "+":
            self._aplicar_conversion(nodo)
            self.emisor.emitComment("<- Unary")
            return
        if op == "-":
            if nodo.get("tipo") == "float":
                self.emisor.emitRM("LDCF", AC1, 0.0, 0, "load 0.0")
                self.emisor.emitRO("SUBF", AC, AC1, AC, "unary - float")
            else:
                self.emisor.emitRM("LDC", AC1, 0, 0, "load 0")
                self.emisor.emitRO("SUB", AC, AC1, AC, "unary -")
        elif op == "!":
            self.emisor.emitRM("JEQ", AC, 2, PC, "br if true")
            self.emisor.emitRM("LDC", AC, 0, 0, "false case")
            self.emisor.emitRM("LDA", PC, 1, PC, "unconditional jmp")
            self.emisor.emitRM("LDC", AC, 1, 0, "true case")
        else:
            raise ErrorGeneracionTM(f"Operador unario no soportado: {op!r}.")
        self._aplicar_conversion(nodo)
        self.emisor.emitComment("<- Unary")

    def _gen_potencia_entera(self, izq, der):
        """Calcula base^exp para enteros no negativos usando solo opcodes estándar TM."""
        self.emisor.emitComment("-> Op ^ (int)")
        self.cGen(izq)
        tmp_base = self._reservar_temporal()
        self.emisor.emitRM("ST", AC, tmp_base, MP, "op: push base")

        self.cGen(der)
        tmp_exp = self._reservar_temporal()
        self.emisor.emitRM("ST", AC, tmp_exp, MP, "op: push exp")

        tmp_res = self._reservar_temporal()
        self.emisor.emitRM("LDC", AC, 1, 0, "pow acc = 1")
        self.emisor.emitRM("ST", AC, tmp_res, MP, "store pow acc")

        inicio_bucle = self.emisor.emitSkip(0)
        self.emisor.emitRM("LD", AC, tmp_exp, MP, "load exp")
        salto_fin = self.emisor.emitSkip(1)

        self.emisor.emitRM("LD", AC1, tmp_res, MP, "load pow acc")
        self.emisor.emitRM("LD", AC, tmp_base, MP, "load base")
        self.emisor.emitRO("MUL", AC, AC1, AC, "op *")
        self.emisor.emitRM("ST", AC, tmp_res, MP, "store pow acc")

        self.emisor.emitRM("LD", AC, tmp_exp, MP, "load exp")
        self.emisor.emitRM("LDC", AC1, 1, 0, "load const 1")
        self.emisor.emitRO("SUB", AC, AC, AC1, "exp - 1")
        self.emisor.emitRM("ST", AC, tmp_exp, MP, "store exp")
        self.emisor.emitRM_Abs("LDA", PC, inicio_bucle, "pow loop")

        fin_bucle = self.emisor.emitSkip(0)
        self.emisor.emitBackup(salto_fin)
        self.emisor.emitRM_Abs("JLE", AC, fin_bucle, "pow end if exp <= 0")
        self.emisor.emitRestore()

        self.emisor.emitRM("LD", AC, tmp_res, MP, "load pow result")
        self._liberar_temporal()
        self._liberar_temporal()
        self._liberar_temporal()
        self.emisor.emitComment("<- Op")

    def _gen_binario(self, nodo):
        op = nodo.get("operador")
        izq, der = nodo["children"]

        if op == "&&":
            self._gen_and(izq, der)
            return
        if op == "||":
            self._gen_or(izq, der)
            return
        if op == "%":
            self._gen_modulo(izq, der)
            return
        if op == "^" and nodo.get("tipo") == "int":
            self._gen_potencia_entera(izq, der)
            self._aplicar_conversion(nodo)
            return

        self.emisor.emitComment("-> Op")
        self.cGen(izq)
        tmp = self._reservar_temporal()
        self.emisor.emitRM("ST", AC, tmp, MP, "op: push left")
        self.cGen(der)
        self.emisor.emitRM("LD", AC1, tmp, MP, "op: load left")
        self._liberar_temporal()

        es_float = nodo.get("tipo") == "float"
        if op == "^":
            self.emisor.emitRO("POWF", AC, AC1, AC, "op ^")
        elif op == "+":
            self.emisor.emitRO("ADDF" if es_float else "ADD", AC, AC1, AC, "op +")
        elif op == "-":
            self.emisor.emitRO("SUBF" if es_float else "SUB", AC, AC1, AC, "op -")
        elif op == "*":
            self.emisor.emitRO("MULF" if es_float else "MUL", AC, AC1, AC, "op *")
        elif op == "/":
            self.emisor.emitRO("DIVF" if es_float else "DIV", AC, AC1, AC, "op /")
        elif op in SALTOS_RELACIONALES:
            salto = SALTOS_RELACIONALES[op]
            cmp_float = "float" in (self._tipo_efectivo(izq), self._tipo_efectivo(der))
            self.emisor.emitRO("SUBF" if cmp_float else "SUB", AC, AC1, AC, f"op {op}")
            self.emisor.emitRM(salto, AC, 2, PC, "br if true")
            self.emisor.emitRM("LDC", AC, 0, AC, "false case")
            self.emisor.emitRM("LDA", PC, 1, PC, "unconditional jmp")
            self.emisor.emitRM("LDC", AC, 1, AC, "true case")
        else:
            raise ErrorGeneracionTM(f"Operador binario no soportado: {op!r}.")
        self._aplicar_conversion(nodo)
        self.emisor.emitComment("<- Op")

    def _gen_and(self, izq, der):
        self.emisor.emitComment("-> Op &&")
        self.cGen(izq)
        salto_falso_1 = self.emisor.emitSkip(1)
        self.cGen(der)
        salto_falso_2 = self.emisor.emitSkip(1)
        self.emisor.emitRM("LDC", AC, 1, 0, "true case")
        salto_fin = self.emisor.emitSkip(1)

        loc_falso = self.emisor.emitSkip(0)
        self.emisor.emitRM("LDC", AC, 0, 0, "false case")
        loc_fin = self.emisor.emitSkip(0)

        self.emisor.emitBackup(salto_falso_1)
        self.emisor.emitRM_Abs("JEQ", AC, loc_falso, "and: jmp false")
        self.emisor.emitBackup(salto_falso_2)
        self.emisor.emitRM_Abs("JEQ", AC, loc_falso, "and: jmp false")
        self.emisor.emitBackup(salto_fin)
        self.emisor.emitRM_Abs("LDA", PC, loc_fin, "jmp to end")
        self.emisor.emitRestore()
        self.emisor.emitComment("<- Op")

    def _gen_or(self, izq, der):
        self.emisor.emitComment("-> Op ||")
        self.cGen(izq)
        salto_verd_1 = self.emisor.emitSkip(1)
        self.cGen(der)
        salto_verd_2 = self.emisor.emitSkip(1)
        self.emisor.emitRM("LDC", AC, 0, 0, "false case")
        salto_fin = self.emisor.emitSkip(1)

        loc_verd = self.emisor.emitSkip(0)
        self.emisor.emitRM("LDC", AC, 1, 0, "true case")
        loc_fin = self.emisor.emitSkip(0)

        self.emisor.emitBackup(salto_verd_1)
        self.emisor.emitRM_Abs("JNE", AC, loc_verd, "or: jmp true")
        self.emisor.emitBackup(salto_verd_2)
        self.emisor.emitRM_Abs("JNE", AC, loc_verd, "or: jmp true")
        self.emisor.emitBackup(salto_fin)
        self.emisor.emitRM_Abs("LDA", PC, loc_fin, "jmp to end")
        self.emisor.emitRestore()
        self.emisor.emitComment("<- Op")

    def _gen_modulo(self, izq, der):
        self.emisor.emitComment("-> Op %")
        self.cGen(izq)
        tmp_a = self._reservar_temporal()
        self.emisor.emitRM("ST", AC, tmp_a, MP, "op: push left")

        self.cGen(der)
        tmp_b = self._reservar_temporal()
        self.emisor.emitRM("ST", AC, tmp_b, MP, "op: push right")

        self.emisor.emitRM("LD", AC1, tmp_a, MP, "op: load left")
        self.emisor.emitRO("DIV", AC, AC1, AC, "op /")
        self.emisor.emitRM("LD", AC1, tmp_b, MP, "op: load right")
        self.emisor.emitRO("MUL", AC, AC, AC1, "op *")
        self.emisor.emitRM("LD", AC1, tmp_a, MP, "op: load left")
        self.emisor.emitRO("SUB", AC, AC1, AC, "op %")

        self._liberar_temporal()
        self._liberar_temporal()
        self.emisor.emitComment("<- Op")

    def _gen_if(self, nodo):
        hijos = nodo["children"]
        cond, rama_then = hijos[0], hijos[1]
        rama_else = hijos[2] if len(hijos) > 2 else None

        self.emisor.emitComment("-> if")
        self.cGen(cond)
        salto_falso = self.emisor.emitSkip(1)

        if rama_else is not None:
            self.emisor.emitComment("if: jump to else belongs here")
            self.cGen(rama_then)
            salto_fin = self.emisor.emitSkip(1)
            self.emisor.emitComment("if: jump to end belongs here")
            inicio_else = self.emisor.emitSkip(0)
            self.emisor.emitBackup(salto_falso)
            self.emisor.emitRM_Abs("JEQ", AC, inicio_else, "if: jmp to else")
            self.emisor.emitRestore()

            self.cGen(rama_else)
            fin_if = self.emisor.emitSkip(0)
            self.emisor.emitBackup(salto_fin)
            self.emisor.emitRM_Abs("LDA", PC, fin_if, "jmp to end")
            self.emisor.emitRestore()
        else:
            self.emisor.emitComment("if: jump to end belongs here")
            self.cGen(rama_then)
            fin_if = self.emisor.emitSkip(0)
            self.emisor.emitBackup(salto_falso)
            self.emisor.emitRM_Abs("JEQ", AC, fin_if, "if: jmp to end")
            self.emisor.emitRestore()
        self.emisor.emitComment("<- if")

    def _gen_while(self, nodo):
        cond, cuerpo = nodo["children"]
        self.emisor.emitComment("-> while")
        inicio = self.emisor.emitSkip(0)
        self.emisor.emitComment("while: jump after body comes back here")
        self.cGen(cond)
        salto_salida = self.emisor.emitSkip(1)
        self.emisor.emitComment("while: jump to end belongs here")
        self.cGen(cuerpo)
        self.emisor.emitRM_Abs("LDA", PC, inicio, "while: jmp back to cond")
        fin = self.emisor.emitSkip(0)
        self.emisor.emitBackup(salto_salida)
        self.emisor.emitRM_Abs("JEQ", AC, fin, "while: jmp to end")
        self.emisor.emitRestore()
        self.emisor.emitComment("<- while")

    def _gen_do_until(self, nodo):
        cuerpo, cond = nodo["children"]
        self.emisor.emitComment("-> repeat")
        inicio = self.emisor.emitSkip(0)
        self.emisor.emitComment("repeat: jump after body comes back here")
        self.cGen(cuerpo)
        self.cGen(cond)
        self.emisor.emitRM_Abs("JEQ", AC, inicio, "repeat: jmp back to body")
        self.emisor.emitComment("<- repeat")


def generar_codigo_tm(
    ast_anotado,
    tabla_simbolos=None,
    archivo_salida=None,
    trace_code=True,
    codefile=None,
):
    """Genera el código objeto TM para un AST semánticamente válido."""
    nombre = Path(archivo_salida).name if archivo_salida is not None else (codefile or "programa.tm")
    return GeneradorTM(trace_code=trace_code).codeGen(
        ast_anotado,
        codefile=nombre,
        tabla_simbolos=tabla_simbolos,
        archivo_salida=archivo_salida,
    )


codeGen = generar_codigo_tm
