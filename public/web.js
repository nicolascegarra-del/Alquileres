/* Páginas públicas: formulario para recibir la plantilla de Excel por correo. */
(function () {
  'use strict';
  var f = document.getElementById('form-lead');
  if (!f) return;
  var msg = document.getElementById('lead-msg'), btn = f.querySelector('button[type=submit]');
  f.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var consent = document.getElementById('lead-ok').checked;
    msg.hidden = false;
    if (!consent) { msg.className = 'err'; msg.textContent = 'Para recibir la plantilla tiene que marcar la casilla.'; return; }
    btn.disabled = true; btn.textContent = 'Enviando…';
    fetch('/api/leads', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email: document.getElementById('lead-mail').value, consent: true, source: f.getAttribute('data-source') || 'plantilla' })
    }).then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { if (!r.ok) throw new Error(j.error || 'No se ha podido enviar. Inténtelo otra vez.'); }); })
      .then(function () {
        f.hidden = true; msg.className = 'msg';
        msg.innerHTML = '<b>¡Enviada!</b> Revise su correo: le hemos mandado la plantilla. Si no la ve en unos minutos, mire en el correo no deseado.';
      })
      .catch(function (e) { msg.className = 'err'; msg.textContent = e.message; })
      .then(function () { btn.disabled = false; btn.textContent = 'Enviarme la plantilla'; });
  });
})();
