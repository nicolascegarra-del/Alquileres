/* Kobro: aplicación del propietario. */
(function () {
  'use strict';

  var MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
  var ICON = {
    ok: '<svg class="i" viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    warn: '<svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
    bad: '<svg class="i" viewBox="0 0 24 24"><path d="M12 5v9"/><path d="M12 18.5v.5"/></svg>',
    none: '<svg class="i" viewBox="0 0 24 24"><path d="M4 11l8-7 8 7v9H4z"/></svg>',
    deal: '<svg class="i" viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/><path d="M9 15l2 2 4-4"/></svg>'
  };
  /* mod: apartado del que depende la pestaña. Cuenta se ve siempre. */
  var TABS = [
    { id: 'clientes', pro: true, label: 'Clientes', svg: '<svg class="i" viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.8-3.2 3-4.8 5.5-4.8s4.7 1.6 5.5 4.8"/><circle cx="17" cy="9" r="2.5"/><path d="M16 14.3c2.2.1 3.9 1.6 4.5 4.7"/></svg>' },
    { id: 'inicio', mod: 'pagos', label: 'Inicio', svg: '<svg class="i" viewBox="0 0 24 24"><rect x="3" y="3" width="8" height="9" rx="2"/><rect x="13" y="3" width="8" height="5" rx="2"/><rect x="13" y="10" width="8" height="11" rx="2"/><rect x="3" y="14" width="8" height="7" rx="2"/></svg>' },
    { id: 'pendiente', mod: 'pagos', label: 'Pendiente', svg: '<svg class="i" viewBox="0 0 24 24"><path d="M12 4l9 16H3z"/><path d="M12 10v4.5"/><path d="M12 17.5v.2"/></svg>' },
    { id: 'facturas', mod: 'suministros', show: function () { return can('suministros') || cobraSum(); }, label: 'Suministros', svg: '<svg class="i" viewBox="0 0 24 24"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5"/><path d="M9 13h6"/><path d="M9 17h4"/></svg>' },
    { id: 'impuestos', mod: 'pagos', edit: true, taxes: true, label: 'Impuestos', svg: '<svg class="i" viewBox="0 0 24 24"><path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/></svg>' },
    { id: 'pisos', mod: 'inmuebles', label: 'Inmuebles', svg: '<svg class="i" viewBox="0 0 24 24"><path d="M4 11l8-7 8 7v9H4z"/><path d="M10 20v-6h4v6"/></svg>' },
    { id: 'cuenta', label: 'Más', svg: '<svg class="i" viewBox="0 0 24 24"><path d="M4 7h16M4 12h16M4 17h16"/></svg>' }
  ];
  /* Permisos de un usuario autorizado: solo ve los apartados de sus permisos y solo puede hacer lo que permiten. */
  var PERMS = [
    { id: 'inmuebles', label: 'Añadir inmuebles', help: 'Dar de alta inmuebles y gestionar inmuebles e inquilinos (cambios, IPC, finalizar contrato).' },
    { id: 'suministros', label: 'Añadir facturas de suministros', help: 'Subir facturas, enviarlas y marcarlas como cobradas.' },
    { id: 'cobros', label: 'Gestionar cobros', help: 'Anotar y quitar cobros de alquileres y de suministros, corregir importes y emitir facturas de alquiler.' },
    { id: 'acuerdos', label: 'Gestionar acuerdos de pago', help: 'Hacer acuerdos y anotar sus cuotas.' },
    { id: 'contactar', label: 'Contactar para reclamar los pagos', help: 'Llamar, enviar WhatsApp o correo con lo que debe.' }
  ];
  var TIPOS = { luz: 'Luz', agua: 'Agua' };

  var params = new URLSearchParams(location.search);
  var S = {
    data: null, tab: 'inicio', screen: null, cartera: null, periodo: 'mes', forma: 'banco', cobroFecha: 'hoy',
    auth: params.has('clave') ? 'clave' : params.has('olvido') ? 'olvido' : (params.has('registro') ? 'registro' : 'login'), support: '', claveTok: params.get('clave') || '', regTipo: ['gestoria', 'asesor'].indexOf(params.get('registro')) >= 0 ? params.get('registro') : 'owner',
    ref: (function () { var r = params.get('ref'); try { if (r) localStorage.setItem('kobro_ref', r); else r = localStorage.getItem('kobro_ref'); } catch (e) { /* sin almacenamiento */ } return r || ''; })(),
    proClients: null, paused: '',
    invToken: params.get('invitacion') || '', invInfo: null, crear: null, err: '', confirm: null, busy: false,
    activar: params.get('activar') || '', pendiente: '', inactivo: '',
    doc: null, pages: [], facProp: 0
  };
  try { S.cartera = localStorage.getItem('klyp_cartera'); S.forma = localStorage.getItem('klyp_forma') || 'banco'; } catch (e) { /* sin almacenamiento */ }

  var view = document.getElementById('view'), tabsEl = document.getElementById('tabs'), tabsBar = document.getElementById('tabsbar'),
    appEl = document.getElementById('app'), toastEl = document.getElementById('toast'), toastT = null;

  /* ---------- tamaño del texto (se guarda por usuario) ---------- */
  var ESCALAS = [0.875, 1, 1.15, 1.3], NOMBRES_TAM = ['Pequeño', 'Normal', 'Grande', 'Muy grande'];
  function aplicarTam(fs) { S.fs = fs; document.documentElement.style.fontSize = (16 * fs) + 'px'; document.documentElement.classList.toggle('fs-big', fs >= 1.15); }
  function fijarTam(fs, guardar) {
    aplicarTam(fs);
    try { localStorage.setItem('klyp_fs', String(fs)); } catch (e) { /* sin almacenamiento */ }
    if (guardar && S.data) { S.data.user.fontScale = fs; api('PUT', '/api/me/prefs', { fontScale: fs }).catch(function () { }); }
    if (guardar && S.data && S.tab === 'cuenta') render(false);
  }
  function tamano(paso, guardar) {
    var i = ESCALAS.indexOf(S.fs);
    fijarTam(ESCALAS[Math.max(0, Math.min(ESCALAS.length - 1, (i < 0 ? 1 : i) + paso))], guardar);
  }
  try { aplicarTam(Number(localStorage.getItem('klyp_fs')) || 1); } catch (e) { aplicarTam(1); }

  /* ---------- utilidades ---------- */
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  /* Importe en euros: 1.630 € / 42,35 € (punto de miles siempre, y el «€» nunca se separa de la cifra). */
  function eur(n) {
    n = Math.round(Number(n) * 100) / 100;
    var neg = n < 0, a = Math.abs(n), ent = Math.floor(a + 1e-9), dec = Math.round((a - ent) * 100);
    var t = String(ent).replace(/\B(?=(\d{3})+(?!\d))/g, '.') + (dec ? ',' + (dec < 10 ? '0' : '') + dec : '');
    return (neg ? '−' : '') + t + '\u00a0€';
  }
  /* Importes en los campos: con coma decimal, como se escribe en España. */
  function numES(n) {
    if (n == null || n === '') return '';
    if (typeof n === 'string') return n;
    return String(Math.round(n * 100) / 100).replace('.', ',');
  }
  function leerNum(t) { var n = parseFloat(String(t == null ? '' : t).replace(/\s/g, '').replace(/\.(?=\d{3}(\D|$))/g, '').replace(',', '.')); return isNaN(n) ? 0 : n; }
  function dias(n) { return n + (n === 1 ? ' día' : ' días'); }
  function nMeses(n) { return n + (n === 1 ? ' mes' : ' meses'); }
  function hoy() { var a = S.data.today.split('-').map(Number); return { y: a[0], m: a[1], d: a[2], ym: a[0] * 12 + a[1] - 1 }; }
  function mes(ym, cap) {
    var t = MESES[ym % 12], y = Math.floor(ym / 12);
    if (y !== hoy().y) t += ' de ' + y;
    return cap ? t.charAt(0).toUpperCase() + t.slice(1) : t;
  }
  function fecha(iso) { var a = iso.split('-').map(Number); return a[2] + ' de ' + MESES[a[1] - 1]; }
  function fechaC(iso) { var a = iso.split('-').map(Number); return a[2] + '/' + a[1] + '/' + a[0]; }
  function nom(p) { return p.alias || p.address; }
  function prop(id) { return S.data.properties.filter(function (p) { return p.id === id; })[0]; }
  function contrato(p, cid) { return p.contracts.filter(function (c) { return c.id === cid; })[0]; }
  function est(p, mo) {
    var h = hoy(), due = mo.due;
    if (mo.paidOn) return { k: 'ok', label: 'Pagado', sub: 'Pagó el ' + fecha(mo.paidOn) };
    if (mo.agreementId) {
      return estAc(S.ags[mo.agreementId]).done ? { k: 'ok', label: 'Pagado con el acuerdo', sub: 'Saldado con el acuerdo de pago' }
        : { k: 'deal', label: 'En acuerdo de pago', sub: 'Se paga con las cuotas del acuerdo' };
    }
    var parcial = mo.paid > 0 ? 'Pagó ' + eur(mo.paid) + ' · faltan ' + eur(mo.falta) : '';
    if (mo.ym < h.ym) return { k: 'bad', label: parcial || 'Sin pagar', sub: 'Mes anterior sin cobrar' };
    if (due < h.d) return { k: 'bad', label: parcial || 'Retrasado ' + dias(h.d - due), sub: 'Tenía que pagar el día ' + due };
    if (due === h.d) return { k: 'warn', label: parcial || 'Se cobra hoy', sub: 'Todavía sin pagar' };
    return { k: 'warn', label: parcial || 'Pendiente', sub: 'Se cobra el día ' + due + ' (faltan ' + dias(due - h.d) + ')' };
  }
  function cent(n) { return Math.round(n * 100); }
  /* Situación de un acuerdo de pago. Importes en céntimos para no arrastrar decimales. */
  function estAc(a) {
    var h = hoy(), total = cent(a.total), extra = cent(a.extra), paid = cent(suma(a.payments, 'amount'));
    var left = Math.max(0, total - paid), cuotas = Math.ceil(total / extra), vencidas = 0;
    for (var ym = a.startYm; ym <= h.ym; ym++) if (ym < h.ym || a.p.dueDay < h.d) vencidas++;
    var late = Math.max(0, Math.min(total, vencidas * extra) - paid);
    var mesActual = Math.max(0, Math.min(total, Math.max(0, h.ym - a.startYm + 1) * extra) - paid);
    var e = { left: left / 100, paid: paid / 100, late: late / 100, thisMonth: mesActual / 100, cuotas: cuotas, endYm: a.startYm + cuotas - 1, done: left === 0 };
    if (e.done) { e.k = 'ok'; e.label = 'Acuerdo cumplido'; }
    else if (a.brokenAt) { e.k = 'bad'; e.label = 'No cumplido · quedan ' + eur(e.left); }
    else if (late) { e.k = 'bad'; e.label = 'Va retrasado · debe ' + eur(e.late) + ' de cuotas'; }
    else if (mesActual && h.ym >= a.startYm) { e.k = 'warn'; e.label = 'Al día · falta la cuota de ' + mes(h.ym); }
    else { e.k = 'deal'; e.label = 'Al día'; }
    return e;
  }
  function vive(c, ym) { return ym >= ymDe(c.startDate) && (!c.endDate || ymDe(c.endDate) >= ym); }
  function ymDe(iso) { return Number(iso.slice(0, 4)) * 12 + Number(iso.slice(5, 7)) - 1; }
  function rentaEn(c, ym) { return !vive(c, ym) ? 0 : (c.nextRaise && ym >= c.nextRaise.fromYm ? c.nextRaise.rent : c.rent); }
  function deuda(p) { return p.months.filter(function (mo) { return est(p, mo).k === 'bad'; }); }
  function suma(arr, k) { return arr.reduce(function (a, x) { return a + x[k]; }, 0); }
  function lv(m) { return S.data.cartera.perms[m]; }
  function can(m) { return lv(m) >= 2; }
  /* Cobrar y enviar facturas de suministros: quien las sube o quien gestiona los cobros. */
  function cobraSum() { return can('suministros') || (can('pagos') && lv('suministros') >= 1); }
  function esPropietario() { return S.data.cartera.role === 'owner'; }
  function listaMeses(arr) {
    var n = arr.map(function (mo) { return mes(mo.ym); });
    return n.length > 1 ? n.slice(0, -1).join(', ') + ' y ' + n[n.length - 1] : n[0];
  }
  /* Textos de WhatsApp / correo del móvil: plantillas que el superadmin puede cambiar en /admin. */
  function plantilla(id, vals) {
    var t = (S.data.templates || {})[id] || {}, f = function (x) {
      return String(x || '').replace(/\{(\w+)\}/g, function (m, k) { return Object.prototype.hasOwnProperty.call(vals, k) ? vals[k] : m; });
    };
    var firma = esGestoria() && S.data.brand ? '\n\n' + S.data.brand : '';  // quien escribe es la gestoría: firma con su nombre
    return { subject: f(t.subject), body: f(t.body) + firma };
  }
  function varsInq(p, c) {
    return { nombre: c.tenant.split(' ')[0], inquilino: c.tenant, direccion: p.address, inmueble: nom(p), propietario: S.data.cartera.ownerName };
  }
  /* Dirección para los enlaces que se envían: la pública configurada o, si no hay, la actual. */
  function base() { return (S.data && S.data.publicUrl) || location.origin; }
  /* ---------- gestorías ---------- */
  function esGestoria() { return !!(S.data && S.data.pro); }
  function esAsesor() { return !!(S.data && S.data.asesor); }
  function enMisClientes() { return (esGestoria() || esAsesor()) && String(S.data.cartera.ownerId) === String(S.data.user.id); }
  function permPro(k) { return !!(S.data.pro && (S.data.pro.boss || S.data.pro.perms[k])); }
  var ACCESOS = { none: 'No entra en la app', ver: 'Puede ver sus alquileres', anotar: 'Puede ver y anotar' };
  function pausa(msg) {
    S.paused = msg; tabsBar.hidden = true; appEl.classList.add('no-tabs');
    view.innerHTML = '<header class="stack"><h1>Cuenta en pausa</h1></header><section class="card mejora"><p>' + esc(msg) + '</p></section>' +
      '<button class="btn plain" data-act="salir">Cerrar sesión</button>';
  }
  function barraCliente() {
    return '<div class="cli-bar"><span>Cliente: <b>' + esc(S.data.cartera.ownerName) + '</b></span>' +
      '<button class="btn mini" data-act="mis-clientes">‹ Mis clientes</button></div>';
  }
  function cargarClientes() {
    if (S.proPide) return;
    S.proPide = true;
    api('GET', '/api/pro/clients').then(function (r) { S.proClients = r.clients; if (enMisClientes()) render(false); })
      .catch(fail).then(function () { S.proPide = false; });
  }
  function avisoPro() {
    var pr = S.data.pro;
    return pr.trialUntil ? '<p class="msg">Está probando Kobro gratis hasta el <b>' + fecha(pr.trialUntil) + '</b>. Ese día la cuenta se pausará (sin borrar nada) hasta que hable con el administrador de la app' + (pr.contact ? ': <b>' + esc(pr.contact) + '</b>' : '') + '.</p>' : '';
  }
  function vClientes() {
    var pr = S.data.pro, cs = S.proClients, q = (S.cliBusca || '').toLowerCase();
    if (!cs) cargarClientes();
    var h = '<header class="stack"><h1>Mis clientes</h1><p class="muted">' + esc(pr.org) + ' · plan ' + esc(pr.plan.name) + ' · ' + pr.used +
      (pr.plan.maxProperties == null ? '' : ' de ' + pr.plan.maxProperties) + ' inmuebles</p></header>' + avisoPro() +
      (permPro('clientes') ? '<button class="btn primary" data-act="ir" data-screen="nuevo-cliente">+ Añadir un cliente</button>' : '');
    if (!cs) return h + '<p class="muted">Cargando sus clientes…</p>';
    if (!cs.length) return h + '<section class="card"><h2>Todavía no tiene clientes</h2><p>Añada a cada propietario que lleva. Después, entre en él y dé de alta sus inmuebles e inquilinos, igual que lo haría el propio propietario.</p></section>';
    var tot = cs.reduce(function (a, c) { return a + c.debt; }, 0), deudores = cs.filter(function (c) { return c.debt > 0.004; }).length;
    h += '<section class="summary"><div class="cifras"><div><p class="muted">Clientes</p><p class="big">' + cs.length + '</p></div>' +
      '<div><p class="muted">Les deben en total</p><p class="big' + (tot ? ' red' : '') + '">' + eur(tot) + '</p></div></div>' +
      (deudores ? '<p class="muted">' + deudores + (deudores === 1 ? ' cliente tiene' : ' clientes tienen') + ' inquilinos con deudas.</p>' : '<p class="muted">Todos los inquilinos están al día.</p>') + '</section>';
    if (cs.length > 5) h += '<label class="f">Buscar un cliente<input type="text" id="cli-busca" value="' + esc(S.cliBusca || '') + '" autocomplete="off"></label>';
    var lista = cs.filter(function (c) { return !q || c.name.toLowerCase().indexOf(q) >= 0; })
      .sort(function (a, b) { return (b.debt > 0) - (a.debt > 0) || a.name.localeCompare(b.name); });
    return h + '<div class="list">' + lista.map(function (c) {
      var mal = c.debt > 0.004;
      return '<div class="cli"><button class="row" data-act="ver-cliente" data-id="' + c.id + '"><span class="dot ' + (mal ? 'bad' : 'ok') + '">' + (mal ? ICON.bad : ICON.ok) + '</span>' +
        '<span><span class="t">' + esc(c.name) + '</span><br><span class="s">' + c.properties + (c.properties === 1 ? ' inmueble' : ' inmuebles') + ' · ' + ACCESOS[c.access] +
        (c.pending ? ' (falta que cree su clave)' : '') + '</span></span><span class="amt' + (mal ? ' red' : '') + '">' + (mal ? 'Debe ' + eur(c.debt) : 'Al día') + '</span></button>' +
        (permPro('clientes') ? '<button class="btn mini plain" data-act="gestionar-cliente" data-id="' + c.id + '">Gestionar</button>' : '') + '</div>';
    }).join('') + '</div>' + (permPro('cobros') ? bloqueLote() : '');
  }
  /* Descargar de una vez el informe anual y las facturas de todos los clientes (gestorías y asesores). */
  function bloqueLote() {
    var y = hoy().y, ys = [y, y - 1];
    return '<section class="card"><h2>Descargar todo de una vez</h2><p class="muted">Un ZIP con una carpeta por cliente: el informe anual en PDF y las facturas del periodo, para la Renta y los trimestres.</p>' +
      '<div class="grid2"><label class="f">Año<select id="lote-y">' + ys.map(function (x) { return '<option>' + x + '</option>'; }).join('') + '</select></label>' +
      '<label class="f">Facturas de<select id="lote-q"><option value="0">Todo el año</option><option value="1">1.er trimestre</option><option value="2">2.º trimestre</option>' +
      '<option value="3">3.er trimestre</option><option value="4">4.º trimestre</option></select></label></div>' +
      '<a class="btn primary" id="lote-link" download href="/api/lote?year=' + y + '&q=0">Descargar el ZIP de todos los clientes</a></section>';
  }
  function linkLote() {
    var a = document.getElementById('lote-link'); if (!a) return;
    a.href = '/api/lote?year=' + document.getElementById('lote-y').value + '&q=' + document.getElementById('lote-q').value;
  }

  /* ---------- asesor fiscal ---------- */
  function vAsesor() {
    var cs = S.data.asesor.clients, y = S.aseY || hoy().y, q = S.aseQ || 0;
    var h = '<header class="stack"><h1>Mis clientes</h1><p class="muted">Acceso gratuito para asesores fiscales: el informe anual y las facturas de los propietarios que se lo dan.</p></header>';
    if (!cs.length) {
      return h + '<section class="card mejora"><h2>Todavía ningún cliente le ha dado acceso</h2>' +
        '<p>Pídales que, en Kobro, vayan a <b>Más → Mi asesor fiscal</b> y escriban su correo: <b>' + esc(S.data.user.email) + '</b>.</p>' +
        '<p class="muted">¿Sus clientes aún no usan Kobro? Recomiéndeselo desde «Más → Recomiende Kobro».</p></section>';
    }
    h += '<div class="grid2"><label class="f">Año<select id="ase-y">' + [hoy().y, hoy().y - 1].map(function (x) { return '<option' + (x === y ? ' selected' : '') + '>' + x + '</option>'; }).join('') + '</select></label>' +
      '<label class="f">Facturas de<select id="ase-q">' + [[0, 'Todo el año'], [1, '1.er trimestre'], [2, '2.º trimestre'], [3, '3.er trimestre'], [4, '4.º trimestre']].map(function (o) {
        return '<option value="' + o[0] + '"' + (o[0] === q ? ' selected' : '') + '>' + o[1] + '</option>'; }).join('') + '</select></label></div>';
    h += '<div class="list">' + cs.map(function (c) {
      return '<section class="card"><h2>' + esc(c.name) + '</h2>' + (c.impuestos
        ? '<div class="btn-row"><a class="btn" download href="/api/report?year=' + y + '&cartera=' + c.ownerId + '">Informe ' + y + ' (PDF)</a>' +
          '<a class="btn" download href="/api/taxes/zip?year=' + y + '&q=' + q + '&cartera=' + c.ownerId + '">Facturas (ZIP)</a></div>'
        : '<p class="muted">Su plan de Kobro no incluye el informe anual ni las facturas.</p>') + '</section>';
    }).join('') + '</div>';
    return h + '<a class="btn primary" download href="/api/lote?year=' + y + '&q=' + q + '">Descargar todo de todos los clientes (ZIP)</a>';
  }

  /* ---------- equipo y logo de la gestoría ---------- */
  var PERMS_EQUIPO = [['clientes', 'Dar de alta y gestionar clientes', 'Añadir clientes, cambiar su acceso o dejar de llevarlos.']].concat(
    [['inmuebles', 'Inmuebles e inquilinos', 'Dar de alta inmuebles, cambiar inquilinos, IPC y fin de contrato.'], ['suministros', 'Facturas de suministros', 'Subirlas y enviarlas.'],
      ['cobros', 'Cobros e informes', 'Anotar cobros, facturas de alquiler y descargar informes.'], ['acuerdos', 'Acuerdos de pago', 'Hacer acuerdos y anotar sus cuotas.'],
      ['contactar', 'Reclamar los pagos', 'Llamar o enviar WhatsApp y correo a los inquilinos.']]);
  function vEquipo(s) {
    var st = S.data.pro.staff, ed = s.uid ? st.filter(function (x) { return x.userId === s.uid; })[0] : null;
    var h = '<button class="back" data-act="volver">‹ Más</button><header class="stack"><h1>' + (ed ? 'Permisos de ' + esc(ed.name) : 'Mi equipo') + '</h1>' +
      (ed ? '' : '<p class="muted">Personas de su despacho que trabajan con sus clientes. Cada una con su propia clave y solo con los permisos que usted elija.</p>') + '</header>';
    if (!ed && st.length) {
      h += '<div class="list">' + st.map(function (x) {
        var t = PERMS_EQUIPO.filter(function (pm) { return x.perms[pm[0]]; }).map(function (pm) { return pm[1].toLowerCase(); });
        return '<section class="card"><h2>' + esc(x.name) + (x.pending ? ' <span class="pill warn">Falta que cree su clave</span>' : '') + '</h2><p class="muted">' + esc(x.email) + '</p>' +
          '<p>' + (t.length ? 'Puede: ' + esc(t.join(', ')) + '.' : 'Solo puede ver los clientes.') + '</p>' +
          '<div class="btn-row"><button class="btn mini" data-act="equipo-editar" data-id="' + x.userId + '">Cambiar permisos</button>' +
          (S.confirm === 'e' + x.userId ? '<button class="btn mini danger" data-act="equipo-quitar-si" data-id="' + x.userId + '">Sí, quitarle el acceso</button>'
            : '<button class="btn mini plain" data-act="equipo-quitar" data-id="' + x.userId + '">Quitar</button>') + '</div></section>';
      }).join('') + '</div>';
    }
    var cur = ed ? ed.perms : { cobros: true, contactar: true };
    return h + '<form id="form-equipo" class="stack-lg"' + (ed ? ' data-uid="' + ed.userId + '"' : '') + '>' + (ed ? '' : '<h2>Añadir a una persona</h2>' +
      '<label class="f">Nombre<input type="text" id="eq-nombre" maxlength="60" required></label>' +
      '<label class="f">Correo<small>Le enviaremos un enlace para crear su contraseña.</small><input type="email" id="eq-mail" inputmode="email" autocapitalize="none" required></label>') +
      '<fieldset class="card permisos"><legend>¿Qué puede hacer?</legend>' + PERMS_EQUIPO.map(function (pm) {
        return '<label class="check"><input type="checkbox" id="eqp-' + pm[0] + '"' + (cur[pm[0]] ? ' checked' : '') + '><span><b>' + pm[1] + '</b><small>' + pm[2] + '</small></span></label>';
      }).join('') + '</fieldset><button class="btn primary" type="submit">' + (ed ? 'Guardar los permisos' : 'Enviar la invitación') + '</button></form>';
  }
  function vLogo() {
    var pr = S.data.pro;
    return '<button class="back" data-act="volver">‹ Más</button><header class="stack"><h1>Logo de la gestoría</h1>' +
      '<p class="muted">Aparece en el informe anual de sus clientes y en las facturas de alquiler («Gestionado por ' + esc(pr.org) + '»). Los mensajes que envíe a los inquilinos llevan su nombre al final.</p></header>' +
      '<section class="card logo-prev">' + (pr.logo ? '<img src="/api/pro/logo?t=' + (S.logoV || 0) + '" alt="Logo de ' + esc(pr.org) + '">' : '<p class="muted">Todavía no ha puesto el logo.</p>') + '</section>' +
      '<label class="btn primary">' + (pr.logo ? 'Cambiar el logo' : 'Elegir el logo') + '<input type="file" id="logo-file" accept="image/*"></label>' +
      (pr.logo ? '<button class="link-del" data-act="logo-quitar">Quitar el logo</button>' : '');
  }
  /* El logo se pasa a JPEG en el propio móvil (fondo blanco, como mucho 600 px de ancho) antes de subirlo. */
  function subirLogo(file) {
    var img = new Image(), url = URL.createObjectURL(file);
    img.onload = function () {
      var k = Math.min(1, 600 / img.width, 300 / img.height), cv = document.createElement('canvas');
      cv.width = Math.round(img.width * k); cv.height = Math.round(img.height * k);
      var g = cv.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, cv.width, cv.height); g.drawImage(img, 0, 0, cv.width, cv.height);
      URL.revokeObjectURL(url);
      run(function () { return api('POST', '/api/pro/brand', { logo: cv.toDataURL('image/jpeg', 0.88) }).then(function () { S.logoV = Date.now(); }); }, 'Logo guardado.');
    };
    img.onerror = function () { toast('No se ha podido leer esa imagen. Pruebe con otra.'); };
    img.src = url;
  }

  /* ---------- asesor fiscal (lado del propietario) y recomendaciones ---------- */
  function vMiAsesor() {
    var d = S.data, as = d.asesores || [], inv = d.asesorInvites || [];
    var h = '<button class="back" data-act="volver">‹ Más</button><header class="stack"><h1>Mi asesor fiscal</h1>' +
      '<p class="muted">Dele acceso gratuito a su asesor: podrá descargar su informe anual y sus facturas para la Renta y los trimestres. No podrá ver ni cambiar nada más.</p></header>';
    if (as.length || inv.length) {
      h += '<div class="list">' + as.map(function (a) {
        return '<section class="card"><h2>' + esc(a.name) + ' <span class="pill ok">Con acceso</span></h2><p class="muted">' + esc(a.email) + '</p>' +
          '<button class="link-del" data-act="asesor-quitar" data-v="' + a.userId + '">Quitarle el acceso</button></section>';
      }).join('') + inv.map(function (i) {
        return '<section class="card"><h2>' + esc(i.name) + ' <span class="pill ' + (i.expired ? 'bad">Invitación caducada' : 'warn">Invitación enviada') + '</span></h2><p class="muted">' + esc(i.email) + '</p>' +
          '<button class="link-del" data-act="asesor-quitar" data-v="' + esc(i.code) + '">Anular la invitación</button></section>';
      }).join('') + '</div>';
    }
    return h + '<form id="form-asesor" class="stack-lg"><h2>' + (as.length ? 'Invitar a otro asesor' : 'Invitar a mi asesor') + '</h2>' +
      '<label class="f">Nombre<input type="text" id="as-nombre" maxlength="60" required></label>' +
      '<label class="f">Correo de su asesor<input type="email" id="as-mail" inputmode="email" autocapitalize="none" required></label>' +
      '<button class="btn primary" type="submit">Enviar la invitación</button></form>';
  }
  function vRecomendar() {
    var r = S.data.ref, link = base() + '/?ref=' + r.code, propietario = !esGestoria() && !esAsesor();
    var txt = 'Te recomiendo Kobro para llevar los alquileres desde el móvil: quién ha pagado, quién debe, facturas de luz y agua y el informe para la Renta. ' +
      (propietario ? 'Con mi enlace tienes 2 meses gratis: ' : 'Pruébala gratis: ') + link;
    return '<button class="back" data-act="volver">‹ Más</button><header class="stack"><h1>Recomiende Kobro</h1></header>' +
      '<section class="card mejora"><h2>' + (propietario ? 'Dos meses gratis para los dos' : 'Gracias por recomendarnos') + '</h2>' +
      '<p>' + (propietario ? 'Por cada propietario que cree su cuenta con su enlace, <b>usted y esa persona tienen 2 meses del plan Básico gratis</b>.'
        : 'Comparta su enlace con los propietarios que conozca: <b>ellos tienen 2 meses del plan Básico gratis</b>. Apuntamos cuántos llegan con su enlace; escríbanos y le contamos sus ventajas.') + '</p>' +
      '<p class="link-copia">' + esc(link) + '</p>' +
      '<a class="btn good" target="_blank" rel="noopener" href="https://wa.me/?text=' + encodeURIComponent(txt) + '">Enviar por WhatsApp</a>' +
      '<button class="btn" data-act="copiar-ref" data-v="' + esc(link) + '">Copiar el enlace</button>' +
      '<p class="muted">' + (r.count ? 'Ya ha recomendado a <b>' + r.count + (r.count === 1 ? ' persona' : ' personas') + '</b>. ¡Gracias!' : 'Todavía nadie se ha registrado con su enlace.') + '</p></section>';
  }

  function radiosAcceso(actual) {
    return '<fieldset class="card permisos"><legend>¿Puede el cliente entrar en la app?</legend>' + ['none', 'ver', 'anotar'].map(function (k) {
      return '<label class="radio"><input type="radio" name="acceso" value="' + k + '"' + (k === actual ? ' checked' : '') + '><span><b>' + ACCESOS[k] + '</b><small>' +
        { none: 'Ustedes lo llevan todo. No necesita correo.', ver: 'Le llega un correo para crear su clave y ve sus cobros e informes, sin cambiar nada.', anotar: 'Le llega un correo para crear su clave y puede anotar cobros y cambiar datos.' }[k] +
        '</small></span></label>';
    }).join('') + '</fieldset>';
  }
  function vNuevoCliente() {
    return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Añadir un cliente</h1><p class="muted">El propietario cuyos alquileres lleva.</p></header>' +
      '<form id="form-cliente" class="stack-lg"><label class="f">Nombre del propietario<input type="text" id="cli-nombre" required maxlength="60" autocomplete="off"></label>' +
      radiosAcceso('none') +
      '<label class="f">Correo del propietario<small>Solo si va a entrar en la app.</small><input type="email" id="cli-mail" inputmode="email" autocapitalize="none" autocomplete="off"></label>' +
      '<button class="btn primary" type="submit">Añadir el cliente</button></form>';
  }
  function vCliente(s) {
    var c = (S.proClients || []).filter(function (x) { return x.id === s.id; })[0];
    if (!c) return '<button class="back" data-act="volver">‹ Volver</button><p class="muted">Ese cliente ya no está en su lista.</p>';
    var sinCorreo = !c.email;
    return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>' + esc(c.name) + '</h1><p class="muted">' +
      (c.email ? esc(c.email) + ' · ' : '') + 'cliente desde el ' + fechaC(c.since) + '</p></header>' +
      '<button class="btn primary" data-act="ver-cliente" data-id="' + c.id + '">Ver sus alquileres</button>' +
      '<form id="form-acceso" class="stack-lg">' + radiosAcceso(c.access) +
      (sinCorreo ? '<label class="f">Correo del propietario<small>Necesario para que pueda entrar.</small><input type="email" id="acc-mail" inputmode="email" autocapitalize="none"></label>' : '') +
      '<button class="btn" type="submit">Guardar el acceso</button>' +
      (c.pending ? '<button class="btn plain" type="button" data-act="reenviar-cliente" data-id="' + c.id + '">Reenviarle el correo para crear su clave</button>' : '') + '</form>' +
      '<section class="card"><h2>Dejar de llevar a este cliente</h2><p>Sus datos son suyos: conserva su cuenta y sus alquileres, con 30 días del plan Básico gratis. Usted deja de verlos.</p>' +
      '<form id="form-fin-cliente" class="stack">' + (sinCorreo ? '<label class="f">Correo del propietario<small>Le enviaremos un enlace para que cree su clave.</small><input type="email" id="fin-mail" inputmode="email" autocapitalize="none" required></label>' : '') +
      '<button class="btn plain" type="submit">Dejar de llevarlo</button></form></section>' +
      (c.email && !c.pending ? '' : '<section class="card peligro"><h2>Borrar el cliente</h2><p>Se borran el cliente y todos sus inmuebles, inquilinos, cobros y facturas. No se puede deshacer.</p>' +
        '<form id="form-borrar-cliente" class="stack"><label class="f">Escriba su nombre para confirmar<input type="text" id="borrar-cli" autocomplete="off"></label>' +
        '<button class="btn danger" type="submit">Borrar para siempre</button></form></section>');
  }

  /* Formulario en pasos: comprueba lo obligatorio del paso actual antes de avanzar. */
  function pasoValido(n) {
    var ok = true;
    document.querySelectorAll('.paso-f[data-paso="' + n + '"] [required]').forEach(function (el) {
      if (ok && !el.checkValidity()) { el.reportValidity(); el.focus(); ok = false; }
    });
    return ok;
  }
  function irPaso(n) {
    var f = document.getElementById('form-piso'), act = Number(f.getAttribute('data-paso'));
    if (act === 1 && n > 1 && !pasoValido(1)) return false;  // lo opcional (paso 3) se puede abrir sin haber terminado el 2
    f.setAttribute('data-paso', n);
    document.querySelectorAll('.paso-f').forEach(function (d) { d.hidden = Number(d.getAttribute('data-paso')) !== n; });
    document.getElementById('paso-txt').textContent = PASOS[n];
    window.scrollTo(0, 0);
    var first = document.querySelector('.paso-f[data-paso="' + n + '"] input:not([type=hidden])'); if (first && n !== 3) first.focus();
    pasados();
    return true;
  }

  /* ---------- planes ---------- */
  function feat(f) { return !!(S.data.plan.features && S.data.plan.features[f]); }
  function llenoInm() { var pl = S.data.plan; return pl.maxProperties != null && S.data.properties.length >= pl.maxProperties; }
  function llenoAyu() { var pl = S.data.plan; return pl.maxHelpers != null && S.data.helpers.length + S.data.invites.length >= pl.maxHelpers; }
  function mejorar(motivo) { go({ name: 'mejorar', motivo: motivo, from: S.screen }); }
  function diasHasta(iso) { var a = iso.split('-').map(Number), t = hoy(); return Math.round((Date.UTC(a[0], a[1] - 1, a[2]) - Date.UTC(t.y, t.m - 1, t.d)) / 864e5); }
  function nomPlan(id) { var p = S.data.plans.filter(function (x) { return x.id === id; })[0]; return p ? p.name : ''; }
  var MOTIVOS = {
    inmuebles: ['Ha llegado al límite de inmuebles', function (pl) { return 'Su plan ' + esc(pl.name) + ' permite ' + (pl.maxProperties === 1 ? '1 inmueble' : pl.maxProperties + ' inmuebles') + '. Para añadir más, elija un plan mayor.'; }],
    ayudantes: ['Ha llegado al límite de personas que le ayudan', function (pl) { return 'Su plan ' + esc(pl.name) + (pl.maxHelpers ? ' permite ' + (pl.maxHelpers === 1 ? '1 persona' : pl.maxHelpers + ' personas') : ' no incluye personas que le ayuden') + '. Para añadir más, elija un plan mayor.'; }],
    suministros: ['Facturas de luz y agua', function () { return 'Suba las facturas de luz, agua u otros gastos, la app las lee sola y se las envía al inquilino para que se las pague.'; }],
    impuestos: ['Impuestos e informe anual', function () { return 'Tenga preparado lo que ha cobrado y facturado cada trimestre y el informe del año para la Renta, listo para su asesor.'; }],
    facturas: ['Facturas de alquiler', function () { return 'Haga las facturas de alquiler de locales y oficinas, con IVA y retención, y envíelas al inquilino cada mes.'; }]
  };
  function lineasPlan(p) {
    var si = function (t) { return '<li class="si">' + t + '</li>'; }, no = function (t) { return '<li class="no">' + t + '</li>'; };
    var inm = p.maxProperties == null ? 'Inmuebles sin límite' : p.maxProperties === 1 ? '1 inmueble' : 'Hasta ' + p.maxProperties + ' inmuebles';
    var ayu = p.maxHelpers == null ? 'Personas que le ayudan sin límite' : p.maxHelpers === 0 ? 'Sin personas que le ayuden' : p.maxHelpers === 1 ? '1 persona que le ayuda' : 'Hasta ' + p.maxHelpers + ' personas que le ayudan';
    return '<ul class="plan-lista">' + si(inm) + si('Cobros, retrasos, acuerdos de pago y avisos por WhatsApp') + (p.maxHelpers === 0 ? no(ayu) : si(ayu)) +
      (p.features.suministros ? si : no)('Facturas de luz y agua, con lectura automática') +
      (p.features.impuestos ? si : no)('Impuestos e informe anual para la Renta') +
      (p.features.facturas ? si : no)('Facturas de alquiler (locales y oficinas)') + '</ul>';
  }
  /* El plan más barato que incluye lo que se pide (para destacarlo). */
  function planParaMotivo(m) {
    var pl = S.data.plan, ps = S.data.plans;
    for (var i = 0; i < ps.length; i++) {
      var p = ps[i];
      if (p.id === pl.id) continue;
      if (MOTIVOS[m] && m !== 'inmuebles' && m !== 'ayudantes' && p.features[m]) return p.id;
      if (m === 'inmuebles' && (p.maxProperties == null || p.maxProperties > S.data.properties.length)) return p.id;
      if (m === 'ayudantes' && (p.maxHelpers == null || p.maxHelpers > S.data.helpers.length + S.data.invites.length)) return p.id;
    }
    return null;
  }
  function vMejorar(s) {
    var d = S.data, pl = d.plan, mo = MOTIVOS[s.motivo], dueno = esPropietario() && !d.authorized && !d.managedBy && !esGestoria(), req = d.planRequest;
    var destaca = s.motivo ? planParaMotivo(s.motivo) : null, propio = pl.ownPlanId;
    var h = '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>' + (mo ? mo[0] : 'Planes') + '</h1>' +
      (mo ? '<p>' + mo[1](pl) + '</p>' : '<p class="muted">Elija el plan que mejor le venga. Puede cambiar cuando quiera y nunca se borra nada.</p>') + '</header>';
    if (pl.trialUntil) h += '<p class="msg">Está probando gratis el plan <b>' + esc(pl.name) + '</b> hasta el ' + fecha(pl.trialUntil) + '. Después pasará al plan ' + esc(pl.ownPlan) + ' sin perder nada.</p>';
    if (!dueno) h += '<p class="msg">Los planes los elige ' + esc(d.cartera.ownerName) + '. Dígale que mejore su plan si necesita esto.</p>';
    if (req && dueno) {
      h += '<section class="card"><h2>Ha pedido el plan ' + esc(nomPlan(req.planId)) + '</h2><p>Lo pidió el ' + fecha(req.date) + '. Kobro se pondrá en contacto con usted para activarlo.</p>' +
        '<button class="btn plain" data-act="anular-plan">Anular la petición</button></section>';
    }
    h += d.plans.map(function (p) {
      var actual = p.id === propio, prueba = pl.trialUntil && p.id === pl.id;
      return '<section class="card plan' + (p.id === destaca ? ' destacado' : '') + '">' +
        (p.id === destaca ? '<p class="pill ok">Le recomendamos este</p>' : '') +
        '<h2>' + esc(p.name) + '</h2><p class="price">' + esc(p.price) + '</p>' + (p.priceYear ? '<p class="muted">o ' + esc(p.priceYear) + '</p>' : '') +
        lineasPlan(p) +
        (actual ? '<p class="pill none">Su plan actual</p>' : prueba ? '<p class="pill warn">Lo está probando gratis</p>' : '') +
        (dueno && !actual && !(req && req.planId === p.id) ? '<button class="btn' + (p.id === destaca ? ' primary' : '') + '" data-act="pedir-plan" data-id="' + p.id + '">' + (d.plans.indexOf(p) < d.plans.map(function (x) { return x.id; }).indexOf(propio) ? 'Pasar al plan ' : 'Quiero el plan ') + esc(p.name) + '</button>' : '') +
        '</section>';
    }).join('');
    return h;
  }

  /* ---------- avisos en el móvil ---------- */
  function avisosPosibles() { return 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window; }
  function b64aBytes(t) {
    var p = '='.repeat((4 - t.length % 4) % 4), raw = atob((t + p).replace(/-/g, '+').replace(/_/g, '/')), out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  /* Estado de los avisos en este móvil: S.push = { key, active, aqui }. */
  function cargarAvisos() {
    if (S.pushPide || !avisosPosibles()) return;
    S.pushPide = true;
    Promise.all([api('GET', '/api/push/key'), navigator.serviceWorker.ready.then(function (r) { return r.pushManager.getSubscription(); })])
      .then(function (x) { S.push = { key: x[0].key, active: x[0].active, aqui: !!x[1] }; render(false); })
      .catch(function () { S.push = { error: true }; render(false); })
      .then(function () { S.pushPide = false; });
  }
  function activarAvisos() {
    if (S.busy) return;
    S.busy = true;
    Notification.requestPermission().then(function (perm) {
      if (perm !== 'granted') throw new Error(perm === 'denied' ? 'Ha bloqueado los avisos. Actívelos en los ajustes del móvil.' : 'No ha dado permiso para los avisos.');
      return navigator.serviceWorker.ready;
    }).then(function (reg) {
      return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64aBytes(S.push.key) });
    }).then(function (sub) {
      return api('POST', '/api/push/subscribe', { endpoint: sub.endpoint });
    }).then(function () {
      S.push.active = S.push.aqui = true; toast('Avisos activados. Le avisaremos cuando un inquilino se retrase.'); render(false);
      try { localStorage.setItem('klyp_no_avisos', '1'); } catch (e) { /* sin almacenamiento */ }
    }).catch(function (e) { toast(e.message || 'No se han podido activar los avisos en este móvil.'); render(false); })
      .then(function () { S.busy = false; });
  }
  function desactivarAvisos() {
    navigator.serviceWorker.ready.then(function (r) { return r.pushManager.getSubscription(); }).then(function (sub) {
      return api('POST', '/api/push/unsubscribe', { endpoint: sub ? sub.endpoint : '' }).then(function () { return sub && sub.unsubscribe(); });
    }).then(function () { S.push.aqui = false; S.push.active = false; toast('Avisos desactivados en este móvil.'); render(false); })
      .catch(function () { toast('No se han podido desactivar. Inténtelo otra vez.'); });
  }
  function vAvisos() {
    var h = '<button class="back" data-act="volver">‹ Más</button><header class="stack"><h1>Avisos en el móvil</h1>' +
      '<p class="muted">Cada mañana, si un inquilino ha pasado su día de pago sin pagar, le llegará un aviso al móvil, aunque no tenga la app abierta. Solo una vez por cada mes impagado.</p></header>';
    if (!avisosPosibles()) {
      return h + (sistema() === 'ios' && !instalada()
        ? '<section class="card mejora"><h2>Primero, ponga la app en la pantalla de inicio</h2><p>En iPhone los avisos solo funcionan con la app añadida a la pantalla de inicio. Después, ábrala desde ahí y vuelva a esta pantalla.</p>' +
          '<button class="btn primary" data-act="ir" data-screen="instalar">Ver cómo hacerlo</button></section>'
        : '<section class="card"><p>Este navegador no permite avisos. Pruebe con Chrome o con la app instalada en el móvil.</p></section>');
    }
    if (!S.push) { cargarAvisos(); return h + '<p class="muted">Un momento…</p>'; }
    if (S.push.error) return h + '<p class="err">No se ha podido comprobar los avisos. Inténtelo más tarde.</p>';
    if (Notification.permission === 'denied') {
      return h + '<section class="card"><h2>Los avisos están bloqueados</h2><p>Para activarlos, abra los <b>ajustes del móvil</b>, busque <b>Notificaciones</b>, después <b>Kobro</b> (o el navegador) y permítalas. Luego vuelva aquí.</p></section>';
    }
    if (S.push.aqui && Notification.permission === 'granted') {
      return h + '<section class="status-card ok"><span class="dot">' + ICON.ok + '</span><div><p class="lbl">Avisos activados</p><p>En este móvil le llegarán los avisos de retrasos.</p></div></section>' +
        '<button class="btn" data-act="aviso-prueba">Enviarme un aviso de prueba</button>' +
        '<button class="link-sec" data-act="avisos-off">Desactivar los avisos en este móvil</button>';
    }
    return h + '<button class="btn primary" data-act="avisos-on">Activar los avisos</button>' +
      '<p class="muted">El móvil le preguntará si permite los avisos de Kobro: pulse <b>Permitir</b>.</p>';
  }
  /* Recuadro en Inicio para descubrir los avisos (una vez; se puede cerrar). */
  function avisoAvisos() {
    var oculto = false;
    try { oculto = localStorage.getItem('klyp_no_avisos') === '1'; } catch (e) { /* sin almacenamiento */ }
    if (oculto || !avisosPosibles() || !esPropietario() || esGestoria() || Notification.permission !== 'default') return '';
    return '<section class="card instalar-aviso"><h2>¿Le avisamos si alguien se retrasa?</h2><p>Le llegará un aviso al móvil cuando un inquilino pase su día de pago sin pagar.</p>' +
      '<div class="btn-row"><button class="btn primary" data-act="cuenta-avisos">Activar avisos</button><button class="btn plain" data-act="no-avisos">Ahora no</button></div></section>';
  }

  /* ---------- tener la app en el móvil ---------- */
  var pedirInstalar = null; // aviso de instalación de Chrome en Android (un toque para instalar)
  window.addEventListener('beforeinstallprompt', function (e) { e.preventDefault(); pedirInstalar = e; if (S.data && !S.screen) render(false); });
  window.addEventListener('appinstalled', function () { pedirInstalar = null; if (S.data) render(false); });
  function instalada() {
    return (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) || window.navigator.standalone === true ||
      document.referrer.indexOf('android-app://') === 0;
  }
  function sistema() {
    var ua = navigator.userAgent;
    if (/iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) return 'ios';
    if (/Android/.test(ua)) return 'android';
    return 'otro';
  }
  function avisoInstalarOculto() { try { return localStorage.getItem('klyp_no_instalar') === '1'; } catch (e) { return false; } }
  /* Recuadro en Inicio para quien aún usa la app desde el navegador del móvil. */
  /* Aviso en Inicio la última semana de la prueba gratis. */
  function avisoPrueba() {
    var pl = S.data.plan;
    if (!pl.trialUntil || !esPropietario() || diasHasta(pl.trialUntil) > 7) return '';
    var n = diasHasta(pl.trialUntil);
    return '<section class="card mejora"><h2>' + (n <= 0 ? 'Hoy es el último día' : 'Quedan ' + dias(n)) + ' de su prueba gratis</h2>' +
      '<p>Después pasará al plan ' + esc(pl.ownPlan) + '. No perderá nada, pero no podrá usar lo que no incluye ese plan.</p>' +
      '<button class="btn primary" data-act="mejorar">Ver los planes</button></section>';
  }
  function avisoInstalar() {
    if (instalada() || sistema() === 'otro' || avisoInstalarOculto()) return '';
    return '<section class="card instalar-aviso"><h2>Tenga la app en la pantalla de su móvil</h2>' +
      '<p>Así la abre con un solo toque, como cualquier otra aplicación.</p>' +
      '<div class="btn-row"><button class="btn primary" data-act="ir" data-screen="instalar">Ver cómo</button>' +
      '<button class="btn plain" data-act="no-instalar">Ahora no</button></div></section>';
  }
  var ICO_COMPARTIR = '<svg class="paso-ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12"/><path d="M8 7l4-4 4 4"/><path d="M6 11H5v10h14V11h-1"/></svg>';
  var ICO_ANADIR = '<svg class="paso-ico" viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M12 8v8M8 12h8"/></svg>';
  var ICO_PUNTOS = '<svg class="paso-ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="5.5" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="12" cy="18.5" r="1.4"/></svg>';
  function paso(n, ico, txt) { return '<li class="paso"><span class="paso-n">' + n + '</span>' + (ico || '') + '<span>' + txt + '</span></li>'; }
  function vBorrarCuenta() {
    var d = S.data, solo = d.authorized;
    return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Borrar mi cuenta</h1></header>' +
      '<section class="card"><p><b>Se borrará todo al momento y no se podrá recuperar:</b></p><ul class="lista">' +
      (solo ? '<li>Su cuenta y su clave.</li><li>Su acceso a los alquileres de quien le invitó. Los alquileres de esa persona <b>no</b> se borran.</li>'
        : '<li>Su cuenta y su clave.</li><li>Sus inmuebles, inquilinos, cobros y acuerdos de pago.</li>' +
          '<li>Las facturas de suministros y las facturas de alquiler, con sus PDF.</li>' +
          '<li>El acceso de las personas que le ayudan.</li>') +
      '</ul>' + (solo ? '' : '<p class="err">La ley obliga a guardar varios años las facturas que ha emitido. Si las necesita, descárguelas antes desde la pestaña Impuestos.</p>') +
      '</section><form id="form-borrar-cuenta" class="stack-lg">' +
      '<label class="f">Escriba su clave para confirmar<input type="password" id="borrar-pin" autocomplete="current-password" required></label>' +
      '<button class="btn danger" type="submit">Borrar mi cuenta para siempre</button>' +
      '<button class="btn plain" type="button" data-act="volver">No, volver</button></form>';
  }
  function vInstalar() {
    var so = sistema(), h = '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Tener la app en el móvil</h1>' +
      '<p class="muted">Después la encontrará en la pantalla de su móvil con el icono azul de la <b>K</b> y el nombre «Kobro».</p></header>';
    if (instalada()) return h + '<section class="card"><p><b>Ya está usando la app instalada.</b> No tiene que hacer nada más.</p></section>';
    var ios = '<section class="card"><h2>En iPhone o iPad</h2><ol class="pasos">' +
      paso(1, '', 'Abra esta página en <b>Safari</b> (la brújula azul).') +
      paso(2, ICO_COMPARTIR, 'Pulse el botón <b>Compartir</b>: un cuadrado con una flecha hacia arriba. Está abajo en el centro, o arriba a la derecha en el iPad.') +
      paso(3, ICO_ANADIR, 'Baje un poco en la lista y pulse <b>«Añadir a pantalla de inicio»</b>.') +
      paso(4, '', 'Pulse <b>«Añadir»</b>, arriba a la derecha.') +
      '</ol><p class="muted">Si no ve la opción, pulse antes en «Editar acciones» al final de la lista y actívela.</p></section>';
    var android = '<section class="card"><h2>En Android</h2>' +
      (S.data.playUrl ? '<p>Descárguela gratis de Google Play, como cualquier otra aplicación:</p><a class="btn primary" href="' + esc(S.data.playUrl) + '" target="_blank" rel="noopener">Abrir Google Play</a>' +
        '<p class="muted">Después entre con el mismo correo y clave de siempre.</p>' :
        (pedirInstalar ? '<p>Pulse este botón y luego «Instalar»:</p><button class="btn primary" data-act="instalar-ya">Instalar la app</button><p class="muted">Si no funciona, siga estos pasos:</p>' : '') +
        '<ol class="pasos">' +
        paso(1, '', 'Abra esta página en <b>Chrome</b>.') +
        paso(2, ICO_PUNTOS, 'Pulse los <b>tres puntos</b> de arriba a la derecha.') +
        paso(3, ICO_ANADIR, 'Pulse <b>«Instalar aplicación»</b> o <b>«Añadir a pantalla de inicio»</b>.') +
        paso(4, '', 'Pulse <b>«Instalar»</b> para confirmar.') + '</ol>') + '</section>';
    return h + (so === 'android' ? android + ios : ios + android);
  }
  function telLimpio(t) { var d = String(t).replace(/\D/g, ''); return d.length === 9 ? '34' + d : d; }
  function tipo(u) { return TIPOS[u.kind] || u.label; }
  function sinPagar(pid) { return S.data.utilities.filter(function (u) { return !u.paidOn && !u.agreementId && (!pid || u.propertyId === pid); }); }
  function periodo(c) { return c.endDate ? 'Del ' + fechaC(c.startDate) + ' al ' + fechaC(c.endDate) : 'Desde el ' + fechaC(c.startDate); }
  function resumen(perms) {
    var t = PERMS.filter(function (m) { return perms[m.id]; }).map(function (m) { return m.label; });
    return t.length ? t.join(' · ') : 'Sin permisos';
  }

  /* Prepara los datos del servidor: inquilino actual y meses de todos los inquilinos, en orden. */
  function preparar(d) {
    var ym = Number(d.today.slice(0, 4)) * 12 + Number(d.today.slice(5, 7)) - 1;
    S.ags = {};
    d.properties.forEach(function (p) {
      p.contracts.forEach(function (c) { c.agreements.forEach(function (a) { a.c = c; a.p = p; S.ags[a.id] = a; }); });
      p.cur = p.contracts.filter(function (c) { return c.active; })[0] || null;
      p.months = [];
      p.contracts.forEach(function (c) { c.months.forEach(function (mo) { mo.c = c; mo.falta = Math.max(0, cent(mo.rent - mo.paid) / 100); p.months.push(mo); }); });
      p.months.sort(function (a, b) { return a.ym - b.ym; });
      p.now = p.cur ? p.cur.months.filter(function (mo) { return mo.ym === ym; })[0] || null : null;
      p.tenant = p.cur ? p.cur.tenant : 'Sin inquilino';
    });
    return d;
  }

  function api(method, url, body) {
    return fetch(url, {
      method: method, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-Cartera': S.cartera || '' },
      body: body ? JSON.stringify(body) : undefined
    }).catch(function () { throw new Error('Sin conexión. Inténtelo otra vez.'); })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) { var e = new Error(j.error || 'No se ha podido completar. Inténtelo otra vez.'); e.status = r.status; e.code = j.code; throw e; }
          return j;
        });
      });
  }

  function toast(txt, undo) {
    clearTimeout(toastT);
    toastEl.innerHTML = '<span>' + esc(txt) + '</span>' + (undo ? '<button id="toast-undo">Deshacer</button>' : '');
    toastEl.hidden = false;
    if (undo) document.getElementById('toast-undo').onclick = function () { toastEl.hidden = true; undo(); };
    toastT = setTimeout(function () { toastEl.hidden = true; }, undo ? 8000 : 4500);
  }
  function fail(e) {
    if (e.status === 401) { S.data = null; S.err = ''; render(true); return; }
    if (e.code && String(e.code).indexOf('plan:') === 0 && S.data) { mejorar(e.code.slice(5)); return; }
    if (e.code === 'paused') { pausa(e.message); return; }
    toast(e.message || 'No se ha podido completar. Inténtelo otra vez.');
  }
  function load(top) {
    return api('GET', '/api/state').then(function (d) {
      S.data = preparar(d); S.cartera = String(d.cartera.ownerId);
      if (d.user.fontScale && d.user.fontScale !== S.fs) fijarTam(d.user.fontScale, false);
      try { localStorage.setItem('klyp_cartera', S.cartera); } catch (e) { /* sin almacenamiento */ }
      if (S.screen && S.screen.id && !prop(S.screen.id)) S.screen = null;
      if (params.has('tab')) { S.tab = params.get('tab'); params.delete('tab'); history.replaceState(null, '', '/app'); }
      if (params.has('borrar')) { params.delete('borrar'); history.replaceState(null, '', '/app'); S.tab = 'cuenta'; S.screen = { name: 'borrar-cuenta' }; }
      render(top);
    });
  }
  /* Ejecuta un cambio, recarga los datos y muestra un aviso (con Deshacer si procede). */
  function run(fn, msg, undo) {
    if (S.busy) return Promise.resolve();
    S.busy = true;
    return fn().then(function (res) { return load(false).then(function () { if (msg) toast(msg, undo); return res; }); })
      .catch(fail).then(function (res) { S.busy = false; return res; });
  }
  function facturaPagada(id, paid, fecha, forma) {
    return function () { return api('POST', '/api/utilities/' + id + '/paid', { paid: paid, date: fecha || '', method: forma || '' }); };
  }
  var FORMAS = { efectivo: 'en efectivo', banco: 'por banco' };

  /* ---------- acceso ---------- */
  function vOlvido() {
    var h = '<button class="back" data-act="auth" data-v="login">‹ Volver a Entrar</button>' +
      '<header class="stack"><h1>He olvidado mi clave</h1></header>' +
      (S.err ? '<p class="err" role="alert">' + esc(S.err) + '</p>' : '');
    if (S.olvidoEnviado) {
      h += '<section class="status-card deal"><span class="dot">' + ICON.deal + '</span><div><p class="lbl">Revise su correo</p>' +
        '<p>Si hay una cuenta con <b>' + esc(S.olvidoEnviado) + '</b>, le hemos enviado un enlace para elegir una clave nueva. Vale 1 hora.</p></div></section>' +
        '<p class="muted">Si no lo ve en unos minutos, mire en el correo no deseado.</p>' +
        '<button class="btn plain" data-act="olvido-otra">Probar con otro correo o móvil</button>';
    } else {
      h += '<p>Escriba su correo o su móvil y le enviaremos un enlace a su correo para elegir una clave nueva.</p>' +
        '<form id="form-olvido-link" class="stack-lg"><label class="f">Su correo o su móvil<input type="text" id="olv-id" autocomplete="username" autocapitalize="none" required></label>' +
        '<button class="btn primary" type="submit">Enviarme el enlace</button></form>';
    }
    return h + '<details class="card mas"><summary>¿Le ha dado Kobro un código de recuperación?</summary><div class="stack-lg" style="margin-top:.8rem">' +
      '<p class="muted">Si no tiene correo o no le llega, pida un código' + (S.support ? ': <b>' + esc(S.support) + '</b>' : '') + ' y escríbalo aquí.</p>' +
      '<form id="form-olvido" class="stack-lg">' +
      '<label class="f">Su correo o su móvil<input type="text" id="olv-tel" autocomplete="username" autocapitalize="none" required></label>' +
      '<label class="f">Código de recuperación<input type="text" id="olv-codigo" maxlength="12" autocapitalize="characters" autocomplete="off" required></label>' +
      '<label class="f">Clave nueva<small>Al menos 6 números o letras. Apúntela.</small>' +
      '<input type="password" id="olv-pin" autocomplete="new-password" required minlength="6"></label>' +
      '<button class="btn" type="submit">Guardar la clave y entrar</button></form></div></details>';
  }
  /* Enlace del correo «He olvidado mi clave»: elegir la clave nueva. */
  function vClaveNueva() {
    return '<header class="stack"><h1>Elija una clave nueva</h1><p class="muted">Al guardarla entrará directamente.</p></header>' +
      (S.err ? '<p class="err" role="alert">' + esc(S.err) + '</p>' : '') +
      '<form id="form-clave-nueva" class="stack-lg"><label class="f">Clave nueva<small>Al menos 6 números o letras. Apúntela.</small>' +
      '<input type="password" id="cn-pin" autocomplete="new-password" required minlength="6"></label>' +
      '<button class="btn primary" type="submit">Guardar la clave y entrar</button></form>' +
      '<button class="link-sec" data-act="auth" data-v="olvido">Pedir otro enlace</button>';
  }
  function vRevisar() {
    return '<header class="stack"><h1>Revise su correo</h1></header>' +
      '<section class="status-card deal"><span class="dot">' + ICON.deal + '</span><div><p class="lbl">Falta un paso</p>' +
      '<p>Le hemos enviado un correo a <b>' + esc(S.pendiente) + '</b>. Pulse el enlace que trae para activar su cuenta.</p></div></section>' +
      '<p class="muted">Si no lo ve en unos minutos, mire en la carpeta de correo no deseado. El enlace vale 48 horas.</p>' +
      '<button class="btn" data-act="reenviar" data-v="' + esc(S.pendiente) + '">Enviarme el correo otra vez</button>' +
      '<button class="btn plain" data-act="auth" data-v="login">Ya la he activado: entrar</button>';
  }
  /* Enlace de invitación: crear la contraseña (cuenta nueva) o entrar con la clave (si ya tiene cuenta). */
  function vInvitacion() {
    var i = S.invInfo;
    return '<header class="stack"><h1>Invitación</h1><p><b>' + esc(i.ownerName) + '</b> le ha dado acceso a sus alquileres.</p></header>' +
      (S.err ? '<p class="err" role="alert">' + esc(S.err) + '</p>' : '') +
      '<form id="form-invitacion" class="stack-lg">' +
      (i.hasAccount
        ? '<p class="msg">Ya tiene una cuenta con <b>' + esc(i.email) + '</b>. Escriba su clave para aceptar.</p>' +
          '<label class="f">Su clave<input type="password" id="invi-pin" autocomplete="current-password" required></label>' +
          '<button class="btn primary" type="submit">Aceptar y entrar</button>'
        : '<label class="f">Su nombre<input type="text" id="invi-nombre" autocomplete="name" required value="' + esc(i.name) + '"></label>' +
          '<label class="f">Su correo<input type="email" value="' + esc(i.email) + '" disabled></label>' +
          '<label class="f">Su móvil (si quiere)<small>Para poder entrar también con el móvil.</small><input type="tel" id="invi-tel" inputmode="tel" autocomplete="tel"></label>' +
          '<label class="f">Cree su contraseña<small>Al menos 6 números o letras. Apúntela.</small><input type="password" id="invi-pin" autocomplete="new-password" required minlength="6"></label>' +
          AVISO_PRIV + '<button class="btn primary" type="submit">Crear mi cuenta y entrar</button>') +
      '</form>';
  }
  var AVISO_PRIV = '<p class="muted">Al crear la cuenta acepta la <a href="/privacidad" target="_blank" rel="noopener">política de privacidad</a>.</p>';
  function vCrear() {
    return '<header class="stack"><h1>Cree su contraseña</h1><p class="muted">' + esc(S.crear.name) + ' · ' + esc(S.crear.email) + '</p></header>' +
      (S.err ? '<p class="err" role="alert">' + esc(S.err) + '</p>' : '') +
      '<form id="form-crear" class="stack-lg"><label class="f">Contraseña<small>Al menos 6 números o letras. Apúntela.</small>' +
      '<input type="password" id="crear-pin" autocomplete="new-password" required minlength="6"></label>' +
      AVISO_PRIV.replace('Al crear la cuenta', 'Al entrar') + '<button class="btn primary" type="submit">Guardar y entrar</button></form>';
  }
  function vAuth() {
    if (S.auth === 'invitacion' && S.invInfo) return vInvitacion();
    if (S.auth === 'crear' && S.crear) return vCrear();
    if (S.auth === 'olvido') return vOlvido();
    if (S.auth === 'clave' && S.claveTok) return vClaveNueva();
    if (S.auth === 'revisar') return vRevisar();
    var reg = S.auth === 'registro';
    return '<header class="stack auth-logo"><h1>Kobro</h1><p class="kb-by">by KLYP</p><p class="muted">Lleve la cuenta de sus alquileres desde el móvil.</p></header>' +
      '<div class="seg"><button data-act="auth" data-v="login" aria-pressed="' + !reg + '">Entrar</button>' +
      '<button data-act="auth" data-v="registro" aria-pressed="' + reg + '">Crear cuenta</button></div>' +
      (S.err ? '<p class="err" role="alert">' + esc(S.err) + '</p>' : '') +
      (S.inactivo && !reg ? '<button class="btn" data-act="reenviar" data-v="' + esc(S.inactivo) + '">Enviarme otra vez el correo de activación</button>' : '') +
      '<form id="form-auth" class="stack-lg">' +
      (reg ? '<fieldset class="card permisos tipos"><legend>¿Quién es usted?</legend>' + [
          ['owner', 'Propietario', 'Llevo mis propios alquileres.'],
          ['gestoria', 'Gestoría o administrador', 'Llevo los alquileres de mis clientes. 30 días gratis.'],
          ['asesor', 'Asesor fiscal', 'Preparo la Renta de mis clientes. Gratis.']].map(function (o) {
          return '<label class="radio"><input type="radio" name="reg-tipo" data-act="reg-tipo" data-v="' + o[0] + '"' + (S.regTipo === o[0] ? ' checked' : '') + '><span><b>' + o[1] + '</b><small>' + o[2] + '</small></span></label>';
        }).join('') + '</fieldset>' +
        (S.regTipo === 'gestoria' ? '<label class="f">Nombre de la gestoría o del despacho<input type="text" id="auth-org" autocomplete="organization" required maxlength="80"></label>' : '') +
        (S.regTipo === 'asesor' ? '<label class="f">Nombre de su despacho<small>Si quiere. Lo verán sus clientes.</small><input type="text" id="auth-org" autocomplete="organization" maxlength="80"></label>' : '') +
        '<label class="f">' + (S.regTipo === 'owner' ? 'Su nombre' : 'Su nombre (persona de contacto)') + '<input type="text" id="auth-nombre" autocomplete="name" required></label>' +
        '<label class="f">Su correo electrónico<small>Le enviaremos un enlace para activar la cuenta.</small>' +
        '<input type="email" id="auth-mail" inputmode="email" autocomplete="email" autocapitalize="none" required></label>' +
        '<label class="f">Su número de móvil<input type="tel" id="auth-tel" inputmode="tel" autocomplete="tel" required></label>'
        : '<label class="f">Su correo o su móvil<input type="text" id="auth-tel" autocomplete="username" autocapitalize="none" required></label>') +
      '<label class="f">Clave' + (reg ? '<small>Invéntese una de al menos 6 números o letras y apúntela.</small>' : '') +
      '<input type="password" id="auth-pin" autocomplete="' + (reg ? 'new-password' : 'current-password') + '" required minlength="6"></label>' +
      (reg && S.regTipo === 'gestoria' ? '<label class="check"><input type="checkbox" id="auth-terms"><span>Acepto las <a href="/condiciones-profesionales" target="_blank" rel="noopener">condiciones para profesionales</a> (encargo del tratamiento de los datos de mis clientes).</span></label>' : '') +
      (reg ? AVISO_PRIV : '') +
      '<button class="btn primary" type="submit">' + (reg ? 'Crear mi cuenta' : 'Entrar') + '</button></form>' +
      (reg ? '' : '<button class="btn plain" data-act="auth" data-v="olvido">He olvidado mi clave</button>') +
      '<p class="muted">El móvil se queda con la sesión abierta: no tendrá que escribir la clave cada vez.</p>';
  }

  /* ---------- inicio ---------- */
  function fila(p, sub, monto, mo) {
    mo = mo === undefined ? p.now : mo;
    var k = mo ? est(p, mo).k : 'none';
    return '<button class="row" data-act="abrir" data-id="' + p.id + '"><span class="dot ' + k + '">' + ICON[k] + '</span>' +
      '<span><span class="t">' + esc(nom(p)) + '</span><br><span class="s">' + sub + '</span></span>' +
      '<span class="amt">' + monto + '</span></button>';
  }
  /* Fila que abre la pantalla de cobro de un mes. */
  function filaCobro(p, mo) {
    var e = est(p, mo);
    return '<button class="row" data-act="cobrar" data-id="' + p.id + '" data-cid="' + mo.c.id + '" data-ym="' + mo.ym + '"><span class="dot ' + e.k + '">' + ICON[e.k] + '</span>' +
      '<span><span class="t">' + esc(nom(p)) + '</span><br><span class="s">' + esc(mo.c.tenant) + (mo.days ? ' · ' + dias(mo.days) : '') +
      '<br><span class="pill ' + e.k + '">' + e.label + '</span></span></span><span class="amt">' + eur(mo.falta) + '</span></button>';
  }
  function vacio() {
    return '<section class="card"><h2>Empiece por su primer inmueble</h2><p>Añada el piso, local o garaje que tiene alquilado y la app llevará la cuenta de cada mes.</p>' +
      (can('inmuebles') ? '<button class="btn primary" data-act="ir" data-screen="form-piso">+ Añadir un inmueble</button>' : '') + '</section>';
  }
  function rango() {
    var h = hoy();
    return S.periodo === '3m' ? [h.ym - 2, h.ym] : S.periodo === 'anio' ? [h.y * 12, h.ym] : [h.ym, h.ym];
  }
  function vInicio() {
    var h = hoy(), r = rango(), ps = S.data.properties, prev = 0, cob = 0, efe = 0, ban = 0, otro = 0, venc = 0, acu = 0;
    var head = '<header class="stack"><h1>Inicio</h1>' +
      (S.data.carteras.length > 1 && !esGestoria() ? '<p class="muted">Alquileres de ' + esc(S.data.cartera.ownerName) + '</p>' : '') + '</header>';
    if (!ps.length) return head + avisoPrueba() + avisoInstalar() + vacio();
    ps.forEach(function (p) {
      p.months.forEach(function (mo) {
        if (mo.ym < r[0] || mo.ym > r[1] || mo.agreementId) return;
        prev += mo.rent;
        mo.receipts.forEach(function (x) {
          cob += x.amount;
          if (x.method === 'efectivo') efe += x.amount; else if (x.method === 'banco') ban += x.amount; else otro += x.amount;
        });
        if (est(p, mo).k === 'bad') venc += mo.falta;
      });
    });
    Object.keys(S.ags).forEach(function (k) {
      S.ags[k].payments.forEach(function (x) { var ym = ymDe(x.paidOn); if (ym >= r[0] && ym <= r[1]) acu += x.amount; });
    });
    /* Suministros: facturas con fecha dentro del periodo. */
    var sf = 0, sc = 0, sp = 0, sn = 0, se = 0, sb = 0, so = 0, verSum = lv('suministros') >= 1;
    if (verSum) {
      S.data.utilities.forEach(function (u) {
        var ym = ymDe(u.billDate);
        if (ym < r[0] || ym > r[1]) return;
        sn++; sf += u.amount;
        if (u.paidOn) {
          sc += u.amount;
          if (u.paidMethod === 'efectivo') se += u.amount; else if (u.paidMethod === 'banco') sb += u.amount; else so += u.amount;
        } else if (!u.agreementId) sp += u.amount;
      });
    }
    var pend = Math.max(0, prev - cob), pct = prev ? Math.min(100, Math.round(cob / prev * 100)) : 0;
    var titulo = S.periodo === '3m' ? 'De ' + mes(r[0]) + ' a ' + mes(r[1]) : S.periodo === 'anio' ? 'Año ' + h.y + ' hasta hoy' : mes(h.ym, true) + ' ' + h.y;
    var kv = function (k, v, cls) { return '<div class="kv"><span>' + k + '</span><b class="r' + (cls ? ' ' + cls : '') + '">' + eur(v) + '</b></div>'; };
    /* Lo que le deben de verdad (igual que en Pendiente), para el botón «Ver quién». */
    var deben = 0;
    if (lv('pagos') >= 1) S.data.properties.forEach(function (p) { p.contracts.forEach(function (c) { deben += debeDe(p, c).t; }); });
    var cobradoT = cob + sc + acu, previstoT = prev + sf, pctT = previstoT ? Math.min(100, Math.round(cobradoT / previstoT * 100)) : 0;
    var aun = Math.max(0, pend - venc);
    var frase = S.periodo === 'mes' ? 'Este mes ha cobrado' : S.periodo === '3m' ? 'En estos 3 meses ha cobrado' : 'Este año ha cobrado';
    return head + avisoPrueba() +
      '<div class="seg seg3">' + [['mes', 'Este mes'], ['3m', '3 meses'], ['anio', 'Este año']].map(function (o) {
        return '<button data-act="periodo" data-v="' + o[0] + '" aria-pressed="' + (S.periodo === o[0]) + '">' + o[1] + '</button>';
      }).join('') + '</div>' +
      '<section class="summary resumen" aria-label="Resumen"><p class="muted">' + titulo + '</p>' +
      '<p class="frase">' + frase + '</p><p class="big">' + eur(cobradoT) + '</p>' +
      (previstoT ? '<p class="muted">de ' + eur(previstoT) + ' previstos</p><div class="bar"><span style="width:' + pctT + '%"></span></div>' : '') +
      (cent(deben) > 0
        ? '<button class="owe-btn" data-act="tab" data-tab="pendiente"><span>Le deben <b>' + eur(deben) + '</b></span><span class="ver">Ver quién ›</span></button>'
        : '<p class="todo-ok">' + ICON.ok + ' Nadie le debe nada</p>') +
      (aun > 0.004 ? '<p class="muted">Aún no ha llegado el día de cobro de ' + eur(aun) + '.</p>' : '') + '</section>' +
      '<details class="card detalle"><summary>Ver el detalle</summary><div class="stack">' +
      '<h2>Alquileres</h2>' + kv('Previsto', prev) + kv('Cobrado', cob) + kv('En efectivo', efe) + kv('Por banco', ban) + (otro ? kv('Sin indicar cómo', otro) : '') +
      (venc ? kv('Le deben (ya vencido)', venc, 'red') : '') + (aun > 0.004 ? kv('Aún no toca', aun) : '') + (acu ? kv('Cuotas de acuerdos de pago cobradas', acu) : '') +
      (verSum ? '<h2>Suministros</h2>' + kv('Facturado (' + sn + (sn === 1 ? ' factura' : ' facturas') + ')', sf) + kv('Cobrado', sc) +
        kv('En efectivo', se) + kv('Por banco', sb) + (so ? kv('Sin indicar cómo', so) : '') + (sp ? kv('Por cobrar', sp, 'red') : '') +
        (sf - sc - sp > 0.004 ? kv('En acuerdos de pago', sf - sc - sp) : '') : '') + '</div></details>' +
      '<section class="card"><h2>Informe anual en PDF</h2><p class="muted">Resumen del año con gráficos: lo cobrado de alquileres y suministros, lo pendiente, la deuda, la ocupación y el detalle por inmueble.</p>' +
      '<div class="grid2"><label class="f">Año<select id="inf-year">' + [h.y, h.y - 1].map(function (x) { return '<option>' + x + '</option>'; }).join('') + '</select></label>' +
      (feat('impuestos') ? '<a class="btn primary" id="inf-link" style="align-self:end" download href="/api/report?year=' + h.y + '&cartera=' + encodeURIComponent(S.cartera || '') + '">Descargar el informe</a>'
        : '<button class="btn primary" style="align-self:end" data-act="mejorar" data-v="impuestos">Descargar el informe</button>') + '</div></section>' + avisoAvisos() + avisoInstalar();
  }
  function filaAcuerdo(a) {
    var e = estAc(a);
    return '<button class="row" data-act="acuerdo" data-id="' + a.p.id + '" data-aid="' + a.id + '"><span class="dot ' + e.k + '">' + ICON[e.k === 'ok' ? 'ok' : e.k === 'bad' ? 'bad' : 'deal'] + '</span>' +
      '<span><span class="t">' + esc(a.c.tenant) + '</span><br><span class="s">' + esc(nom(a.p)) + ' · cuota de ' + eur(a.extra) + '<br><span class="pill ' + e.k + '">' + e.label + '</span></span></span>' +
      '<span class="amt">' + eur(e.left) + '</span></button>';
  }

  /* ---------- pendiente ---------- */
  /* Lo que debe un inquilino: meses vencidos (lo que falta), facturas y acuerdos sin terminar. */
  function debeDe(p, c) {
    var h = hoy(), d = p.months.filter(function (mo) {
      /* Desde el mismo día de cobro ya aparece: si es puntual, ese día se le anota el cobro. */
      return mo.c === c && mo.falta > 0 && !mo.agreementId && (mo.ym < h.ym || mo.due <= h.d);
    });
    var u = sinPagar(p.id).filter(function (x) { return x.contractId === c.id; });
    var ags = c.agreements.filter(function (a) { return !estAc(a).done; });
    return { d: d, u: u, ags: ags, t: suma(d, 'falta') + suma(u, 'amount') + ags.reduce(function (acc, a) { return acc + estAc(a).left; }, 0) };
  }
  function lineaMes(mo) {
    return '<b>Alquiler de ' + mes(mo.ym) + '</b><br>' + (mo.paid ? 'Faltan ' + eur(mo.falta) + ' de ' + eur(mo.rent) : eur(mo.rent)) + (mo.days ? ' (' + dias(mo.days) + ')' : '');
  }
  function vPendiente() {
    var lista = [], sin = [], total = 0;
    S.data.properties.forEach(function (p) {
      var tiene = false;
      p.contracts.forEach(function (c) {
        var x = debeDe(p, c);
        if (cent(x.t) > 0) { x.p = p; x.c = c; lista.push(x); total += x.t; tiene = true; }
      });
      if (!tiene) sin.push(p);
    });
    lista.sort(function (a, b) { return b.t - a.t; });
    var h = '<header><h1>Pendiente</h1></header>';
    if (!S.data.properties.length) return h + vacio();
    if (!lista.length) {
      h += '<section class="status-card ok"><span class="dot">' + ICON.ok + '</span><div><p class="lbl">Todo cobrado</p><p>Nadie debe alquiler ni facturas.</p></div></section>';
    } else {
      h += '<section class="summary" aria-label="Total pendiente"><p class="muted">Le deben en total</p><p class="big red">' + eur(total) + '</p>' +
        '<p><b>' + lista.length + (lista.length === 1 ? ' persona' : ' personas') + '</b> con deudas</p></section>' +
        '<section class="stack">' + lista.map(function (x) {
          var p = x.p, c = x.c, fuera = !c.active && c.endDate && c.endDate < S.data.today;
          return '<article class="card"><h2>' + esc(c.tenant) + '</h2><p class="muted">' + esc(nom(p)) +
            (fuera ? ' · <b>ya no vive aquí</b> (salió el ' + fechaC(c.endDate) + ')' : '') + '</p>' +
            '<p class="owe">Debe <b>' + eur(x.t) + '</b></p>' +
            x.d.map(function (mo) {
              return '<div class="kv"><span>' + lineaMes(mo) + '</span>' +
                (can('pagos') ? '<button class="btn mini" data-act="cobrar" data-id="' + p.id + '" data-cid="' + c.id + '" data-ym="' + mo.ym + '">Cobrar</button>' : '') + '</div>';
            }).join('') +
            x.u.map(function (u) {
              return '<div class="kv"><span><b>Factura de ' + esc(tipo(u).toLowerCase()) + '</b><br>' + eur(u.amount) + ' · ' + fechaC(u.billDate) + '</span>' +
                (cobraSum() ? '<button class="btn mini" data-act="factura-pagada" data-id="' + u.id + '">Cobrar</button>' : '') + '</div>';
            }).join('') +
            x.ags.map(function (a) {
              var e = estAc(a);
              return '<div class="kv"><span><b>Acuerdo de pago</b> · quedan ' + eur(e.left) + '<br><span class="pill ' + e.k + '">' + e.label + '</span></span>' +
                '<button class="btn mini" data-act="acuerdo" data-id="' + p.id + '" data-aid="' + a.id + '">Ver</button></div>';
            }).join('') +
            (can('pagos') && x.d.length + (cobraSum() ? x.u.length : 0) > 1 ? '<button class="btn good" data-act="cobrar-todo" data-id="' + p.id + '" data-cid="' + c.id + '">' + ICON.ok + ' Ha pagado todo</button>' : '') +
            (can('contactar') ? '<button class="btn primary" data-act="contactar" data-id="' + p.id + '" data-cid="' + c.id + '">Contactar</button>' : '') +
            ((x.d.some(function (mo) { return mo.ym < hoy().ym; }) || x.u.length) && can('acuerdos') ? '<button class="btn" data-act="nuevo-acuerdo" data-id="' + p.id + '" data-cid="' + c.id + '">Hacer un acuerdo de pago</button>' : '') + '</article>';
        }).join('') + '</section>';
    }
    if (sin.length) {
      h += '<section class="stack"><h2>Al día (' + sin.length + ')</h2><div class="list">' +
        sin.map(function (p) { return fila(p, esc(p.tenant), ''); }).join('') + '</div></section>';
    }
    return h;
  }

  /* Cobrar de una vez todo lo que debe un inquilino (meses y facturas de suministros). */
  function vCobrarTodo(sc) {
    var p = prop(sc.id), c = p && contrato(p, sc.cid), h = '<button class="back" data-act="volver">‹ Volver</button>';
    if (!c) return h + '<p class="msg">Ese inquilino ya no existe.</p>';
    var x = debeDe(p, c), us = cobraSum() ? x.u : [], total = suma(x.d, 'falta') + suma(us, 'amount');
    if (!x.d.length && !us.length) return h + '<p class="msg">' + esc(c.tenant) + ' ya no debe nada.</p>';
    return h + '<header class="stack"><h1>Ha pagado todo</h1><p class="muted">' + esc(c.tenant) + ' · ' + esc(nom(p)) + '</p></header>' +
      '<section class="card">' + x.d.map(function (mo) { return '<div class="kv"><span>Alquiler de ' + mes(mo.ym) + '</span><b class="r">' + eur(mo.falta) + '</b></div>'; }).join('') +
      us.map(function (u) { return '<div class="kv"><span>Factura de ' + esc(tipo(u).toLowerCase()) + ' del ' + fechaC(u.billDate) + '</span><b class="r">' + eur(u.amount) + '</b></div>'; }).join('') +
      '<div class="kv total"><span><b>Total</b></span><b class="r">' + eur(total) + '</b></div></section>' +
      (x.ags.length ? '<p class="muted">Los acuerdos de pago no se incluyen: sus cuotas se anotan en cada acuerdo.</p>' : '') +
      '<form id="form-cobrar-todo" class="stack-lg">' + camposCobro() + '<button class="btn primary" type="submit">Guardar: ha pagado ' + eur(total) + '</button></form>';
  }

  /* ---------- contactar ---------- */
  function vContacto(sc) {
    var p = prop(sc.id), c = p && contrato(p, sc.cid);
    if (!c) return vPendiente();
    var x = debeDe(p, c), partes = [], fuera = !c.active && c.endDate && c.endDate < S.data.today;
    if (x.d.length) partes.push('el alquiler de ' + listaMeses(x.d) + ' (' + eur(suma(x.d, 'falta')) + ')');
    if (x.u.length) partes.push((x.u.length === 1 ? 'una factura' : x.u.length + ' facturas') + ' de suministros (' + eur(suma(x.u, 'amount')) + ')');
    c.agreements.forEach(function (a) { var ea = estAc(a); if (!ea.done && !a.brokenAt && ea.thisMonth) partes.push('la cuota del acuerdo de pago (' + eur(ea.thisMonth) + ')'); });
    var tpl = partes.length ? plantilla('recordatorio', Object.assign(varsInq(p, c), { deuda: partes.join(' y '), total: eur(x.t) })) : null;
    var msg = tpl ? tpl.body : '';
    var tel = telLimpio(c.phone);
    var h = '<button class="back" data-act="volver">‹ Volver</button>' +
      '<header class="stack"><h1>' + esc(c.tenant) + '</h1><p class="muted">' + esc(nom(p)) + (fuera ? ' · ya no vive aquí' : '') + '</p></header>' +
      '<section class="card"><h2>Contacto</h2>' +
      (tel ? '<p class="phone">' + esc(c.phone) + '</p><div class="btn-row"><a class="btn" href="tel:+' + tel + '">Llamar</a>' +
        '<a class="btn" target="_blank" rel="noopener" href="https://wa.me/' + tel + (msg ? '?text=' + encodeURIComponent(msg) : '') + '">WhatsApp</a></div>'
        : '<p class="muted">No tiene apuntado su teléfono.</p>') +
      (c.email ? '<a class="btn plain" href="mailto:' + encodeURIComponent(c.email) + (msg ? '?subject=' + encodeURIComponent(tpl ? tpl.subject : '') + '&body=' + encodeURIComponent(msg) : '') + '">Correo: ' + esc(c.email) + '</a>' : '') +
      (msg ? '<p class="muted">Mensaje de recordatorio:</p><p class="msg">' + esc(msg) + '</p>' : '') + '</section>';
    if (cent(x.t) > 0) {
      h += '<section class="card"><h2>Lo que debe: ' + eur(x.t) + '</h2>' +
        x.d.map(function (mo) { return '<div class="kv"><span>' + lineaMes(mo) + '</span></div>'; }).join('') +
        x.u.map(function (u) { return '<div class="kv"><span>Factura de ' + esc(tipo(u).toLowerCase()) + ' del ' + fechaC(u.billDate) + '</span><b class="r">' + eur(u.amount) + '</b></div>'; }).join('') +
        x.ags.map(function (a) {
          var e = estAc(a);
          return '<div class="kv"><span>Acuerdo de pago · quedan ' + eur(e.left) + '<br><span class="pill ' + e.k + '">' + e.label + '</span></span>' +
            '<button class="btn mini" data-act="acuerdo" data-id="' + p.id + '" data-aid="' + a.id + '">Ver</button></div>';
        }).join('') + '</section>';
    }
    return h;
  }

  /* ---------- cobrar ---------- */
  function vCobro(sc) {
    var p = prop(sc.id), c = p && contrato(p, sc.cid), mo = c && c.months.filter(function (m) { return m.ym === sc.ym; })[0];
    var h = '<button class="back" data-act="volver">‹ Volver</button>';
    if (!mo) return h + '<p class="msg">Ese mes ya no existe.</p>';
    h += '<header class="stack"><h1>Cobrar ' + mes(mo.ym) + '</h1><p class="muted">' + esc(c.tenant) + ' · ' + esc(nom(p)) + '</p></header>' +
      '<section class="card"><div class="kv"><span>Alquiler de ' + mes(mo.ym) + (mo.days ? ' (' + dias(mo.days) + ')' : '') + '</span><b class="r">' + eur(mo.rent) + '</b></div>' +
      (mo.tax ? '<div class="kv"><span class="muted">Base ' + eur(mo.tax.base) + (mo.tax.iva ? ' + IVA ' + eur(mo.tax.iva) : '') + (mo.tax.irpf ? ' − retención ' + eur(mo.tax.irpf) : '') + '</span></div>' : '') +
      (mo.paid ? '<div class="kv"><span>Ya cobrado</span><b class="r">' + eur(mo.paid) + '</b></div>' : '') +
      '<div class="kv"><span>Falta</span><b class="r">' + eur(mo.falta) + '</b></div></section>';
    if (mo.falta <= 0) return h + '<p class="msg">Este mes ya está cobrado del todo.</p>';
    return h + '<form id="form-cobro" class="stack-lg">' +
      '<label class="f">Importe cobrado (€)<small>Si le ha pagado solo una parte, escriba lo que ha pagado; el resto queda pendiente.</small>' +
      '<input type="text" id="cob-importe" inputmode="decimal" autocomplete="off" required value="' + numES(cent(mo.falta) / 100) + '"></label>' +
      camposCobro() + '<button class="btn primary" type="submit">Guardar el cobro</button></form>';
  }
  /* Fecha y forma del cobro: iguales para alquileres y suministros. */
  function camposCobro() {
    return '<div class="f"><span>¿Cuándo lo ha cobrado?</span><div class="seg">' +
      '<button type="button" data-act="cobro-fecha" data-v="hoy" aria-pressed="true">Hoy</button>' +
      '<button type="button" data-act="cobro-fecha" data-v="otra" aria-pressed="false">Otra fecha</button></div>' +
      '<input type="date" id="cob-fecha" max="' + S.data.today + '" value="' + S.data.today + '" hidden></div>' +
      '<div class="f"><span>¿Cómo?</span><div class="seg">' +
      '<button type="button" data-act="cobro-forma" data-v="efectivo" aria-pressed="' + (S.forma === 'efectivo') + '">Efectivo</button>' +
      '<button type="button" data-act="cobro-forma" data-v="banco" aria-pressed="' + (S.forma === 'banco') + '">Banco</button></div></div>';
  }
  function vCobroSum(sc) {
    var u = S.data.utilities.filter(function (x) { return x.id === sc.uid; })[0], h = '<button class="back" data-act="volver">‹ Volver</button>';
    if (!u) return h + '<p class="msg">Esa factura ya no existe.</p>';
    var p = prop(u.propertyId), c = contrato(p, u.contractId);
    h += '<header class="stack"><h1>Cobrar ' + esc(tipo(u).toLowerCase()) + '</h1><p class="muted">' + esc(c ? c.tenant : '') + ' · ' + esc(nom(p)) + '</p></header>' +
      '<section class="card"><div class="kv"><span>Factura de ' + esc(tipo(u).toLowerCase()) + ' del ' + fechaC(u.billDate) + '</span><b class="r">' + eur(u.amount) + '</b></div>' +
      '<a class="btn plain" target="_blank" rel="noopener" href="' + u.url + '">Ver el PDF</a></section>';
    if (u.paidOn) return h + '<p class="msg">Esta factura ya está cobrada.</p>';
    return h + '<form id="form-cobro-sum" class="stack-lg">' + camposCobro() + '<button class="btn primary" type="submit">Guardar el cobro</button></form>';
  }

  /* Factura de alquiler de un mes: emitirla, verla y enviarla. Solo si el inquilino tiene NIF o IVA/retención. */
  function lineaFactura(pid, mo) {
    var c = mo.c, f = c.invoices.filter(function (x) { return x.ym === mo.ym; })[0];
    if (f) {
      return '<div class="kv0 cobro"><span>Factura <a target="_blank" rel="noopener" href="' + f.url + '">' + esc(f.ref) + '</a> · ' + eur(f.total) +
        (f.emailedAt ? ' · enviada el ' + fecha(f.emailedAt) : f.emailError ? ' · <span class="red">correo no enviado</span>' : '') + '</span>' +
        (can('pagos') && c.email && S.data.mailReady ? '<button class="btn mini plain" data-act="enviar-factura-alq" data-iid="' + f.id + '">' + (f.emailedAt ? 'Reenviar' : 'Enviar') + '</button>' : '') + '</div>';
    }
    if (!can('pagos') || mo.agreementId || !(c.tenantNif || c.ivaPct || c.irpfPct)) return '';
    return '<div class="kv0 cobro"><span>Sin factura</span><button class="btn mini plain" data-act="emitir-factura" data-cid="' + c.id + '" data-ym="' + mo.ym + '">Emitir factura</button></div>';
  }

  /* ---------- ficha del inmueble (gestión) ---------- */
  function vPiso(id) {
    var p = prop(id), c = p.cur, h, pagos = lv('pagos') >= 1, edit = can('inmuebles');
    h = '<button class="back" data-act="volver">‹ Volver</button>' +
      '<header class="stack"><h1>' + esc(nom(p)) + '</h1><p class="muted">' + esc(p.tenant) + (p.alias ? ' · ' + esc(p.address) : '') + '</p></header>';
    var proximo = p.contracts.filter(function (k) { return k.startDate > S.data.today; })[0];
    if (!c && edit) {
      h += '<section class="status-card none"><span class="dot">' + ICON.none + '</span><div><p class="lbl">Sin inquilino</p><p>' +
        (proximo ? esc(proximo.tenant) + ' entrará el ' + fechaC(proximo.startDate) + '.' : 'Ahora mismo no hay ningún contrato de alquiler.') + '</p></div></section>' +
        (proximo ? '' : '<button class="btn primary" data-act="nuevo-contrato" data-id="' + id + '">+ Asignar un inquilino</button>');
    }
    h += '<section class="card"><h2>Inquilinos</h2>' + (p.contracts.length ? '' : '<p class="muted">Todavía no ha tenido ninguno.</p>') +
      p.contracts.slice().reverse().map(function (k) {
        var fin = k.endDate && k.endDate < S.data.today, r = k.nextRaise;
        return '<div class="sub"><p><b>' + esc(k.tenant) + '</b> ' + (k.active ? '<span class="pill ok">Actual</span>' : fin ? '<span class="pill none">Anterior</span>' : '<span class="pill warn">Entrará</span>') + '</p>' +
          '<p class="muted">' + periodo(k) + (k.rent != null ? ' · ' + eur(k.rent) + ' al mes' : '') + (k.phone ? ' · ' + esc(k.phone) : '') + '</p>' +
          (r ? '<p>Subida del IPC del ' + String(r.pct).replace('.', ',') + ' %: <b>' + eur(r.rent) + '</b> desde ' + mes(r.fromYm) + '.</p>'
            : (!fin && k.rent != null ? '<p class="muted">Sin subida de IPC programada.</p>' : '')) +
          (k.ivaPct || k.irpfPct || k.autoInvoice ? '<p class="muted">' + [k.ivaPct ? 'IVA ' + k.ivaPct + ' %' : '', k.irpfPct ? 'retención ' + k.irpfPct + ' %' : '',
            k.tenantNif ? 'NIF ' + esc(k.tenantNif) : '', k.autoInvoice ? 'factura automática el día ' + k.invoiceDay : ''].filter(Boolean).join(' · ') + '</p>' : '') +
          (k.autoInvoice && esPropietario() && !(S.data.fiscal && S.data.fiscal.nif) ? '<p class="err">La factura automática no se hará hasta que rellene sus datos fiscales en Cuenta.</p>' : '') +
          '<div class="btn-row">' + (edit ? '<button class="btn mini" data-act="editar-contrato" data-id="' + id + '" data-cid="' + k.id + '">Cambiar datos</button>' +
            (fin ? '' : '<button class="btn mini" data-act="ipc" data-id="' + id + '" data-cid="' + k.id + '">Subida IPC</button>') : '') +
          (can('contactar') ? '<button class="btn mini plain" data-act="contactar" data-id="' + id + '" data-cid="' + k.id + '">Contactar</button>' : '') +
          (edit && !fin ? '<button class="btn mini plain" data-act="fin-contrato" data-id="' + id + '" data-cid="' + k.id + '">' + (k.endDate ? 'Cambiar fin' : 'Finalizar contrato') + '</button>' : '') +
          '</div></div>';
      }).join('') +
      (edit && c ? '<button class="btn" data-act="nuevo-contrato" data-id="' + id + '">Cambiar de inquilino</button>' : '') + '</section>';
    if (pagos && p.months.length) {
      var todos = p.months.slice().reverse().slice(0, 12), verTodo = S.verMeses === id;
      var visibles = verTodo ? todos : todos.filter(function (m2, i) { return i < 2 || (m2.falta > 0 && !m2.agreementId); });
      var ocultos = todos.length - visibles.length;
      h += '<section class="card"><h2>Mes a mes</h2>' + visibles.map(function (m2) {
        var s = est(p, m2);
        return '<div class="sub"><div class="kv0"><span><b>' + mes(m2.ym, true) + '</b> · ' + eur(m2.rent) + (m2.days ? ' (' + dias(m2.days) + ')' : '') +
          (m2.custom ? ' (corregido)' : '') + (m2.c !== c ? ' · ' + esc(m2.c.tenant) : '') +
          '<br><span class="pill ' + s.k + '">' + s.label + '</span></span>' +
          (can('pagos') && !m2.agreementId && m2.falta > 0 ? '<button class="btn mini" data-act="cobrar" data-id="' + id + '" data-cid="' + m2.c.id + '" data-ym="' + m2.ym + '">Cobrar</button>' : '') + '</div>' +
          (m2.tax ? '<div class="kv0 cobro"><span>Base ' + eur(m2.tax.base) + (m2.tax.iva ? ' + IVA ' + eur(m2.tax.iva) : '') + (m2.tax.irpf ? ' − retención ' + eur(m2.tax.irpf) : '') + '</span></div>' : '') +
          lineaFactura(id, m2) +
          m2.receipts.map(function (x) {
            return '<div class="kv0 cobro"><span>Cobró ' + eur(x.amount) + ' el ' + fecha(x.paidOn) + (x.method ? ' · ' + x.method : '') + '</span>' +
              (can('pagos') && !m2.agreementId ? '<button class="btn mini plain" data-act="quitar-cobro" data-rid="' + x.id + '">Quitar</button>' : '') + '</div>';
          }).join('') + '</div>';
      }).join('') +
        (ocultos ? '<button class="btn plain" data-act="ver-meses" data-id="' + id + '">Ver meses anteriores (' + ocultos + ')</button>'
          : verTodo && todos.length > 2 ? '<button class="btn plain" data-act="ver-meses" data-id="0">Ver solo los últimos</button>' : '') +
        (can('pagos') ? '<button class="link-sec" data-act="importe" data-id="' + id + '">Corregir el importe de un mes</button>' : '') + '</section>';
      var conAc = p.contracts.filter(function (k) { return k.agreements.length; }), conDeuda = p.contracts.filter(function (k) {
        return deuda(p).some(function (m3) { return m3.c === k && m3.ym < hoy().ym; }) || sinPagar(id).some(function (u) { return u.contractId === k.id; });
      });
      if (conAc.length || conDeuda.length) {
        h += '<section class="card"><h2>Acuerdos de pago</h2>' + conAc.map(function (k) {
          return k.agreements.map(function (a) {
            var ea = estAc(a);
            return '<div class="kv"><span><b>' + esc(k.tenant) + '</b> · quedan ' + eur(ea.left) + '<br><span class="pill ' + ea.k + '">' + ea.label + '</span></span>' +
              '<button class="btn mini" data-act="acuerdo" data-id="' + id + '" data-aid="' + a.id + '">Ver</button></div>';
          }).join('');
        }).join('') + (can('acuerdos') ? conDeuda.map(function (k) {
          return '<button class="btn" data-act="nuevo-acuerdo" data-id="' + id + '" data-cid="' + k.id + '">Hacer un acuerdo de pago con ' + esc(k.tenant.split(' ')[0]) + '</button>';
        }).join('') : '') + '</section>';
      }
    }
    if (p.utilities && lv('suministros') >= 1) {
      var us = sinPagar(id);
      h += '<section class="card"><h2>Facturas de suministros sin pagar</h2>' + (us.length ? us.map(function (u) {
        var cu = contrato(p, u.contractId);
        return '<div class="kv"><span><b>' + esc(tipo(u)) + '</b> · ' + eur(u.amount) + '<br><span class="muted">' + fechaC(u.billDate) +
          (cu && cu !== c ? ' · ' + esc(cu.tenant) : '') + (u.sentAt ? '' : ' · sin enviar') + '</span></span>' +
          (cobraSum() ? '<button class="btn mini" data-act="factura-pagada" data-id="' + u.id + '">Cobrar</button>' : '') + '</div>';
      }).join('') : '<p class="muted">Ninguna.</p>') +
        (function () {
          var r = resumenFacturas(S.data.utilities.filter(function (x) { return x.propertyId === id; }));
          return '<p class="muted">En ' + hoy().y + ': ' + r.n + (r.n === 1 ? ' factura' : ' facturas') + ' · ' + eur(r.anio) + ' · cobrado ' + eur(r.pagado) + '</p>';
        })() +
        (can('suministros') ? '<button class="btn" data-act="nueva-factura" data-id="' + id + '">Subir una factura</button>' : '') +
        '<button class="btn plain" data-act="fac-prop" data-id="' + id + '">Ver todas las facturas de este inmueble</button></section>';
    }
    if (lv('inmuebles') >= 1) {
      h += '<section class="card"><h2>Datos del inmueble</h2>' +
        (p.alias ? '<div class="kv"><span>Nombre</span><b class="r">' + esc(p.alias) + '</b></div>' : '') +
        '<div class="kv"><span>Dirección</span><b class="r">' + esc(p.address) + '</b></div>' +
        '<div class="kv"><span>Día de cobro</span><b class="r">Día ' + p.dueDay + '</b></div>' +
        (lv('suministros') >= 1 ? '<div class="kv"><span>Facturas de suministros</span><b class="r">' + (p.utilities ? 'Sí' : 'No') + '</b></div>' : '');
      if (edit) {
        h += '<button class="btn" data-act="editar" data-id="' + id + '">Cambiar estos datos</button>' +
          (S.confirm === id
            ? '<p class="err">¿Seguro? El inmueble dejará de aparecer en la app.</p><div class="btn-row">' +
            '<button class="btn danger" data-act="borrar-si" data-id="' + id + '">Sí, quitarlo</button>' +
            '<button class="btn plain" data-act="borrar-no">No, dejarlo</button></div>'
            : '<button class="btn plain" data-act="borrar" data-id="' + id + '">Quitar este inmueble</button>');
      }
      h += '</section>';
    }
    return h;
  }

  /* ---------- inmuebles e inquilinos ---------- */
  function vPisos() {
    var ps = S.data.properties, pl = S.data.plan;
    var h = '<header class="stack"><h1>Mis inmuebles</h1><p class="muted">' +
      (pl.maxProperties == null ? ps.length + (ps.length === 1 ? ' inmueble' : ' inmuebles')
        : ps.length + ' de ' + pl.maxProperties + (pl.customLimit ? ' permitidos' : ' con el plan ' + esc(pl.name))) + '</p></header>';
    if (!ps.length) return h + vacio();
    return h + (can('inmuebles') ? '<button class="btn primary" data-act="ir" data-screen="form-piso">+ Añadir un inmueble</button>' : '') +
      '<div class="list">' + ps.map(function (p) {
        return fila(p, esc(p.tenant) + ' · día ' + p.dueDay + (p.alias ? '<br>' + esc(p.address) : ''), p.cur && p.cur.rent != null ? eur(p.cur.rent) : '');
      }).join('') + '</div>';
  }
  /* Datos del inquilino: lo imprescindible y, plegado, lo opcional. */
  function camposContrato(c, nuevo) {
    var abierto = c && (c.email || c.endDate || c.ivaPct || c.irpfPct || c.autoInvoice);
    return camposBasicos(c) + '<details class="card mas"' + (abierto ? ' open' : '') + '><summary><b>Más datos</b> · correo, fecha de fin, IPC… (si quiere)</summary>' +
      '<div class="stack-lg" style="margin-top:.9rem">' + camposExtra(c, nuevo) + '</div></details>';
  }
  function camposBasicos(c, dia) {
    function val(k) { return c && c[k] != null ? ' value="' + esc(c[k]) + '"' : ''; }
    return '<label class="f">Nombre del inquilino<input type="text" id="con-inq" maxlength="80" required' + val('tenant') + '></label>' +
      '<label class="f">Teléfono del inquilino<small>Para llamarle y enviarle las facturas por WhatsApp.</small>' +
      '<input type="tel" id="con-tel" inputmode="tel" maxlength="30"' + val('phone') + '></label>' +
      '<label class="f">Renta al mes (€)<input type="text" id="con-renta" inputmode="decimal" autocomplete="off" required value="' + (c && c.rent != null ? numES(c.rent) : '') + '"></label>' +
      (dia ? '<label class="f">Día del mes en que paga<input type="number" id="piso-dia" inputmode="numeric" min="1" max="28" required value="5"></label>' : '') +
      '<label class="f">Fecha en que empieza el contrato<input type="date" id="con-inicio" required value="' + (c ? c.startDate : S.data.today) + '"></label>' +
      (c ? '' : '<fieldset class="card pasados" id="con-pasados" hidden><legend>Los meses anteriores a este ya han vencido. ¿Qué hacemos con ellos?</legend>' +
        '<label class="radio"><input type="radio" name="pasados" value="pendientes" checked><span><b>Generarlos como pendientes de cobro</b><small>Aparecerán en Pendiente hasta que los cobre.</small></span></label>' +
        '<label class="radio"><input type="radio" name="pasados" value="cobrados"><span><b>Generarlos como ya cobrados</b><small>Para un inquilino que está al día.</small></span></label>' +
        '<label class="radio"><input type="radio" name="pasados" value="no"><span><b>No generarlos</b><small>Se empieza a contar desde este mes.</small></span></label></fieldset>');
  }
  function camposExtra(c, nuevo) {
    function val(k) { return c && c[k] != null ? ' value="' + esc(c[k]) + '"' : ''; }
    return '<label class="f">Correo del inquilino<small>Si quiere enviarle las facturas también por correo.</small>' +
      '<input type="email" id="con-mail" inputmode="email" autocapitalize="none" maxlength="120"' + val('email') + '></label>' +
      '<label class="f">Fecha en que termina<small>Déjela vacía si todavía no se sabe.</small><input type="date" id="con-fin"' + val('endDate') + '></label>' +
      '<details class="card"' + (c && (c.ivaPct || c.irpfPct || c.autoInvoice) ? ' open' : '') + '><summary><b>Impuestos y factura</b> (locales, oficinas…)</summary><div class="stack-lg" style="margin-top:.8rem">' +
      '<p class="muted">La vivienda no lleva IVA ni retención. Los locales y oficinas suelen llevar IVA del 21 % y, si el inquilino es empresa o autónomo, retención de IRPF del 19 %. Consulte con su asesor.</p>' +
      '<div class="grid2"><label class="f">IVA<select id="con-iva">' + [0, 21, 10].map(function (x) {
        return '<option value="' + x + '"' + ((c ? c.ivaPct : 0) === x ? ' selected' : '') + '>' + (x ? x + ' %' : 'Sin IVA') + '</option>'; }).join('') + '</select></label>' +
      '<label class="f">Retención de IRPF<select id="con-irpf">' + [0, 19].map(function (x) {
        return '<option value="' + x + '"' + ((c ? c.irpfPct : 0) === x ? ' selected' : '') + '>' + (x ? x + ' %' : 'Sin retención') + '</option>'; }).join('') + '</select></label></div>' +
      '<p class="msg" id="con-total"></p>' +
      '<label class="f">NIF del inquilino<small>Necesario para hacerle facturas.</small><input type="text" id="con-nif" maxlength="20" autocapitalize="characters"' + val('tenantNif') + '></label>' +
      '<label class="f">Dirección fiscal del inquilino<small>Si es distinta de la del inmueble.</small><input type="text" id="con-dirf" maxlength="160"' + val('tenantAddress') + '></label>' +
      '<label class="check"><input type="checkbox" id="con-auto"' + (c && c.autoInvoice ? ' checked' : '') + '><span><b>Hacer y enviar la factura automáticamente cada mes</b>' +
      '<small>El día que elija, la app emite la factura del mes y se la envía por correo al inquilino.</small></span></label>' +
      '<label class="f">Día del mes en que se hace la factura<input type="number" id="con-dia-fac" min="1" max="28" value="' + (c ? c.invoiceDay : 1) + '"></label>' +
      '</div></details>' +
      (nuevo ? '<label class="f">Subida del IPC para el próximo año (%)<small>Si ya la sabe. Por ejemplo 2,8. Puede dejarlo vacío y ponerla más adelante.</small>' +
        '<input type="text" id="con-ipc" inputmode="decimal" maxlength="6"></label>' +
        '<label class="f">¿Desde qué fecha se aplica la subida?<small>La renta sube sola desde la mensualidad de ese mes.</small><input type="date" id="con-ipc-fecha"></label>' : '');
  }
  var PASOS = { 1: 'Paso 1 de 2: el inmueble', 2: 'Paso 2 de 2: el inquilino', 3: 'Más datos (si quiere)' };
  function vFormPiso(id) {
    var p = id ? prop(id) : null;
    function val(k) { return p ? ' value="' + esc(p[k]) + '"' : ''; }
    var sumCheck = lv('suministros') >= 1 && (feat('suministros') || (p && p.utilities)) ? '<label class="check"><input type="checkbox" id="piso-sum"' + (p && p.utilities ? ' checked' : '') + '>' +
      '<span><b>Necesito facturas de suministros</b><small>Márquelo si el inquilino paga aparte la luz, el agua u otros gastos y quiere subirle las facturas.</small></span></label>' : '';
    if (!p) {  // inmueble nuevo: en pasos, con lo opcional al final
      return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Añadir un inmueble</h1><p class="muted" id="paso-txt">' + PASOS[1] + '</p></header>' +
        '<form id="form-piso" class="stack-lg" novalidate data-paso="1">' +
        '<div class="paso-f stack-lg" data-paso="1">' +
        '<label class="f">Nombre<small>Para reconocerlo rápido. Por ejemplo: «Piso de la playa» o «Local de la farmacia».</small><input type="text" id="piso-alias" maxlength="100"></label>' +
        '<label class="f">Dirección<input type="text" id="piso-dir" maxlength="120" placeholder="Calle, número y piso" required></label>' +
        '<button class="btn primary" type="button" data-act="paso-ir" data-v="2">Siguiente ›</button></div>' +
        '<div class="paso-f stack-lg" data-paso="2" hidden>' + camposBasicos(null, true) +
        '<button class="btn primary" type="submit">Guardar</button>' +
        '<button class="btn plain" type="button" data-act="paso-ir" data-v="3">Añadir más datos (si quiere)</button>' +
        '<button class="link-sec" type="button" data-act="paso-ir" data-v="1">‹ Volver al paso 1</button></div>' +
        '<div class="paso-f stack-lg" data-paso="3" hidden><p class="muted">Todo esto es opcional: puede rellenarlo ahora o más adelante desde la ficha del inmueble.</p>' +
        sumCheck + camposExtra(null, true) +
        '<button class="btn primary" type="submit">Guardar</button>' +
        '<button class="link-sec" type="button" data-act="paso-ir" data-v="2">‹ Volver al paso 2</button></div></form>';
    }
    return '<button class="back" data-act="volver">‹ Volver</button><header><h1>Cambiar datos</h1></header>' +
      '<form id="form-piso" class="stack-lg">' +
      '<label class="f">Nombre<small>Para reconocerlo rápido. Por ejemplo: «Piso de la playa, 2º B» o «Local de la farmacia».</small>' +
      '<input type="text" id="piso-alias" maxlength="100"' + val('alias') + '></label>' +
      '<label class="f">Dirección<input type="text" id="piso-dir" maxlength="120" placeholder="Calle, número y piso" required' + val('address') + '></label>' +
      '<label class="f">Día del mes en que paga<input type="number" id="piso-dia" inputmode="numeric" min="1" max="28" required value="' + p.dueDay + '"></label>' + sumCheck +
      '<button class="btn primary" type="submit">Guardar</button></form>';
  }
  function vFormContrato(s) {
    var p = prop(s.id), c = s.cid ? contrato(p, s.cid) : null;
    return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>' + (c ? 'Datos del inquilino' : 'Inquilino nuevo') + '</h1>' +
      '<p class="muted">' + esc(nom(p)) + '</p></header>' +
      (!c && p.cur && !p.cur.endDate ? '<p class="msg">' + esc(p.cur.tenant) + ' quedará como inquilino anterior, con fecha de salida el día antes de que entre el nuevo. Sus pagos y deudas se conservan.</p>' : '') +
      '<form id="form-contrato" class="stack-lg">' + camposContrato(c, !c) +
      '<button class="btn primary" type="submit">Guardar</button></form>' +
      (c ? (S.confirm === 'c' + c.id
        ? '<p class="err">¿Seguro que quiere quitar a ' + esc(c.tenant) + '?</p><div class="btn-row">' +
        '<button class="btn danger" data-act="quitar-contrato-si" data-id="' + p.id + '" data-cid="' + c.id + '">Sí, quitarlo</button>' +
        '<button class="btn plain" data-act="borrar-no">No, dejarlo</button></div>'
        : '<button class="btn plain" data-act="quitar-contrato" data-cid="' + c.id + '">Quitar este inquilino (si lo apuntó por error)</button>') : '');
  }
  function vFormIpc(s) {
    var p = prop(s.id), c = contrato(p, s.cid), r = c.nextRaise;
    return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Subida del IPC</h1>' +
      '<p class="muted">' + esc(nom(p)) + ' · ' + esc(c.tenant) + ' · paga ' + eur(c.rent) + ' al mes</p></header>' +
      (r ? '<p class="msg">Ya hay una subida programada del ' + String(r.pct).replace('.', ',') + ' %: pagará ' + eur(r.rent) + ' desde ' + mes(r.fromYm) + '. Si guarda otra, la sustituye.</p>' : '') +
      '<form id="form-ipc" class="stack-lg" data-renta="' + c.rent + '">' +
      '<div id="ipc-sug">' + sugerenciaIpc() + '</div>' +
      '<label class="f">Porcentaje de subida (%)<small>Por ejemplo 2,8.</small><input type="text" id="ipc-pct" inputmode="decimal" maxlength="6" required autocomplete="off"></label>' +
      '<label class="f">¿Desde qué fecha se aplica?<small>Le proponemos el aniversario del contrato, que es cuando suele tocar. La renta sube desde la mensualidad de ese mes; los anteriores no cambian.</small>' +
      '<input type="date" id="ipc-fecha" required value="' + aniversario(c) + '"></label>' +
      '<p class="msg" id="ipc-prev">Escriba el porcentaje y aquí verá la renta nueva.</p>' +
      '<button class="btn primary" type="submit">Guardar la subida</button></form>' +
      (r ? '<button class="btn plain" data-act="quitar-ipc" data-id="' + p.id + '" data-cid="' + c.id + '">Quitar la subida programada</button>' : '');
  }

  /* Próximo aniversario del contrato (a partir del mes que viene), para proponerlo como fecha de la subida. */
  function aniversario(c) {
    var a = c.startDate.split('-').map(Number), h = hoy(), d = Math.min(a[2], 28), y = h.y;
    if (y * 12 + a[1] - 1 <= h.ym) y++;
    if (c.endDate && y + '-' + (a[1] < 10 ? '0' : '') + a[1] > c.endDate.slice(0, 7)) return '';
    return y + '-' + (a[1] < 10 ? '0' : '') + a[1] + '-' + (d < 10 ? '0' : '') + d;
  }
  /* Último IPC publicado por el INE (el mismo que usa la calculadora pública). */
  function sugerenciaIpc() {
    if (!S.ipc) {
      if (!S.ipcPide) {
        S.ipcPide = true;
        fetch('/api/ipc').then(function (r) { return r.json(); }).then(function (d) {
          S.ipc = d; var el = document.getElementById('ipc-sug'); if (el) el.innerHTML = sugerenciaIpc();
        }).catch(function () { });
      }
      return '';
    }
    var u = S.ipc.months && S.ipc.months[0];
    if (!u) return '';
    var a = u.ym.split('-');
    return '<section class="card ipc-sug"><p class="muted">Último IPC publicado por el INE</p>' +
      '<p><b>' + MESES[Number(a[1]) - 1] + ' de ' + a[0] + ': ' + String(u.pct).replace('.', ',') + ' %</b></p>' +
      '<button class="btn" type="button" data-act="usar-ipc" data-v="' + u.pct + '">Usar este porcentaje</button>' +
      '<p class="muted">Mire en su contrato qué índice se aplica. En viviendas con contrato desde el 26 de mayo de 2023 puede corresponder otro índice (el IRAV): ante la duda, consulte a su asesor.</p></section>';
  }
  function previaIpc() {
    var f = document.getElementById('form-ipc'), out = document.getElementById('ipc-prev');
    if (!f || !out) return;
    var renta = Number(f.getAttribute('data-renta')), pct = leerNum(document.getElementById('ipc-pct').value), fe = document.getElementById('ipc-fecha').value;
    if (!pct) { out.textContent = 'Escriba el porcentaje y aquí verá la renta nueva.'; return; }
    var nueva = Math.round(renta * (1 + pct / 100) * 100) / 100, dif = Math.round((nueva - renta) * 100) / 100;
    out.innerHTML = 'Pagará <b>' + eur(nueva) + '</b> al mes' + (fe ? ' desde ' + mes(ymDe(fe)) : '') + ' (' + (dif >= 0 ? 'sube ' : 'baja ') + eur(Math.abs(dif)) + ').';
  }

  function vFinContrato(sc) {
    var p = prop(sc.id), c = contrato(p, sc.cid);
    return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Finalizar contrato</h1><p class="muted">' + esc(c.tenant) + ' · ' + esc(nom(p)) + '</p></header>' +
      '<p class="msg">Los meses hasta esa fecha siguen contando: lo que deba se conserva en Pendiente. Si sale a mitad de mes, ese mes se cobra por días. ' +
      'Después podrá asignar un inquilino nuevo al inmueble.</p>' +
      '<form id="form-fin" class="stack-lg"><label class="f">Último día del contrato<input type="date" id="fin-fecha" required min="' + c.startDate + '" value="' + (c.endDate || S.data.today) + '"></label>' +
      '<button class="btn primary" type="submit">Finalizar el contrato</button></form>';
  }

  /* ---------- impuestos ---------- */
  function vImpuestos() { return '<button class="back" data-act="tab" data-tab="cuenta">‹ Más</button>' + vImpuestos2(); }
  function vImpuestos2() {
    if (!feat('impuestos')) return '<header class="stack"><h1>Impuestos</h1></header>' + tarjetaMejora('impuestos');
    var h = hoy(), y = S.taxYear || h.y, q = S.taxQ == null ? Math.floor((h.m - 1) / 3) + 1 : S.taxQ, clave = y + '-' + q + '-' + S.cartera, T = S.taxData;
    S.taxYear = y; S.taxQ = q;
    if (!T || T.clave !== clave) {
      if (S.taxPide !== clave) {
        S.taxPide = clave;
        api('GET', '/api/taxes?year=' + y + '&q=' + q).then(function (r) { r.clave = clave; S.taxData = r; if (S.tab === 'impuestos' && !S.screen) render(false); })
          .catch(function (e) { S.taxPide = null; toast(e.message); });
      }
    }
    var cab = '<header class="stack"><h1>Impuestos</h1><p class="muted">Sus facturas de alquiler (ventas) y de suministros de cada periodo, para su asesor.</p></header>' +
      '<div class="grid2"><label class="f">Año<select id="tax-year">' + [h.y, h.y - 1, h.y - 2, h.y - 3].map(function (x) {
        return '<option' + (x === y ? ' selected' : '') + '>' + x + '</option>'; }).join('') + '</select></label>' +
      '<label class="f">Periodo<select id="tax-q">' + [[0, 'Todo el año'], [1, '1er trimestre'], [2, '2º trimestre'], [3, '3er trimestre'], [4, '4º trimestre']].map(function (o) {
        return '<option value="' + o[0] + '"' + (o[0] === q ? ' selected' : '') + '>' + o[1] + '</option>'; }).join('') + '</select></label></div>';
    if (!T || T.clave !== clave) return cab + '<div class="espera"><span></span></div>';
    var v = T.sales, u = T.supplies, sv = function (k) { return v.reduce(function (a, x) { return a + x[k]; }, 0) / 100; };
    var su = u.reduce(function (a, x) { return a + x.amount; }, 0) / 100;
    return cab +
      '<section class="summary"><p class="muted">Del ' + fechaC(T.from) + ' al ' + fechaC(T.to) + '</p>' +
      '<h2>Alquiler (ventas): ' + v.length + (v.length === 1 ? ' factura' : ' facturas') + '</h2>' +
      '<div class="kv"><span>Base imponible</span><b class="r">' + eur(sv('base')) + '</b></div>' +
      '<div class="kv"><span>IVA repercutido</span><b class="r">' + eur(sv('iva')) + '</b></div>' +
      '<div class="kv"><span>Retenciones de IRPF</span><b class="r">' + eur(sv('irpf')) + '</b></div>' +
      '<div class="kv"><span>Total facturado</span><b class="r">' + eur(sv('total')) + '</b></div>' +
      '<h2>Suministros: ' + u.length + (u.length === 1 ? ' factura' : ' facturas') + '</h2>' +
      '<div class="kv"><span>Importe total</span><b class="r">' + eur(su) + '</b></div></section>' +
      (v.length || u.length ? '<a class="btn primary" href="/api/taxes/zip?year=' + y + '&q=' + q + '&cartera=' + encodeURIComponent(S.cartera || '') + '" download>Descargar todo en un ZIP para el asesor</a>' +
        '<p class="muted">El ZIP lleva los PDF ordenados en carpetas (Alquiler y Suministros, por inmueble) y un resumen de cada grupo que se abre con Excel.</p>' : '') +
      '<section class="card"><h2>Facturas de alquiler</h2>' + (v.length ? v.map(function (i) {
        return '<div class="kv"><span><a target="_blank" rel="noopener" href="/factura/' + esc(i.file) + '">' + i.year + '-' + esc(i.series) + '-' + String(i.number).padStart(4, '0') + '</a> · ' + fechaC(i.issue_date) +
          '<br><span class="muted">' + esc(i.alias || i.address) + ' · ' + esc(i.tenant) + '</span></span><b class="r">' + eur(i.total / 100) + '</b></div>';
      }).join('') : '<p class="muted">Ninguna en este periodo.</p>') + '</section>' +
      '<section class="card"><h2>Facturas de suministros</h2>' + (u.length ? u.map(function (x) {
        return '<div class="kv"><span><a target="_blank" rel="noopener" href="/factura/' + esc(x.file) + '">' + esc(TIPOS[x.kind] || x.label || 'Otro') + '</a> · ' + fechaC(x.bill_date) +
          '<br><span class="muted">' + esc(x.alias || x.address) + ' · ' + esc(x.tenant) + '</span></span><b class="r">' + eur(x.amount / 100) + '</b></div>';
      }).join('') : '<p class="muted">Ninguna en este periodo.</p>') + '</section>';
  }

  /* ---------- facturas de suministros ---------- */
  function waFactura(u) {
    var p = prop(u.propertyId), c = contrato(p, u.contractId);
    var t = plantilla('suministro_movil', Object.assign(varsInq(p, c), { tipo: tipo(u).toLowerCase(), fecha: fechaC(u.billDate), importe: eur(u.amount), enlace: base() + u.url }));
    var txt = t.body, asunto = t.subject;
    return {
      txt: txt, c: c, href: 'https://wa.me/' + telLimpio(c.phone) + '?text=' + encodeURIComponent(txt),
      mail: 'mailto:' + encodeURIComponent(c.email || '') + '?subject=' + encodeURIComponent(asunto) + '&body=' + encodeURIComponent(txt)
    };
  }
  /* Botones para enviar una factura: WhatsApp, correo y el archivo de verdad (menú de compartir del móvil). */
  function botonesEnvio(u, fuerte) {
    var w = waFactura(u);
    var directo = S.data.mailReady && w.c.email;
    return '<div class="btn-row"><a class="btn' + (fuerte ? ' good' : '') + '" target="_blank" rel="noopener" href="' + esc(w.href) + '" data-act="enviada" data-id="' + u.id + '">WhatsApp</a>' +
      (directo ? '<button class="btn' + (fuerte && !u.emailSentAt ? ' good' : '') + '" data-act="mail-auto" data-id="' + u.id + '">' + (u.emailSentAt ? 'Reenviar correo' : 'Correo') + '</button>'
        : '<a class="btn' + (fuerte ? ' good' : '') + '" href="' + esc(w.mail) + '" data-act="enviada" data-id="' + u.id + '">Correo</a>') + '</div>' +
      (navigator.share && navigator.canShare ? '<button class="btn" data-act="compartir-pdf" data-id="' + u.id + '">Enviar el PDF como archivo</button>' : '');
  }
  function resumenFacturas(us) {
    var y = String(hoy().y), anio = us.filter(function (u) { return u.billDate.slice(0, 4) === y; });
    return {
      pend: suma(us.filter(function (u) { return !u.paidOn && !u.agreementId; }), 'amount'),
      acuerdo: suma(us.filter(function (u) { return !u.paidOn && u.agreementId; }), 'amount'),
      anio: suma(anio, 'amount'), pagado: suma(anio.filter(function (u) { return u.paidOn; }), 'amount'), n: anio.length,
      tipos: anio.reduce(function (acc, u) { var t = tipo(u); acc[t] = (acc[t] || 0) + u.amount; return acc; }, {})
    };
  }
  function tarjetaMejora(m) {
    var id = planParaMotivo(m);
    return '<section class="card mejora"><h2>' + MOTIVOS[m][0] + '</h2><p>' + MOTIVOS[m][1](S.data.plan) + '</p>' +
      (id ? '<p class="muted">Incluido en el plan ' + esc(nomPlan(id)) + '.</p>' : '') +
      '<button class="btn primary" data-act="mejorar" data-v="' + m + '">Ver planes</button></section>';
  }
  function vFacturas() {
    if (!feat('suministros') && !S.data.utilities.length) return '<header class="stack"><h1>Suministros</h1></header>' + tarjetaMejora('suministros');
    var conSum = S.data.properties.filter(function (p) { return p.utilities; }), edit = can('suministros'), cobra = cobraSum(), y = hoy().y;
    if (S.facProp && !prop(S.facProp)) S.facProp = 0;
    var us = S.data.utilities.filter(function (u) { return !S.facProp || u.propertyId === S.facProp; });
    var pend = us.filter(function (u) { return !u.paidOn; }), hechas = us.filter(function (u) { return u.paidOn; });
    function item(u) {
      var p = prop(u.propertyId), w = waFactura(u);
      var ac = u.agreementId ? S.ags[u.agreementId] : null;
      if (u.agreementId) {
        return '<article class="card"><p><span class="pill deal">En acuerdo de pago</span></p><h2>' + esc(tipo(u)) + ' · ' + eur(u.amount) + '</h2>' +
          '<p class="muted">' + esc(nom(p)) + ' · ' + esc(w.c.tenant) + ' · factura del ' + fechaC(u.billDate) + '</p>' +
          '<div class="btn-row"><a class="btn" target="_blank" rel="noopener" href="' + u.url + '">Ver el PDF</a>' +
          (ac ? '<button class="btn" data-act="acuerdo" data-id="' + p.id + '" data-aid="' + ac.id + '">Ver el acuerdo</button>' : '<span></span>') + '</div></article>';
      }
      return '<article class="card"><p><span class="pill ' + (u.paidOn ? 'ok' : 'bad') + '">' + (u.paidOn ? 'Cobrada el ' + fecha(u.paidOn) + (FORMAS[u.paidMethod] ? ' ' + FORMAS[u.paidMethod] : '') : 'Pendiente de cobro') + '</span> ' +
        (u.paidOn ? '' : u.emailSentAt ? '<span class="pill ok">Correo enviado el ' + fecha(u.emailSentAt) + '</span>'
          : '<span class="pill ' + (u.sentAt ? 'ok' : 'warn') + '">' + (u.sentAt ? 'Enviada el ' + fecha(u.sentAt) : 'Sin enviar') + '</span>') +
        (!u.paidOn && u.emailError && !u.emailSentAt ? ' <span class="pill bad">Correo no enviado</span>' : '') + '</p>' +
        '<h2>' + esc(tipo(u)) + ' · ' + eur(u.amount) + '</h2><p class="muted">' + esc(nom(p)) + ' · ' + esc(w.c.tenant) + ' · factura del ' + fechaC(u.billDate) + '</p>' +
        (!u.paidOn && u.emailError && !u.emailSentAt ? '<p class="err">' + esc(u.emailError) + '</p>' : '') +
        (u.paidOn || !cobra ? '' : S.envio === u.id
          ? '<div class="envio"><p><b>¿Cómo se la envía?</b></p>' + botonesEnvio(u, true) + '<button class="link-sec" data-act="envio" data-id="0">Cancelar</button></div>'
          : '<button class="btn' + (u.sentAt || u.emailSentAt ? ' plain' : ' primary') + '" data-act="envio" data-id="' + u.id + '">' + (u.sentAt || u.emailSentAt ? 'Enviarla otra vez' : 'Enviar al inquilino') + '</button>') +
        (cobra && !u.paidOn ? '<button class="btn good" data-act="factura-pagada" data-id="' + u.id + '">' + ICON.ok + ' Ha pagado</button>' : '') +
        '<div class="links"><a class="link-sec" target="_blank" rel="noopener" href="' + u.url + '">Ver el PDF</a>' +
        (cobra && u.paidOn ? '<button class="link-sec" data-act="factura-impagada" data-id="' + u.id + '">Quitar el cobro</button>' : '') +
        (edit && S.confirm !== 'u' + u.id ? '<button class="link-del" data-act="borrar-factura" data-id="' + u.id + '">Borrar la factura</button>' : '') + '</div>' +
        (edit ? (S.confirm === 'u' + u.id
          ? '<p class="err">¿Seguro que quiere borrar esta factura?</p><div class="btn-row"><button class="btn danger" data-act="borrar-factura-si" data-id="' + u.id + '">Sí, borrarla</button>' +
          '<button class="btn plain" data-act="borrar-no">No, dejarla</button></div>'
          : '') : '') + '</article>';
    }
    var h = '<header class="stack"><h1>Suministros</h1><p class="muted">Facturas de luz, agua y otros gastos que paga el inquilino.</p></header>';
    if (!conSum.length) {
      return h + '<section class="card"><h2>Ningún inmueble las tiene activadas</h2><p>Para subir facturas, abra el inmueble, pulse «Cambiar estos datos» y marque «Necesito facturas de suministros».</p></section>';
    }
    h += (edit ? '<button class="btn primary" data-act="nueva-factura" data-id="' + (S.facProp || '') + '">+ Subir una factura</button>' : '') +
      '<label class="f">Ver facturas de<select id="fac-filtro"><option value="0">Todos los inmuebles</option>' + conSum.map(function (p) {
        return '<option value="' + p.id + '"' + (p.id === S.facProp ? ' selected' : '') + '>' + esc(nom(p)) + '</option>';
      }).join('') + '</select></label>';
    if (S.facProp) {
      var r = resumenFacturas(us);
      h += '<section class="card"><h2>' + esc(nom(prop(S.facProp))) + '</h2>' +
        '<div class="kv"><span>Pendiente de cobrar</span><b class="r' + (r.pend ? ' red' : '') + '">' + eur(r.pend) + '</b></div>' +
        (r.acuerdo ? '<div class="kv"><span>En acuerdo de pago</span><b class="r">' + eur(r.acuerdo) + '</b></div>' : '') +
        '<div class="kv"><span>Facturas de ' + y + '</span><b class="r">' + r.n + ' · ' + eur(r.anio) + '</b></div>' +
        Object.keys(r.tipos).map(function (t) { return '<div class="kv"><span>· ' + esc(t) + '</span><b class="r">' + eur(r.tipos[t]) + '</b></div>'; }).join('') +
        '<div class="kv"><span>Cobrado de ' + y + '</span><b class="r">' + eur(r.pagado) + '</b></div></section>';
    } else {
      h += '<section class="card"><h2>Por inmueble</h2>' + conSum.map(function (p) {
        var r = resumenFacturas(S.data.utilities.filter(function (u) { return u.propertyId === p.id; }));
        return '<button class="kv link" data-act="fac-prop" data-id="' + p.id + '"><span><b>' + esc(nom(p)) + '</b><br><span class="muted">' + y + ': ' + eur(r.anio) + ' · cobrado ' + eur(r.pagado) + '</span></span>' +
          '<span class="pill ' + (r.pend ? 'bad' : 'ok') + '">' + (r.pend ? 'Debe ' + eur(r.pend) : 'Al día') + '</span></button>';
      }).join('') + '</section>';
    }
    return h + '<section class="stack"><h2>Pendientes de cobro (' + pend.length + ')</h2>' + (pend.length ? pend.map(item).join('') : '<p class="muted">No hay facturas pendientes.</p>') + '</section>' +
      (hechas.length ? '<section class="stack"><h2>Cobradas (' + hechas.length + ')</h2>' + hechas.slice(0, 30).map(item).join('') + '</section>' : '');
  }
  function vDoc() {
    if (S.doc) return '<div class="kv"><span><b>' + esc(S.doc.name) + '</b><br><span class="muted">PDF</span></span><button class="btn mini plain" type="button" data-act="doc-quitar">Quitar</button></div>';
    return S.pages.map(function (pg, i) {
      return '<div class="kv"><span class="pg"><img src="' + pg.url + '" alt=""><b>Página ' + (i + 1) + '</b></span>' +
        '<button class="btn mini plain" type="button" data-act="pagina-quitar" data-i="' + i + '">Quitar</button></div>';
    }).join('');
  }
  /* Subida de una factura en dos pasos: 1) el documento, 2) los datos (leídos con IA si está configurada), con el documento a la vista. */
  function vNuevaFactura() {
    var F = S.fac, ps = S.data.properties.filter(function (p) { return p.utilities; }), c = F.campos;
    if (F.paso === 'leyendo') {
      return '<header class="stack"><h1>Leyendo la factura…</h1><p class="muted">La IA está sacando el importe, la fecha y el tipo. Tarda unos segundos.</p></header>' +
        '<div class="espera" role="status"><span></span></div>';
    }
    if (F.paso === 'doc') {
      return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Subir una factura</h1><p class="muted">Paso 1 de 2: el documento</p></header>' +
        '<section class="card"><p class="muted">Elija el PDF de la factura o, si la tiene en papel, hágale una foto (una por página).</p>' +
        '<div id="doc-lista">' + vDoc() + '</div>' +
        '<label class="btn primary">Elegir el PDF<input type="file" id="fac-archivo" accept="application/pdf,.pdf,image/*" multiple hidden></label>' +
        '<label class="btn">' + (S.pages.length ? 'Hacer foto de otra página' : 'Hacer una foto') + '<input type="file" id="fac-foto" accept="image/*" capture="environment" hidden></label></section>' +
        '<button class="btn primary" data-act="fac-siguiente">Siguiente' + (S.data.aiReady ? ': leer los datos' : '') + ' ›</button>';
    }
    return '<button class="back" data-act="fac-atras">‹ Volver</button><header class="stack"><h1>Subir una factura</h1><p class="muted">Paso 2 de 2: los datos</p></header>' +
      (F.ia ? '<p class="msg">Datos leídos con ' + esc(F.ia.provider) + (F.ia.company ? ' · ' + esc(F.ia.company) : '') + (F.ia.period ? ' · periodo ' + esc(F.ia.period) : '') +
        '. <b>Revíselos con la factura antes de guardar.</b></p>' : '') +
      (F.iaError ? '<p class="err">No se ha podido leer con IA: ' + esc(F.iaError) + ' Rellene los datos a mano.</p>' : '') +
      '<div class="fac-grid"><details class="visor card"' + (window.innerWidth >= 900 ? ' open' : '') + '><summary>Ver la factura</summary><div id="visor"><p class="muted">Cargando…</p></div></details>' +
      '<form id="form-factura" class="stack-lg">' +
      '<label class="f">¿De qué inmueble es?' + (F.ia && F.ia.address ? '<small>Dirección en la factura: ' + esc(F.ia.address) + '</small>' : '') + '<select id="fac-piso">' + ps.map(function (p) {
        return '<option value="' + p.id + '"' + (p.id === c.propertyId ? ' selected' : '') + '>' + esc(nom(p)) + '</option>';
      }).join('') + '</select></label>' +
      '<label class="f">¿De qué es?<select id="fac-tipo">' + [['luz', 'Luz'], ['agua', 'Agua'], ['otro', 'Otro']].map(function (o) {
        return '<option value="' + o[0] + '"' + (c.kind === o[0] ? ' selected' : '') + '>' + o[1] + '</option>';
      }).join('') + '</select></label>' +
      '<label class="f" id="fac-otro-caja"' + (c.kind === 'otro' ? '' : ' hidden') + '>Escriba de qué es<small>Por ejemplo: gas, comunidad, basuras.</small><input type="text" id="fac-otro" maxlength="40" value="' + esc(c.label || '') + '"></label>' +
      '<label class="f">Importe total (€)<input type="text" id="fac-importe" inputmode="decimal" autocomplete="off" required value="' + numES(c.amount || '') + '"></label>' +
      '<label class="f">Fecha de la factura<small>Se le apunta al inquilino que estaba en el inmueble ese día.</small>' +
      '<input type="date" id="fac-fecha" required value="' + (c.billDate || S.data.today) + '"></label>' +
      (S.data.mailReady ? '<label class="check"><input type="checkbox" id="fac-mail"' + (c.mail === false ? '' : ' checked') + '><span><b>Enviarla por correo al inquilino al guardar</b>' +
        '<small>Con el PDF adjunto. Solo si tiene apuntado su correo.</small></span></label>' : '') +
      '<button class="btn primary" type="submit">Guardar la factura</button></form></div>';
  }
  /* Guarda lo escrito en el paso 2 para no perderlo al ir atrás. */
  function guardarCampos() {
    var g = function (i) { var el = document.getElementById(i); return el ? el.value : undefined; };
    if (!document.getElementById('form-factura')) return;
    S.fac.campos = { propertyId: Number(g('fac-piso')), kind: g('fac-tipo'), label: g('fac-otro'), amount: g('fac-importe'), billDate: g('fac-fecha'),
      mail: document.getElementById('fac-mail') ? document.getElementById('fac-mail').checked : undefined };
  }
  /* Muestra la factura: las fotos tal cual; el PDF con PDF.js (funciona también en los móviles que no abren PDF dentro de la página). */
  function mostrarVisor() {
    var box = document.getElementById('visor');
    if (!box || !S.fac) return;
    if (S.pages.length) {
      box.innerHTML = S.pages.map(function (pg, i) { return '<img src="' + pg.url + '" alt="Página ' + (i + 1) + '">'; }).join('');
      return;
    }
    var abrir = '<a class="btn plain" target="_blank" rel="noopener" href="' + S.fac.url + '">Abrir la factura en otra pestaña</a>';
    import('/vendor/pdfjs/pdf.min.mjs').then(function (pdfjs) {
      pdfjs.GlobalWorkerOptions.workerSrc = '/vendor/pdfjs/pdf.worker.min.mjs';
      return pdfjs.getDocument({ data: bytesDeB64(S.fac.b64) }).promise;
    }).then(function (pdf) {
      if (!document.body.contains(box)) return;
      box.innerHTML = '';
      var ancho = Math.max(280, box.clientWidth || 320), cadena = Promise.resolve();
      for (var n = 1; n <= Math.min(pdf.numPages, 10); n++) {
        (function (n) {
          cadena = cadena.then(function () { return pdf.getPage(n); }).then(function (page) {
            var v1 = page.getViewport({ scale: 1 }), escala = ancho / v1.width * (window.devicePixelRatio || 1);
            var vp = page.getViewport({ scale: escala }), cv = document.createElement('canvas');
            cv.width = vp.width; cv.height = vp.height; box.appendChild(cv);
            return page.render({ canvasContext: cv.getContext('2d'), viewport: vp }).promise;
          });
        })(n);
      }
      return cadena.then(function () { box.insertAdjacentHTML('beforeend', abrir); });
    }).catch(function () { box.innerHTML = '<p class="muted">No se puede mostrar aquí.</p>' + abrir; });
  }
  function vFacturaOk(s) {
    var u = S.data.utilities.filter(function (x) { return x.id === s.uid; })[0];
    if (!u) return vFacturas();
    var w = waFactura(u);
    return '<button class="back" data-act="volver">‹ Volver a Facturas</button><header class="stack"><h1>Factura guardada</h1>' +
      '<p>Queda anotada como <b>pendiente de pago</b> por ' + esc(w.c.tenant) + ': ' + esc(tipo(u).toLowerCase()) + ', ' + eur(u.amount) + '.</p></header>' +
      (u.emailSentAt ? '<section class="status-card ok"><span class="dot">' + ICON.ok + '</span><div><p class="lbl">Enviada por correo</p><p>A ' + esc(w.c.email) + ', con el PDF adjunto.</p></div></section>' : '') +
      (u.emailError && !u.emailSentAt ? '<p class="err">El correo no se ha podido enviar: ' + esc(u.emailError) + '</p>' : '') +
      '<h2>' + (u.emailSentAt ? 'Enviarla también por otra vía' : 'Envíesela a ' + esc(w.c.tenant.split(' ')[0])) + '</h2>' +
      (w.c.phone ? '' : '<p class="msg">No tiene apuntado su teléfono: WhatsApp le pedirá que elija a quién enviarla.</p>') +
      (w.c.email ? '' : '<p class="msg">No tiene apuntado su correo: puede añadirlo en la ficha del inmueble, en «Inquilinos».</p>') +
      botonesEnvio(u, true) +
      '<p class="muted">' + (S.data.mailReady && w.c.email ? '«Correo» la envía directamente desde la app, con el PDF adjunto. WhatsApp abre el mensaje ya escrito, con un enlace a la factura.'
        : 'WhatsApp y Correo abren el mensaje ya escrito, con un enlace a la factura.') + ' «Enviar el PDF como archivo» adjunta el documento: elija WhatsApp o su correo en el menú que aparece.</p>' +
      '<p class="msg">' + esc(w.txt) + '</p>' +
      '<a class="btn plain" target="_blank" rel="noopener" href="' + u.url + '">Ver el PDF</a>';
  }

  /* ---------- acuerdos de pago ---------- */
  function vNuevoAcuerdo(sc) {
    var p = prop(sc.id), c = contrato(p, sc.cid), h = hoy();
    var d = deuda(p).filter(function (mo) { return mo.c === c && mo.ym < h.ym; }), u = sinPagar(p.id).filter(function (x) { return x.contractId === c.id; });
    var total = suma(d, 'falta') + suma(u, 'amount'), actual = deuda(p).filter(function (mo) { return mo.c === c && mo.ym === h.ym; })[0];
    if (!cent(total)) return '<button class="back" data-act="volver">‹ Volver</button><p class="msg">' + esc(c.tenant) + ' no tiene deudas pendientes.</p>';
    return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Acuerdo de pago</h1>' +
      '<p class="muted">' + esc(c.tenant) + ' · ' + esc(nom(p)) + '</p></header>' +
      '<section class="card"><h2>Lo que debe hoy: ' + eur(total) + '</h2>' +
      d.map(function (mo) { return '<div class="kv"><span>Alquiler de ' + mes(mo.ym) + (mo.paid ? ' (lo que falta)' : '') + '</span><b class="r">' + eur(mo.falta) + '</b></div>'; }).join('') +
      u.map(function (x) { return '<div class="kv"><span>Factura de ' + esc(tipo(x).toLowerCase()) + ' del ' + fechaC(x.billDate) + '</span><b class="r">' + eur(x.amount) + '</b></div>'; }).join('') +
      '<p class="muted">Todo esto pasa al acuerdo y deja de aparecer suelto en Pendiente.' +
      (actual ? ' La renta de ' + mes(h.ym) + ' (' + eur(actual.falta) + ') no entra: se cobra aparte, como siempre.' : '') + '</p></section>' +
      '<form id="form-acuerdo" class="stack-lg">' +
      '<label class="f">Deuda que se paga con el acuerdo (€)<small>Normalmente lo que debe. Puede cambiarlo si han acordado otra cantidad.</small>' +
      '<input type="text" id="ac-total" inputmode="decimal" autocomplete="off" required value="' + numES(cent(total) / 100) + '"></label>' +
      '<label class="f">¿Cuánto pagará al mes en total? (€)<small>' + (vive(c, h.ym + 1) || vive(c, h.ym)
        ? 'Incluida la renta. Lo que pase de la renta va a la deuda.' : esc(c.tenant.split(' ')[0]) + ' ya no vive aquí: todo lo que pague va a la deuda.') + '</small>' +
      '<input type="text" id="ac-mensual" inputmode="decimal" autocomplete="off" required></label>' +
      '<label class="f">¿Desde qué mes?<select id="ac-inicio"><option value="' + h.ym + '">' + mes(h.ym, true) + ' (este mes)</option>' +
      '<option value="' + (h.ym + 1) + '">' + mes(h.ym + 1, true) + ' (el que viene)</option></select></label>' +
      '<p class="msg" id="ac-prev">Escriba cuánto pagará al mes y aquí verá cuánto va a la deuda y cuándo termina.</p>' +
      '<label class="f">Notas (si quiere)<textarea id="ac-nota" maxlength="300" placeholder="Por ejemplo: lo hablamos por teléfono el día 20"></textarea></label>' +
      '<button class="btn primary" type="submit">Guardar el acuerdo</button></form>';
  }
  /* Vista previa del acuerdo mientras se escribe. */
  function previa() {
    var el = document.getElementById('ac-prev'); if (!el || !S.screen) return;
    var c = contrato(prop(S.screen.id), S.screen.cid), start = Number(document.getElementById('ac-inicio').value);
    var total = cent(leerNum(document.getElementById('ac-total').value)), mensual = cent(leerNum(document.getElementById('ac-mensual').value));
    var renta = cent(rentaEn(c, start)), extra = mensual - renta;
    if (!total || !mensual) { el.textContent = 'Escriba cuánto pagará al mes y aquí verá cuánto va a la deuda y cuándo termina.'; return; }
    if (extra <= 0) { el.textContent = 'Tiene que ser más que la renta (' + eur(renta / 100) + ') para que la deuda vaya bajando.'; return; }
    var n = Math.ceil(total / extra), ultima = total - (n - 1) * extra;
    el.innerHTML = 'Cada mes: ' + (renta ? eur(renta / 100) + ' de renta + ' : '') + '<b>' + eur(extra / 100) + ' para la deuda</b>.<br>' +
      'Terminará de pagarla en <b>' + mes(start + n - 1) + '</b> (' + nMeses(n) + ')' + (ultima !== extra ? '; la última cuota será de ' + eur(ultima / 100) : '') + '.';
  }
  function textoAcuerdo(a) {
    var e = estAc(a), renta = rentaEn(a.c, a.startYm);
    return plantilla('acuerdo', Object.assign(varsInq(a.p, a.c), {
      deuda_total: eur(a.total), cuota: eur(a.extra), con_renta: renta ? ' además de la renta (' + eur(renta + a.extra) + ' en total cada mes)' : '',
      desde: mes(a.startYm), hasta: mes(e.endYm), pagado: eur(e.paid), queda: eur(e.left),
      situacion: e.paid ? ' Lleva pagados ' + eur(e.paid) + ' y quedan ' + eur(e.left) + '.' : ''
    })).body;
  }
  function vAcuerdo(sc) {
    var a = S.ags[sc.aid];
    if (!a) return vInicio();
    var e = estAc(a), renta = rentaEn(a.c, a.startYm), edit = can('acuerdos'), tel = telLimpio(a.c.phone);
    var meses = a.p.months.filter(function (mo) { return mo.agreementId === a.id; });
    var facts = S.data.utilities.filter(function (u) { return u.agreementId === a.id; });
    var h = '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Acuerdo de pago</h1>' +
      '<p class="muted">' + esc(a.c.tenant) + ' · ' + esc(nom(a.p)) + '</p></header>' +
      '<section class="status-card ' + e.k + '"><span class="dot">' + ICON[e.k === 'warn' ? 'warn' : e.k] + '</span><div><p class="lbl">' + esc(e.label) + '</p>' +
      '<p>Pagado ' + eur(e.paid) + ' de ' + eur(a.total) + '</p></div></section>' +
      '<div class="bar"><span style="width:' + Math.round(e.paid / a.total * 100) + '%"></span></div>';
    if (edit && !e.done) {
      h += '<form id="form-abono" class="card stack"><h2>Anotar un pago del acuerdo</h2>' +
        '<label class="f">Cantidad (€)<small>Solo la parte de la deuda. La renta del mes se anota aparte, en Pagos.</small>' +
        '<input type="text" id="ab-importe" inputmode="decimal" autocomplete="off" required value="' + numES(cent(e.thisMonth || Math.min(a.extra, e.left)) / 100) + '"></label>' +
        '<label class="f">Fecha<input type="date" id="ab-fecha" required value="' + S.data.today + '"></label>' +
        '<button class="btn good" type="submit">' + ICON.ok + ' Ha pagado</button></form>';
    }
    h += '<section class="card"><h2>Condiciones</h2>' +
      '<div class="kv"><span>Deuda del acuerdo</span><b class="r">' + eur(a.total) + '</b></div>' +
      '<div class="kv"><span>Cuota para la deuda</span><b class="r">' + eur(a.extra) + ' al mes</b></div>' +
      (renta ? '<div class="kv"><span>Paga al mes en total</span><b class="r">' + eur(renta + a.extra) + '</b></div>' : '') +
      '<div class="kv"><span>Desde</span><b class="r">' + mes(a.startYm, true) + '</b></div>' +
      '<div class="kv"><span>Hasta</span><b class="r">' + mes(e.endYm, true) + ' (' + nMeses(e.cuotas) + ')</b></div>' +
      '<div class="kv"><span>Queda por pagar</span><b class="r">' + eur(e.left) + '</b></div>' +
      (a.note ? '<p class="msg">' + esc(a.note) + '</p>' : '') + '</section>' +
      '<section class="card"><h2>Pagos del acuerdo</h2>' + (a.payments.length ? a.payments.slice().reverse().map(function (x) {
        return '<div class="kv"><span><b>' + eur(x.amount) + '</b><br><span class="muted">' + fecha(x.paidOn) + '</span></span>' +
          (edit ? '<button class="btn mini plain" data-act="quitar-abono" data-aid="' + a.id + '" data-pid="' + x.id + '">Quitar</button>' : '') + '</div>';
      }).join('') : '<p class="muted">Todavía no ha pagado ninguna cuota.</p>') + '</section>' +
      '<section class="card"><h2>Qué deuda incluye</h2>' +
      meses.map(function (mo) { return '<div class="kv"><span>Alquiler de ' + mes(mo.ym) + '</span><b class="r">' + eur(mo.rent) + '</b></div>'; }).join('') +
      facts.map(function (u) { return '<div class="kv"><span>Factura de ' + esc(tipo(u).toLowerCase()) + ' del ' + fechaC(u.billDate) + '</span><b class="r">' + eur(u.amount) + '</b></div>'; }).join('') +
      '</section>';
    if (!e.done && can('contactar')) {
      h += '<a class="btn" target="_blank" rel="noopener" href="https://wa.me/' + tel + '?text=' + encodeURIComponent(textoAcuerdo(a)) + '">Enviar el acuerdo por WhatsApp</a>';
    }
    if (edit && !e.done) {
      h += a.brokenAt ? '<button class="btn" data-act="acuerdo-activo" data-aid="' + a.id + '">Volver a darlo por bueno</button>'
        : '<button class="btn plain" data-act="acuerdo-roto" data-aid="' + a.id + '">Marcar como no cumplido</button>';
    }
    if (edit && !a.payments.length) {
      h += S.confirm === 'a' + a.id
        ? '<p class="err">¿Seguro? La deuda vuelve a aparecer suelta en Pendiente.</p><div class="btn-row">' +
        '<button class="btn danger" data-act="anular-acuerdo-si" data-id="' + a.p.id + '" data-aid="' + a.id + '">Sí, anularlo</button><button class="btn plain" data-act="borrar-no">No</button></div>'
        : '<button class="btn plain" data-act="anular-acuerdo" data-aid="' + a.id + '">Anular el acuerdo (si se apuntó por error)</button>';
    }
    return h;
  }
  function vImporte(sc) {
    var p = prop(sc.id), ms = p.months.filter(function (mo) { return !mo.agreementId; }).slice(-12).reverse();
    return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>Corregir el importe de un mes</h1>' +
      '<p class="muted">' + esc(nom(p)) + '</p></header>' +
      '<p class="msg">Cuando alguien entra o sale a mitad de mes, la app reparte la renta por días. Aquí puede poner otra cantidad si lo han acordado así.</p>' +
      '<form id="form-importe" class="stack-lg"><label class="f">¿Qué mes?<select id="imp-mes">' + ms.map(function (mo) {
        return '<option value="' + mo.c.id + ':' + mo.ym + '">' + mes(mo.ym, true) + ' · ' + esc(mo.c.tenant) + ' · ' + eur(mo.rent) + (mo.days ? ' (' + dias(mo.days) + ')' : '') + '</option>';
      }).join('') + '</select></label>' +
      '<label class="f">Importe nuevo (€)<small>Déjelo vacío para volver al importe que calcula la app.</small>' +
      '<input type="text" id="imp-importe" inputmode="decimal" autocomplete="off"></label>' +
      '<button class="btn primary" type="submit">Guardar</button></form>';
  }

  /* ---------- cuenta ---------- */
  /* «Más»: lista corta de opciones; cada una abre su pantalla. */
  function seccionesCuenta() {
    var d = S.data, pl = d.plan, out = [];
    var plan = !esGestoria() && !esAsesor() && esPropietario() && !d.managedBy, h;
    if (plan) out.push({ id: 'plan', t: 'Mi plan', s: pl.name + (pl.trialUntil ? ' · prueba hasta el ' + fecha(pl.trialUntil) : ''), h: '<section class="card"><h2>Mi plan: ' + esc(pl.name) + '</h2>' +
        '<div class="kv"><span>Inmuebles</span><b class="r">' + d.properties.length + (pl.maxProperties == null ? ' (sin límite)' : ' de ' + pl.maxProperties) + '</b></div>' +
        '<div class="kv"><span>Personas que me ayudan</span><b class="r">' + (d.helpers.length + d.invites.length) + (pl.maxHelpers == null ? ' (sin límite)' : ' de ' + pl.maxHelpers) + '</b></div>' +
        (pl.trialUntil ? '<p class="msg">Está probando gratis el plan ' + esc(pl.name) + ' hasta el ' + fecha(pl.trialUntil) + '. Después pasará al plan ' + esc(pl.ownPlan) + ' sin perder nada.</p>' : '') +
        (d.planRequest ? '<p class="muted">Ha pedido el plan ' + esc(nomPlan(d.planRequest.planId)) + '. Kobro se pondrá en contacto con usted.</p>' : '') +
        (d.user.isAdmin ? '' : '<button class="btn" data-act="mejorar">Ver los planes</button>') + '</section>' });
    if (plan && !d.readOnly) out.push({ id: 'ayuda', t: 'Personas que me ayudan', s: (d.helpers.length + d.invites.length) ? (d.helpers.length + d.invites.length) + ' ' + ((d.helpers.length + d.invites.length) === 1 ? 'persona' : 'personas') : 'Un hijo, su gestor…', h: '<section class="card"><h2>Personas que me ayudan</h2>' +
        (d.helpers.length || d.invites.length ? '' : '<p class="muted">Añada a un hijo o a su gestor y elija qué apartados ve cada uno: por ejemplo, uno revisa los pagos y otro sube las facturas. Le llegará un correo para crear su contraseña.</p>') +
        d.helpers.map(function (a) {
          return '<div class="sub"><p><b>' + esc(a.name) + '</b></p><p class="muted">' + esc(resumen(a.perms)) + '</p>' +
            '<div class="btn-row"><button class="btn mini" data-act="permisos" data-uid="' + a.userId + '">Cambiar permisos</button>' +
            '<button class="btn mini plain" data-act="quitar-ayuda" data-id="' + a.userId + '">Quitar</button></div></div>';
        }).join('') +
        d.invites.map(function (i) {
          return '<div class="sub"><p><b>' + esc(i.name) + '</b> <span class="pill ' + (i.expired ? 'bad">Invitación caducada' : 'warn">Invitación enviada') + '</span></p>' +
            '<p class="muted">' + (i.email ? esc(i.email) + '<br>' : '') + esc(resumen(i.perms)) + '</p>' +
            '<div class="btn-row">' + (i.email ? '<button class="btn mini" data-act="reenviar-invitacion" data-code="' + esc(i.code) + '">Reenviar correo</button>' : '<span></span>') +
            '<button class="btn mini plain" data-act="quitar-invitacion" data-code="' + esc(i.code) + '">Anular</button></div></div>';
        }).join('') +
        '<button class="btn" data-act="ir" data-screen="invitar">+ Añadir una persona</button></section>' });
    if (d.carteras.length > 1 && !esGestoria()) {
      h = '';
      h += '<section class="card"><h2>¿Qué alquileres quiere ver?</h2>' + d.carteras.map(function (c) {
        var on = c.ownerId === d.cartera.ownerId;
        return '<button class="btn' + (on ? ' primary' : '') + '" data-act="cartera" data-id="' + c.ownerId + '">' +
          (c.role === 'owner' ? 'Los míos' : 'Los de ' + esc(c.name)) + '</button>';
      }).join('') + '</section>';
      out.push({ id: 'carteras', t: '¿Qué alquileres quiere ver?', s: d.cartera.role === 'owner' ? 'Los míos' : 'Los de ' + d.cartera.ownerName, h: h });
    }
    h = '';
    h += '<section class="card"><h2>Tamaño del texto</h2><p class="muted">Se guarda en su cuenta: lo verá igual en todos sus dispositivos.</p>' +
      '<div class="seg seg4">' + ESCALAS.map(function (x, i) {
        return '<button data-act="fs-set" data-v="' + x + '" aria-pressed="' + (S.fs === x) + '" style="font-size:' + (0.8 + i * 0.12) + 'rem">' + NOMBRES_TAM[i] + '</button>';
      }).join('') + '</div></section>';
    out.push({ id: 'texto', t: 'Tamaño del texto', s: NOMBRES_TAM[Math.max(0, ESCALAS.indexOf(S.fs))], h: h });
    h = '';
    if (esPropietario() && d.fiscal && !esGestoria() && !esAsesor() && !d.readOnly) {
      h += '<section class="card"><h2>Datos para las facturas</h2><p class="muted">Aparecen como emisor en las facturas de alquiler. Las facturas se numeran por año: ' + d.today.slice(0, 4) + '-' + esc(d.fiscal.series) + '-0001, 0002…</p>' +
        '<form id="form-fiscal" class="stack">' +
        '<label class="f">Nombre o razón social<input type="text" id="fis-nombre" maxlength="100" value="' + esc(d.fiscal.name) + '"></label>' +
        '<label class="f">NIF<input type="text" id="fis-nif" maxlength="20" autocapitalize="characters" value="' + esc(d.fiscal.nif) + '"></label>' +
        (function () {
          var F = d.fiscal, campo = function (id, k, lbl, max, extra) {
            return '<label class="f">' + lbl + '<input type="' + (extra || 'text') + '" id="fis-' + id + '" maxlength="' + max + '" value="' + esc(F[k] || '') + '"' +
              (id === 'cp' ? ' inputmode="numeric"' : id === 'iban' ? ' autocapitalize="characters"' : '') + '></label>';
          };
          return '<div class="grid2">' + campo('calle', 'street', 'Calle', 120) + campo('num', 'number', 'Número, piso, puerta', 20) + '</div>' +
            '<div class="grid2">' + campo('cp', 'zip', 'Código postal', 10) + campo('pob', 'town', 'Población', 80) + '</div>' +
            '<div class="grid2">' + campo('mun', 'city', 'Municipio', 80) + campo('prov', 'province', 'Provincia', 60) + '</div>' +
            '<div class="grid2">' + campo('tel', 'phone', 'Teléfono', 30, 'tel') + campo('mail', 'email', 'Correo', 120, 'email') + '</div>' +
            '<label class="f">Número de cuenta (IBAN)<small>Aparece en las facturas para que le paguen por transferencia.</small>' +
            '<input type="text" id="fis-iban" maxlength="34" autocapitalize="characters" placeholder="ES00 0000 0000 0000 0000 0000" value="' + esc((F.iban || '').replace(/(.{4})/g, '$1 ').trim()) + '"></label>';
        })() +
        '<label class="f">Serie de las facturas<small>Una letra o código corto. Normalmente «A».</small><input type="text" id="fis-serie" maxlength="6" autocapitalize="characters" value="' + esc(d.fiscal.series) + '"></label>' +
        '<button class="btn" type="submit">Guardar datos fiscales</button></form></section>';
    }
    if (h) out.push({ id: 'fiscal', t: 'Datos para las facturas', s: d.fiscal && d.fiscal.nif ? d.fiscal.name : 'Solo si hace facturas de alquiler', h: h });
    out.push({ id: 'clave', t: 'Cambiar mi clave', s: '', h: '<section class="card"><form id="form-clave" class="stack">' +
      '<label class="f">Clave actual<input type="password" id="clave-actual" autocomplete="current-password" required></label>' +
      '<label class="f">Clave nueva<small>Al menos 6 números o letras.</small><input type="password" id="clave-nueva" autocomplete="new-password" required minlength="6"></label>' +
      '<button class="btn primary" type="submit">Cambiar la clave</button></form></section>' });
    return out;
  }
  function vCuenta() {
    var d = S.data, h = '<header class="stack"><h1>Más</h1><p class="muted">' + esc(d.user.name) +
      [d.user.email, d.user.phone].filter(Boolean).map(function (x) { return ' · ' + esc(x); }).join('') + '</p></header>';
    if (esGestoria()) {
      var pr = d.pro;
      h += '<section class="card"><h2>' + esc(pr.org) + '</h2>' +
        '<div class="kv"><span>Plan</span><b class="r">' + esc(pr.plan.name) + '</b></div>' +
        '<div class="kv"><span>Clientes</span><b class="r">' + pr.clients + '</b></div>' +
        '<div class="kv"><span>Inmuebles</span><b class="r">' + pr.used + (pr.plan.maxProperties == null ? '' : ' de ' + pr.plan.maxProperties) + '</b></div>' +
        (pr.trialUntil ? avisoPro() : '<p class="muted">Cuenta activa.</p>') +
        (pr.contact ? '<p class="muted">Para cambiar de plan o ampliarlo, escriba a ' + esc(pr.contact) + '.</p>' : '') + '</section>';
    } else if (esPropietario() && d.managedBy) {
      h += '<section class="card"><h2>Sus alquileres los lleva ' + esc(d.managedBy) + '</h2>' +
        '<p>' + (d.readOnly ? 'Puede ver sus cobros, lo pendiente y el informe anual. Para cambiar algo, hable con su gestoría.' : 'Puede ver y anotar sus cobros.') + '</p>' +
        '<p class="muted">Su plan está incluido.</p></section>';
    } else if (esAsesor()) {
      h += '<section class="card"><h2>Asesor fiscal</h2><p>Su cuenta es gratuita: descarga el informe anual y las facturas de los clientes que le dan acceso.</p></section>';
    } else if (!esPropietario()) {
      h += '<section class="card"><h2>Usuario autorizado de ' + esc(d.cartera.ownerName) + '</h2>' +
        (PERMS.some(function (x) { return d.cartera.can[x.id]; }) ? '<p>Solo ve los apartados de lo que puede hacer: ' + esc(resumen(d.cartera.can).toLowerCase()) + '.</p>'
          : '<p class="msg">' + esc(d.cartera.ownerName) + ' todavía no le ha dado permiso para ningún apartado.</p>') +
        (d.authorized ? '<p class="muted">Su cuenta no tiene alquileres propios. Si quiere llevar los suyos, necesita una suscripción: póngase en contacto con Kobro.</p>' : '') + '</section>';
    }
    var menu = [];
    if (TABS.some(function (t) { return t.id === 'impuestos'; }) && lv('pagos') >= 2 && S.data.taxes && !enMisClientes())
      menu.push('<button class="row menu ico" data-act="tab" data-tab="impuestos"><span class="dot deal">' + TABS.filter(function (t) { return t.id === 'impuestos'; })[0].svg + '</span>' +
        '<span><span class="t">Impuestos</span><br><span class="s">Resumen por trimestre y ZIP para su asesor</span></span><span class="amt">›</span></button>');
    seccionesCuenta().forEach(function (x) {
      menu.push('<button class="row menu" data-act="cuenta-sec" data-v="' + x.id + '"><span><span class="t">' + esc(x.t) + '</span>' +
        (x.s ? '<br><span class="s">' + esc(x.s) + '</span>' : '') + '</span><span class="amt">›</span></button>');
    });
    var fila = function (scr, t, sub) { return '<button class="row menu" data-act="ir" data-screen="' + scr + '"><span><span class="t">' + t + '</span><br><span class="s">' + sub + '</span></span><span class="amt">›</span></button>'; };
    if (d.pro && d.pro.boss) {
      menu.unshift(fila('logo', 'Logo de la gestoría', d.pro.logo ? 'En los informes y facturas de sus clientes' : 'Póngalo en los informes de sus clientes'));
      menu.unshift(fila('equipo', 'Mi equipo', d.pro.staff.length ? d.pro.staff.length + (d.pro.staff.length === 1 ? ' persona' : ' personas') : 'Personas de su despacho, con permisos'));
    }
    if (esPropietario() && !esGestoria() && !esAsesor() && !d.managedBy && !d.readOnly)
      menu.push(fila('mi-asesor', 'Mi asesor fiscal', (d.asesores || []).length ? (d.asesores || []).map(function (a) { return esc(a.name); }).join(', ') : 'Dele acceso gratis para la Renta'));
    if (d.ref && (!esGestoria() || (d.pro && d.pro.boss)) && !d.authorized)
      menu.push(fila('recomendar', 'Recomiende Kobro', esGestoria() || esAsesor() ? 'Comparta su enlace con sus clientes' : '2 meses gratis para usted y para quien invite'));
    if (!esAsesor() && (!esGestoria() || !enMisClientes())) menu.push('<button class="row menu" data-act="ir" data-screen="avisos"><span><span class="t">Avisos en el móvil</span><br><span class="s">Cuando un inquilino se retrasa</span></span><span class="amt">›</span></button>');
    if (!instalada()) menu.push('<button class="row menu" data-act="ir" data-screen="instalar"><span><span class="t">Tener la app en el móvil</span><br><span class="s">Ábrala con un solo toque</span></span><span class="amt">›</span></button>');
    h += '<div class="list">' + menu.join('') + '</div>' +
      (d.user.isAdmin ? '<a class="btn" href="/admin">Panel de administración</a>' : '') +
      '<button class="btn plain" data-act="salir">Cerrar sesión</button>' +
      '<div class="links">' + (d.user.isAdmin ? '' : '<button class="link-del" data-act="ir" data-screen="borrar-cuenta">Borrar mi cuenta</button>') +
      '<a class="link-sec" href="/privacidad" target="_blank" rel="noopener">Política de privacidad</a></div>';
    return h;
  }
  function vCuentaSec(sc) {
    var x = seccionesCuenta().filter(function (y) { return y.id === sc.sec; })[0];
    if (!x) return vCuenta();
    return '<button class="back" data-act="volver">‹ Más</button><header class="stack"><h1>' + esc(x.t) + '</h1></header>' + x.h.replace(/<h2>[^<]*<\/h2>/, '');
  }
  /* Invitación nueva, o cambio de permisos de alguien que ya ayuda (s.uid). */
  function vInvitar(s) {
    var a = s.uid ? S.data.helpers.filter(function (x) { return x.userId === s.uid; })[0] : null;
    if (s.uid && !a) return vCuenta();
    return '<button class="back" data-act="volver">‹ Volver</button><header class="stack"><h1>' + (a ? 'Permisos de ' + esc(a.name) : 'Añadir una persona') + '</h1>' +
      '<p class="muted">' + (a ? 'Elija qué ve y qué puede anotar en cada apartado.' : 'Le enviaremos un correo con un enlace para crear su contraseña. Si ya tiene cuenta, solo tendrá que entrar.') + '</p></header>' +
      '<form id="form-invitar" class="stack-lg">' +
      (a ? '' : '<label class="f">Nombre<input type="text" id="inv-nombre" maxlength="60" required></label>' +
        '<label class="f">Correo<input type="email" id="inv-mail" inputmode="email" autocapitalize="none" maxlength="120" required></label>') +
      '<fieldset class="card permisos"><legend>Qué puede hacer</legend><p class="muted">Siempre puede ver todo. Marque lo que además puede hacer.</p>' +
      PERMS.map(function (m) {
        return '<label class="check"><input type="checkbox" id="inv-' + m.id + '"' + (a && a.perms[m.id] ? ' checked' : '') + '><span><b>' + m.label + '</b><small>' + m.help + '</small></span></label>';
      }).join('') + '</fieldset>' +
      '<button class="btn primary" type="submit">' + (a ? 'Guardar permisos' : 'Enviar invitación') + '</button></form>';
  }
  /* ---------- pintar ---------- */
  function render(top) {
    var h, s = S.screen;
    if (!S.data) {
      h = vAuth(); tabsBar.hidden = true; appEl.classList.add('no-tabs');
    } else {
      var mc = enMisClientes();
      var tabs = TABS.filter(function (t) {
        if (mc) return t.pro || t.id === 'cuenta';
        return !t.pro && (!t.mod || lv(t.mod) >= (t.edit ? 2 : 1)) && (!t.show || t.show()) && (!t.taxes || S.data.taxes);
      });
      if (!tabs.some(function (t) { return t.id === S.tab; })) S.tab = tabs[0].id;
      if (s && s.name === 'piso') h = vPiso(s.id);
      else if (s && s.name === 'form-piso') h = vFormPiso(s.id);
      else if (s && s.name === 'form-contrato') h = vFormContrato(s);
      else if (s && s.name === 'form-ipc') h = vFormIpc(s);
      else if (s && s.name === 'nueva-factura' && S.fac) h = vNuevaFactura();
      else if (s && s.name === 'factura-ok') h = vFacturaOk(s);
      else if (s && s.name === 'nuevo-acuerdo') h = vNuevoAcuerdo(s);
      else if (s && s.name === 'cobro') h = vCobro(s);
      else if (s && s.name === 'cobro-sum') h = vCobroSum(s);
      else if (s && s.name === 'contacto') h = vContacto(s);
      else if (s && s.name === 'fin-contrato') h = vFinContrato(s);
      else if (s && s.name === 'acuerdo') h = vAcuerdo(s);
      else if (s && s.name === 'importe') h = vImporte(s);
      else if (s && s.name === 'invitar') h = vInvitar(s);
      else if (s && s.name === 'instalar') h = vInstalar();
      else if (s && s.name === 'mejorar') h = vMejorar(s);
      else if (s && s.name === 'cobrar-todo') h = vCobrarTodo(s);
      else if (s && s.name === 'cuenta-sec') h = vCuentaSec(s);
      else if (s && s.name === 'avisos') h = vAvisos();
      else if (s && s.name === 'equipo') h = vEquipo(s);
      else if (s && s.name === 'logo') h = vLogo();
      else if (s && s.name === 'mi-asesor') h = vMiAsesor();
      else if (s && s.name === 'recomendar') h = vRecomendar();
      else if (s && s.name === 'nuevo-cliente') h = vNuevoCliente();
      else if (s && s.name === 'cliente') h = vCliente(s);
      else if (s && s.name === 'borrar-cuenta') h = vBorrarCuenta();
      else h = { inicio: vInicio, pendiente: vPendiente, facturas: vFacturas, impuestos: vImpuestos, pisos: vPisos, cuenta: vCuenta, clientes: esAsesor() ? vAsesor : vClientes }[S.tab]();
      if (esGestoria() && !mc) h = barraCliente() + h;
      tabsBar.hidden = false; appEl.classList.remove('no-tabs');
      var barra = tabs.filter(function (t) { return t.id !== 'impuestos'; }), actual = S.tab === 'impuestos' ? 'cuenta' : S.tab;
      tabsEl.style.gridTemplateColumns = 'repeat(' + barra.length + ',1fr)';
      tabsEl.classList.toggle('many', barra.length > 5);
      tabsEl.innerHTML = barra.map(function (t) {
        return '<button class="tab" data-act="tab" data-tab="' + t.id + '"' + (t.id === actual ? ' aria-current="page"' : '') + '>' + t.svg + t.label + '</button>';
      }).join('');
    }
    view.innerHTML = h;
    totalContrato(); pasados();
    appEl.classList.toggle('ancho', !!(s && s.name === 'nueva-factura' && S.fac && S.fac.paso === 'datos'));
    if (s && s.name === 'nueva-factura' && S.fac && S.fac.paso === 'datos') mostrarVisor();
    if (top) window.scrollTo(0, 0);
  }
  function go(screen) { S.screen = screen; S.confirm = null; render(true); }

  /* ---------- eventos ---------- */
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('[data-act]'); if (!b) return;
    var act = b.getAttribute('data-act'), id = Number(b.getAttribute('data-id')) || null, ym = Number(b.getAttribute('data-ym')),
      cid = Number(b.getAttribute('data-cid')) || null, p;
    if (act === 'auth') { S.auth = b.getAttribute('data-v'); S.err = ''; S.inactivo = ''; render(false); }
    else if (act === 'reenviar') {
      if (S.busy) return;
      S.busy = true;
      api('POST', '/api/activation/resend', { id: b.getAttribute('data-v') })
        .then(function () { toast('Le hemos enviado otra vez el correo. Revise también el correo no deseado.'); })
        .catch(function (e) { toast(e.message); }).then(function () { S.busy = false; });
    }
    else if (act === 'tab') { S.tab = b.getAttribute('data-tab'); go(null); }
    else if (act === 'abrir') go({ name: 'piso', id: id });
    else if (act === 'editar') go({ name: 'form-piso', id: id });
    else if (act === 'nuevo-contrato') go({ name: 'form-contrato', id: id });
    else if (act === 'fin-contrato') go({ name: 'fin-contrato', id: id, cid: cid });
    else if (act === 'editar-contrato') go({ name: 'form-contrato', id: id, cid: cid });
    else if (act === 'ipc') go({ name: 'form-ipc', id: id, cid: cid });
    else if (act === 'ir') {
      var scr = b.getAttribute('data-screen');
      if (scr === 'form-piso' && llenoInm()) return mejorar('inmuebles');
      if (scr === 'invitar' && llenoAyu()) return mejorar('ayudantes');
      go({ name: scr });
    }
    else if (act === 'mejorar') mejorar(b.getAttribute('data-v') || null);
    else if (act === 'equipo-editar') go({ name: 'equipo', uid: id });
    else if (act === 'equipo-quitar') { S.confirm = 'e' + id; render(false); }
    else if (act === 'equipo-quitar-si') { S.confirm = null; run(function () { return api('DELETE', '/api/pro/staff/' + id); }, 'Ya no tiene acceso.'); }
    else if (act === 'logo-quitar') run(function () { return api('POST', '/api/pro/brand', { logo: '' }); }, 'Logo quitado.');
    else if (act === 'asesor-quitar') run(function () { return api('DELETE', '/api/asesor-invite/' + b.getAttribute('data-v')); }, 'Acceso quitado.');
    else if (act === 'copiar-ref') {
      var lk = b.getAttribute('data-v');
      (navigator.clipboard ? navigator.clipboard.writeText(lk) : Promise.reject()).then(function () { toast('Enlace copiado. Péguelo donde quiera enviarlo.'); },
        function () { toast('Mantenga el dedo sobre el enlace para copiarlo.'); });
    }
    else if (act === 'avisos-on') activarAvisos();
    else if (act === 'avisos-off') desactivarAvisos();
    else if (act === 'aviso-prueba') run(function () { return api('POST', '/api/push/test', {}); }, 'Aviso enviado: le llegará en unos segundos.');
    else if (act === 'cuenta-avisos') { S.tab = 'cuenta'; go({ name: 'avisos' }); }
    else if (act === 'no-avisos') { try { localStorage.setItem('klyp_no_avisos', '1'); } catch (e) { /* sin almacenamiento */ } render(false); }
    else if (act === 'olvido-otra') { S.olvidoEnviado = ''; S.err = ''; render(false); }
    else if (act === 'reg-tipo') { S.regTipo = b.getAttribute('data-v'); S.err = ''; render(false); }
    else if (act === 'ver-cliente') { S.cartera = String(id); S.tab = 'inicio'; S.screen = null; load(true).catch(fail); }
    else if (act === 'mis-clientes') { S.cartera = String(S.data.user.id); S.tab = 'clientes'; S.screen = null; S.proClients = null; load(true).catch(fail); }
    else if (act === 'gestionar-cliente') go({ name: 'cliente', id: id });
    else if (act === 'reenviar-cliente') run(function () { return api('POST', '/api/pro/clients/' + id + '/resend', {}); }, 'Correo enviado.');
    else if (act === 'pedir-plan') {
      run(function () { return api('POST', '/api/plan-request', { planId: id }); }, 'Petición enviada. Kobro se pondrá en contacto con usted para activar el plan.')
        .then(function () { window.scrollTo(0, 0); });
    }
    else if (act === 'anular-plan') run(function () { return api('DELETE', '/api/plan-request'); }, 'Petición anulada.');
    else if (act === 'no-instalar') {
      try { localStorage.setItem('klyp_no_instalar', '1'); } catch (e) { /* sin almacenamiento */ }
      toast('De acuerdo. Lo tiene en Cuenta cuando quiera.'); render(false);
    }
    else if (act === 'instalar-ya' && pedirInstalar) {
      var pi = pedirInstalar; pedirInstalar = null;
      pi.prompt(); pi.userChoice.then(function () { render(false); }).catch(function () { });
    }
    else if (act === 'permisos') go({ name: 'invitar', uid: Number(b.getAttribute('data-uid')) });
    else if (act === 'volver') {
      if (S.screen && S.screen.from !== undefined) go(S.screen.from);
      else go(S.screen && S.screen.id && S.screen.name !== 'piso' && S.tab === 'pisos' ? { name: 'piso', id: S.screen.id } : null);
    }
    else if (act === 'periodo') { S.periodo = b.getAttribute('data-v'); render(false); }
    else if (act === 'contactar') go({ name: 'contacto', id: id, cid: cid, from: S.screen });
    else if (act === 'cobro-fecha') {
      S.cobroFecha = b.getAttribute('data-v');
      [].forEach.call(document.querySelectorAll('[data-act=cobro-fecha]'), function (x) { x.setAttribute('aria-pressed', String(x === b)); });
      document.getElementById('cob-fecha').hidden = S.cobroFecha !== 'otra';
    }
    else if (act === 'cobro-forma') {
      S.forma = b.getAttribute('data-v');
      try { localStorage.setItem('klyp_forma', S.forma); } catch (e) { /* sin almacenamiento */ }
      [].forEach.call(document.querySelectorAll('[data-act=cobro-forma]'), function (x) { x.setAttribute('aria-pressed', String(x === b)); });
    }
    else if (act === 'quitar-cobro') {
      run(function () { return api('DELETE', '/api/receipts/' + b.getAttribute('data-rid')); }, 'Cobro quitado.');
    }
    else if (act === 'emitir-factura') {
      if (!feat('facturas')) return mejorar('facturas');
      run(function () { return api('POST', '/api/contracts/' + cid + '/invoices', { ym: ym }); }, 'Factura emitida.');
    }
    else if (act === 'enviar-factura-alq') {
      if (S.busy) return;
      S.busy = true; b.disabled = true; b.textContent = 'Enviando…';
      api('POST', '/api/rent-invoices/' + b.getAttribute('data-iid') + '/email', {})
        .then(function (r) { return load(false).then(function () { toast('Factura enviada a ' + r.to + '.'); }); })
        .catch(function (e) { return load(false).catch(function () { }).then(function () { toast(e.message); }); })
        .then(function () { S.busy = false; });
    }
    else if (act === 'fs') tamano(Number(b.getAttribute('data-v')), true);
    else if (act === 'fs-set') fijarTam(Number(b.getAttribute('data-v')), true);
    else if (act === 'nueva-factura') {
      if (!feat('suministros')) return mejorar('suministros');
      S.doc = null; S.pages = [];
      if (S.fac && S.fac.url) URL.revokeObjectURL(S.fac.url);
      S.fac = { paso: 'doc', leer: true, campos: { propertyId: id, kind: 'luz' } };
      go({ name: 'nueva-factura', id: id });
    }
    else if (act === 'fac-atras') { guardarCampos(); S.fac.paso = 'doc'; render(true); }
    else if (act === 'fac-siguiente') {
      if (S.busy) return;
      S.busy = true;
      docFactura().then(function (b64) {
        S.fac.b64 = b64;
        if (S.fac.url) URL.revokeObjectURL(S.fac.url);
        S.fac.url = URL.createObjectURL(new Blob([bytesDeB64(b64)], { type: 'application/pdf' }));
        if (!S.data.aiReady || !S.fac.leer) { S.fac.paso = 'datos'; return; }
        S.fac.paso = 'leyendo'; render(true);
        return api('POST', '/api/utilities/read', { pdf: b64 }).then(function (r) {
          var c = S.fac.campos;
          S.fac.ia = r; S.fac.iaError = ''; S.fac.leer = false;
          c.kind = r.kind; c.label = r.label;
          if (r.amount) c.amount = r.amount;
          if (r.billDate) c.billDate = r.billDate;
          if (r.propertyId) c.propertyId = r.propertyId;
        }, function (e) { S.fac.ia = null; S.fac.iaError = e.message; S.fac.leer = false; })
          .then(function () { S.fac.paso = 'datos'; });
      }).then(function () { render(true); }, function (e) { toast(e.message); })
        .then(function () { S.busy = false; });
    }
    else if (act === 'mail-auto') { S.envio = null;
      if (S.busy) return;
      b.disabled = true; b.textContent = 'Enviando…';
      S.busy = true;
      api('POST', '/api/utilities/' + id + '/email', {})
        .then(function (r) { return load(false).then(function () { toast('Factura enviada por correo a ' + r.to + ', con el PDF adjunto.'); }); })
        .catch(function (e) { if (e.status === 401) return fail(e); return load(false).catch(function () { }).then(function () { toast(e.message); }); })
        .then(function () { S.busy = false; });
    }
    else if (act === 'fac-prop') { S.facProp = id; S.tab = 'facturas'; go(null); }
    else if (act === 'doc-quitar') { S.doc = null; S.fac.leer = true; pintarDoc(); }
    else if (act === 'pagina-quitar') { S.pages.splice(Number(b.getAttribute('data-i')), 1); S.fac.leer = true; pintarDoc(); }
    else if (act === 'nuevo-acuerdo') go({ name: 'nuevo-acuerdo', id: id, cid: cid });
    else if (act === 'acuerdo') go({ name: 'acuerdo', id: id, aid: Number(b.getAttribute('data-aid')) });
    else if (act === 'importe') go({ name: 'importe', id: id });
    else if (act === 'quitar-abono') {
      run(function () { return api('DELETE', '/api/agreements/' + b.getAttribute('data-aid') + '/payments/' + b.getAttribute('data-pid')); }, 'Pago quitado.');
    }
    else if (act === 'acuerdo-roto' || act === 'acuerdo-activo') {
      run(function () { return api('POST', '/api/agreements/' + b.getAttribute('data-aid') + '/broken', { broken: act === 'acuerdo-roto' }); },
        act === 'acuerdo-roto' ? 'Acuerdo marcado como no cumplido. La deuda que queda sigue en Pendiente.' : 'Acuerdo activo otra vez.');
    }
    else if (act === 'anular-acuerdo') { S.confirm = 'a' + b.getAttribute('data-aid'); render(false); }
    else if (act === 'anular-acuerdo-si') {
      S.confirm = null;
      run(function () { return api('DELETE', '/api/agreements/' + b.getAttribute('data-aid')).then(function () { S.screen = { name: 'piso', id: id }; }); }, 'Acuerdo anulado.');
    }
    else if (act === 'usar-ipc') { var ip = document.getElementById('ipc-pct'); ip.value = String(b.getAttribute('data-v')).replace('.', ','); previaIpc(); ip.focus(); }
    else if (act === 'cuenta-sec') go({ name: 'cuenta-sec', sec: b.getAttribute('data-v') });
    else if (act === 'paso-ir') irPaso(Number(b.getAttribute('data-v')));
    else if (act === 'envio') { S.envio = id || null; render(false); }
    else if (act === 'ver-meses') { S.verMeses = id || null; render(false); }
    else if (act === 'cobrar-todo') { S.cobroFecha = 'hoy'; go({ name: 'cobrar-todo', id: id, cid: cid, from: S.screen }); }
    else if (act === 'cobrar') { S.cobroFecha = 'hoy'; go({ name: 'cobro', id: id, cid: cid, ym: ym, from: S.screen }); }
    else if (act === 'factura-pagada') { S.cobroFecha = 'hoy'; go({ name: 'cobro-sum', uid: id, from: S.screen }); }
    else if (act === 'factura-impagada') {
      var uq = S.data.utilities.filter(function (x) { return x.id === id; })[0];
      run(facturaPagada(id, false), 'Cobro de la factura quitado.', uq && function () { run(facturaPagada(id, true, uq.paidOn, uq.paidMethod)); });
    }
    else if (act === 'enviada') { S.envio = null;
      /* El enlace abre WhatsApp; aquí solo se apunta que se ha enviado. */
      api('POST', '/api/utilities/' + id + '/sent', {}).then(function () { return load(false); }).catch(function () { });
    }
    else if (act === 'compartir-pdf') { S.envio = null;
      var u = S.data.utilities.filter(function (x) { return x.id === id; })[0], w = waFactura(u);
      fetch(u.url).then(function (r) { return r.blob(); }).then(function (blob) {
        var f = new File([blob], 'factura-' + tipo(u).toLowerCase().replace(/[^a-z0-9]+/g, '-') + '.pdf', { type: 'application/pdf' });
        if (!navigator.canShare({ files: [f] })) throw new Error('no');
        return navigator.share({ files: [f], text: w.txt });
      }).then(function () { return api('POST', '/api/utilities/' + id + '/sent', {}).then(function () { return load(false); }); })
        .catch(function (e) { if (!e || e.name !== 'AbortError') toast('Este móvil no deja enviar el archivo desde aquí. Use el botón de WhatsApp.'); });
    }
    else if (act === 'borrar-factura') { S.confirm = 'u' + id; render(false); }
    else if (act === 'borrar-factura-si') { S.confirm = null; run(function () { return api('DELETE', '/api/utilities/' + id); }, 'Factura borrada.'); }
    else if (act === 'borrar') { S.confirm = id; render(false); }
    else if (act === 'borrar-no') { S.confirm = null; render(false); }
    else if (act === 'borrar-si') { S.screen = null; S.confirm = null; run(function () { return api('DELETE', '/api/properties/' + id); }, 'Inmueble quitado.'); }
    else if (act === 'quitar-contrato') { S.confirm = 'c' + cid; render(false); }
    else if (act === 'quitar-contrato-si') {
      S.confirm = null;
      run(function () { return api('DELETE', '/api/contracts/' + cid).then(function () { S.screen = { name: 'piso', id: id }; }); }, 'Inquilino quitado.');
    }
    else if (act === 'quitar-ipc') {
      run(function () { return api('DELETE', '/api/contracts/' + cid + '/ipc').then(function () { S.screen = { name: 'piso', id: id }; }); }, 'Subida quitada.');
    }
    else if (act === 'cartera') { S.cartera = String(id); S.tab = 'inicio'; S.screen = null; load(true).catch(fail); }
    else if (act === 'quitar-ayuda') run(function () { return api('DELETE', '/api/helpers/' + id); }, 'Ya no tiene acceso a sus alquileres.');
    else if (act === 'reenviar-invitacion') run(function () { return api('POST', '/api/invites/' + b.getAttribute('data-code') + '/resend', {}); }, 'Invitación enviada otra vez.');
    else if (act === 'quitar-invitacion') run(function () { return api('DELETE', '/api/invites/' + b.getAttribute('data-code')); }, 'Invitación anulada.');
    else if (act === 'copiar') {
      var t = b.getAttribute('data-txt');
      (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(function () { toast('Mensaje copiado.'); })
        .catch(function () { toast('No se ha podido copiar. Mantenga pulsado el texto para copiarlo.'); });
    }
    else if (act === 'salir') {
      api('POST', '/api/logout', {}).catch(function () { }).then(function () {
        S.data = null; S.cartera = null; S.tab = 'inicio'; S.screen = null; S.err = '';
        try { localStorage.removeItem('klyp_cartera'); } catch (e) { /* sin almacenamiento */ }
        render(true);
      });
    }
  });

  /* Lo que paga el inquilino con IVA y retención, mientras se escribe. */
  /* La pregunta de los meses vencidos solo sale si el contrato empieza antes de este mes. */
  function pasados() {
    var box = document.getElementById('con-pasados'), ini = document.getElementById('con-inicio');
    if (box && ini) box.hidden = !ini.value || ymDe(ini.value) >= hoy().ym;
  }
  function totalContrato() {
    var el = document.getElementById('con-total'); if (!el) return;
    var base = cent(leerNum(document.getElementById('con-renta').value)), iva = Number(document.getElementById('con-iva').value), irpf = Number(document.getElementById('con-irpf').value);
    var vi = Math.round(base * iva / 100), vr = Math.round(base * irpf / 100);
    el.hidden = !(iva || irpf) || !base;
    el.innerHTML = 'Cada mes: base ' + eur(base / 100) + (iva ? ' + IVA ' + eur(vi / 100) : '') + (irpf ? ' − retención ' + eur(vr / 100) : '') +
      ' = <b>el inquilino paga ' + eur((base + vi - vr) / 100) + '</b>' + (irpf ? ' (la retención la ingresa él en Hacienda)' : '') + '.';
  }
  document.addEventListener('input', function (ev) {
    if (ev.target.id === 'cli-busca') { /* buscar clientes sin perder el cursor */
      S.cliBusca = ev.target.value; var pos = ev.target.selectionStart; render(false);
      var el = document.getElementById('cli-busca'); if (el) { el.focus(); el.setSelectionRange(pos, pos); } return;
    }
    if (/^ac-/.test(ev.target.id)) previa();
    if (/^ipc-(pct|fecha)$/.test(ev.target.id)) previaIpc(); if (/^con-(renta|iva|irpf)$/.test(ev.target.id)) totalContrato(); if (ev.target.id === 'con-inicio') pasados(); });
  document.addEventListener('change', function (ev) {
    if (ev.target.id === 'logo-file' && ev.target.files[0]) { subirLogo(ev.target.files[0]); return; }
    if (ev.target.id === 'lote-y' || ev.target.id === 'lote-q') { linkLote(); return; }
    if (ev.target.id === 'ase-y' || ev.target.id === 'ase-q') { S.aseY = Number(document.getElementById('ase-y').value); S.aseQ = Number(document.getElementById('ase-q').value); render(false); return; }
    var t = ev.target;
    if (/^ac-/.test(t.id)) { previa(); return; }
    if (/^con-(iva|irpf)$/.test(t.id)) { totalContrato(); return; }
    if (t.id === 'con-inicio') { pasados(); return; }
    if (t.id === 'inf-year') { document.getElementById('inf-link').href = '/api/report?year=' + t.value + '&cartera=' + encodeURIComponent(S.cartera || ''); return; }
    if (t.id === 'tax-year' || t.id === 'tax-q') { S.taxYear = Number(document.getElementById('tax-year').value); S.taxQ = Number(document.getElementById('tax-q').value); render(false); return; }
    if (t.id === 'fac-filtro') { S.facProp = Number(t.value); render(false); return; }
    if ((t.id === 'fac-foto' || t.id === 'fac-archivo') && t.files && t.files.length) { S.fac.leer = true; añadirDoc([].slice.call(t.files)); t.value = ''; return; }
    if (t.id === 'fac-tipo') { document.getElementById('fac-otro-caja').hidden = t.value !== 'otro'; }
  });

  function pintarDoc() {
    var el = document.getElementById('doc-lista');
    if (el) el.innerHTML = vDoc();
    var foto = document.getElementById('fac-foto');
    if (foto) foto.parentNode.firstChild.textContent = S.pages.length ? 'Hacer foto de otra página' : 'Hacer una foto';
  }
  /* Reduce una foto a JPEG de 1600 px como mucho: se lee bien y ocupa poco. */
  function fotoJpeg(file) {
    return new Promise(function (ok, ko) {
      var url = URL.createObjectURL(file), img = new Image();
      img.onload = function () {
        var k = Math.min(1, 1600 / Math.max(img.width, img.height)), c = document.createElement('canvas');
        c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
        var g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        ok({ url: c.toDataURL('image/jpeg', 0.8), w: c.width, h: c.height });
      };
      img.onerror = function () { URL.revokeObjectURL(url); ko(new Error('No se ha podido leer esa foto.')); };
      img.src = url;
    });
  }
  function añadirDoc(files) {
    var pdf = files.filter(function (f) { return f.type === 'application/pdf' || /\.pdf$/i.test(f.name); })[0];
    if (pdf) { S.doc = { file: pdf, name: pdf.name }; S.pages = []; pintarDoc(); return; }
    S.doc = null;
    Promise.all(files.map(fotoJpeg)).then(function (pgs) { S.pages = S.pages.concat(pgs); pintarDoc(); }).catch(function (e) { toast(e.message); });
  }
  function bytesDeB64(b64) { var bin = atob(b64), out = new Uint8Array(bin.length); for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i); return out; }
  function b64DeBytes(u8) { var s = ''; for (var i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000)); return btoa(s); }
  /* Junta las fotos en un PDF (una página A4 por foto). Las fotos van tal cual, como JPEG dentro del PDF. */
  function pdfDeFotos(pages) {
    var parts = [], offs = [], len = 0, n = 2 + pages.length * 3;
    function put(x) { var b = typeof x === 'string' ? Uint8Array.from(x, function (ch) { return ch.charCodeAt(0); }) : x; parts.push(b); len += b.length; }
    function obj(i, body) { offs[i] = len; put(i + ' 0 obj\n'); body(); put('\nendobj\n'); }
    put('%PDF-1.4\n%\xe2\xe3\xcf\xd3\n');
    obj(1, function () { put('<< /Type /Catalog /Pages 2 0 R >>'); });
    obj(2, function () { put('<< /Type /Pages /Count ' + pages.length + ' /Kids [' + pages.map(function (_, i) { return (3 + i * 3) + ' 0 R'; }).join(' ') + '] >>'); });
    pages.forEach(function (pg, i) {
      var o = 3 + i * 3, jpg = bytesDeB64(pg.url.split(',')[1]), W = 595, H = 842, m = 20;
      var k = Math.min((W - 2 * m) / pg.w, (H - 2 * m) / pg.h), w = pg.w * k, h = pg.h * k;
      var cmd = 'q ' + w.toFixed(2) + ' 0 0 ' + h.toFixed(2) + ' ' + ((W - w) / 2).toFixed(2) + ' ' + ((H - h) / 2).toFixed(2) + ' cm /Im0 Do Q';
      obj(o, function () { put('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ' + W + ' ' + H + '] /Resources << /XObject << /Im0 ' + (o + 1) + ' 0 R >> >> /Contents ' + (o + 2) + ' 0 R >>'); });
      obj(o + 1, function () {
        put('<< /Type /XObject /Subtype /Image /Width ' + pg.w + ' /Height ' + pg.h + ' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ' + jpg.length + ' >>\nstream\n');
        put(jpg); put('\nendstream');
      });
      obj(o + 2, function () { put('<< /Length ' + cmd.length + ' >>\nstream\n' + cmd + '\nendstream'); });
    });
    var xref = len;
    put('xref\n0 ' + (n + 1) + '\n0000000000 65535 f \n');
    for (var i = 1; i <= n; i++) put(String(offs[i]).padStart(10, '0') + ' 00000 n \n');
    put('trailer\n<< /Size ' + (n + 1) + ' /Root 1 0 R >>\nstartxref\n' + xref + '\n%%EOF\n');
    var out = new Uint8Array(len), at = 0;
    parts.forEach(function (b) { out.set(b, at); at += b.length; });
    return out;
  }
  /* El documento de la factura en base64: el PDF elegido o las fotos convertidas en PDF. */
  function docFactura() {
    if (S.pages.length) {
      var pdf = pdfDeFotos(S.pages);
      if (pdf.length > 5 * 1024 * 1024) return Promise.reject(new Error('Las fotos ocupan demasiado (máximo 5 MB). Quite alguna página.'));
      return Promise.resolve(b64DeBytes(pdf));
    }
    return leerPdf(S.doc && S.doc.file);
  }
  function leerPdf(file) {
    return new Promise(function (ok, ko) {
      if (!file) return ko(new Error('Haga una foto a la factura o elija el PDF.'));
      if (file.size > 5 * 1024 * 1024) return ko(new Error('El PDF es demasiado grande (máximo 5 MB).'));
      var r = new FileReader();
      r.onload = function () { ok(String(r.result).split(',')[1] || ''); };
      r.onerror = function () { ko(new Error('No se ha podido leer el archivo.')); };
      r.readAsDataURL(file);
    });
  }

  document.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var f = ev.target.id, v = function (i) { var el = document.getElementById(i); return el ? el.value.trim() : ''; };
    function datosContrato() {
      return { tenant: v('con-inq'), phone: v('con-tel'), email: v('con-mail'), rent: v('con-renta'), startDate: v('con-inicio'), endDate: v('con-fin'), ipcPct: v('con-ipc'), ipcDate: v('con-ipc-fecha'),
        pastMode: (document.querySelector('input[name=pasados]:checked') || {}).value, ivaPct: v('con-iva'), irpfPct: v('con-irpf'), tenantNif: v('con-nif'), tenantAddress: v('con-dirf'), autoInvoice: !!(document.getElementById('con-auto') || {}).checked, invoiceDay: v('con-dia-fac') };
    }
    if (f === 'form-auth') {
      var reg = S.auth === 'registro', ident = v('auth-tel');
      if (S.busy) return;
      S.busy = true;
      S.inactivo = '';
      if (reg) {
        api('POST', '/api/register', { name: v('auth-nombre'), email: v('auth-mail'), phone: ident, pin: document.getElementById('auth-pin').value,
          kind: S.regTipo, org: S.regTipo !== 'owner' ? v('auth-org') : '', terms: S.regTipo === 'gestoria' ? document.getElementById('auth-terms').checked : false, ref: S.ref })
          .then(function (r) {
            /* La cuenta queda pendiente: la invitación se acepta al activarla. */
            S.err = ''; S.pendiente = r.email; S.auth = 'revisar';
            history.replaceState(null, '', '/app'); render(true);
          })
          .catch(function (e) { S.err = e.message; render(false); })
          .then(function () { S.busy = false; });
        return;
      }
      api('POST', '/api/login', { phone: ident, pin: document.getElementById('auth-pin').value })
        .then(function () { S.err = ''; return load(true); })
        .catch(function (e) { if (e.code === 'paused') { pausa(e.message); return; } S.err = e.message; S.inactivo = e.code === 'inactive' ? ident : ''; render(false); })
        .then(function () { S.busy = false; });
    } else if (f === 'form-piso') {
      if (!S.screen.id) {
        var fp = document.getElementById('form-piso'), pa = Number(fp.getAttribute('data-paso'));
        if (pa === 1) { irPaso(2); return; }
        if (!pasoValido(1)) { irPaso(1); return; }
        if (!pasoValido(2)) { if (pa !== 2) { irPaso(2); pasoValido(2); } return; }
      }
      var id = S.screen.id, body = id ? {} : datosContrato();
      body.alias = v('piso-alias'); body.address = v('piso-dir'); body.dueDay = v('piso-dia'); body.utilities = document.getElementById('piso-sum') ? document.getElementById('piso-sum').checked : !!(id && prop(id).utilities);
      run(function () {
        return api(id ? 'PUT' : 'POST', '/api/properties' + (id ? '/' + id : ''), body).then(function (r) { S.tab = id ? S.tab : 'pisos'; S.screen = { name: 'piso', id: r.id }; return r; });
      }, 'Guardado.').then(function () { window.scrollTo(0, 0); });
    } else if (f === 'form-contrato') {
      var sc = S.screen;
      run(function () {
        return api(sc.cid ? 'PUT' : 'POST', sc.cid ? '/api/contracts/' + sc.cid : '/api/properties/' + sc.id + '/contracts', datosContrato())
          .then(function () { S.screen = { name: 'piso', id: sc.id }; });
      }, 'Guardado.').then(function () { window.scrollTo(0, 0); });
    } else if (f === 'form-ipc') {
      var si = S.screen, nueva = null;
      run(function () {
        return api('POST', '/api/contracts/' + si.cid + '/ipc', { pct: v('ipc-pct'), date: v('ipc-fecha') }).then(function (r) { nueva = r.rent; S.screen = { name: 'piso', id: si.id }; });
      }).then(function () { if (nueva != null) { toast('Subida guardada: pagará ' + eur(nueva) + ' al mes.'); window.scrollTo(0, 0); } });
    } else if (f === 'form-factura') {
      var fb = { propertyId: Number(v('fac-piso')), kind: v('fac-tipo'), label: v('fac-otro'), amount: v('fac-importe'), billDate: v('fac-fecha') };
      var porCorreo = document.getElementById('fac-mail') && document.getElementById('fac-mail').checked, aviso = null;
      run(function () {
        fb.pdf = S.fac.b64;
        return api('POST', '/api/utilities', fb)
          .then(function (r) {
            if (!porCorreo) return r;
            /* Se envía después de guardar: si el correo falla, la factura queda guardada igualmente. */
            return api('POST', '/api/utilities/' + r.id + '/email', {}).then(function (m) { aviso = 'Factura guardada y enviada por correo a ' + m.to + '.'; return r; },
              function (e) { aviso = 'Factura guardada, pero el correo no se ha enviado: ' + e.message; return r; });
          })
          .then(function (r) {
            S.doc = null; S.pages = []; if (S.fac.url) URL.revokeObjectURL(S.fac.url); S.fac = null;
            S.tab = lv('suministros') >= 1 ? 'facturas' : S.tab; S.screen = { name: 'factura-ok', uid: r.id };
          });
      }).then(function () { window.scrollTo(0, 0); if (aviso) toast(aviso); });
    } else if (f === 'form-cobrar-todo') {
      var st = S.screen, pt = prop(st.id), ct = contrato(pt, st.cid), xt = debeDe(pt, ct), fechaT = S.cobroFecha === 'otra' ? v('cob-fecha') : S.data.today, hechoT = false;
      run(function () {
        var cadena = Promise.resolve();
        xt.d.forEach(function (mo) {
          cadena = cadena.then(function () { return api('POST', '/api/contracts/' + ct.id + '/receipts', { ym: mo.ym, amount: numES(mo.falta), date: fechaT, method: S.forma }); });
        });
        if (cobraSum()) xt.u.forEach(function (u) { cadena = cadena.then(facturaPagada(u.id, true, fechaT, S.forma)); });
        return cadena.then(function () { hechoT = true; S.screen = st.from; });
      }).then(function () { if (hechoT) { window.scrollTo(0, 0); toast(ct.tenant.split(' ')[0] + ' ya no debe nada. Cobro anotado ' + FORMAS[S.forma] + '.'); } });
    } else if (f === 'form-cobro-sum') {
      var ss = S.screen, hecho = false;
      run(function () {
        return facturaPagada(ss.uid, true, S.cobroFecha === 'otra' ? v('cob-fecha') : S.data.today, S.forma)().then(function () { hecho = true; S.screen = ss.from; });
      }).then(function () {
        if (!hecho) return;
        window.scrollTo(0, 0);
        toast('Factura anotada como cobrada ' + FORMAS[S.forma] + '.', function () { run(facturaPagada(ss.uid, false), 'Cobro quitado.'); });
      });
    } else if (f === 'form-cobro') {
      var sc = S.screen, nuevo = null;
      run(function () {
        return api('POST', '/api/contracts/' + sc.cid + '/receipts', {
          ym: sc.ym, amount: v('cob-importe'), date: S.cobroFecha === 'otra' ? v('cob-fecha') : S.data.today, method: S.forma
        }).then(function (r) { nuevo = r; S.screen = sc.from; });
      }).then(function () {
        if (!nuevo) return;
        window.scrollTo(0, 0);
        toast('Cobro anotado' + (nuevo.left > 0 ? '. Faltan ' + eur(nuevo.left) + ' de ' + mes(sc.ym) + '.' : ': ' + mes(sc.ym) + ' queda cobrado.'),
          function () { run(function () { return api('DELETE', '/api/receipts/' + nuevo.id); }, 'Cobro quitado.'); });
      });
    } else if (f === 'form-acuerdo') {
      var sa = S.screen;
      run(function () {
        return api('POST', '/api/contracts/' + sa.cid + '/agreements', { total: v('ac-total'), monthly: v('ac-mensual'), startYm: Number(v('ac-inicio')), note: v('ac-nota') })
          .then(function (r) { S.screen = { name: 'acuerdo', id: sa.id, aid: r.id }; });
      }, 'Acuerdo guardado. Puede enviárselo por WhatsApp.').then(function () { window.scrollTo(0, 0); });
    } else if (f === 'form-abono') {
      var aid = S.screen.aid;
      run(function () { return api('POST', '/api/agreements/' + aid + '/payments', { amount: v('ab-importe'), date: v('ab-fecha') }); }, 'Pago anotado.');
    } else if (f === 'form-importe') {
      var sel = v('imp-mes').split(':'), si2 = S.screen;
      run(function () {
        return api('POST', '/api/contracts/' + sel[0] + '/amount', { ym: Number(sel[1]), amount: v('imp-importe') }).then(function () { S.screen = { name: 'piso', id: si2.id }; });
      }, 'Importe guardado.').then(function () { window.scrollTo(0, 0); });
    } else if (f === 'form-invitar') {
      var nombre = v('inv-nombre'), uid = S.screen.uid, perms = {};
      PERMS.forEach(function (m) { perms[m.id] = document.getElementById('inv-' + m.id).checked; });
      if (uid) {
        run(function () { return api('PUT', '/api/helpers/' + uid, { perms: perms }).then(function () { S.screen = null; }); }, 'Permisos guardados.')
          .then(function () { window.scrollTo(0, 0); });
      } else {
        var enviado = null;
        run(function () {
          return api('POST', '/api/invites', { name: nombre, email: v('inv-mail'), perms: perms }).then(function (r) { enviado = r.email; S.screen = null; });
        }).then(function () { if (enviado) { window.scrollTo(0, 0); toast('Invitación enviada a ' + enviado + '.'); } });
      }
    } else if (f === 'form-olvido-link') {
      if (S.busy) return;
      S.busy = true;
      var oid = v('olv-id');
      api('POST', '/api/reset-link', { id: oid }).then(function () { S.err = ''; S.olvidoEnviado = oid; render(false); })
        .catch(function (e) { S.err = e.message; render(false); }).then(function () { S.busy = false; });
    } else if (f === 'form-clave-nueva') {
      if (S.busy) return;
      S.busy = true;
      api('POST', '/api/reset', { token: S.claveTok, pin: document.getElementById('cn-pin').value })
        .then(function () { S.err = ''; S.auth = 'login'; S.claveTok = ''; history.replaceState(null, '', '/app'); return load(true); })
        .then(function () { toast('Clave cambiada. Ya ha entrado.'); })
        .catch(function (e) { S.err = e.message; render(false); })
        .then(function () { S.busy = false; });
    } else if (f === 'form-olvido') {
      if (S.busy) return;
      S.busy = true;
      api('POST', '/api/reset', { phone: v('olv-tel'), code: v('olv-codigo'), pin: document.getElementById('olv-pin').value })
        .then(function () { S.err = ''; S.auth = 'login'; history.replaceState(null, '', '/app'); return load(true); })
        .then(function () { toast('Clave cambiada. Ya ha entrado.'); })
        .catch(function (e) { S.err = e.message; render(false); })
        .then(function () { S.busy = false; });
    } else if (f === 'form-fin') {
      var sf = S.screen;
      run(function () { return api('POST', '/api/contracts/' + sf.cid + '/end', { endDate: v('fin-fecha') }).then(function () { S.screen = { name: 'piso', id: sf.id }; }); },
        'Contrato finalizado.').then(function () { window.scrollTo(0, 0); });
    } else if (f === 'form-fiscal') {
      run(function () {
        return api('PUT', '/api/me/fiscal', { name: v('fis-nombre'), nif: v('fis-nif'), series: v('fis-serie'), street: v('fis-calle'), number: v('fis-num'),
          zip: v('fis-cp'), town: v('fis-pob'), city: v('fis-mun'), province: v('fis-prov'), phone: v('fis-tel'), email: v('fis-mail'), iban: v('fis-iban') });
      }, 'Datos fiscales guardados.');
    } else if (f === 'form-equipo') {
      var fe = document.getElementById('form-equipo'), euid = fe.getAttribute('data-uid'), eperms = {};
      PERMS_EQUIPO.forEach(function (pm) { eperms[pm[0]] = document.getElementById('eqp-' + pm[0]).checked; });
      run(function () {
        return (euid ? api('PUT', '/api/pro/staff/' + euid, { perms: eperms }) : api('POST', '/api/pro/staff', { name: v('eq-nombre'), email: v('eq-mail'), perms: eperms }))
          .then(function () { S.screen = { name: 'equipo' }; });
      }, euid ? 'Permisos guardados.' : 'Invitación enviada: le llegará un correo para crear su contraseña.');
    } else if (f === 'form-asesor') {
      run(function () { return api('POST', '/api/asesor-invite', { name: v('as-nombre'), email: v('as-mail') }); }, 'Invitación enviada a su asesor.');
    } else if (f === 'form-cliente') {
      var acc = (document.querySelector('input[name=acceso]:checked') || {}).value || 'none';
      run(function () {
        return api('POST', '/api/pro/clients', { name: v('cli-nombre'), access: acc, email: v('cli-mail') }).then(function (r) {
          S.cartera = String(r.id); S.tab = 'pisos'; S.screen = null; S.proClients = null;
        });
      }, 'Cliente añadido. Ahora dé de alta sus inmuebles.');
    } else if (f === 'form-acceso') {
      var cid2 = S.screen.id, acc2 = (document.querySelector('input[name=acceso]:checked') || {}).value;
      run(function () { return api('PUT', '/api/pro/clients/' + cid2, { access: acc2, email: v('acc-mail') }).then(function () { S.proClients = null; S.screen = null; }); },
        acc2 === 'none' ? 'Acceso guardado.' : 'Acceso guardado. Si es la primera vez, le hemos enviado un correo para crear su clave.');
    } else if (f === 'form-fin-cliente') {
      var cid3 = S.screen.id;
      run(function () { return api('POST', '/api/pro/clients/' + cid3 + '/end', { email: v('fin-mail') }).then(function () { S.proClients = null; S.screen = null; }); },
        'Ya no lleva a este cliente. Él conserva sus datos.');
    } else if (f === 'form-borrar-cliente') {
      var cid4 = S.screen.id;
      run(function () { return api('DELETE', '/api/pro/clients/' + cid4, { confirm: v('borrar-cli') }).then(function () { S.proClients = null; S.screen = null; }); },
        'Cliente borrado.');
    } else if (f === 'form-borrar-cuenta') {
      if (S.busy) return;
      S.busy = true;
      api('POST', '/api/me/delete', { pin: document.getElementById('borrar-pin').value }).then(function () {
        try { localStorage.removeItem('klyp_cartera'); localStorage.removeItem('klyp_no_instalar'); } catch (e) { /* sin almacenamiento */ }
        S.data = null; S.cartera = null; S.tab = 'inicio'; S.screen = null; S.err = ''; S.auth = 'login';
        render(true); toast('Su cuenta y todos sus datos se han borrado.');
      }).catch(fail).then(function () { S.busy = false; });
    } else if (f === 'form-clave') {
      run(function () {
        return api('POST', '/api/password', { current: document.getElementById('clave-actual').value, pin: document.getElementById('clave-nueva').value });
      }, 'Clave cambiada.');
    } else if (f === 'form-invitacion' || f === 'form-crear') {
      if (S.busy) return;
      S.busy = true;
      var req = f === 'form-invitacion'
        ? api('POST', '/api/invitation/accept', { token: S.invToken, name: v('invi-nombre'), phone: v('invi-tel'), pin: document.getElementById('invi-pin').value })
        : api('POST', '/api/activate', { token: S.activar, pin: document.getElementById('crear-pin').value });
      req.then(function (r) {
        if (r && r.ownerId) S.cartera = String(r.ownerId);
        S.err = ''; S.auth = 'login'; S.invToken = ''; S.activar = ''; S.tab = 'inicio';
        history.replaceState(null, '', '/app');
        return load(true).then(function () { toast(f === 'form-invitacion' ? 'Invitación aceptada. ¡Bienvenido!' : 'Contraseña guardada. ¡Bienvenido!'); });
      }).catch(function (e) { S.err = e.message; render(false); }).then(function () { S.busy = false; });
    }
  });

  /* ---------- arranque ---------- */
  api('GET', '/api/info').then(function (d) { S.support = d.support || ''; if (!S.data && S.auth === 'olvido') render(false); }).catch(function () { });
  /* Enlace del correo de activación: activa la cuenta y deja la sesión abierta. */
  /* Si el enlace pide crear la contraseña o aceptar una invitación, se muestra esa pantalla y no se carga la app. */
  var inicio = Promise.resolve(true), parar = function (e) { S.err = e.message; S.auth = 'login'; S.invToken = ''; S.activar = ''; history.replaceState(null, '', '/app'); return true; };
  if (S.claveTok) {
    inicio = Promise.resolve(false); render(true);  // enlace de «He olvidado mi clave»: primero la clave nueva
  } else if (S.invToken) {
    inicio = api('POST', '/api/invitation/info', { token: S.invToken }).then(function (i) { S.invInfo = i; S.auth = 'invitacion'; render(true); return false; }, parar);
  } else if (S.activar) {
    inicio = api('POST', '/api/activate', { token: S.activar, check: true }).then(function (r) {
      if (r.needPin) { S.crear = r; S.auth = 'crear'; render(true); return false; }
      return api('POST', '/api/activate', { token: S.activar }).then(function (a) {
        if (a.ownerId) S.cartera = String(a.ownerId);
        S.activar = ''; history.replaceState(null, '', '/app');
        setTimeout(function () { toast('Cuenta activada. ¡Bienvenido a Kobro!'); }, 300);
        return true;
      });
    }).catch(parar);
  }
  inicio.then(function (seguir) { if (seguir) return load(true); }).catch(function (e) {
    if (e.status === 401) { render(true); return; }
    if (e.code === 'paused') { pausa(e.message); return; }
    view.innerHTML = '<header><h1>Kobro</h1></header><p class="err">' + esc(e.message) + '</p><button class="btn" onclick="location.reload()">Probar otra vez</button>';
  });

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () { navigator.serviceWorker.register('/sw.js').catch(function () { }); });
  }
})();
