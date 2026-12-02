const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const elements = new Map();
function element(id) {
    if (!elements.has(id)) {
        elements.set(id, {value: '', innerText: '', innerHTML: '', style: {}, disabled: false});
    }
    return elements.get(id);
}
let enviado;
let respuesta = {resultado: [], errores: []};
let respuestaInicioTm = {};
let respuestaEntradaTm = {};
let respuestaDetenerTm = {};
const context = vm.createContext({
    window: {},
    document: {
        getElementById: element,
        addEventListener() {},
        querySelector() { return null; },
    },
    eel: {
        ejecutar_fase_compilador(fase, codigo) {
            enviado = {fase, codigo};
            return async () => respuesta;
        },
        iniciar_ejecucion_tm(codigo, lote) {
            enviado = {fase: 'ejecucion_tm', codigo, lote};
            return async () => respuestaInicioTm;
        },
        enviar_entrada_tm(sesionId, valor) {
            enviado = {fase: 'enviar_entrada', sesionId, valor};
            return async () => respuestaEntradaTm;
        },
        detener_ejecucion_tm(sesionId) {
            enviado = {fase: 'detener_tm', sesionId};
            return async () => respuestaDetenerTm;
        },
    },
});
vm.runInContext(fs.readFileSync(`${__dirname}/web/script.js`, 'utf8'), context);
vm.runInContext('verTab = () => {}; verTabInferior = () => {};', context);

(async () => {
    const fuente = 'main {\n x +\n +; cout << x; // &lt;\n}';
    element('editor').value = fuente;
    await context.compilar('lexico');
    assert.equal(enviado.codigo, fuente);
    respuesta = {resultado: {name: 'Programa', children: []}, errores: [{desc: 'inválido'}],
        errores_lexicos: [{linea: 2, columna: 3, desc: 'Carácter no reconocido'}], errores_sintacticos: []};
    await context.compilar('sintactico');
    assert.equal(enviado.codigo, fuente);
    assert.match(element('err-lexico').innerText, /Carácter no reconocido/);
    assert.equal(element('err-sintactico').innerText, '0 errores detectados.');
    respuesta = {resultado: 'Pendiente', errores: [], implementado: false};
    await context.compilar('semantico');
    assert.match(element('err-semantico').innerText, /no está implementada/);
    const multilinea = context.resaltarCodigo('main {\n\nint x;\n}\n');
    assert.equal(multilinea.split('\n').length, 5);
    assert.ok(!multilinea.includes('<br>'));
    assert.match(context.anotacionesSemanticas({tipo: 'int', tipo_efectivo: 'float',
        constante: true, valor_constante: 2}), /tipo: float.*valor: 2\.0/);
    const resaltado = context.resaltarCodigo('bool ok; if true then cin >> x; cout << x; end');
    assert.ok(!resaltado.includes('token-error'));
    assert.match(resaltado, /&gt;&gt;/);
    assert.match(resaltado, /&lt;&lt;/);
    const tabla = context.generarTablaTokens([{tipo: 'OPERADOR_REL', valor: '<', linea: 1, columna: 1}]);
    assert.match(tabla, /&lt;<\/td>/);
    const html = context.renderizarArbol({name: 'Op (<)', children: [{name: 'Valor', value: '<script>'}]});
    assert.ok(!html.includes('<script>'));
    const original = {name: 'Programa', children: [{name: 'Valor', value: 'false'}]};
    const anotado = {name: 'Programa', tipo: 'void', children: [
        {name: 'Valor', value: 'false', tipo: 'bool', constante: true, valor_constante: false,
         dtype: 'bool', direccion: 0, valido: true}
    ]};
    respuesta = {
        resultado: anotado, ast_original: original, arbol_anotado: anotado,
        errores: [], errores_lexicos: [], errores_sintacticos: [], errores_semanticos: [],
        semantico_ejecutado: true, semantico_valido: true, traza_semantica: [{accion: 'insertar'}],
        tabla_simbolos: [{id: 1, nombre: '<variable>', tipo: 'bool', ambito: 'main',
            lineas: [2, 3, 3], direccion: 0, tamano: 1}]
    };
    await context.compilar('semantico');
    assert.match(element('tab-semantico').innerHTML, /valor: false/);
    assert.match(element('tab-semantico').innerHTML, /dtype heredado: bool/);
    assert.match(element('tab-semantico').innerHTML, /Recorrido semántico/);
    assert.match(element('tab-hash').innerHTML, /&lt;variable&gt;/);
    assert.match(element('tab-hash').innerHTML, /2, 3, 3/);
    const historial = context.generarTablaSimbolos([
        {id: 1, nombre: 'x', tipo: 'int', ambito: 'main', constante: false,
         ultimo_valor_conocido: 0, lineas: [2, 3], direccion: 0, tamano: 4},
        {id: 2, nombre: 'c', tipo: 'float', ambito: 'main', constante: false,
         lineas: [2], direccion: 8, tamano: 8}
    ]);
    assert.match(historial, /Último valor conocido/);
    assert.match(historial, /<td>0<\/td>/);
    assert.match(historial, /<td>—<\/td>/);
    assert.ok(!historial.includes('no determinado'));
    assert.ok(!element('tab-sintactico').innerHTML.includes('dtype heredado'));
    respuesta.semantico_ejecutado = false;
    respuesta.semantico_valido = false;
    respuesta.resultado = 'Corrige la sintaxis';
    respuesta.tabla_simbolos = [];
    respuesta.errores_sintacticos = [{linea: 1, columna: 2, desc: 'Falta cierre'}];
    await context.compilar('semantico');
    assert.match(element('err-semantico').innerText, /no ejecutado/);
    assert.match(element('tab-hash').innerHTML, /No hay símbolos/);
    assert.equal(element('tab-semantico').innerText, 'Corrige la sintaxis');

    // Fase 5: rótulos exactos en web/index.html
    const htmlIndex = fs.readFileSync(`${__dirname}/web/index.html`, 'utf8');
    assert.match(htmlIndex, />Código Intermedio<\/button>/);
    assert.match(htmlIndex, />Código intermedio de tres direcciones<\/button>/);

    // Compilación intermedia exitosa (.tm y .ci)
    respuesta = {
        resultado: '  0:    LDC  0,5(0)\n  1:   HALT  0,0,0\n',
        ast_original: original,
        arbol_anotado: anotado,
        tabla_simbolos: [{id: 1, nombre: 'x', tipo: 'float', ambito: 'main', lineas: [2], direccion: 0, tamano: 8}],
        traza_semantica: [],
        errores: [],
        errores_lexicos: [],
        errores_sintacticos: [],
        errores_semanticos: [],
        errores_intermedio: [],
        semantico_ejecutado: true,
        semantico_valido: true,
        tm_generado: true,
        ci_generado: true,
        usa_extension_float: true,
        codigo_tm: '  0:   LDCF  0,5.0(0)\n  1:   OUTF  0,0,0\n  2:   HALT  0,0,0\n',
        instrucciones_tm: [
            {direccion: 0, opcode: 'LDCF', tipo: 'RM', operandos: '0,5.0(0)', comentario: 'constante'},
            {direccion: 1, opcode: 'OUTF', tipo: 'RO', operandos: '0,0,0', comentario: 'salida'},
            {direccion: 2, opcode: 'HALT', tipo: 'RO', operandos: '0,0,0', comentario: 'fin'},
        ],
        mapa_memoria: [{simbolo_id: 1, nombre: 'x', tipo: 'float', ambito: 'main', slot_tm: 0}],
        codigo_ci: '    x = 5.0\n    write x\n',
        instrucciones_ci: [
            {linea: 1, op: '=', arg1: '5.0', arg2: null, res: 'x', texto: 'x = 5.0'},
            {linea: 2, op: 'write', arg1: 'x', arg2: null, res: null, texto: 'write x'},
        ],
        temporales_ci: [],
        etiquetas_ci: [],
    };
    await context.compilar('intermedio');
    assert.match(element('tab-intermedio').innerHTML, /LDCF/);
    assert.match(element('tab-intermedio').innerHTML, /TM \+ extensión float/);
    assert.match(element('tab-ci').innerHTML, /Código intermedio de tres direcciones/);
    assert.match(element('tab-ci').innerHTML, /write x/);
    assert.equal(element('err-intermedio').innerText, '0 errores de generación detectados.');
    assert.equal(element('btn-ejecutar').disabled, false);

    // Consola interactiva: pausa -> error de formato -> reintento válido -> error runtime
    element('tm-entradas-lote').value = '';
    respuestaInicioTm = {
        ...respuesta,
        sesion_id: 'ses-1',
        ejecucion: {
            estado: 'esperando_entrada',
            pc: 2,
            salidas: [],
            entradas_consumidas: [],
            pasos: 2,
            esperando_entrada: true,
            esperando_tipo: 'float',
            error: null,
        },
    };
    await context.ejecutar();
    assert.equal(element('tm-input-bar').style.display, 'flex');
    assert.match(element('tm-input-prompt').innerText, /float/);
    assert.equal(element('btn-detener-tm').disabled, false);

    element('tm-input-valor').value = 'no_valido';
    respuestaEntradaTm = {
        sesion_id: 'ses-1',
        error_entrada: 'Entrada real no válida',
        ejecucion: respuestaInicioTm.ejecucion,
    };
    await context.enviarEntradaTM();
    assert.match(element('tm-input-error').innerText, /Entrada real no válida/);
    assert.equal(element('tm-input-bar').style.display, 'flex');

    element('tm-input-valor').value = '-1.5';
    respuestaEntradaTm = {
        sesion_id: null,
        error_entrada: null,
        ejecucion: {
            estado: 'detenido',
            pc: 5,
            salidas: [-1.5],
            entradas_consumidas: [-1.5],
            pasos: 5,
            esperando_entrada: false,
            esperando_tipo: null,
            error: null,
        },
    };
    await context.enviarEntradaTM();
    assert.equal(element('tm-input-bar').style.display, 'none');
    assert.match(element('tm-consola').innerText, /IN {2}> -1\.5/);
    assert.match(element('tm-consola').innerText, /OUT : -1\.5/);
    assert.equal(element('btn-detener-tm').disabled, true);

    // Limpieza estricta ante errores semánticos posteriores
    respuesta = {
        resultado: 'Corrige errores',
        ast_original: original,
        arbol_anotado: {...anotado, valido: false},
        tabla_simbolos: [],
        traza_semantica: [],
        errores: [{linea: 4, columna: 5, desc: 'suma no declarada'}],
        errores_lexicos: [],
        errores_sintacticos: [],
        errores_semanticos: [{linea: 4, columna: 5, desc: 'suma no declarada'}],
        errores_intermedio: [],
        semantico_ejecutado: true,
        semantico_valido: false,
        tm_generado: false,
        ci_generado: false,
        codigo_tm: '',
        codigo_ci: '',
    };
    await context.compilar('intermedio');
    assert.doesNotMatch(element('tab-intermedio').innerHTML, /LDCF/);
    assert.doesNotMatch(element('tab-ci').innerHTML, /write x/);
    assert.doesNotMatch(element('tm-consola').innerText, /OUT : -1\.5/);
    assert.equal(element('btn-ejecutar').disabled, true);

    // Detener sesión manualmente
    respuestaInicioTm = {
        ...respuesta,
        tm_generado: true,
        ci_generado: true,
        codigo_tm: '  0: IN 0,0,0\n',
        codigo_ci: '    read x\n',
        errores_semanticos: [],
        semantico_valido: true,
        sesion_id: 'ses-2',
        ejecucion: {
            estado: 'esperando_entrada',
            pc: 1,
            salidas: [],
            entradas_consumidas: [],
            pasos: 1,
            esperando_entrada: true,
            esperando_tipo: 'int',
            error: null,
        },
    };
    await context.ejecutar();
    respuestaDetenerTm = {
        sesion_id: null,
        ejecucion: {
            estado: 'detenido',
            pc: 1,
            salidas: [],
            entradas_consumidas: [],
            pasos: 1,
            esperando_entrada: false,
            esperando_tipo: null,
            error: null,
        },
    };
    await context.detenerEjecucionTM();
    assert.match(element('tm-consola').innerText, /detenida por el usuario/);
    assert.equal(element('tm-input-bar').style.display, 'none');

    console.log('OK: fuente, errores por fase, AST original/anotado, constantes, tabla, TM/CI y consola interactiva.');
})().catch(error => {console.error(error); process.exitCode = 1;});
