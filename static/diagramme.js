// Diagramme mit lokal ausgeliefertem Chart.js (kein CDN). Daten stehen im data-diagramm-Attribut.
// Farben kommen aus den JoFlo-Variablen und folgen dem Hell/Dunkel-Umschalter. Eine Signalfarbe:
// Neongelb nur für die hervorgehobene Reihe, alle anderen grau (Strichart unterscheidet sie).
(function () {
  if (typeof Chart === 'undefined') return;
  var zahl = new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR' });
  var diagramme = [];

  function farbe(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function baue(canvas) {
    var daten = JSON.parse(canvas.dataset.diagramm);
    var hell = document.documentElement.dataset.modus === 'hell';
    var graustufen = [farbe('--ink-2'), farbe('--mute')];
    var striche = [[], [6, 4]];
    var reihen = daten.reihen.map(function (r, i) {
      var haupt = i === 0;
      var grau = graustufen[(i - 1) % graustufen.length] || farbe('--mute');
      var wert = r.werte.map(function (w) { return w === null ? null : Number(w); });
      if (daten.typ === 'bar') {
        return {
          label: r.name, data: wert, backgroundColor: farbe('--akz'),
          borderColor: hell ? '#3f4045' : 'transparent', borderWidth: hell ? 1 : 0
        };
      }
      return {
        label: r.name, data: wert, spanGaps: false, tension: 0.2,
        borderColor: haupt ? farbe('--akz') : grau, backgroundColor: haupt ? farbe('--akz') : grau,
        borderWidth: haupt ? 3 : 2, borderDash: haupt ? [] : striche[(i - 1) % striche.length],
        pointRadius: 3
      };
    });
    var tinte = farbe('--ink-2'), linie = farbe('--linie');
    return new Chart(canvas, {
      type: daten.typ,
      data: { labels: daten.labels, datasets: reihen },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        indexAxis: daten.typ === 'bar' ? 'y' : 'x',
        plugins: {
          legend: { display: reihen.length > 1, labels: { color: tinte } },
          tooltip: { callbacks: { label: function (c) {
            var v = daten.typ === 'bar' ? c.parsed.x : c.parsed.y;
            return c.dataset.label + ': ' + (v === null ? 'n. v.' : zahl.format(v));
          } } }
        },
        scales: {
          x: { ticks: { color: tinte }, grid: { color: linie } },
          y: { ticks: { color: tinte }, grid: { color: linie } }
        }
      }
    });
  }

  document.querySelectorAll('canvas[data-diagramm]').forEach(function (c) { diagramme.push([c, baue(c)]); });

  // Bei Moduswechsel neu zeichnen.
  new MutationObserver(function () {
    diagramme = diagramme.map(function (p) { p[1].destroy(); return [p[0], baue(p[0])]; });
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-modus'] });
})();
