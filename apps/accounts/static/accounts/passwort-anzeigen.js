// Anzeigen-Knopf fuer Passwortfelder (T-029). Ohne Inline-Skript, damit die CSP (T-038) gilt.
document.querySelectorAll('input[type="password"]').forEach(function (feld) {
  var knopf = document.createElement('button');
  knopf.type = 'button';
  knopf.textContent = 'Anzeigen';
  knopf.setAttribute('aria-controls', feld.id);
  knopf.addEventListener('click', function () {
    var sichtbar = feld.type === 'text';
    feld.type = sichtbar ? 'password' : 'text';
    knopf.textContent = sichtbar ? 'Anzeigen' : 'Verbergen';
  });
  feld.insertAdjacentElement('afterend', knopf);
});
