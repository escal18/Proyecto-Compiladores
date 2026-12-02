"""Generador paralelo de código intermedio de tres direcciones (archivo .ci).

Equivalente en Python a intermedio.h e intermedio.c de la guía de referencia.
Recorre el mismo AST anotado validado que utiliza generador_tm.py, sin mutarlo,
produciendo temporales simbólicos (t1, t2...), etiquetas (L1, L2...) y una
representación estructurada lista para el IDE y la línea de comandos.
"""

from pathlib import Path


class ErrorGeneracionCI(RuntimeError):
    """Se lanza cuando el AST o alguna construcción no puede generar código .ci."""


class GeneradorCI:
    """Recorre el AST validado y emite código intermedio de tres direcciones."""

    def __init__(self):
        self._instrucciones = []
        self._temporales = []
        self._etiquetas = []
        self._contador_temp = 0
        self._contador_etiq = 0

    def _nuevo_temporal(self):
        self._contador_temp += 1
        nombre = f"t{self._contador_temp}"
        self._temporales.append(nombre)
        return nombre

    def _nueva_etiqueta(self):
        self._contador_etiq += 1
        nombre = f"L{self._contador_etiq}"
        self._etiquetas.append(nombre)
        return nombre

    def _emitir(self, op, arg1=None, arg2=None, res=None, texto=""):
        self._instrucciones.append({
            "linea": len(self._instrucciones) + 1,
            "op": op,
            "arg1": arg1,
            "arg2": arg2,
            "res": res,
            "texto": texto,
        })

    def _aplicar_conversion(self, nodo, operando):
        if nodo.get("conversion") == {"de": "int", "a": "float"}:
            temp = self._nuevo_temporal()
            self._emitir("itof", operando, None, temp, f"{temp} = itof({operando})")
            return temp
        return operando

    def generar(self, ast_anotado, tabla_simbolos=None, archivo_salida=None):
        """Genera código de tres direcciones para un AST semánticamente válido."""
        if not isinstance(ast_anotado, dict) or not ast_anotado.get("valido"):
            raise ErrorGeneracionCI(
                "No se puede generar código intermedio (.ci): el AST contiene errores semánticos o es inválido."
            )

        self._instrucciones = []
        self._temporales = []
        self._etiquetas = []
        self._contador_temp = 0
        self._contador_etiq = 0

        self._gen_stmt(ast_anotado)

        if archivo_salida is not None:
            self.escribir_archivo(archivo_salida)

        return {
            "codigo_ci": self.renderizar(),
            "instrucciones_ci": self.instrucciones_estructuradas(),
            "temporales": list(self._temporales),
            "etiquetas": list(self._etiquetas),
            "total_instrucciones": len(self._instrucciones),
        }

    def renderizar(self):
        """Formatea el listado .ci completo en texto legible con etiquetas al margen."""
        lineas = []
        for inst in self._instrucciones:
            if inst["op"] == "label":
                lineas.append(inst["texto"])
            else:
                lineas.append(f"    {inst['texto']}")
        return ("\n".join(lineas) + "\n") if lineas else ""

    def instrucciones_estructuradas(self):
        """Devuelve copia de los cuádruplos estructurados serializables a JSON."""
        return [dict(inst) for inst in self._instrucciones]

    def escribir_archivo(self, ruta):
        """Escribe el archivo .ci en UTF-8 y devuelve su Path."""
        destino = Path(ruta)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(self.renderizar(), encoding="utf-8")
        return destino

    def _gen_stmt(self, nodo):
        clase = nodo.get("clase")
        hijos = nodo.get("children", [])

        if clase in ("programa", "main", "bloque"):
            for hijo in hijos:
                self._gen_stmt(hijo)
            return

        if clase == "declaracion":
            for var in hijos:
                inicializadores = var.get("children", [])
                if inicializadores:
                    val = self._gen_expr(inicializadores[0])
                    nombre = var.get("value")
                    self._emitir("=", val, None, nombre, f"{nombre} = {val}")
            return

        if clase == "asignacion":
            destino, expr = hijos
            val = self._gen_expr(expr)
            nombre = destino.get("value")
            self._emitir("=", val, None, nombre, f"{nombre} = {val}")
            return

        if clase == "postfijo":
            var = hijos[0]
            nombre = var.get("value")
            op = nodo.get("operador")
            op_arit = "+" if op == "++" else "-"
            paso = "1.0" if (var.get("tipo_efectivo") or var.get("tipo")) == "float" else "1"
            temp = self._nuevo_temporal()
            self._emitir(op_arit, nombre, paso, temp, f"{temp} = {nombre} {op_arit} {paso}")
            self._emitir("=", temp, None, nombre, f"{nombre} = {temp}")
            return

        if clase == "cin":
            destino = hijos[0]
            nombre = destino.get("value")
            self._emitir("read", None, None, nombre, f"read {nombre}")
            return

        if clase == "cout":
            val = self._gen_expr(hijos[0])
            self._emitir("write", val, None, None, f"write {val}")
            return

        if clase == "if":
            cond, rama_then = hijos[0], hijos[1]
            rama_else = hijos[2] if len(hijos) > 2 else None
            c = self._gen_expr(cond)
            if rama_else is None:
                l_fin = self._nueva_etiqueta()
                self._emitir("if_false", c, None, l_fin, f"if_false {c} goto {l_fin}")
                self._gen_stmt(rama_then)
                self._emitir("label", None, None, l_fin, f"{l_fin}:")
            else:
                l_else = self._nueva_etiqueta()
                l_fin = self._nueva_etiqueta()
                self._emitir("if_false", c, None, l_else, f"if_false {c} goto {l_else}")
                self._gen_stmt(rama_then)
                self._emitir("goto", None, None, l_fin, f"goto {l_fin}")
                self._emitir("label", None, None, l_else, f"{l_else}:")
                self._gen_stmt(rama_else)
                self._emitir("label", None, None, l_fin, f"{l_fin}:")
            return

        if clase == "while":
            cond, cuerpo = hijos
            l_inicio = self._nueva_etiqueta()
            l_fin = self._nueva_etiqueta()
            self._emitir("label", None, None, l_inicio, f"{l_inicio}:")
            c = self._gen_expr(cond)
            self._emitir("if_false", c, None, l_fin, f"if_false {c} goto {l_fin}")
            self._gen_stmt(cuerpo)
            self._emitir("goto", None, None, l_inicio, f"goto {l_inicio}")
            self._emitir("label", None, None, l_fin, f"{l_fin}:")
            return

        if clase == "do_until":
            cuerpo, cond = hijos
            l_inicio = self._nueva_etiqueta()
            self._emitir("label", None, None, l_inicio, f"{l_inicio}:")
            self._gen_stmt(cuerpo)
            c = self._gen_expr(cond)
            self._emitir("if_false", c, None, l_inicio, f"if_false {c} goto {l_inicio}")
            return

        raise ErrorGeneracionCI(f"Clase de sentencia AST no soportada para .ci: {clase!r}.")

    def _gen_expr(self, nodo):
        clase = nodo.get("clase")

        if clase == "literal":
            return self._aplicar_conversion(nodo, str(nodo.get("value")))

        if clase == "identificador":
            return self._aplicar_conversion(nodo, str(nodo.get("value")))

        if clase == "unario":
            op = nodo.get("operador")
            val = self._gen_expr(nodo["children"][0])
            if op == "+":
                return self._aplicar_conversion(nodo, val)
            if op in ("-", "!"):
                temp = self._nuevo_temporal()
                op_cod = "u-" if op == "-" else "!"
                self._emitir(op_cod, val, None, temp, f"{temp} = {op}{val}")
                return self._aplicar_conversion(nodo, temp)
            raise ErrorGeneracionCI(f"Operador unario no soportado en .ci: {op!r}.")

        if clase == "binario":
            op = nodo.get("operador")
            izq, der = nodo["children"]
            if op == "&&":
                l_falso = self._nueva_etiqueta()
                l_fin = self._nueva_etiqueta()
                temp = self._nuevo_temporal()
                r1 = self._gen_expr(izq)
                self._emitir("if_false", r1, None, l_falso, f"if_false {r1} goto {l_falso}")
                r2 = self._gen_expr(der)
                self._emitir("if_false", r2, None, l_falso, f"if_false {r2} goto {l_falso}")
                self._emitir("=", "true", None, temp, f"{temp} = true")
                self._emitir("goto", None, None, l_fin, f"goto {l_fin}")
                self._emitir("label", None, None, l_falso, f"{l_falso}:")
                self._emitir("=", "false", None, temp, f"{temp} = false")
                self._emitir("label", None, None, l_fin, f"{l_fin}:")
                return temp

            if op == "||":
                l_verd = self._nueva_etiqueta()
                l_fin = self._nueva_etiqueta()
                temp = self._nuevo_temporal()
                r1 = self._gen_expr(izq)
                self._emitir("if_true", r1, None, l_verd, f"if_true {r1} goto {l_verd}")
                r2 = self._gen_expr(der)
                self._emitir("if_true", r2, None, l_verd, f"if_true {r2} goto {l_verd}")
                self._emitir("=", "false", None, temp, f"{temp} = false")
                self._emitir("goto", None, None, l_fin, f"goto {l_fin}")
                self._emitir("label", None, None, l_verd, f"{l_verd}:")
                self._emitir("=", "true", None, temp, f"{temp} = true")
                self._emitir("label", None, None, l_fin, f"{l_fin}:")
                return temp

            r1 = self._gen_expr(izq)
            r2 = self._gen_expr(der)
            temp = self._nuevo_temporal()
            self._emitir(op, r1, r2, temp, f"{temp} = {r1} {op} {r2}")
            return self._aplicar_conversion(nodo, temp)

        raise ErrorGeneracionCI(f"Clase de expresión AST no soportada para .ci: {clase!r}.")


def generar_codigo_intermedio(ast_anotado, tabla_simbolos=None, archivo_salida=None):
    """Genera el código intermedio de tres direcciones (.ci) para un AST válido."""
    return GeneradorCI().generar(
        ast_anotado,
        tabla_simbolos=tabla_simbolos,
        archivo_salida=archivo_salida,
    )


generarCodigoIntermedio = generar_codigo_intermedio
