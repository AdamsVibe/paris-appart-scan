(function () {
  var form = document.getElementById("filtres");
  var tbody = document.querySelector(".listings tbody");
  if (!form || !tbody) return;

  var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr.annonce"));
  var compteur = document.getElementById("compteur");
  var vide = document.getElementById("vide");
  var hint = document.getElementById("filtre-hint");
  var recherche = document.getElementById("recherche");
  var arr = document.getElementById("arr");
  var scan = document.getElementById("scan");
  var loyerMin = document.getElementById("loyer-min");
  var loyerMax = document.getElementById("loyer-max");
  var tri = document.getElementById("tri");

  function norm(value) {
    return value
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
  }

  function nombre(row, key) {
    var raw = row.getAttribute("data-" + key);
    if (raw === null || raw === "") return null;
    var parsed = Number(raw);
    return Number.isFinite(parsed) ? parsed : null;
  }

  function comparer(a, b) {
    var mode = tri.value || "loyer-asc";
    var desc = /-desc$/.test(mode);
    var field = mode.replace(/-(asc|desc)$/, "");
    var result = 0;

    if (field === "surface") {
      var sa = nombre(a, "surface");
      var sb = nombre(b, "surface");
      if (sa === null && sb !== null) return 1;
      if (sa !== null && sb === null) return -1;
      if (sa !== null && sb !== null && sa !== sb) result = sa < sb ? -1 : 1;
    } else if (field === "date") {
      var da = a.getAttribute("data-date") || "";
      var db = b.getAttribute("data-date") || "";
      if (da !== db) result = da < db ? -1 : 1;
    } else if (field === "arr") {
      result = nombre(a, "arr") - nombre(b, "arr");
    } else {
      result = nombre(a, "loyer") - nombre(b, "loyer");
    }

    if (desc) result = -result;
    if (result) return result;

    var loyer = nombre(a, "loyer") - nombre(b, "loyer");
    if (loyer) return loyer;
    return (a.getAttribute("data-titre") || "").localeCompare(
      b.getAttribute("data-titre") || "",
      "fr"
    );
  }

  function libelle(n) {
    var formatted = new Intl.NumberFormat("fr-FR").format(n);
    return formatted + (n === 1 ? " annonce" : " annonces");
  }

  function appliquer() {
    var query = norm(recherche.value.trim());
    var arrondi = arr.value;
    var rapport = scan.value;
    var min = loyerMin.value === "" ? null : Number(loyerMin.value);
    var max = loyerMax.value === "" ? null : Number(loyerMax.value);
    var meubles = {};
    Array.prototype.forEach.call(
      form.querySelectorAll('input[name="meuble"]:checked'),
      function (input) {
        meubles[input.value] = true;
      }
    );

    if (hint) {
      var inverses = min !== null && max !== null && min > max;
      hint.hidden = !inverses;
      hint.textContent = inverses
        ? "Le loyer minimum est supérieur au maximum."
        : "";
    }

    var visibles = rows.filter(function (row) {
      if (arrondi && row.getAttribute("data-arr") !== arrondi) return false;
      if (rapport && row.getAttribute("data-date") !== rapport) return false;
      var loyer = nombre(row, "loyer");
      if (min !== null && loyer < min) return false;
      if (max !== null && loyer > max) return false;
      if (!meubles[row.getAttribute("data-meuble")]) return false;
      if (query && norm(row.getAttribute("data-search") || "").indexOf(query) === -1) {
        return false;
      }
      return true;
    });

    visibles.sort(comparer);
    rows.forEach(function (row) {
      row.hidden = true;
    });
    visibles.forEach(function (row) {
      row.hidden = false;
      tbody.appendChild(row);
    });
    rows.forEach(function (row) {
      if (row.hidden) tbody.appendChild(row);
    });

    if (compteur) compteur.textContent = libelle(visibles.length);
    if (vide) vide.hidden = visibles.length !== 0;
  }

  var params = new URLSearchParams(window.location.search);
  var voulu = params.get("scan");
  if (voulu && Array.prototype.some.call(scan.options, function (option) {
    return option.value === voulu;
  })) {
    scan.value = voulu;
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
  });
  form.addEventListener("input", appliquer);
  form.addEventListener("change", appliquer);
  form.addEventListener("reset", function () {
    window.setTimeout(appliquer, 0);
  });

  try {
    appliquer();
  } catch (error) {
    console.error(error);
    rows.forEach(function (row) {
      row.hidden = false;
    });
  }
})();
