let archivosAbiertos = [];
let idActivo = null;
let sesionTmActiva = null;

function desbloquearEjecucion() {
    const btnEjecutar = document.getElementById('btn-ejecutar');
    if (btnEjecutar) btnEjecutar.disabled = false;
}

function limpiarVistasCodigoYEjecucion(mensaje = 'Corrige los errores antes de generar código o ejecutar.') {
    if (sesionTmActiva && eel?.detener_ejecucion_tm) {
        const idPrevio = sesionTmActiva;
        sesionTmActiva = null;
        try { eel.detener_ejecucion_tm(idPrevio)(); } catch (_) {}
    } else {
        sesionTmActiva = null;
    }

    const seguro = escaparHtml(mensaje);
    const tabTm = document.getElementById('tab-intermedio');
    if (tabTm) {
        tabTm.innerHTML = seguro;
        tabTm.innerText = mensaje;
    }
    const tabCi = document.getElementById('tab-ci');
    if (tabCi) {
        tabCi.innerHTML = seguro;
        tabCi.innerText = mensaje;
    }

    const consola = document.getElementById('tm-consola');
    if (consola) {
        consola.innerHTML = seguro;
        consola.innerText = mensaje;
        consola.style.color = '#f44336';
    }
    const estado = document.getElementById('tm-estado');
    if (estado) {
        estado.innerText = 'Bloqueado por errores';
        estado.className = 'tm-estado-badge estado-bloqueado';
    }
    const inputBar = document.getElementById('tm-input-bar');
    if (inputBar) inputBar.style.display = 'none';
    const inputErr = document.getElementById('tm-input-error');
    if (inputErr) inputErr.innerText = '';
    const btnStop = document.getElementById('btn-detener-tm');
    if (btnStop) btnStop.disabled = true;
    const btnEjecutar = document.getElementById('btn-ejecutar');
    if (btnEjecutar) btnEjecutar.disabled = true;
}

async function nuevo() {
    const id = Date.now();
    const nuevoArchivo = { id, ruta: null, nombre: "Sin título", contenido: "", original: "", modificado: false };
    archivosAbiertos.push(nuevoArchivo);
    seleccionarArchivo(id);
    actualizarPestañas();
}

async function abrir() {
    let datos = await eel.abrir_archivo_py()();
    if (datos) {
        const yaAbierto = archivosAbiertos.find(a => a.ruta === datos.ruta);
        if (yaAbierto) { seleccionarArchivo(yaAbierto.id); return; }
        const id = Date.now();
        archivosAbiertos.push({ id, ruta: datos.ruta, nombre: datos.ruta.split(/[\\/]/).pop(), contenido: datos.contenido, original: datos.contenido, modificado: false });
        seleccionarArchivo(id);
        actualizarPestañas();
    }
}

function seleccionarArchivo(id) {
    idActivo = id;
    const archivo = archivosAbiertos.find(a => a.id === id);
    if (archivo) {
        document.getElementById('editor').value = archivo.contenido;
        desbloquearEjecucion();
        actualizarEditor();
        actualizarPestañas();
    }
}

async function guardar() {
    const archivo = archivosAbiertos.find(a => a.id === idActivo);
    if (!archivo) return;
    const contenidoActual = document.getElementById('editor').value;
    let resultado = await eel.guardar_archivo_py(contenidoActual, archivo.ruta)();
    if (resultado) {
        archivo.ruta = resultado;
        archivo.nombre = resultado.split(/[\\/]/).pop();
        archivo.contenido = contenidoActual;
        archivo.original = contenidoActual;
        archivo.modificado = false;
        actualizarPestañas();
        actualizarEditor();
    }
}

async function guardarComo() {
    const archivo = archivosAbiertos.find(a => a.id === idActivo);
    if (!archivo) return;
    const contenidoActual = document.getElementById('editor').value;
    let resultado = await eel.guardar_archivo_py(contenidoActual, null)();
    if (resultado) {
        archivo.ruta = resultado;
        archivo.nombre = resultado.split(/[\\/]/).pop();
        archivo.contenido = contenidoActual;
        archivo.original = contenidoActual;
        archivo.modificado = false;
        actualizarPestañas();
        actualizarEditor();
    }
}

function cerrarActual() { if (idActivo) cerrarArchivo(idActivo); }

async function cerrarArchivo(id, event) {
    if (event) event.stopPropagation();
    const archivo = archivosAbiertos.find(a => a.id === id);
    if (archivo && archivo.modificado) {
        const confirmar = await mostrarConfirmacion(`¿Cerrar ${archivo.nombre}? Tienes cambios sin guardar.`);
        if (!confirmar) return;
    }
    archivosAbiertos = archivosAbiertos.filter(a => a.id !== id);
    if (archivosAbiertos.length > 0) {
        if (idActivo === id) seleccionarArchivo(archivosAbiertos[0].id);
    } else {
        idActivo = null;
        document.getElementById('editor').value = '';
        actualizarEditor();
    }
    actualizarPestañas();
}

async function salir() {
    const confirmar = await mostrarConfirmacion("¿Está seguro de que desea salir del IDE?");
    if (confirmar) { eel.finalizar_programa()(); setTimeout(() => { window.close(); }, 100); }
}

function mostrarConfirmacion(mensaje) {
    return new Promise((resolve) => {
        const modal = document.getElementById('custom-modal');
        document.getElementById('modal-message').innerText = mensaje;
        modal.style.display = 'flex';
        document.getElementById('modal-accept').onclick = () => { modal.style.display = 'none'; resolve(true); };
        document.getElementById('modal-cancel').onclick = () => { modal.style.display = 'none'; resolve(false); };
    });
}

function actualizarPestañas() {
    const contenedor = document.getElementById('file-tabs-container');
    contenedor.innerHTML = '';
    archivosAbiertos.forEach(archivo => {
        const tab = document.createElement('div');
        tab.className = `file-tab ${archivo.id === idActivo ? 'active' : ''}`;
        tab.onclick = () => seleccionarArchivo(archivo.id);
        const mod = archivo.modificado ? ' ●' : '';
        tab.innerHTML = `<span class="file-icon"><svg viewBox="0 0 24 24"><path d="M19 9V17.8C19 18.9201 19 19.4802 18.782 19.908C18.5903 20.2843 18.2843 20.5903 17.908 20.782C17.4802 21 16.9201 21 15.8 21H8.2C7.07989 21 6.51984 21 6.09202 20.782C5.71569 20.5903 5.40973 20.2843 5.21799 19.908C5 19.4802 5 18.9201 5 17.8V6.2C5 5.07989 5 4.51984 5.21799 4.09202C5.40973 3.71569 5.71569 3.40973 6.09202 3.21799C6.51984 3 7.0799 3 8.2 3H13M19 9L13 3M19 9H14C13.4477 9 13 8.55228 13 8V3"></path></svg></span><span>${archivo.nombre}${mod}</span><button class="close-tab-btn" onclick="cerrarArchivo(${archivo.id}, event)">×</button>`;
        contenedor.appendChild(tab);
    });
}

function actualizarEditor() {
    const editor = document.getElementById('editor');
    const highlightingContent = document.getElementById('highlighting-content');
    const lineNumbers = document.getElementById('line-numbers');
    const highlight = document.getElementById('line-highlight');
    const archivo = archivosAbiertos.find(a => a.id === idActivo);
    const texto = editor.value;

    highlightingContent.innerHTML = resaltarCodigo(texto) + '\n';

    const pos = editor.selectionStart;
    const lineasSub = texto.substring(0, pos).split(/\r?\n/);
    const filaActual = lineasSub.length;

    if (archivo) {
        archivo.contenido = texto;
        archivo.modificado = archivo.contenido !== archivo.original;
        actualizarPestañas();
        highlight.style.display = 'block';
        highlight.style.top = `${(filaActual - 1) * 24 + 10}px`;
    }
    desbloquearEjecucion();

    const totalLineas = texto.split(/\r?\n/).length;
    let numerosHtml = "";
    for (let i = 1; i <= totalLineas; i++) {
        numerosHtml += `<div class="${i === filaActual ? 'active-line' : ''}">${i}</div>`;
    }
    lineNumbers.innerHTML = numerosHtml;

    const columnaActual = lineasSub[filaActual - 1].length + 1;
    document.getElementById('posicion-cursor').innerText =
        `Archivo: ${archivo ? archivo.nombre : 'Sin título'} | Línea: ${filaActual} | Columna: ${columnaActual}`;

    sincronizarScroll();
}

function escaparHtml(texto) {
    return String(texto).replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function resaltarCodigo(codigo) {
    const regexMaster = /(?<c3>\/\*[\s\S]*?\*\/|\/\/[^\r\n]*)|(?<c4>\b(if|else|end|do|until|while|switch|case|int|float|bool|main|cin|cout|then|true|false)\b)|(?<c1>[0-9]+\.[0-9]+|[0-9]+)|(?<c5>\+\+|--|[+*/%^-])|(?<c6>>>|<<|<=|>=|!=|==|<|>|&&|\|\||!)|(?<c2>[a-zA-Z][a-zA-Z0-9]*)|(?<simbolo>[(){};,="'])|(?<espacio>\s+)|(?<error>[\s\S])/g;
    return codigo.replace(regexMaster, (match, ...args) => {
        const groups = args[args.length - 1];
        const safe = escaparHtml(match);
        for (const tipo of ['c3', 'c4', 'c1', 'c5', 'c6', 'c2']) {
            if (groups[tipo]) return `<span class="token-${tipo}">${safe}</span>`;
        }
        if (groups.simbolo || groups.espacio) return safe;
        return `<span class="token-error">${safe}</span>`;
    }).replace(/\r\n|\r/g, '\n');
}

function sincronizarScroll() {
    const editor = document.getElementById('editor');
    const highlighting = document.getElementById('highlighting-content');
    const lineNumbers = document.getElementById('line-numbers');

    highlighting.scrollTop = editor.scrollTop;
    highlighting.scrollLeft = editor.scrollLeft;
    lineNumbers.scrollTop = editor.scrollTop;

    document.getElementById('line-highlight').style.transform = `translateY(-${editor.scrollTop}px)`;
}

async function compilar(fase) {
    const codigo = document.getElementById('editor').value;
    const res = await eel.ejecutar_fase_compilador(fase, codigo)();

    const tabMap = {
        'lexico': 'tab-lexico',
        'sintactico': 'tab-sintactico',
        'semantico': 'tab-semantico',
        'intermedio': 'tab-intermedio'
    };
    const errorTabMap = {
        'lexico': 'err-lexico',
        'sintactico': 'err-sintactico',
        'semantico': 'err-semantico',
        'intermedio': 'err-intermedio'
    };

    const displayArea = document.getElementById(tabMap[fase]);

    if (fase === 'lexico' && Array.isArray(res.resultado)) {
        displayArea.innerHTML = generarTablaTokens(res.resultado);
    } else if (['sintactico', 'semantico'].includes(fase) && res.resultado && typeof res.resultado === 'object') {
        displayArea.innerHTML = `<div class="ast-container">${renderizarArbol(res.resultado)}</div>`;
    } else if (fase !== 'intermedio' || !res.tm_generado) {
        displayArea.innerText = res.resultado || "";
    }

    const mostrarErrores = (id, errores, mensaje = '0 errores detectados.') => {
        const area = document.getElementById(id);
        if (!area) return;
        area.innerText = errores.length ? errores.map(e =>
            `Error en Línea ${e.linea ?? 'N/A'}, Columna ${e.columna ?? 'N/A'}: ${e.desc}`
        ).join('\n') : mensaje;
        area.style.color = errores.length ? '#f44336' : '#4ec9b0';
    };

    if (['sintactico', 'semantico', 'intermedio'].includes(fase) && Array.isArray(res.errores_lexicos)) {
        sincronizarPanelesAnalisis(res, fase, displayArea, mostrarErrores);
    } else {
        mostrarErrores(errorTabMap[fase], res.errores || [],
            res.implementado === false ? 'Esta fase todavía no está implementada.' : '0 errores detectados.');
        if (res.errores?.length) {
            limpiarVistasCodigoYEjecucion('Corrige los errores previos antes de generar código o ejecutar.');
            verTabInferior(null, errorTabMap[fase]);
        }
    }

    displayArea.scrollTop = 0;
    verTab(null, tabMap[fase]);
}

function sincronizarPanelesAnalisis(res, fase, displayArea, mostrarErrores) {
    const errsLex = res.errores_lexicos || [];
    const errsSin = res.errores_sintacticos || [];
    const errsSem = res.errores_semanticos || [];
    const errsInt = res.errores_intermedio || [];
    const errsSis = res.errores_sistema || [];

    mostrarErrores('err-lexico', errsLex);
    mostrarErrores('err-sintactico', errsSin);

    if (fase === 'semantico' || fase === 'intermedio') {
        mostrarErrores('err-semantico', errsSem,
            res.semantico_ejecutado ? '0 errores semánticos detectados.'
                : 'Análisis semántico no ejecutado: corrige los errores de las fases anteriores.');
        document.getElementById('tab-hash').innerHTML = generarTablaSimbolos(res.tabla_simbolos || []);
        if (res.ast_original) {
            document.getElementById('tab-sintactico').innerHTML =
                '<div class="ast-container">' + renderizarArbol(res.ast_original) + '</div>';
        }
        if (res.semantico_ejecutado) {
            const traza = '<details><summary>Recorrido semántico (' +
                (res.traza_semantica || []).length + ' pasos)</summary><pre>' +
                escaparHtml(JSON.stringify(res.traza_semantica || [], null, 2)) + '</pre></details>';
            const semPane = document.getElementById('tab-semantico');
            semPane.innerHTML = '<p>' +
                (res.semantico_valido ? 'Programa semánticamente válido.' :
                    errsSem.length + ' errores semánticos detectados.') +
                '</p><div class="ast-container">' + renderizarArbol(res.arbol_anotado) + '</div>' + traza;
        } else if (fase === 'semantico') {
            displayArea.innerText = res.resultado || 'Corrige los errores previos.';
        }
    }

    if (fase === 'intermedio') {
        mostrarErrores('err-intermedio', errsInt,
            res.tm_generado ? '0 errores de generación detectados.'
                : 'Código intermedio no generado: corrige los errores de las fases anteriores.');
    }

    const hayErrores = errsLex.length || errsSin.length || errsSem.length || errsInt.length || errsSis.length
        || (['semantico', 'intermedio'].includes(fase) && res.semantico_ejecutado === false);

    if (hayErrores) {
        limpiarVistasCodigoYEjecucion('No se generó código: corrige los errores detectados.');
    } else if (fase === 'intermedio' && res.tm_generado) {
        document.getElementById('tab-intermedio').innerHTML = generarVistaTM(res);
        document.getElementById('tab-ci').innerHTML = generarVistaCI(res);
        desbloquearEjecucion();
    } else if (fase === 'semantico' && res.semantico_valido) {
        desbloquearEjecucion();
    }

    if (errsLex.length) verTabInferior(null, 'err-lexico');
    else if (errsSin.length) verTabInferior(null, 'err-sintactico');
    else if (errsSem.length) verTabInferior(null, 'err-semantico');
    else if (errsInt.length) verTabInferior(null, 'err-intermedio');
    if (errsSis.length) {
        mostrarErrores('err-semantico', errsSis);
        verTabInferior(null, 'err-semantico');
    }
}

function generarVistaTM(res) {
    const instrucciones = res.instrucciones_tm || [];
    const mapa = res.mapa_memoria || [];
    const modo = res.usa_extension_float ? 'TM + extensión float' : 'TM estándar (Louden)';
    const resumen = `<div class="tm-resumen"><strong>Código Intermedio (.tm)</strong> · ` +
        `${instrucciones.length} instrucciones · ${escaparHtml(modo)} · ` +
        `${mapa.length} variables en memoria (gp)</div>`;

    const tablaMapa = mapa.length ? `<details class="tm-details"><summary>Mapa de memoria TM (${mapa.length} slots)</summary>` +
        `<table class="tabla-tokens"><thead><tr><th>ID</th><th>Nombre</th><th>Tipo</th><th>Ámbito</th><th>Slot (gp)</th></tr></thead><tbody>` +
        mapa.map(m => `<tr><td>${escaparHtml(m.simbolo_id)}</td><td>${escaparHtml(m.nombre)}</td><td>${escaparHtml(m.tipo)}</td><td>${escaparHtml(m.ambito)}</td><td>${escaparHtml(m.slot_tm)}</td></tr>`).join('') +
        `</tbody></table></details>` : '';

    const tablaInstr = `<table class="tabla-tokens tabla-tm"><thead><tr><th>Dir.</th><th>Instrucción</th><th>Operandos</th><th>Comentario</th></tr></thead><tbody>` +
        instrucciones.map(i => `<tr><td>${escaparHtml(i.direccion)}</td><td><span class="badge-tm">${escaparHtml(i.opcode)}</span></td>` +
            `<td><code>${escaparHtml(i.operandos)}</code></td><td>${escaparHtml(i.comentario || '')}</td></tr>`).join('') +
        `</tbody></table>`;

    const crudo = `<details open class="tm-details"><summary>Listado completo (.tm)</summary>` +
        `<pre class="codigo-tm-raw">${escaparHtml(res.codigo_tm || '')}</pre></details>`;

    return resumen + tablaMapa + crudo + tablaInstr;
}

function generarVistaCI(res) {
    const instrucciones = res.instrucciones_ci || [];
    const temps = (res.temporales_ci || []).length;
    const etiqs = (res.etiquetas_ci || []).length;
    const resumen = `<div class="tm-resumen"><strong>Código intermedio de tres direcciones (.ci)</strong> · ` +
        `${instrucciones.length} líneas · ${temps} temporales · ${etiqs} etiquetas</div>`;
    const listado = `<pre class="codigo-ci">${escaparHtml(res.codigo_ci || '')}</pre>`;
    const tabla = instrucciones.length ? `<details class="tm-details"><summary>Cuádruplos (${instrucciones.length})</summary>` +
        `<table class="tabla-tokens"><thead><tr><th>#</th><th>Op</th><th>Arg 1</th><th>Arg 2</th><th>Resultado</th></tr></thead><tbody>` +
        instrucciones.map(i => `<tr><td>${escaparHtml(i.linea)}</td><td><code>${escaparHtml(i.op)}</code></td>` +
            `<td>${escaparHtml(i.arg1 ?? '—')}</td><td>${escaparHtml(i.arg2 ?? '—')}</td><td>${escaparHtml(i.res ?? '—')}</td></tr>`).join('') +
        `</tbody></table></details>` : '';
    return resumen + listado + tabla;
}

async function exportarSemantico() {
    const codigo = document.getElementById('editor').value;
    const resultado = await eel.exportar_semantico_py(codigo)();
    if (!resultado) return;
    const consola = document.getElementById('tm-consola') || document.getElementById('res-ejecucion');
    consola.style.color = resultado.error ? '#f44336' : '#4ec9b0';
    consola.innerText = resultado.error || ('Evidencias de fase 3 guardadas en: ' +
        resultado.ruta + '\nErrores semánticos registrados: ' + resultado.errores_semanticos);
    verTabInferior(null, 'res-ejecucion');
}

async function exportarCodigo() {
    const codigo = document.getElementById('editor').value;
    const resultado = await eel.exportar_codigo_py(codigo)();
    if (!resultado) return;
    const consola = document.getElementById('tm-consola') || document.getElementById('res-ejecucion');
    consola.style.color = resultado.error ? '#f44336' : '#4ec9b0';
    consola.innerText = resultado.error || ('Archivos exportados en: ' +
        resultado.ruta + '\nGenerados: ' + (resultado.archivos || []).join(', '));
    verTabInferior(null, 'res-ejecucion');
}

// Función auxiliar para mantener limpio el código
function generarTablaTokens(tokens) {
    return `
        <table class="tabla-tokens">
            <thead>
                <tr><th>Token</th><th>Lexema</th><th>Línea</th><th>Col</th></tr>
            </thead>
            <tbody>
                ${tokens.map(t => `
                    <tr>
                        <td><span class="badge-${t.tipo}">${t.tipo}</span></td>
                        <td>${escaparHtml(t.valor)}</td>
                        <td>${t.linea}</td>
                        <td>${t.columna}</td>
                    </tr>
                `).join('')}
            </tbody>
        </table>`;
}

async function ejecutar() {
    const consola = document.getElementById('tm-consola');
    const estado = document.getElementById('tm-estado');
    if (consola) {
        consola.innerText = 'Compilando e iniciando ejecución en TM...';
        consola.style.color = '#e5e7eb';
    }
    if (estado) {
        estado.innerText = 'Ejecutando...';
        estado.className = 'tm-estado-badge';
    }
    verTabInferior(null, 'res-ejecucion');

    const codigo = document.getElementById('editor').value;
    const lote = document.getElementById('tm-entradas-lote')?.value || '';
    const respuesta = await eel.iniciar_ejecucion_tm(codigo, lote)();

    if (Array.isArray(respuesta.errores_lexicos)) {
        sincronizarPanelesAnalisis(
            respuesta,
            'intermedio',
            document.getElementById('tab-intermedio'),
            (id, errores, mensaje = '0 errores detectados.') => {
                const area = document.getElementById(id);
                if (!area) return;
                area.innerText = errores.length ? errores.map(e =>
                    `Error en Línea ${e.linea ?? 'N/A'}, Columna ${e.columna ?? 'N/A'}: ${e.desc}`
                ).join('\n') : mensaje;
                area.style.color = errores.length ? '#f44336' : '#4ec9b0';
            }
        );
    }

    if (!respuesta.tm_generado || !respuesta.ejecucion) {
        return;
    }

    renderizarEstadoEjecucion(respuesta.ejecucion, respuesta.sesion_id);
}

async function enviarEntradaTM() {
    if (!sesionTmActiva) return;
    const campo = document.getElementById('tm-input-valor');
    const errorSpan = document.getElementById('tm-input-error');
    const valor = campo ? campo.value : '';
    const respuesta = await eel.enviar_entrada_tm(sesionTmActiva, valor)();

    if (respuesta.error_entrada) {
        if (errorSpan) errorSpan.innerText = respuesta.error_entrada;
        campo?.focus?.();
        return;
    }

    if (errorSpan) errorSpan.innerText = '';
    if (campo) campo.value = '';
    renderizarEstadoEjecucion(respuesta.ejecucion, respuesta.sesion_id);
}

async function detenerEjecucionTM() {
    if (!sesionTmActiva) return;
    const respuesta = await eel.detener_ejecucion_tm(sesionTmActiva)();
    renderizarEstadoEjecucion(respuesta.ejecucion, null, true);
}

function renderizarEstadoEjecucion(ejecucion, sesionId, cancelado = false) {
    sesionTmActiva = sesionId || null;
    const consola = document.getElementById('tm-consola');
    const estado = document.getElementById('tm-estado');
    const inputBar = document.getElementById('tm-input-bar');
    const promptLbl = document.getElementById('tm-input-prompt');
    const inputVal = document.getElementById('tm-input-valor');
    const inputErr = document.getElementById('tm-input-error');
    const btnStop = document.getElementById('btn-detener-tm');

    if (!ejecucion) return;

    const lineas = [];
    for (const ent of ejecucion.entradas_consumidas || []) {
        lineas.push(`IN  > ${ent}`);
    }
    for (const sal of ejecucion.salidas || []) {
        lineas.push(`OUT : ${sal}`);
    }

    if (ejecucion.estado === 'error' && ejecucion.error) {
        lineas.push(`ERROR [${ejecucion.error.codigo}] (PC=${ejecucion.error.pc}): ${ejecucion.error.desc}`);
    } else if (ejecucion.estado === 'esperando_entrada') {
        const tipo = ejecucion.esperando_tipo === 'float' ? 'flotante (float)' : 'entero (int)';
        lineas.push(`... esperando entrada de tipo ${tipo} (PC=${ejecucion.pc}) ...`);
    } else if (ejecucion.estado === 'detenido') {
        lineas.push(cancelado
            ? `--- Ejecución detenida por el usuario (${ejecucion.pasos} pasos) ---`
            : `--- Programa finalizado correctamente (${ejecucion.pasos} pasos) ---`);
    }

    if (consola) {
        consola.innerText = lineas.join('\n') || '(Sin salidas)';
        consola.style.color = ejecucion.estado === 'error' ? '#f44336'
            : (ejecucion.estado === 'detenido' && !cancelado ? '#4ec9b0' : '#e5e7eb');
    }

    if (estado) {
        if (ejecucion.estado === 'error') {
            estado.innerText = `Error: ${ejecucion.error?.codigo || 'TM'}`;
            estado.className = 'tm-estado-badge estado-error';
        } else if (ejecucion.estado === 'esperando_entrada') {
            estado.innerText = `Esperando entrada (${ejecucion.esperando_tipo || 'int'})`;
            estado.className = 'tm-estado-badge estado-espera';
        } else {
            estado.innerText = cancelado ? 'Detenido' : `Finalizado (${ejecucion.pasos} pasos)`;
            estado.className = 'tm-estado-badge estado-ok';
        }
    }

    if (ejecucion.esperando_entrada) {
        if (inputBar) inputBar.style.display = 'flex';
        if (promptLbl) {
            promptLbl.innerText = ejecucion.esperando_tipo === 'float'
                ? 'Entrada (float):' : 'Entrada (int):';
        }
        if (btnStop) btnStop.disabled = false;
        inputVal?.focus?.();
    } else {
        if (inputBar) inputBar.style.display = 'none';
        if (inputErr) inputErr.innerText = '';
        if (btnStop) btnStop.disabled = true;
    }
}

function verTab(evt, name) {
    const panel = document.getElementById("right-panel");
    if (!panel) return;

    panel.querySelectorAll(".tab-content").forEach(c => c.classList.remove("active"));
    const content = panel.querySelector("#" + name);
    if (content) content.classList.add("active");

    panel.querySelectorAll(".tabs .tab-link").forEach(b => b.classList.remove("active"));

    if (evt && evt.currentTarget) {
        evt.currentTarget.classList.add("active");
        return;
    }

    const btn = Array.from(panel.querySelectorAll(".tabs .tab-link"))
        .find(b => (b.getAttribute("onclick") || "").includes(`'${name}'`));
    if (btn) btn.classList.add("active");
}

function verTabInferior(evt, name) {
    const panel = document.querySelector(".bottom-pane");
    if (!panel) return;

    panel.querySelectorAll(".tab-content-inf").forEach(c => c.classList.remove("active"));
    const content = panel.querySelector("#" + name);
    if (content) content.classList.add("active");

    panel.querySelectorAll(".tabs .tab-link").forEach(b => b.classList.remove("active"));

    if (evt && evt.currentTarget) {
        evt.currentTarget.classList.add("active");
        return;
    }

    const btn = Array.from(panel.querySelectorAll(".tabs .tab-link"))
        .find(b => (b.getAttribute("onclick") || "").includes(`'${name}'`));
    if (btn) btn.classList.add("active");
}

window.onkeydown = (e) => {
    if (e.ctrlKey) {
        if (e.key === 's') { e.preventDefault(); guardar(); }
        if (e.key === 'o') { e.preventDefault(); abrir(); }
        if (e.key === 'n') { e.preventDefault(); nuevo(); }
    }
};

window.onload = () => {
    nuevo();
    const ed = document.getElementById('editor');
    ed.addEventListener('input', actualizarEditor);
    ed.addEventListener('click', actualizarEditor);
    ed.addEventListener('keyup', actualizarEditor);
    ed.addEventListener('scroll', sincronizarScroll);
    const inputTm = document.getElementById('tm-input-valor');
    inputTm?.addEventListener?.('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            enviarEntradaTM();
        }
    });
    actualizarEditor();
};

document.addEventListener('DOMContentLoaded', function () {
    const resizer = document.getElementById('dragMe');
    const leftSide = document.getElementById('left-panel');
    let x = 0; let leftWidth = 0;

    const mouseDownHandler = function (e) {
        x = e.clientX;
        leftWidth = leftSide.getBoundingClientRect().width;
        document.addEventListener('mousemove', mouseMoveHandler);
        document.addEventListener('mouseup', mouseUpHandler);
    };

    const mouseMoveHandler = function (e) {
        const dx = e.clientX - x;
        const containerWidth = resizer.parentNode.getBoundingClientRect().width;
        const newLeftWidth = ((leftWidth + dx) * 100) / containerWidth;
        leftSide.style.flex = `0 0 ${newLeftWidth}%`;
        actualizarEditor();
    };

    const mouseUpHandler = function () {
        document.removeEventListener('mousemove', mouseMoveHandler);
        document.removeEventListener('mouseup', mouseUpHandler);
    };

    resizer.addEventListener('mousedown', mouseDownHandler);
});


function generarTablaSimbolos(simbolos) {
    if (!simbolos.length) return '<p>No hay símbolos registrados.</p>';
    return '<table class="tabla-tokens"><thead><tr>' +
        ['ID', 'Nombre', 'Tipo', 'Ámbito', 'Último valor conocido', 'Líneas', 'Desplazamiento', 'Bytes'].map(
            titulo => '<th>' + titulo + '</th>').join('') + '</tr></thead><tbody>' +
        simbolos.map(s => '<tr>' + [
            s.id, s.nombre, s.tipo, s.ambito,
            s.constante ? formatearValor(s.valor_constante, s.tipo) :
                (s.ultimo_valor_conocido !== undefined ? formatearValor(s.ultimo_valor_conocido, s.tipo) : '—'),
            s.lineas.join(', '), s.direccion, s.tamano
        ].map(valor => '<td>' + escaparHtml(valor) + '</td>').join('') + '</tr>').join('') +
        '</tbody></table>';
}

function formatearValor(valor, tipo) {
    return tipo === 'float' && Number.isInteger(valor) ? valor.toFixed(1) : JSON.stringify(valor);
}

function anotacionesSemanticas(nodo) {
    const atributos = [];
    if (nodo.dtype) atributos.push('dtype heredado: ' + nodo.dtype);
    if (nodo.tipo) atributos.push('tipo: ' + (nodo.tipo_efectivo || nodo.tipo));
    if (nodo.constante) atributos.push('valor: ' + formatearValor(nodo.valor_constante, nodo.tipo_efectivo || nodo.tipo));
    else if (nodo.tipo && nodo.tipo !== 'void') atributos.push('valor: no determinado');
    if (nodo.conversion) atributos.push('conversión: ' + nodo.conversion.de + ' → ' + nodo.conversion.a);
    if (nodo.tipo_esperado) atributos.push('tipo esperado: ' + nodo.tipo_esperado);
    if (nodo.valido === false) atributos.push('error');
    return atributos.length ? '<small class="semantic-attrs">' +
        escaparHtml(atributos.join(' | ')) + '</small>' : '';
}

function renderizarArbol(nodo) {
    if (!nodo) return '';
    const nombre = '<span class="tree-name">' + escaparHtml(nodo.name) + '</span>';
    const valor = nodo.value !== undefined
        ? ' <span class="tree-value">' + escaparHtml(nodo.value) + '</span>' : '';
    const atributos = anotacionesSemanticas(nodo);
    if (!nodo.children?.length) {
        return '<div class="tree-leaf">' + nombre + valor + atributos + '</div>';
    }
    return '<details open class="tree-node"><summary>' + nombre + valor + atributos +
        '</summary><div class="tree-children">' +
        nodo.children.map(renderizarArbol).join('') + '</div></details>';
}
