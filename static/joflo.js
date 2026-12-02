// Umschalter hell/dunkel, Lesefortschritt (grau) und Abschnittsleiste. Kein scrollIntoView.
(function () {
  var wurzel = document.documentElement;
  var knopf = document.getElementById('modusknopf');
  try {
    var gespeichert = localStorage.getItem('joflo-modus');
    if (gespeichert === 'hell' || gespeichert === 'dunkel') wurzel.dataset.modus = gespeichert;
  } catch (e) {}
  if (knopf) {
    knopf.addEventListener('click', function () {
      var neu = wurzel.dataset.modus === 'hell' ? 'dunkel' : 'hell';
      wurzel.dataset.modus = neu;
      try { localStorage.setItem('joflo-modus', neu); } catch (e) {}
    });
  }
  var balken = document.getElementById('fortschritt');
  if (balken && wurzel.dataset.zweck === 'arbeit') {
    var aktualisiere = function () {
      var hoehe = document.documentElement.scrollHeight - window.innerHeight;
      balken.style.width = hoehe > 0 ? (100 * window.scrollY / hoehe) + '%' : '0';
    };
    window.addEventListener('scroll', aktualisiere, { passive: true });
    aktualisiere();
  }
  var links = document.querySelectorAll('.leiste a');
  if (links.length && 'IntersectionObserver' in window) {
    var beobachter = new IntersectionObserver(function (eintraege) {
      eintraege.forEach(function (e) {
        if (!e.isIntersecting) return;
        links.forEach(function (a) {
          a.setAttribute('aria-current', a.getAttribute('href') === '#' + e.target.id ? 'true' : 'false');
        });
      });
    }, { rootMargin: '-30% 0px -60% 0px' });
    document.querySelectorAll('section.band[id]').forEach(function (s) { beobachter.observe(s); });
  }
})();
