/*
 * app.js - Lógica de la interfaz (navegador).
 *
 * Qué hace
 * --------
 * - Maneja las pestañas y crea los mapas Leaflet solo cuando se abre su pestaña
 *   (Leaflet calcula mal el tamaño de un mapa que está oculto).
 * - Pide los datos al servidor (/api/...) con fetch y los muestra: tablas, métricas
 *   y líneas sobre el mapa. NINGUNA cifra de la red está escrita aquí: todo llega
 *   del servidor.
 * - No contiene algoritmos: BFS, Dijkstra, Held-Karp, etc. corren en Python. El
 *   navegador solo dibuja los resultados.
 */
'use strict';

// Estado global de la página: mapas creados, resumen de la red y lista del itinerario.
const estado = {
    mapas: {},          // id del div -> { mapa, capa }
    resumen: null,      // respuesta de /api/resumen
    itinerario: [],     // aeropuertos elegidos (objetos con iata, lat, lon, ...)
    cargado: {},        // pestañas cuyo contenido ya se pidió una vez
};

// =====================================================================================
// Utilidades
// =====================================================================================

/** Atajo para document.getElementById. */
const $ = (id) => document.getElementById(id);

/**
 * Llama a la API y devuelve el JSON. Si el servidor responde con error (4xx/5xx),
 * lanza un Error con el mensaje {"error": "..."} que envía el backend; así cada
 * pestaña puede mostrar el motivo exacto (IATA inexistente, ruta inalcanzable...).
 */
async function api(url, opciones = {}) {
    const resp = await fetch(url, opciones);
    let datos = null;
    try {
        datos = await resp.json();
    } catch (_) {
        datos = null;   // respuesta sin JSON (no debería pasar en /api/)
    }
    if (!resp.ok) {
        const error = new Error((datos && datos.error) || `Error HTTP ${resp.status}`);
        error.datos = datos;
        error.status = resp.status;
        throw error;
    }
    return datos;
}

/** Escapa texto antes de insertarlo como HTML (los nombres vienen del dataset). */
function esc(texto) {
    return String(texto ?? '').replace(/[&<>"']/g, (c) => (
        { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

/** Número con formato peruano (separador de miles y coma decimal). */
function fmt(n, decimales = 1) {
    if (n === null || n === undefined || Number.isNaN(n)) return '—';
    return Number(n).toLocaleString('es-PE', { maximumFractionDigits: decimales });
}

const fmtKm = (n) => (n === null || n === undefined ? 'inalcanzable' : `${fmt(n)} km`);

/** Muestra un mensaje dentro de un contenedor (info, ok, aviso o error). */
function mensaje(idContenedor, texto, tipo = 'info') {
    $(idContenedor).innerHTML = texto ? `<div class="alerta alerta-${tipo}">${esc(texto)}</div>` : '';
}

/** Lee un código IATA de un campo de texto (mayúsculas y sin espacios). */
const leerIata = (input) => input.value.trim().toUpperCase();

/** Muestra un camino como "LIM → AMS → NRT". */
const textoCamino = (camino) => (camino || []).map(esc).join(' → ');

/**
 * Desactiva un botón mientras se espera la respuesta del servidor, para que no se
 * envíe dos veces la misma consulta, y lo reactiva al terminar (aunque falle).
 */
async function conBotonOcupado(boton, tarea) {
    boton.disabled = true;
    try {
        return await tarea();
    } finally {
        boton.disabled = false;
    }
}

// =====================================================================================
// Pestañas
// =====================================================================================

// Qué hay que cargar la primera vez que se abre cada pestaña.
const alAbrir = {
    robustez: cargarRobustez,
    benchmark: cargarBenchmark,
};

function abrirPestana(id) {
    document.querySelectorAll('.tab').forEach((t) => t.classList.toggle('active', t.dataset.tab === id));
    document.querySelectorAll('.tab-content').forEach((c) => c.classList.toggle('active-content', c.id === id));

    // Los mapas de la pestaña se crean ahora (ya visibles) o se reajustan al tamaño real.
    document.querySelectorAll(`#${id} .mapa`).forEach((div) => {
        const { mapa } = obtenerMapa(div.id);
        setTimeout(() => mapa.invalidateSize(), 50);
    });

    if (alAbrir[id] && !estado.cargado[id]) {
        estado.cargado[id] = true;
        alAbrir[id]();
    }
}

// =====================================================================================
// Mapas (Leaflet)
// =====================================================================================

/**
 * Devuelve el mapa del div indicado, creándolo la primera vez. Cada mapa tiene una
 * "capa" (layerGroup) donde se dibuja todo, para poder borrarla de una sola vez.
 * preferCanvas dibuja con <canvas>: necesario para las ~3 000 líneas del MST.
 */
function obtenerMapa(idDiv) {
    if (!estado.mapas[idDiv]) {
        const mapa = L.map(idDiv, { preferCanvas: true, worldCopyJump: true }).setView([5, -60], 2);
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            maxZoom: 12,
            attribution: '&copy; OpenStreetMap',
        }).addTo(mapa);
        estado.mapas[idDiv] = { mapa, capa: L.layerGroup().addTo(mapa) };
    }
    return estado.mapas[idDiv];
}

function limpiarMapa(idDiv) {
    obtenerMapa(idDiv).capa.clearLayers();
}

/**
 * "Desenvuelve" las longitudes de una línea para que no cruce todo el mapa cuando
 * pasa por el antimeridiano (por ejemplo LAX -> NRT). Si dos puntos seguidos
 * difieren en más de 180°, se suma o resta 360° al resto de la línea.
 */
function desenvolver(puntos) {
    const resultado = [];
    let desplazamiento = 0;
    puntos.forEach((p, i) => {
        if (i > 0) {
            const diferencia = p[1] - puntos[i - 1][1];
            if (diferencia > 180) desplazamiento -= 360;
            else if (diferencia < -180) desplazamiento += 360;
        }
        resultado.push([p[0], p[1] + desplazamiento]);
    });
    return resultado;
}

/**
 * Dibuja un camino (lista de aeropuertos con lat/lon) y devuelve sus coordenadas.
 * Si se pasa "marcador" (función aeropuerto, posición -> {estilo, extra}), también
 * marca cada aeropuerto EN LA MISMA coordenada desenvuelta de la línea: así, si el
 * camino cruza el antimeridiano, el marcador queda al final de la línea y no en la
 * otra punta del mapa.
 */
function dibujarCamino(idDiv, aeropuertos, estilo, marcador = null) {
    const coords = desenvolver(aeropuertos.map((a) => [a.lat, a.lon]));
    L.polyline(coords, { weight: 4, opacity: 0.85, ...estilo }).addTo(obtenerMapa(idDiv).capa);
    if (marcador) {
        aeropuertos.forEach((a, i) => {
            const m = marcador(a, i, aeropuertos.length);
            if (m) marcar(idDiv, a, m.estilo, m.extra || '', coords[i]);
        });
    }
    return coords;
}

/**
 * Marca un aeropuerto con un círculo y una etiqueta al pasar el mouse.
 * "posicion" permite dibujarlo en una coordenada desenvuelta (ver dibujarCamino).
 */
function marcar(idDiv, a, estilo = {}, extra = '', posicion = null) {
    L.circleMarker(posicion || [a.lat, a.lon], { radius: 6, weight: 2, fillOpacity: 0.9, ...estilo })
        .bindTooltip(`<strong>${esc(a.iata)}</strong> ${esc(a.ciudad)} (${esc(a.pais)})${extra}`)
        .addTo(obtenerMapa(idDiv).capa);
}

/** Estilo de marcador para caminos: extremos grandes, escalas pequeñas. */
function marcadorCamino(colorBorde) {
    return (a, i, n) => {
        const extremo = i === 0 || i === n - 1;
        return {
            estilo: { radius: extremo ? 8 : 5, color: extremo ? '#212529' : colorBorde, fillColor: 'white' },
            extra: extremo ? '' : ' (escala)',
        };
    };
}

/**
 * Acerca el mapa para que se vean todas las coordenadas dibujadas. Sin animación:
 * la animación de Leaflet depende de requestAnimationFrame, que el navegador pausa
 * si la pestaña no está visible, y el mapa podía quedarse en la vista anterior.
 */
function encuadrar(idDiv, coords) {
    if (coords.length) {
        obtenerMapa(idDiv).mapa.fitBounds(L.latLngBounds(coords).pad(0.15), { animate: false });
    }
}

/** Lee una variable de color de CSS (así los colores se definen en un solo lugar). */
const color = (nombre) => getComputedStyle(document.documentElement).getPropertyValue(nombre).trim();

// =====================================================================================
// Buscador de aeropuertos (autocompletado compartido)
// =====================================================================================

/**
 * Al escribir en un campo .buscador se consulta /api/aeropuertos?q=... (con una pausa
 * de 250 ms para no hacer una petición por cada tecla) y se llena el <datalist>
 * compartido. Al elegir una opción, el campo queda con el código IATA.
 */
function activarBuscador(input) {
    let temporizador = null;
    input.addEventListener('input', () => {
        clearTimeout(temporizador);
        const texto = input.value.trim();
        if (texto.length < 2) return;
        temporizador = setTimeout(async () => {
            try {
                const lista = await api(`/api/aeropuertos?q=${encodeURIComponent(texto)}&limite=15`);
                $('sugerencias-aeropuertos').innerHTML = lista.map((a) =>
                    `<option value="${esc(a.iata)}">${esc(a.iata)} — ${esc(a.nombre)}, ${esc(a.ciudad)} (${esc(a.pais)})</option>`,
                ).join('');
            } catch (_) {
                // Sin sugerencias: el usuario igual puede escribir el IATA completo.
            }
        }, 250);
    });
}

// =====================================================================================
// Pestaña Información
// =====================================================================================

/** Busca un valor anidado del resumen: "topes.held_karp" -> resumen.topes.held_karp. */
function valorAnidado(objeto, ruta) {
    return ruta.split('.').reduce((o, clave) => (o == null ? undefined : o[clave]), objeto);
}

async function cargarResumen() {
    try {
        const r = await api('/api/resumen');
        estado.resumen = r;
        // Cada elemento con data-resumen="campo" recibe el valor de ese campo.
        document.querySelectorAll('[data-resumen]').forEach((el) => {
            const valor = valorAnidado(r, el.dataset.resumen);
            if (Array.isArray(valor)) {
                el.textContent = valor.length ? `${valor.length} (${valor.join(', ')})` : 'ninguno';
            } else {
                el.textContent = typeof valor === 'number' ? fmt(valor, 2) : (valor ?? '—');
            }
        });
        $('info-hubs').textContent = r.top_hubs.map((h) => `${h.iata} (${h.salida})`).join(', ');
        // El tope de escalas del frente de Pareto también viene del servidor.
        $('rutas-max-escalas').max = r.topes.max_escalas;
        $('rutas-max-escalas').value = r.topes.max_escalas_defecto;
        actualizarAvisoItinerario();
    } catch (e) {
        document.querySelector('#info .section-subtitle').innerHTML =
            `<span class="alerta alerta-error">No se pudo cargar el resumen: ${esc(e.message)}</span>`;
    }
}

// =====================================================================================
// Pestaña Rutas: BFS vs Dijkstra
// =====================================================================================

/** Tarjeta de resultado de una ruta (camino, km, escalas y vuelos). */
function tarjetaRuta(titulo, r, colorLinea) {
    return `
        <div class="card">
            <h3 style="color:${colorLinea}">${esc(titulo)}</h3>
            <p class="camino">${textoCamino(r.camino)}</p>
            <div class="metricas">
                <div class="metrica"><span>Distancia</span><strong>${fmtKm(r.km)}</strong></div>
                <div class="metrica"><span>Escalas</span><strong>${r.escalas}</strong></div>
                <div class="metrica"><span>Vuelos</span><strong>${r.vuelos}</strong></div>
            </div>
            <p class="helper-text">Algoritmo: ${esc(r.algoritmo)}</p>
        </div>`;
}

async function compararRutas() {
    const origen = leerIata($('rutas-origen'));
    const destino = leerIata($('rutas-destino'));
    mensaje('rutas-mensaje', '');
    $('rutas-resultados').innerHTML = '';
    limpiarMapa('mapa-rutas');
    if (!origen || !destino) {
        mensaje('rutas-mensaje', 'Indica origen y destino.', 'aviso');
        return;
    }
    try {
        const r = await api(`/api/ruta?origen=${encodeURIComponent(origen)}&destino=${encodeURIComponent(destino)}`);
        const bfs = r.menos_escalas;
        const dij = r.menor_distancia;

        // Dijkstra se dibuja primero (debajo) y BFS encima, punteado, para ver ambas
        // aunque compartan tramos.
        const c1 = dibujarCamino('mapa-rutas', dij.aeropuertos, { color: color('--color-dijkstra'), weight: 6 },
            marcadorCamino(color('--color-dijkstra')));
        const c2 = dibujarCamino('mapa-rutas', bfs.aeropuertos, { color: color('--color-bfs'), dashArray: '8 8' },
            marcadorCamino(color('--color-bfs')));
        encuadrar('mapa-rutas', [...c1, ...c2]);
        $('rutas-leyenda').innerHTML = `
            <span><i class="linea" style="background:var(--color-bfs)"></i> Menos escalas (BFS)</span>
            <span><i class="linea" style="background:var(--color-dijkstra)"></i> Menor distancia (Dijkstra)</span>`;

        // Frase comparativa: cuánto ahorra Dijkstra en km y cuántas escalas más usa.
        const ahorro = bfs.km - dij.km;
        const masEscalas = dij.escalas - bfs.escalas;
        const comparacion = ahorro > 0.05
            ? `La ruta de menor distancia ahorra ${fmt(ahorro)} km (${fmt(100 * ahorro / bfs.km)} %)`
              + (masEscalas > 0 ? ` a cambio de ${masEscalas} escala(s) más.` : ' sin agregar escalas.')
            : 'Ambos criterios coinciden en distancia.';

        $('rutas-resultados').innerHTML =
            tarjetaRuta('Menos escalas (BFS)', bfs, color('--color-bfs')) +
            tarjetaRuta('Menor distancia (Dijkstra)', dij, color('--color-dijkstra')) +
            `<div class="card"><h3>Comparación</h3><p>${esc(comparacion)}</p></div>`;
    } catch (e) {
        mensaje('rutas-mensaje', e.message, e.status === 422 ? 'aviso' : 'error');
    }
}

/** Lee origen y destino de la pestaña Rutas; muestra un aviso si falta alguno. */
function leerOrigenDestino() {
    const origen = leerIata($('rutas-origen'));
    const destino = leerIata($('rutas-destino'));
    mensaje('rutas-mensaje', '');
    if (!origen || !destino) {
        mensaje('rutas-mensaje', 'Indica origen y destino.', 'aviso');
        return null;
    }
    return { origen, destino };
}

// Colores para los puntos del frente de Pareto (de menos escalas a menor distancia).
const COLORES_PARETO = ['#0d6efd', '#6f42c1', '#d63384', '#fd7e14', '#20c997', '#198754', '#6c757d'];

/**
 * Frente de Pareto (programación dinámica multicriterio): todas las rutas que no
 * son peores en escalas Y en kilómetros a la vez. Se dibuja cada una en un color.
 */
async function verPareto() {
    const od = leerOrigenDestino();
    if (!od) return;
    $('rutas-resultados').innerHTML = '';
    limpiarMapa('mapa-rutas');
    const p = new URLSearchParams({ ...od, max_escalas: $('rutas-max-escalas').value });
    try {
        const r = await api(`/api/ruta/pareto?${p}`);
        const coords = [];
        r.frente.forEach((punto, i) => {
            const c = COLORES_PARETO[i % COLORES_PARETO.length];
            coords.push(...dibujarCamino('mapa-rutas', punto.aeropuertos,
                { color: c, weight: 6 - Math.min(i, 3), dashArray: i ? '10 6' : null }, marcadorCamino(c)));
        });
        encuadrar('mapa-rutas', coords);
        $('rutas-leyenda').innerHTML = r.frente.map((punto, i) =>
            `<span><i class="linea" style="background:${COLORES_PARETO[i % COLORES_PARETO.length]}"></i>
             ${punto.escalas} escala(s) — ${fmtKm(punto.km)}</span>`).join('');

        const aviso = r.incluye_menor_distancia
            ? 'El último punto es la ruta de menor distancia de toda la red (coincide con Dijkstra).'
            : `Con más de ${r.max_escalas} escalas existe una ruta aún más corta (${fmtKm(r.menor_distancia_global_km)}).`;
        $('rutas-resultados').innerHTML = `
            <div class="card tabla-scroll" style="grid-column: 1 / -1">
                <h3>Frente de Pareto: escalas vs. kilómetros (hasta ${r.max_escalas} escalas)</h3>
                <p class="helper-text">${esc(r.algoritmo)}. Cada fila es una ruta no dominada: para tener menos
                   kilómetros hay que aceptar más escalas. La primera fila tiene el mínimo de escalas (como BFS).</p>
                <table class="tabla"><thead><tr><th>Escalas</th><th class="num">Vuelos</th><th class="num">km</th><th>Ruta</th></tr></thead>
                <tbody>${r.frente.map((punto, i) => `<tr><td><i class="linea" style="background:${COLORES_PARETO[i % COLORES_PARETO.length]}"></i> ${punto.escalas}</td>
                    <td class="num">${punto.vuelos}</td><td class="num">${fmt(punto.km)}</td>
                    <td class="camino">${textoCamino(punto.camino)}</td></tr>`).join('')}</tbody></table>
                <div class="alerta alerta-info">${esc(aviso)}</div>
            </div>`;
    } catch (e) {
        mensaje('rutas-mensaje', e.message, e.status === 422 ? 'aviso' : 'error');
    }
}

/**
 * Ruta por regiones (divide y vencerás): misma distancia que Dijkstra, calculada
 * resolviendo cada región aérea por separado. Se muestra cuánto trabajo hizo frente
 * a Dijkstra sobre toda la red.
 */
async function verRegiones() {
    const od = leerOrigenDestino();
    if (!od) return;
    $('rutas-resultados').innerHTML = '';
    limpiarMapa('mapa-rutas');
    mensaje('rutas-mensaje', 'Calculando (la primera consulta preprocesa las regiones, unos segundos)…');
    try {
        const r = await api(`/api/ruta/regiones?${new URLSearchParams(od)}`);
        mensaje('rutas-mensaje', '');
        const c = color('--primary-purple');
        encuadrar('mapa-rutas', dibujarCamino('mapa-rutas', r.aeropuertos, { color: c, weight: 5 }, marcadorCamino(c)));
        $('rutas-leyenda').innerHTML = `<span><i class="linea" style="background:${c}"></i> Ruta por regiones</span>`;

        const t = r.trabajo;
        const filasRegiones = Object.entries(r.resumen_regiones.regiones).map(([nombre, x]) =>
            `<tr><td>${esc(nombre)}</td><td class="num">${fmt(x.aeropuertos, 0)}</td><td class="num">${fmt(x.rutas_internas, 0)}</td>
                 <td class="num">${x.entradas}</td><td class="num">${x.salidas}</td></tr>`).join('');
        $('rutas-resultados').innerHTML = `
            <div class="card">
                <h3 style="color:${c}">Ruta por regiones (divide y vencerás)</h3>
                <p class="camino">${textoCamino(r.camino)}</p>
                <div class="metricas">
                    <div class="metrica"><span>Distancia</span><strong>${fmtKm(r.km)}</strong></div>
                    <div class="metrica"><span>Escalas</span><strong>${r.escalas}</strong></div>
                    <div class="metrica"><span>Regiones</span><strong>${r.regiones.map(esc).join(' → ')}</strong></div>
                    <div class="metrica"><span>Atajos usados</span><strong>${r.atajos_usados}</strong></div>
                </div>
            </div>
            <div class="card tabla-scroll">
                <h3>Trabajo de la consulta</h3>
                <table class="tabla"><thead><tr><th></th><th class="num">Nodos definitivos</th><th class="num">Aristas revisadas</th></tr></thead>
                <tbody>
                    <tr><td>Por regiones</td><td class="num">${fmt(t.regiones.nodos, 0)}</td><td class="num">${fmt(t.regiones.relajaciones, 0)}</td></tr>
                    <tr><td>Dijkstra en toda la red</td><td class="num">${fmt(t.dijkstra_completo.nodos, 0)}</td><td class="num">${fmt(t.dijkstra_completo.relajaciones, 0)}</td></tr>
                </tbody></table>
                <p class="helper-text">Las regiones que no son de origen ni de destino se cruzan por sus aeropuertos de enlace
                   con atajos precalculados, sin explorar su interior.</p>
            </div>
            <div class="card tabla-scroll">
                <h3>Regiones (${esc(r.resumen_regiones.criterio)})</h3>
                <table class="tabla"><thead><tr><th>Región</th><th class="num">Aeropuertos</th><th class="num">Rutas internas</th>
                    <th class="num">Entradas</th><th class="num">Salidas</th></tr></thead><tbody>${filasRegiones}</tbody></table>
                <p class="helper-text">Grafo de enlaces: ${fmt(r.resumen_regiones.nodos_enlace, 0)} aeropuertos y
                   ${fmt(r.resumen_regiones.aristas_enlace, 0)} aristas (${fmt(r.resumen_regiones.atajos_podados, 0)} atajos redundantes podados).</p>
            </div>`;
    } catch (e) {
        mensaje('rutas-mensaje', e.message, e.status === 422 ? 'aviso' : 'error');
    }
}

// =====================================================================================
// Pestaña Itinerario
// =====================================================================================

/** Vuelve a pintar la lista de aeropuertos elegidos y el selector de destino final. */
function pintarListaItinerario() {
    $('itin-lista').innerHTML = estado.itinerario.map((a, i) => `
        <li class="${i === 0 ? 'origen' : ''}" title="${esc(a.nombre)}">
            ${i === 0 ? '<i class="fa-solid fa-plane-departure"></i>' : ''}${esc(a.iata)}
            <button data-quitar="${i}" title="Quitar">&times;</button>
        </li>`).join('');

    // El destino final solo puede ser uno de los elegidos (menos el origen).
    const seleccionado = $('itin-destino').value;
    $('itin-destino').innerHTML = '<option value="">Sin destino fijo</option>' +
        estado.itinerario.slice(1).map((a) =>
            `<option value="${esc(a.iata)}" ${a.iata === seleccionado ? 'selected' : ''}>${esc(a.iata)} — ${esc(a.ciudad)}</option>`,
        ).join('');
    actualizarAvisoItinerario();
}

/**
 * Explica qué algoritmo se usará y avisa si la cantidad de aeropuertos supera el tope
 * del algoritmo elegido (los topes vienen del servidor, no están escritos aquí).
 */
function actualizarAvisoItinerario() {
    const aviso = $('itin-aviso');
    if (!estado.resumen) return;
    const topes = estado.resumen.topes;
    const n = estado.itinerario.length;
    const algoritmo = $('itin-algoritmo').value;
    let texto = `Held-Karp es exacto hasta ${topes.held_karp} aeropuertos; por encima se usa la heurística, que da un resultado aproximado.`;
    let clase = 'alerta alerta-info';
    if (algoritmo === 'auto' && n > topes.held_karp) {
        texto = `Con ${n} aeropuertos se usará la heurística (vecino más cercano + 2-opt): resultado APROXIMADO.`;
        clase = 'alerta alerta-aviso';
    } else if (algoritmo !== 'auto' && algoritmo !== 'heuristica' && n > topes[algoritmo]) {
        texto = `El algoritmo elegido admite hasta ${topes[algoritmo]} aeropuertos y hay ${n}. Usa "Automático" o la heurística.`;
        clase = 'alerta alerta-error';
    } else if (algoritmo === 'heuristica') {
        texto = 'La heurística es rápida pero no garantiza el óptimo: el resultado es aproximado.';
        clase = 'alerta alerta-aviso';
    }
    aviso.className = clase;
    aviso.textContent = texto;
}

async function agregarAlItinerario() {
    const input = $('itin-buscar');
    const iata = leerIata(input);
    mensaje('itin-mensaje', '');
    if (!iata) return;
    if (estado.itinerario.some((a) => a.iata === iata)) {
        mensaje('itin-mensaje', `${iata} ya está en la lista.`, 'aviso');
        return;
    }
    try {
        // Se valida contra el servidor: si el IATA no existe responde 404.
        const a = await api(`/api/aeropuertos/${encodeURIComponent(iata)}`);
        estado.itinerario.push(a);
        input.value = '';
        pintarListaItinerario();
        limpiarMapa('mapa-itinerario');
        estado.itinerario.forEach((x, i) => marcar('mapa-itinerario', x, {
            radius: 8, color: '#212529', fillColor: i === 0 ? color('--color-bfs') : 'white',
        }));
        encuadrar('mapa-itinerario', estado.itinerario.map((x) => [x.lat, x.lon]));
    } catch (e) {
        mensaje('itin-mensaje', e.message, 'error');
    }
}

/** Tabla con los tramos de un itinerario (cada tramo con sus escalas intermedias). */
function tablaTramos(titulo, tramos) {
    if (!tramos.length) return `<div class="card"><h3>${esc(titulo)}</h3><p class="helper-text">Este orden no se puede volar por la red.</p></div>`;
    return `
        <div class="card tabla-scroll">
            <h3>${esc(titulo)}</h3>
            <table class="tabla">
                <thead><tr><th>#</th><th>Tramo</th><th>Camino real</th><th class="num">km</th><th class="num">Escalas</th></tr></thead>
                <tbody>${tramos.map((t, i) => `
                    <tr><td>${i + 1}</td><td>${esc(t.origen)} → ${esc(t.destino)}</td>
                        <td class="camino">${textoCamino(t.camino)}</td>
                        <td class="num">${fmt(t.km)}</td><td class="num">${t.escalas}</td></tr>`).join('')}
                </tbody>
            </table>
        </div>`;
}

async function optimizarItinerario() {
    mensaje('itin-mensaje', '');
    $('itin-resultados').innerHTML = '';
    if (estado.itinerario.length < 2) {
        mensaje('itin-mensaje', 'Agrega al menos 2 aeropuertos.', 'aviso');
        return;
    }
    const cuerpo = {
        aeropuertos: estado.itinerario.map((a) => a.iata),
        modo: $('itin-modo').value,
        destino: $('itin-modo').value === 'abierto' ? ($('itin-destino').value || null) : null,
        algoritmo: $('itin-algoritmo').value,
    };
    try {
        const r = await api('/api/itinerario', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(cuerpo),
        });
        dibujarItinerario(r);
        mostrarResultadoItinerario(r);
    } catch (e) {
        // 422 = instancia inviable: se listan los pares que no se pueden conectar.
        if (e.status === 422 && e.datos && e.datos.problemas) {
            $('itin-mensaje').innerHTML = `<div class="alerta alerta-error">${esc(e.message)}<ul>${
                e.datos.problemas.slice(0, 12).map((p) =>
                    `<li>${esc(p.desde)} → ${esc(p.hasta)}: ${esc(p.motivo)}</li>`).join('')}</ul></div>`;
        } else {
            mensaje('itin-mensaje', e.message, 'error');
        }
    }
}

/** Ruta original en gris punteado y optimizada en verde, con los caminos reales. */
function dibujarItinerario(r) {
    limpiarMapa('mapa-itinerario');
    const coords = [];
    r.tramos_ingresado.forEach((t) => coords.push(...dibujarCamino('mapa-itinerario', t.aeropuertos,
        { color: color('--color-original'), weight: 3, dashArray: '6 8', opacity: 0.8 })));
    // Aeropuertos elegidos (extremos de cada tramo) grandes, con su número de parada;
    // aeropuertos intermedios (escalas no elegidas por el usuario) pequeños.
    const parada = (iata) => r.orden.indexOf(iata);
    r.tramos.forEach((t) => {
        coords.push(...dibujarCamino('mapa-itinerario', t.aeropuertos,
            { color: color('--color-optimizada'), weight: 5 },
            (a, i, n) => (i === 0 || i === n - 1
                ? { estilo: { radius: 9, color: '#212529',
                              fillColor: parada(a.iata) === 0 ? color('--color-bfs') : color('--color-optimizada') },
                    extra: ` — parada ${parada(a.iata) + 1}` }
                : { estilo: { radius: 4, color: color('--color-optimizada'), fillColor: 'white' }, extra: ' (escala)' })));
    });
    encuadrar('mapa-itinerario', coords);
}

function mostrarResultadoItinerario(r) {
    const etiqueta = r.exacto
        ? '<span class="etiqueta etiqueta-exacto">Óptimo exacto</span>'
        : '<span class="etiqueta etiqueta-aprox">Resultado aproximado</span>';
    const vuelta = r.modo === 'cerrado' ? ` → ${esc(r.orden[0])}` : '';
    $('itin-resultados').innerHTML = `
        <div class="card bloque">
            <h3>Resultado ${etiqueta}</h3>
            <p class="camino">${textoCamino(r.orden)}${vuelta}</p>
            ${r.aproximado ? `<div class="alerta alerta-aviso">${esc(r.mensaje)}</div>` : ''}
            <div class="metricas">
                <div class="metrica"><span>Distancia optimizada</span><strong class="text-green">${fmtKm(r.costo_km)}</strong></div>
                <div class="metrica"><span>Orden ingresado</span><strong>${fmtKm(r.costo_orden_ingresado_km)}</strong></div>
                <div class="metrica"><span>Mejora</span><strong>${r.mejora_pct === null ? '—' : fmt(r.mejora_pct, 2) + ' %'}</strong></div>
                <div class="metrica"><span>Escalas totales</span><strong>${r.escalas_totales}</strong></div>
                <div class="metrica"><span>Vuelos totales</span><strong>${r.vuelos_totales}</strong></div>
                <div class="metrica"><span>Algoritmo</span><strong>${esc(r.algoritmo)}</strong></div>
                <div class="metrica"><span>Trabajo realizado</span><strong>${fmt(r.evaluados, 0)}</strong></div>
            </div>
            <p class="helper-text">"Trabajo realizado": rutas completas (fuerza bruta), nodos del árbol (backtracking),
                estados de la tabla (Held-Karp) o candidatos revisados (heurística).</p>
        </div>
        <div class="compare-grid">
            ${tablaTramos('Orden ingresado', r.tramos_ingresado)}
            ${tablaTramos('Orden optimizado', r.tramos)}
        </div>`;
}

// =====================================================================================
// Pestaña Red: hubs, SCC y MST
// =====================================================================================

async function verHubs() {
    mensaje('red-mensaje', '');
    try {
        const hubs = await api(`/api/hubs?k=${encodeURIComponent($('red-k').value)}`);
        limpiarMapa('mapa-red');
        const maximo = hubs.length ? hubs[0].salida : 1;
        hubs.forEach((h, i) => marcar('mapa-red', h, {
            // El radio crece con la raíz del grado para que el área sea proporcional.
            radius: 5 + 15 * Math.sqrt(h.salida / maximo),
            color: color('--color-dijkstra'), fillColor: color('--color-dijkstra'), fillOpacity: 0.5,
        }, ` — #${i + 1}, ${h.salida} destinos directos`));
        $('red-resultados').innerHTML = `
            <div class="card tabla-scroll"><h3>Ranking por destinos directos (grado de salida)</h3>
            <table class="tabla"><thead><tr><th>#</th><th>IATA</th><th>Aeropuerto</th><th>País</th>
                <th class="num">Salida</th><th class="num">Entrada</th><th class="num">Total</th></tr></thead>
            <tbody>${hubs.map((h, i) => `<tr><td>${i + 1}</td><td>${esc(h.iata)}</td>
                <td>${esc(h.nombre)}, ${esc(h.ciudad)}</td><td>${esc(h.pais)}</td>
                <td class="num">${h.salida}</td><td class="num">${h.entrada}</td><td class="num">${h.total}</td></tr>`).join('')}
            </tbody></table></div>`;
    } catch (e) {
        mensaje('red-mensaje', e.message, 'error');
    }
}

async function verScc() {
    mensaje('red-mensaje', '');
    try {
        const r = await api('/api/scc');
        $('red-resultados').innerHTML = `
            <div class="card bloque tabla-scroll">
                <h3>Componentes fuertemente conexas (Tarjan)</h3>
                <p>${fmt(r.num_componentes, 0)} componentes. La gigante agrupa ${fmt(r.gigante, 0)} aeropuertos
                   que pueden llegar unos a otros respetando el sentido de los vuelos.</p>
                <p class="helper-text">Distribución de tamaños: ${r.distribucion.map((d) =>
                    `${d.cantidad} de tamaño ${d.tamano}`).join(' · ')}</p>
                <table class="tabla"><thead><tr><th>#</th><th class="num">Tamaño</th><th>Ejemplos</th><th></th></tr></thead>
                <tbody>${r.componentes.map((c) => `<tr><td>${c.indice}</td><td class="num">${c.tamano}</td>
                    <td class="camino">${c.ejemplo.map(esc).join(', ')}${c.tamano > c.ejemplo.length ? ', …' : ''}</td>
                    <td><button class="btn-link" data-scc="${c.indice}">Ver en el mapa</button></td></tr>`).join('')}
                </tbody></table>
            </div>`;
    } catch (e) {
        mensaje('red-mensaje', e.message, 'error');
    }
}

async function verMiembrosScc(indice) {
    try {
        const r = await api(`/api/scc/${indice}`);
        limpiarMapa('mapa-red');
        r.aeropuertos.forEach((a) => marcar('mapa-red', a, { radius: 3, color: color('--primary-purple'), fillColor: color('--primary-purple') }));
        encuadrar('mapa-red', r.aeropuertos.map((a) => [a.lat, a.lon]));
        mensaje('red-mensaje', `Componente ${indice}: ${fmt(r.tamano, 0)} aeropuertos.`, 'ok');
    } catch (e) {
        mensaje('red-mensaje', e.message, 'error');
    }
}

async function verMst() {
    mensaje('red-mensaje', 'Calculando el bosque de expansión mínima…');
    try {
        const r = await api(`/api/mst?region=${encodeURIComponent($('red-region').value)}`);
        limpiarMapa('mapa-red');
        const { capa } = obtenerMapa('mapa-red');
        const todos = [];
        r.aristas.forEach((a) => {
            const linea = desenvolver(a.coords);
            todos.push(...linea);
            L.polyline(linea, { color: color('--primary-purple'), weight: 1.5, opacity: 0.7 })
                .bindTooltip(`${a.u} — ${a.v}: ${fmt(a.km)} km`).addTo(capa);
        });
        encuadrar('mapa-red', todos);
        mensaje('red-mensaje', '');
        $('red-resultados').innerHTML = `
            <div class="card"><h3>Bosque de expansión mínima — ${r.region === 'mundo' ? 'red completa' : 'Sudamérica'}</h3>
            <div class="metricas">
                <div class="metrica"><span>Nodos</span><strong>${fmt(r.num_nodos, 0)}</strong></div>
                <div class="metrica"><span>Aristas</span><strong>${fmt(r.num_aristas, 0)}</strong></div>
                <div class="metrica"><span>Componentes</span><strong>${fmt(r.num_componentes, 0)}</strong></div>
                <div class="metrica"><span>Costo total</span><strong>${fmtKm(r.costo_total_km)}</strong></div>
            </div>
            <p class="helper-text">Aristas = nodos − componentes. ${esc(r.algoritmo)} sobre la versión no dirigida;
               el peso de {u, v} es el menor de los dos sentidos.</p></div>`;
    } catch (e) {
        mensaje('red-mensaje', e.message, 'error');
    }
}

// =====================================================================================
// Pestaña Robustez
// =====================================================================================

const nombreEstrategia = { ninguno: 'Red completa', hubs: 'Hubs', azar: 'Al azar (1 semilla)' };

async function cargarRobustez() {
    $('rob-info').innerHTML = '<div class="alerta alerta-info">Cargando el análisis de robustez…</div>';
    try {
        const r = await api('/api/robustez');
        const info = r.info;
        $('rob-info').innerHTML = `<div class="alerta alerta-info">
            Muestra fija de ${fmt(info.num_pares, 0)} pares (${info.num_origenes} orígenes × ${info.destinos_por_origen} destinos,
            semilla ${info.semilla}). Hubs retirados en orden: ${info.hubs.map(esc).join(', ')}.
            Al azar (semilla ${info.semilla}): ${info.azar.map(esc).join(', ')}.
            Promedio al azar sobre ${info.semillas_azar.length} semillas (${info.semillas_azar[0]} a ${info.semillas_azar.at(-1)}).</div>`;

        const filas = r.filas.map((f) => `
            <tr class="${f.estrategia === 'hubs' ? 'destacada' : ''}">
                <td>${esc(nombreEstrategia[f.estrategia])}</td><td class="num">${f.k}</td>
                <td class="num">${fmt(f.pct_alcanzable, 2)} %</td><td class="num">${fmt(f.escalas_promedio, 3)}</td>
                <td class="num">${f.incremento_escalas >= 0 ? '+' : ''}${fmt(f.incremento_escalas, 3)}</td>
                <td class="num">${f.pares_perdidos}</td><td class="num">${f.pares_con_mas_escalas}</td>
                <td class="num">${fmt(f.tamano_scc_gigante, 0)}</td></tr>`).join('');

        const ms = (p, m, d) => `${fmt(p.media[m], d)} ± ${fmt(p.desviacion[m], d)}`;
        const promedio = r.promedio_azar.map((p) => `
            <tr><td class="num">${p.k}</td><td class="num">${ms(p, 'pct_alcanzable', 2)} %</td>
                <td class="num">${ms(p, 'escalas_promedio', 3)}</td><td class="num">${ms(p, 'incremento_escalas', 3)}</td>
                <td class="num">${ms(p, 'pares_perdidos', 1)}</td><td class="num">${ms(p, 'pares_con_mas_escalas', 1)}</td>
                <td class="num">${ms(p, 'tamano_scc_gigante', 1)}</td></tr>`).join('');

        $('rob-tablas').innerHTML = `
            <div class="card bloque tabla-scroll"><h3>Hubs vs. aeropuertos al azar (una semilla)</h3>
            <table class="tabla"><thead><tr><th>Estrategia</th><th class="num">k</th><th class="num">% alcanzable</th>
                <th class="num">Escalas promedio</th><th class="num">Incremento</th><th class="num">Pares perdidos</th>
                <th class="num">Pares con más escalas</th><th class="num">SCC gigante</th></tr></thead>
            <tbody>${filas}</tbody></table></div>
            <div class="card bloque tabla-scroll"><h3>Línea base al azar: media ± desviación estándar (${r.promedio_azar.length ? r.promedio_azar[0].num_semillas : 0} semillas)</h3>
            <table class="tabla"><thead><tr><th class="num">k</th><th class="num">% alcanzable</th><th class="num">Escalas promedio</th>
                <th class="num">Incremento</th><th class="num">Pares perdidos</th><th class="num">Pares con más escalas</th>
                <th class="num">SCC gigante</th></tr></thead>
            <tbody>${promedio}</tbody></table></div>`;
    } catch (e) {
        estado.cargado.robustez = false;   // permite reintentar al volver a la pestaña
        $('rob-info').innerHTML = `<div class="alerta alerta-error">${esc(e.message)}</div>`;
    }
}

async function consultarSinHub() {
    const origen = leerIata($('rob-origen'));
    const destino = leerIata($('rob-destino'));
    const hub = leerIata($('rob-hub'));
    mensaje('rob-mensaje', '');
    limpiarMapa('mapa-robustez');
    try {
        const p = new URLSearchParams({ origen, destino, hub });
        const r = await api(`/api/robustez/escalas?${p}`);
        const coords = [];
        // El hub retirado se resalta en rojo dentro del camino "con el hub".
        const conHub = (a, i, n) => (a.iata === hub
            ? { estilo: { radius: 9, color: color('--color-alerta'), fillColor: 'white' }, extra: ' (hub retirado)' }
            : marcadorCamino(color('--color-bfs'))(a, i, n));
        if (r.aeropuertos_antes.length) {
            coords.push(...dibujarCamino('mapa-robustez', r.aeropuertos_antes,
                { color: color('--color-bfs'), weight: 6 }, conHub));
        }
        if (r.aeropuertos_despues.length) {
            coords.push(...dibujarCamino('mapa-robustez', r.aeropuertos_despues,
                { color: color('--color-alerta'), dashArray: '8 8' }, marcadorCamino(color('--color-alerta'))));
        }
        encuadrar('mapa-robustez', coords);

        let texto;
        if (r.camino_antes === null) {
            texto = `${origen} → ${destino} no tiene ruta ni siquiera con ${hub}.`;
        } else if (r.ruta_perdida) {
            texto = `Con ${hub}: ${r.camino_antes.join(' → ')} (${r.escalas_antes} escala(s)). Sin ${hub} la ruta deja de existir.`;
        } else {
            texto = `Con ${hub}: ${r.camino_antes.join(' → ')} (${r.escalas_antes} escala(s)). `
                + `Sin ${hub}: ${r.camino_despues.join(' → ')} (${r.escalas_despues} escala(s)). `
                + `Escalas adicionales: ${r.adicionales}.`;
        }
        mensaje('rob-mensaje', texto, r.ruta_perdida ? 'error' : (r.adicionales > 0 ? 'aviso' : 'ok'));
    } catch (e) {
        mensaje('rob-mensaje', e.message, 'error');
    }
}

// =====================================================================================
// Pestaña Benchmark
// =====================================================================================

async function cargarBenchmark() {
    try {
        const r = await api('/api/benchmark');
        if (!r.disponible) {
            $('bench-contenido').innerHTML = `<div class="alerta alerta-info">${esc(r.mensaje)}</div>`;
            estado.cargado.benchmark = false;   // se vuelve a consultar la próxima vez
            return;
        }
        // Datos del equipo donde se midió (maquina.json) para interpretar los tiempos.
        const m = r.maquina;
        const maquina = m ? `<div class="alerta alerta-info">Medido el ${esc(m.fecha)} en ${esc(m.sistema)},
            ${esc(m.procesador)} (${esc(m.nucleos_logicos)} núcleos lógicos), Python ${esc(m.python)}.
            Modo ${esc(m.modo)}, duración ${fmt(m.duracion_s)} s. Tiempo: mediana de varias corridas
            (time.perf_counter); memoria: pico con tracemalloc en una corrida aparte.</div>` : '';
        $('bench-contenido').innerHTML = maquina +
            r.graficos.map((g) => `<img class="grafico-bench" src="/benchmarks/${encodeURIComponent(g)}" alt="${esc(g)}">`).join('') +
            r.tablas.map((t) => `
                <div class="card bloque tabla-scroll"><h3>${esc(t.archivo)}</h3>
                <table class="tabla"><thead><tr>${t.columnas.map((c) => `<th>${esc(c)}</th>`).join('')}</tr></thead>
                <tbody>${t.filas.map((f) => `<tr>${f.map((v) => `<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody>
                </table></div>`).join('');
    } catch (e) {
        $('bench-contenido').innerHTML = `<div class="alerta alerta-error">${esc(e.message)}</div>`;
    }
}

// =====================================================================================
// Inicio: conectar botones y cargar el resumen
// =====================================================================================

document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.tab').forEach((t) => t.addEventListener('click', () => abrirPestana(t.dataset.tab)));
    document.querySelectorAll('.buscador').forEach(activarBuscador);

    // Rutas
    $('rutas-calcular').addEventListener('click', (ev) => conBotonOcupado(ev.currentTarget, compararRutas));
    $('rutas-pareto').addEventListener('click', (ev) => conBotonOcupado(ev.currentTarget, verPareto));
    $('rutas-regiones').addEventListener('click', (ev) => conBotonOcupado(ev.currentTarget, verRegiones));

    // Itinerario
    $('itin-agregar').addEventListener('click', agregarAlItinerario);
    $('itin-buscar').addEventListener('keydown', (ev) => { if (ev.key === 'Enter') agregarAlItinerario(); });
    $('itin-lista').addEventListener('click', (ev) => {
        // Delegación de eventos: un solo listener para todos los botones "×".
        const boton = ev.target.closest('[data-quitar]');
        if (!boton) return;
        estado.itinerario.splice(Number(boton.dataset.quitar), 1);
        pintarListaItinerario();
    });
    $('itin-modo').addEventListener('change', () => {
        $('itin-destino').disabled = $('itin-modo').value !== 'abierto';
    });
    $('itin-algoritmo').addEventListener('change', actualizarAvisoItinerario);
    $('itin-optimizar').addEventListener('click', (ev) => conBotonOcupado(ev.currentTarget, optimizarItinerario));
    $('itin-limpiar').addEventListener('click', () => {
        estado.itinerario = [];
        pintarListaItinerario();
        limpiarMapa('mapa-itinerario');
        $('itin-resultados').innerHTML = '';
        mensaje('itin-mensaje', '');
    });

    // Red
    $('red-hubs').addEventListener('click', (ev) => conBotonOcupado(ev.currentTarget, verHubs));
    $('red-scc').addEventListener('click', (ev) => conBotonOcupado(ev.currentTarget, verScc));
    $('red-mst').addEventListener('click', (ev) => conBotonOcupado(ev.currentTarget, verMst));
    $('red-resultados').addEventListener('click', (ev) => {
        const boton = ev.target.closest('[data-scc]');
        if (boton) verMiembrosScc(boton.dataset.scc);
    });

    // Robustez
    $('rob-consultar').addEventListener('click', (ev) => conBotonOcupado(ev.currentTarget, consultarSinHub));

    cargarResumen();
});
