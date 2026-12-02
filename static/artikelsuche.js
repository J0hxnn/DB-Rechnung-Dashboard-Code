// Übernimmt die Wahl aus der Artikelsuche (kein Inline-Skript, kein eval).
document.addEventListener("click", function (ereignis) {
  var knopf = ereignis.target.closest(".treffer-wahl, .treffer-leeren");
  if (!knopf) { return; }
  var ziel = document.getElementById(knopf.dataset.ziel);
  var anzeige = knopf.dataset.anzeige ? document.getElementById(knopf.dataset.anzeige) : null;
  if (ziel) { ziel.value = knopf.classList.contains("treffer-wahl") ? knopf.dataset.wert : ""; }
  if (anzeige) { anzeige.value = knopf.classList.contains("treffer-wahl") ? knopf.dataset.text : ""; }
  var liste = knopf.closest("ul.treffer") || (ziel && ziel.parentElement.querySelector("ul.treffer"));
  if (liste) { liste.replaceChildren(); }
});
