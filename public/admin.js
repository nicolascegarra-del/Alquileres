/* Kobro: panel de administración. */
(function () {
  'use strict';
  var D = null, toastT = null;
  var $ = function (id) { return document.getElementById(id); };
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function fecha(iso) { if (!iso) return 'Nunca'; var a = iso.split('-'); return a[2] + '/' + a[1] + '/' + a[0]; }
  function api(method, url, body) {
    return fetch(url, { method: method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (!r.ok) { var e = new Error(j.error || 'No se ha podido completar.'); e.status = r.status; throw e; }
          return j;
        });
      });
  }
  function toast(t) {
    clearTimeout(toastT); $('toast').textContent = t; $('toast').hidden = false;
    toastT = setTimeout(function () { $('toast').hidden = true; }, 4000);
  }
  function plan(id) { return D.plans.filter(function (p) { return p.id === id; })[0]; }
  var MODS = [['pagos', 'Pagos'], ['inmuebles', 'Inmuebles']], VER = null;
  var FEATS = [['suministros', 'Suministros'], ['impuestos', 'Impuestos'], ['facturas', 'Facturas de alquiler']];
  function limite(u) { return u.maxProps != null ? u.maxProps : plan(u.planId).maxProperties; }
  function tope(n) { return n == null ? 'sin límite' : n; }

  function render() {
    var q = $('buscar').value.trim().toLowerCase();
    var us = D.users.filter(function (u) { return !q || u.name.toLowerCase().indexOf(q) >= 0 || u.phone.indexOf(q) >= 0 || (u.email || '').indexOf(q) >= 0; });
    $('stats').innerHTML = '<div class="card"><p class="muted">Usuarios</p><p class="price">' + D.users.length + '</p></div>' +
      D.plans.map(function (p) {
        return '<div class="card"><p class="muted">Plan ' + esc(p.name) + '</p><p class="price">' +
          D.users.filter(function (u) { return u.planId === p.id; }).length + '</p></div>';
      }).join('') +
      '<div class="card"><p class="muted">Inmuebles</p><p class="price">' + D.users.reduce(function (a, u) { return a + u.properties; }, 0) + '</p></div>';
    $('usuarios').innerHTML = us.length ? us.map(function (u) {
      var p = plan(u.planId);
      var tipo = u.isAdmin ? '' : u.accountType === 'gestoria'
        ? '<br><span class="pill deal">Gestoría · ' + esc(u.orgName) + ' · ' + u.proClients + (u.proClients === 1 ? ' cliente' : ' clientes') + '</span> ' +
          (u.proPaid ? '<span class="pill ok">Activa (paga)</span> <button class="btn plain" data-pro="' + u.id + '" data-v="0">Quitar pago</button>'
            : (u.proActive ? '<span class="pill warn">Prueba hasta ' + fecha(u.trialUntil) + '</span>' : '<span class="pill bad">En pausa</span>') +
              ' <button class="btn" data-pro="' + u.id + '" data-v="1">Marcar como pagada</button> <button class="btn plain" data-prueba="' + u.id + '">+15 días de prueba</button>')
        : u.accountType === 'empleado' ? '<br><span class="pill deal">Empleado de ' + esc(u.orgName || 'una gestoría') + '</span>'
        : u.accountType === 'asesor' ? '<br><span class="pill deal">Asesor fiscal' + (u.orgName ? ' · ' + esc(u.orgName) : '') + ' (gratis)</span>'
        : u.managedBy ? '<br><span class="pill none">Cliente de ' + esc(u.managedBy) + '</span>'
        : u.authorized
        ? '<br><span class="pill none">Autorizado' + (u.helps.length ? ' de ' + esc(u.helps.join(', ')) : '') + '</span> <button class="btn plain" data-tipo="' + u.id + '" data-v="owner">Pasar a propietario</button>'
        : (u.helps.length ? '<br><span class="muted">Propietario · también ayuda a ' + esc(u.helps.join(', ')) + '</span>' +
          (u.properties === 0 ? ' <button class="btn plain" data-tipo="' + u.id + '" data-v="authorized">Pasar a autorizado</button>' : '') : '');
      tipo += (u.referredBy ? '<br><span class="pill none">Recomendado por ' + esc(u.referredBy) + '</span>' : '') +
        (u.referrals ? ' <span class="pill ok">' + u.referrals + (u.referrals === 1 ? ' recomendación' : ' recomendaciones') + '</span>' : '');
      return '<tr><td><b>' + esc(u.name) + '</b>' + (u.isAdmin ? ' <span class="pill ok">Admin</span>' : '') + tipo + '</td>' +
        '<td class="num">' + (u.phone.indexOf('@') < 0 ? esc(u.phone) : '—') + '</td><td>' + esc(u.email || '—') +
        (u.activated ? '' : '<br><span class="pill warn">' + (u.mustSetPin ? 'Sin contraseña todavía' : 'Sin activar') + '</span>' +
          (u.mustSetPin ? '' : ' <button class="btn plain" data-activar="' + u.id + '">Activar</button>') +
          (u.email ? ' <button class="btn plain" data-reenviar="' + u.id + '">Reenviar correo</button>' : '')) + '</td><td class="num">' + fecha(u.createdAt) + '</td><td class="num">' + fecha(u.lastSeen) + '</td>' +
        '<td class="num">' + u.properties + ' / ' + tope(limite(u)) + (u.maxProps != null ? ' <span class="pill warn">propio</span>' : '') +
        ' <button class="btn plain" data-ver="' + u.id + '">Ver</button></td><td class="num">' + u.helpers + ' / ' + tope(p.maxHelpers) + '</td>' +
        '<td><select data-plan-user="' + u.id + '" aria-label="Plan de ' + esc(u.name) + '">' + D.plans.map(function (x) {
          return '<option value="' + x.id + '"' + (x.id === u.planId ? ' selected' : '') + '>' + esc(x.name) + '</option>';
        }).join('') + '</select>' +
        (u.trialUntil ? '<br><span class="pill warn">Prueba hasta ' + fecha(u.trialUntil) + '</span>' : '') +
        (u.planRequest ? '<br><span class="pill ok">Pide ' + esc((plan(u.planRequest) || {}).name || '') + ' (' + fecha(u.planRequestDate) + ')</span>' : '') + '</td>' +
        '<td>' + (u.taxesEnabled ? '<span class="pill ok">Activado</span> <button class="btn plain" data-imp="' + u.id + '" data-v="0">Desactivar</button>'
          : '<span class="pill none">No</span> <button class="btn" data-imp="' + u.id + '" data-v="1">Activar</button>') + '</td>' +
        '<td>' + (u.disabled.indexOf('suministros') < 0
          ? '<span class="pill ok">Activadas</span> <button class="btn plain" data-sum="' + u.id + '" data-v="0">Desactivar</button>'
          : '<span class="pill bad">Desactivadas</span> <button class="btn" data-sum="' + u.id + '" data-v="1">Activar</button>') + '</td>' +
        '<td>' + MODS.map(function (m) {
          return '<label class="mod"><input type="checkbox" data-mod-user="' + u.id + '" value="' + m[0] + '"' + (u.disabled.indexOf(m[0]) < 0 ? ' checked' : '') + '>' + m[1] + '</label>';
        }).join('') + '</td>' +
        '<td>' + (u.blocked ? '<span class="pill bad">Desactivado</span> <button class="btn" data-bloquear="' + u.id + '" data-v="0">Activar</button>'
          : '<span class="pill ok">Activo</span> <button class="btn plain" data-bloquear="' + u.id + '" data-v="1">Desactivar</button>') + '</td>' +
        '<td><button class="btn" data-reset="' + u.id + '">Código de recuperación</button></td></tr>';
    }).join('') : '<tr><td colspan="13" class="muted">' + (D.users.length ? 'Ningún usuario coincide con la búsqueda.' : 'Todavía no se ha dado de alta nadie.') + '</td></tr>';
    $('planes').innerHTML = D.plans.map(function (p) {
      return '<tr><td><input type="text" id="pl-nombre-' + p.id + '" value="' + esc(p.name) + '" maxlength="30" aria-label="Nombre del plan">' +
        (p.kind === 'pro' ? '<br><span class="pill deal">Gestorías</span>' : '') + '</td>' +
        '<td><input type="text" id="pl-precio-' + p.id + '" value="' + esc(p.price) + '" maxlength="30" aria-label="Precio al mes"></td>' +
        '<td><input type="text" id="pl-anual-' + p.id + '" value="' + esc(p.priceYear || '') + '" maxlength="30" aria-label="Precio al año"></td>' +
        '<td><input type="number" id="pl-inm-' + p.id + '" value="' + (p.maxProperties == null ? '' : p.maxProperties) + '" min="0" placeholder="Sin límite" aria-label="Máximo de inmuebles"></td>' +
        '<td><input type="number" id="pl-ayu-' + p.id + '" value="' + (p.maxHelpers == null ? '' : p.maxHelpers) + '" min="0" placeholder="Sin límite" aria-label="Máximo de ayudantes"></td>' +
        '<td>' + FEATS.map(function (f) {
          return '<label class="mod"><input type="checkbox" id="pl-f-' + f[0] + '-' + p.id + '"' + (p.features[f[0]] ? ' checked' : '') + '>' + f[1] + '</label>';
        }).join('') + '</td>' +
        '<td><button class="btn primary" data-guardar-plan="' + p.id + '">Guardar</button></td></tr>';
    }).join('');
  }

  var SMTP = ['host', 'port', 'security', 'user', 'from_addr', 'from_name', 'reply_to'];
  function renderSmtp(c) {
    SMTP.forEach(function (k) { $('smtp-' + k).value = c[k] || (k === 'security' ? 'starttls' : ''); });
    $('smtp-password').value = '';
    $('smtp-pass-ayuda').textContent = c.hasPassword ? 'Hay una guardada. Déjela vacía para no cambiarla.' : '';
    $('smtp-estado').innerHTML = c.ready ? '<span class="pill ok">Configurado: se envían los correos de activación y las facturas</span>'
      : '<span class="pill bad">Sin configurar: nadie puede crear una cuenta nueva hasta que lo configure</span>';
    $('aviso-smtp').hidden = c.ready;
  }
  function usuario(id) { return D.users.filter(function (x) { return x.id === Number(id); })[0]; }
  /* Inmuebles de un usuario y su límite propio. */
  function detalle() {
    var u = usuario(VER); if (!u) return;
    var p = plan(u.planId), box = $('detalle');
    box.hidden = false; box.innerHTML = '<p class="muted">Cargando…</p>';
    api('GET', '/api/admin/users/' + u.id + '/properties').then(function (r) {
      box.innerHTML = '<div class="topbar"><h3>Inmuebles de ' + esc(u.name) + ' (' + r.properties.length + ')</h3><button class="btn mini plain" id="detalle-cerrar">Cerrar</button></div>' +
        (r.properties.length ? '<div class="tablewrap"><table><thead><tr><th>Nombre</th><th>Dirección</th><th>Inquilino ahora</th><th>Facturas</th><th>Alta</th></tr></thead><tbody>' +
          r.properties.map(function (x) {
            return '<tr><td><b>' + esc(x.alias || '—') + '</b></td><td>' + esc(x.address) + '</td><td>' + esc(x.tenant || 'Sin inquilino') + '</td>' +
              '<td>' + (x.utilities ? 'Sí · ' + x.bills + (x.bills === 1 ? ' factura' : ' facturas') : 'No') + '</td><td class="num">' + fecha(x.createdAt) + '</td></tr>';
          }).join('') + '</tbody></table></div>' : '<p class="muted">Todavía no ha dado de alta ningún inmueble.</p>') +
        '<label class="f" style="max-width:420px">Límite de inmuebles para este usuario<small>Déjelo vacío para usar el de su plan ' + esc(p.name) + ' (' + tope(p.maxProperties) + '). ' +
        'Si pone un número, vale solo para este usuario, cambie o no de plan.</small>' +
        '<input type="number" id="detalle-limite" min="0" placeholder="El del plan (' + tope(p.maxProperties) + ')" value="' + (u.maxProps == null ? '' : u.maxProps) + '"></label>' +
        '<button class="btn primary" style="max-width:420px" data-limite="' + u.id + '">Guardar límite</button>' +
        '<div class="card stack peligro"><h3>Borrar datos de este usuario</h3>' +
        (u.countFrom ? '<p>Ahora cuenta desde el <b>' + fecha(u.countFrom) + '</b>: los meses anteriores no aparecen.</p>' : '') +
        '<label class="f" style="max-width:520px">¿Qué quiere borrar?<small>«Empezar de cero» borra cobros, acuerdos y facturas.</small><select id="wipe-mode">' +
        '<option value="datos">Empezar de cero (se conservan inmuebles e inquilinos)</option>' +
        '<option value="todo">Borrar todo (también inmuebles e inquilinos)</option></select></label>' +
        '<label class="f" style="max-width:300px">Contar desde<small>Los meses anteriores a esta fecha no aparecerán ni contarán como deuda. Vacío: sin límite.</small>' +
        '<input type="date" id="wipe-desde" value="' + (new Date().getFullYear() + 1) + '-01-01"></label>' +
        '<label class="f" style="max-width:420px">Para confirmar, escriba <b>' + esc((u.email || u.phone).toLowerCase()) + '</b><input type="text" id="wipe-confirm" autocomplete="off" autocapitalize="none"></label>' +
        '<p class="err">No se puede deshacer. Antes, haga una copia de seguridad del volumen /data.</p>' +
        '<button class="btn danger" style="max-width:420px" data-wipe="' + u.id + '">Borrar</button></div>';
      box.scrollIntoView({ block: 'start', behavior: 'smooth' });
    }).catch(function (e) { box.innerHTML = '<p class="err">' + esc(e.message) + '</p>'; });
  }
  $('alta').addEventListener('submit', function (ev) {
    ev.preventDefault();
    api('POST', '/api/admin/users', { name: $('alta-nombre').value, email: $('alta-mail').value, planId: Number($('alta-plan').value) })
      .then(function (r) { ev.target.reset(); toast('Alta hecha. Correo enviado a ' + r.email + '.'); return load(); })
      .catch(function (e) { toast(e.message); });
  });
  /* ---------- textos de los mensajes ---------- */
  var EJEMPLO = { nombre: 'Luis', inquilino: 'Luis Gil', direccion: 'Calle Sol 3, 2º B', inmueble: 'Piso Centro', propietario: 'Óscar Nicolás',
    deuda: 'el alquiler de octubre (400 €) y una factura de suministros (35 €)', total: '435 €', tipo: 'luz', fecha: '18/11/2026', importe: '45,30 €',
    enlace: location.origin + '/factura/…', deuda_total: '1.200 €', cuota: '200 €', con_renta: ' además de la renta (600 € en total cada mes)',
    desde: 'diciembre', hasta: 'mayo de 2027', pagado: '200 €', queda: '1.000 €', situacion: ' Lleva pagados 200 € y quedan 1.000 €.',
    numero: '2027-A-0001', mes: 'enero de 2027' };
  var PL = [], ultimo = null;
  function rellena(t) { return String(t || '').replace(/\{(\w+)\}/g, function (m, k) { return EJEMPLO.hasOwnProperty(k) ? EJEMPLO[k] : m; }); }
  function renderPlantillas() {
    $('plantillas').innerHTML = PL.map(function (t) {
      return '<details class="card plantilla-d" style="max-width:760px"' + (ABIERTA === t.id ? ' open' : '') + ' data-tpl-d="' + t.id + '"><summary><span><b>' + esc(t.name) + '</b><br><span class="muted">' + esc(t.channel) + '</span></span>' +
        (t.custom ? '<span class="pill warn">Personalizado</span>' : '<span class="pill none">Original</span>') + '</summary>' +
        '<form class="stack plantilla" data-tpl="' + t.id + '">' +
        (t.hasSubject ? '<label class="f">Asunto<input type="text" name="subject" maxlength="300" value="' + esc(t.subject) + '"></label>' : '') +
        '<label class="f">Texto<textarea name="body" rows="' + Math.min(12, Math.max(4, t.body.split('\n').length + 2)) + '">' + esc(t.body) + '</textarea></label>' +
        (Object.keys(t.vars).length ? '<div class="vars">' + Object.keys(t.vars).map(function (k) {
          return '<button type="button" class="var" data-var="' + k + '" title="' + esc(t.vars[k]) + '">{' + k + '}</button>';
        }).join('') + '</div><details><summary class="muted">Qué es cada variable</summary><ul class="clean">' + Object.keys(t.vars).map(function (k) {
          return '<li><b>{' + k + '}</b>: ' + esc(t.vars[k]) + '</li>'; }).join('') + '</ul></details>' : '') +
        '<div class="msg previa"><b>Vista previa con datos de ejemplo:</b><br>' + vista(t.hasSubject ? t.subject : null, t.body) + '</div>' +
        '<div class="btn-row"><button class="btn primary" type="submit">Guardar</button>' +
        (t.custom ? '<button class="btn plain" type="button" data-restaurar="' + t.id + '">Restaurar el original</button>' : '<span></span>') + '</div></form></details>';
    }).join('');
  }
  /* Recordar qué texto estaba abierto al guardar (se vuelve a pintar la lista). */
  var ABIERTA = null;
  document.addEventListener('toggle', function (ev) {
    var d = ev.target; if (!d.getAttribute || !d.getAttribute('data-tpl-d')) return;
    if (d.open) ABIERTA = d.getAttribute('data-tpl-d'); else if (ABIERTA === d.getAttribute('data-tpl-d')) ABIERTA = null;
  }, true);
  function vista(subject, body) {
    return (subject != null ? '<b>Asunto:</b> ' + esc(rellena(subject)) + '<br><br>' : '') + esc(rellena(body)).replace(/\n/g, '<br>');
  }
  function cargaPlantillas() { return api('GET', '/api/admin/templates').then(function (r) { PL = r.templates; renderPlantillas(); }); }
  $('plantillas').addEventListener('focusin', function (ev) { if (ev.target.name === 'subject' || ev.target.name === 'body') ultimo = ev.target; });
  $('plantillas').addEventListener('input', function (ev) {
    var f = ev.target.form; if (!f) return;
    f.querySelector('.previa').innerHTML = '<b>Vista previa con datos de ejemplo:</b><br>' + vista(f.subject ? f.subject.value : null, f.body.value);
  });
  $('plantillas').addEventListener('click', function (ev) {
    var b = ev.target.closest('button'); if (!b) return;
    var f = b.form || b.closest('form');
    if (b.getAttribute('data-var')) {
      var campo = ultimo && f.contains(ultimo) ? ultimo : f.body, ins = '{' + b.getAttribute('data-var') + '}';
      var a = campo.selectionStart == null ? campo.value.length : campo.selectionStart, z = campo.selectionEnd == null ? a : campo.selectionEnd;
      campo.value = campo.value.slice(0, a) + ins + campo.value.slice(z); campo.focus(); campo.selectionStart = campo.selectionEnd = a + ins.length;
      campo.dispatchEvent(new Event('input', { bubbles: true }));
    }
    if (b.getAttribute('data-restaurar')) {
      api('PUT', '/api/admin/templates/' + b.getAttribute('data-restaurar'), { reset: true }).then(cargaPlantillas).then(function () { toast('Texto original restaurado.'); })
        .catch(function (e) { toast(e.message); });
    }
  });
  $('plantillas').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var f = ev.target;
    api('PUT', '/api/admin/templates/' + f.getAttribute('data-tpl'), { subject: f.subject ? f.subject.value : '', body: f.body.value })
      .then(cargaPlantillas).then(function () { toast('Texto guardado.'); }).catch(function (e) { toast(e.message); });
  });

  var IA = null;
  function renderIa(c) {
    IA = c;
    $('ia-provider').innerHTML = '<option value="">Sin IA (rellenar a mano)</option>' + Object.keys(c.names).map(function (k) {
      return '<option value="' + k + '"' + (c.provider === k ? ' selected' : '') + '>' + esc(c.names[k]) + '</option>';
    }).join('');
    $('ia-model').value = c.model || '';
    $('ia-key').value = '';
    $('ia-key-ayuda').textContent = c.hasKey ? 'Hay una guardada. Déjela vacía para no cambiarla.' : '';
    ayudaModelo();
    $('ia-estado').innerHTML = c.ready ? '<span class="pill ok">Activada: ' + esc(c.names[c.provider]) + '</span>' : '<span class="pill warn">Sin IA: las facturas se rellenan a mano</span>';
  }
  function ayudaModelo() {
    var p = $('ia-provider').value;
    $('ia-model').placeholder = p && IA ? IA.defaults[p] : '';
    $('ia-model-ayuda').textContent = p && IA ? 'Déjelo vacío para usar el recomendado: ' + IA.defaults[p] + '.' : '';
  }
  $('ia-provider').addEventListener('change', ayudaModelo);
  $('ia').addEventListener('submit', function (ev) {
    ev.preventDefault();
    api('PUT', '/api/admin/ai', { provider: $('ia-provider').value, key: $('ia-key').value, model: $('ia-model').value })
      .then(function () { return api('GET', '/api/admin/ai'); }).then(function (c) { renderIa(c); toast('Guardado. Pulse «Probar» para comprobarlo.'); })
      .catch(function (e) { toast(e.message); });
  });
  $('ia-probar').addEventListener('click', function (ev) {
    var b = ev.target, out = $('ia-resultado');
    b.disabled = true; b.textContent = 'Probando…'; out.hidden = true;
    api('POST', '/api/admin/ai/test', {}).then(function (r) {
      var bien = r.kind === r.expected.kind && r.amount === r.expected.amount && r.billDate === r.expected.billDate;
      out.textContent = (bien ? 'Funciona. ' : 'Responde, pero no ha leído bien la factura de prueba. ') +
        'Ha leído: ' + r.kind + ', ' + (r.amount == null ? 'sin importe' : r.amount + ' €') + ', fecha ' + (r.billDate || 'sin fecha') + (r.address ? ', ' + r.address : '') + '.';
      out.hidden = false;
    }).catch(function (e) { out.textContent = e.message; out.hidden = false; })
      .then(function () { b.disabled = false; b.textContent = 'Probar'; });
  });
  /* ---------- correos captados y IPC ---------- */
  var LEADS = [];
  function renderLeads(ls) {
    LEADS = ls;
    var activos = ls.filter(function (l) { return !l.unsubscribed; }).length;
    $('leads-resumen').textContent = ls.length + (ls.length === 1 ? ' correo' : ' correos') + ', ' + activos + ' sin darse de baja.';
    $('leads').innerHTML = ls.length ? ls.map(function (l) {
      return '<tr><td>' + esc(l.email) + '</td><td>' + esc(l.source) + '</td><td class="num">' + fecha(l.createdAt.slice(0, 10)) + '</td><td>' +
        (l.unsubscribed ? '<span class="pill bad">De baja</span>' : '<span class="pill ok">Acepta correos</span>') + '</td></tr>';
    }).join('') : '<tr><td colspan="4" class="muted">Todavía nadie ha pedido la plantilla.</td></tr>';
  }
  $('leads-csv').addEventListener('click', function () {
    var q = function (v) { return '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"'; };
    var csv = ['correo;origen;alta;consentimiento;baja'].concat(LEADS.map(function (l) {
      return [l.email, l.source, l.createdAt, l.consentAt, l.unsubscribed || ''].map(q).join(';');
    })).join('\r\n');
    var a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' }));
    a.download = 'correos-web.csv'; a.click();
  });
  var MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
  function renderIpc(d) {
    $('ipc-estado').textContent = d.fromIne ? 'Última descarga del INE: ' + new Date(d.updatedAt * 1000).toLocaleString('es-ES') + '.'
      : 'Todavía no se ha podido descargar nada del INE. Mientras tanto, la calculadora solo muestra los datos que ponga aquí.';
    $('ipc').innerHTML = d.months.length ? d.months.map(function (m) {
      var a = m.ym.split('-');
      return '<tr><td>' + MESES[Number(a[1]) - 1] + ' de ' + a[0] + '</td><td class="num">' + String(m.pct).replace('.', ',') + ' %</td><td>' +
        (m.manual ? '<span class="pill warn">Puesto a mano</span>' : 'INE') + '</td></tr>';
    }).join('') : '<tr><td colspan="3" class="muted">Sin datos.</td></tr>';
  }
  $('ipc-guardar').addEventListener('click', function () {
    api('PUT', '/api/admin/ipc', { ym: $('ipc-mes').value, pct: $('ipc-pct').value }).then(function (d) { renderIpc(d); toast('Dato guardado.'); })
      .catch(function (e) { toast(e.message); });
  });

  $('contacto-guardar').addEventListener('click', function () {
    api('PUT', '/api/admin/contact', { email: $('contacto').value }).then(function () { toast('Correo guardado.'); }).catch(function (e) { toast(e.message); });
  });

  function load() {
    return Promise.all([api('GET', '/api/admin/overview'), api('GET', '/api/admin/smtp'), api('GET', '/api/admin/ai'),
      api('GET', '/api/admin/leads'), api('GET', '/api/admin/ipc')]).then(function (r) {
      D = r[0]; $('panel').hidden = false; render(); $('contacto').value = D.contactEmail || ''; renderSmtp(r[1]); renderIa(r[2]); renderLeads(r[3].leads); renderIpc(r[4]);
      if (!PL.length) cargaPlantillas().catch(function (e) { toast(e.message); });
      var sel = $('alta-plan'), prev = sel.value;
      sel.innerHTML = D.plans.map(function (p) { return '<option value="' + p.id + '">' + esc(p.name) + '</option>'; }).join('');
      if (prev) sel.value = prev;
    });
  }
  $('smtp').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var body = { password: $('smtp-password').value };
    SMTP.forEach(function (k) { body[k] = $('smtp-' + k).value; });
    api('PUT', '/api/admin/smtp', body).then(function () { return api('GET', '/api/admin/smtp'); })
      .then(function (c) { renderSmtp(c); toast('Datos del correo guardados. Envíe una prueba para comprobarlos.'); })
      .catch(function (e) { toast(e.message); });
  });
  $('smtp-test').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var b = ev.target.querySelector('button'); b.disabled = true; b.textContent = 'Enviando…';
    api('POST', '/api/admin/smtp/test', { to: $('smtp-to').value })
      .then(function () { toast('Correo de prueba enviado. Mire la bandeja de entrada (y la de correo no deseado).'); })
      .catch(function (e) { toast(e.message); })
      .then(function () { b.disabled = false; b.textContent = 'Enviar prueba'; });
  });
  function change(promise, msg) {
    promise.then(load).then(function () { toast(msg); }).catch(function (e) { toast(e.message); load().catch(function () { }); });
  }

  $('buscar').addEventListener('input', function () { if (D) render(); });
  document.addEventListener('change', function (ev) {
    var id = ev.target.getAttribute('data-plan-user');
    if (id) change(api('PUT', '/api/admin/users/' + id, { planId: Number(ev.target.value) }), 'Plan cambiado.');
    var mu = ev.target.getAttribute('data-mod-user');
    if (mu) {
      var off = [].filter.call(document.querySelectorAll('[data-mod-user="' + mu + '"]'), function (c) { return !c.checked; }).map(function (c) { return c.value; });
      if (usuario(mu).disabled.indexOf('suministros') >= 0) off.push('suministros');
      change(api('PUT', '/api/admin/users/' + mu, { disabled: off }), 'Apartados guardados.');
    }
  });
  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('button'); if (!b) return;
    var u = b.getAttribute('data-bloquear'), p = b.getAttribute('data-guardar-plan'), rs = b.getAttribute('data-reset');
    var pro = b.getAttribute('data-pro'), prueba = b.getAttribute('data-prueba');
    if (pro) change(api('PUT', '/api/admin/users/' + pro, { proPaid: b.getAttribute('data-v') === '1' }), b.getAttribute('data-v') === '1' ? 'Gestoría activada.' : 'Pago quitado: la gestoría se pausará si no está en prueba.');
    if (prueba) change(api('PUT', '/api/admin/users/' + prueba, { trialDays: 15 }), 'Prueba alargada 15 días desde hoy.');
    var su = b.getAttribute('data-sum'), ver = b.getAttribute('data-ver'), lim = b.getAttribute('data-limite');
    var act = b.getAttribute('data-activar'), ree = b.getAttribute('data-reenviar');
    var tp = b.getAttribute('data-tipo');
    if (tp) change(api('PUT', '/api/admin/users/' + tp, { accountType: b.getAttribute('data-v') }),
      b.getAttribute('data-v') === 'owner' ? 'Ahora es propietario: puede tener alquileres propios.' : 'Ahora es usuario autorizado.');
    var imp = b.getAttribute('data-imp');
    if (imp) change(api('PUT', '/api/admin/users/' + imp, { taxesEnabled: b.getAttribute('data-v') === '1' }), b.getAttribute('data-v') === '1' ? 'Impuestos activado.' : 'Impuestos desactivado.');
    if (act) change(api('PUT', '/api/admin/users/' + act, { activate: true }), 'Cuenta activada. Ya puede entrar.');
    if (ree) change(api('POST', '/api/admin/users/' + ree + '/activation', {}).then(function (r) { return r; }), 'Correo de activación enviado.');
    if (su) {
      var off = usuario(su).disabled.filter(function (x) { return x !== 'suministros'; });
      if (b.getAttribute('data-v') === '0') off.push('suministros');
      change(api('PUT', '/api/admin/users/' + su, { disabled: off }), b.getAttribute('data-v') === '0' ? 'Facturas de suministros desactivadas para este usuario.' : 'Facturas de suministros activadas.');
    }
    if (ver) { VER = Number(ver); detalle(); }
    if (b.id === 'detalle-cerrar') { VER = null; $('detalle').hidden = true; }
    var wp = b.getAttribute('data-wipe');
    if (wp) {
      b.disabled = true;
      api('POST', '/api/admin/users/' + wp + '/wipe', { mode: $('wipe-mode').value, countFrom: $('wipe-desde').value, confirm: $('wipe-confirm').value })
        .then(function (r) { toast(r.properties ? 'Datos borrados. Se conservan ' + r.properties + ' inmuebles y sus inquilinos.' : 'Datos borrados.'); return load(); })
        .then(function () { detalle(); }).catch(function (e) { toast(e.message); b.disabled = false; });
    }
    if (lim) change(api('PUT', '/api/admin/users/' + lim, { maxProps: $('detalle-limite').value }).then(function (r) { setTimeout(detalle, 300); return r; }), 'Límite guardado.');
    if (rs) api('POST', '/api/admin/users/' + rs + '/reset', {}).then(function (r) {
      $('reset-nombre').textContent = r.name; $('reset-codigo').textContent = r.code; $('reset-box').hidden = false;
      $('reset-box').scrollIntoView({ block: 'center' });
    }).catch(function (e) { toast(e.message); });
    if (u) change(api('PUT', '/api/admin/users/' + u, { blocked: b.getAttribute('data-v') === '1' }), b.getAttribute('data-v') === '1' ? 'Cuenta desactivada.' : 'Cuenta activada.');
    if (p) change(api('PUT', '/api/admin/plans/' + p, {
      name: $('pl-nombre-' + p).value, price: $('pl-precio-' + p).value, priceYear: $('pl-anual-' + p).value,
      maxProperties: $('pl-inm-' + p).value, maxHelpers: $('pl-ayu-' + p).value,
      features: FEATS.reduce(function (o, f) { o[f[0]] = $('pl-f-' + f[0] + '-' + p).checked; return o; }, {})
    }), 'Plan guardado.');
  });

  function start() {
    return load().then(function () { $('aviso').hidden = true; $('entrar').hidden = true; }).catch(function (e) {
      $('entrar').hidden = e.status !== 401;
      $('aviso').hidden = e.status === 401;
      $('aviso').textContent = e.message;
    });
  }
  $('entrar').addEventListener('submit', function (ev) {
    ev.preventDefault();
    api('POST', '/api/login', { phone: $('adm-id').value, pin: $('adm-pin').value }).then(start)
      .catch(function (e) { $('aviso').hidden = false; $('aviso').textContent = e.message; });
  });
  start();

  /* En el móvil las tablas se ven como tarjetas: cada dato lleva delante el nombre de su columna. */
  function etiquetar() {
    document.querySelectorAll('.tablewrap table').forEach(function (t) {
      var hs = Array.prototype.map.call(t.querySelectorAll('thead th'), function (th) { return th.textContent.trim(); });
      t.querySelectorAll('tbody tr').forEach(function (tr) {
        Array.prototype.forEach.call(tr.children, function (td, i) { if (!td.hasAttribute('colspan')) td.setAttribute('data-label', hs[i] || ''); });
      });
    });
  }
  var pendienteEtiquetar = null;
  new MutationObserver(function () {
    if (pendienteEtiquetar) return;
    pendienteEtiquetar = setTimeout(function () { pendienteEtiquetar = null; etiquetar(); }, 30);
  }).observe(document.body, { childList: true, subtree: true });

  /* Menú de apartados: solo se ve lo del apartado elegido. Se recuerda en la dirección (#planes…). */
  var SECS = ['usuarios', 'planes', 'correo', 'web', 'ajustes'];
  function verSec(sec) {
    if (SECS.indexOf(sec) < 0) sec = 'usuarios';
    document.querySelectorAll('#panel [data-sec]').forEach(function (el) {
      if (el.tagName === 'BUTTON') el.setAttribute('aria-current', el.getAttribute('data-sec') === sec ? 'page' : 'false');
      else el.hidden = el.getAttribute('data-sec') !== sec;
    });
    if (location.hash.slice(1) !== sec) history.replaceState(null, '', '#' + sec);
  }
  document.querySelector('.adm-menu').addEventListener('click', function (ev) {
    var b = ev.target.closest('button[data-sec]'); if (!b) return;
    verSec(b.getAttribute('data-sec')); window.scrollTo(0, 0);
  });
  window.addEventListener('hashchange', function () { verSec(location.hash.slice(1)); });
  verSec(location.hash.slice(1));
})();
