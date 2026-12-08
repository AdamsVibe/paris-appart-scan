#!/usr/bin/env python3
"""Génère le site statique à partir de data/scans/*.json.

Aucune dépendance hors bibliothèque standard. Sortie : _site/
"""

from __future__ import annotations

import html
import json
import shutil
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCANS_DIR = ROOT / "data" / "scans"
ZONES_PATH = ROOT / "data" / "zones.json"
ASSETS_DIR = ROOT / "assets"
MAP_PATH = ASSETS_DIR / "paris-arrondissements.png"
SCHEMA_PATH = ROOT / "data" / "scan.schema.json"
SITE = ROOT / "_site"
BASE_URL = "https://adamsvibe.github.io/paris-appart-scan/"

MOIS = (
    "janvier février mars avril mai juin juillet août "
    "septembre octobre novembre décembre"
).split()
MOIS_COURT = (
    "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc."
).split()

MEUBLES = ("non meublé", "non précisé", "meublé")
MEUBLE_LABEL = {
    "non meublé": "Non meublé",
    "non précisé": "Non précisé",
    "meublé": "Meublé",
}
MEUBLE_SECTION = {
    "non meublé": "Non meublé",
    "non précisé": "Meublé non précisé",
    "meublé": "Meublé",
}
MEUBLE_BADGE = {
    "non meublé": "badge badge-vide",
    "non précisé": "badge badge-flou",
    "meublé": "badge badge-meuble",
}
MEUBLE_PLURAL = {
    "non meublé": ("non meublé", "non meublés"),
    "non précisé": ("non précisé", "non précisés"),
    "meublé": ("meublé", "meublés"),
}

SCAN_REQUIRED = {"date", "criteres", "sites_lus", "sites_non_lus", "annonces"}
SCAN_KEYS = SCAN_REQUIRED | {"resume"}
ANNONCE_KEYS = {
    "titre",
    "loyer",
    "loyer_affiche",
    "surface_m2",
    "arrondissement",
    "emplacement",
    "vendeur",
    "meuble",
    "lien",
    "source",
    "note",
    "chambres",
    "date_publication",
    "date_disponibilite",
}
ANNONCE_REQUIRED = {
    "titre",
    "loyer",
    "surface_m2",
    "arrondissement",
    "emplacement",
    "vendeur",
    "meuble",
    "lien",
}


class ScanError(Exception):
    pass


ZONES: list[dict] = []


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def norm(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def n_label(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def date_fr(iso: str) -> str:
    year, month, day = (int(part) for part in iso.split("-"))
    jour = "1er" if day == 1 else str(day)
    return f"{jour} {MOIS[month - 1]} {year}"


def date_court(iso: str) -> str:
    year, month, day = (int(part) for part in iso.split("-"))
    jour = "1er" if day == 1 else str(day)
    return f"{jour} {MOIS_COURT[month - 1]} {year}"


def euro(amount: float) -> str:
    grouped = f"{int(round(float(amount))):,}".replace(",", "\u202f")
    return f"{grouped}\u00a0€"


def surface_label(value: object) -> str:
    if value is None:
        return "—"
    number = round(float(value), 2)
    if abs(number - round(number)) < 1e-9:
        body = str(int(round(number)))
    else:
        body = f"{number:.2f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"{body}\u00a0m²"


def arr_label(number: int) -> str:
    return "1er" if number == 1 else f"{number}e"


def arr_html(number: int) -> str:
    label = arr_label(number)
    pretty = "1<sup>er</sup>" if number == 1 else f"{number}<sup>e</sup>"
    return f'<abbr title="{label} arrondissement">{pretty}</abbr>'


def validate_date_field(annonce: dict, key: str, where: str, *, allow_immediate: bool) -> None:
    if key not in annonce or annonce[key] is None:
        return
    value = annonce[key]
    if allow_immediate and value == "immédiate":
        return
    if isinstance(value, str) and len(value) == 10 and value[4] == "-" and value[7] == "-":
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            parsed = None
        if parsed is not None and parsed.isoformat() == value:
            return
    extra = ", ou « immédiate »" if allow_immediate else ""
    raise ScanError(f"{where}.{key} : date AAAA-MM-JJ, null, ou omettre le champ{extra}")


def date_valeur_html(value: object, *, allow_immediate: bool) -> str:
    if value is None or value == "":
        return "—"
    if allow_immediate and value == "immédiate":
        return "immédiate"
    return f'<time datetime="{esc(value)}">{esc(date_court(str(value)))}</time>'


def loyer_text(annonce: dict) -> str:
    shown = annonce.get("loyer_affiche")
    if isinstance(shown, str) and shown.strip():
        return shown.strip()
    return euro(annonce["loyer"])


def badge(meuble: str) -> str:
    return f'<span class="{MEUBLE_BADGE[meuble]}">{esc(MEUBLE_LABEL[meuble])}</span>'


def root_href(depth: int, rel: str) -> str:
    prefix = "../" * depth
    if not rel:
        return prefix or "./"
    return prefix + rel


def require_keys(obj: dict, required: set[str], allowed: set[str], where: str) -> None:
    unknown = set(obj) - allowed
    if unknown:
        names = ", ".join(sorted(unknown))
        raise ScanError(f"{where} : champ inconnu ({names})")
    missing = required - set(obj)
    if missing:
        names = ", ".join(sorted(missing))
        raise ScanError(f"{where} : champ manquant ({names})")


def validate_annonce(annonce: object, where: str) -> dict:
    if not isinstance(annonce, dict):
        raise ScanError(f"{where} : l'annonce doit être un objet")
    require_keys(annonce, ANNONCE_REQUIRED, ANNONCE_KEYS, where)

    titre = annonce["titre"]
    if not isinstance(titre, str) or not titre.strip():
        raise ScanError(f"{where}.titre : texte obligatoire")

    if not is_number(annonce["loyer"]) or annonce["loyer"] < 0:
        raise ScanError(f"{where}.loyer : nombre ≥ 0 (euros, sans le parking en sus)")

    if "loyer_affiche" in annonce:
        shown = annonce["loyer_affiche"]
        if not isinstance(shown, str) or not shown.strip():
            raise ScanError(f"{where}.loyer_affiche : texte non vide, ou omettre le champ")

    for key in ("source", "note"):
        if key not in annonce:
            continue
        shown = annonce[key]
        if not isinstance(shown, str) or not shown.strip():
            raise ScanError(f"{where}.{key} : texte non vide, ou omettre le champ")

    if "chambres" in annonce:
        chambres = annonce["chambres"]
        if chambres is not None and (
            isinstance(chambres, bool) or not isinstance(chambres, int) or chambres < 0
        ):
            raise ScanError(f"{where}.chambres : entier ≥ 0, null, ou omettre le champ")

    validate_date_field(annonce, "date_publication", where, allow_immediate=False)
    validate_date_field(annonce, "date_disponibilite", where, allow_immediate=True)

    surface = annonce["surface_m2"]
    if surface is not None and (not is_number(surface) or surface <= 0):
        raise ScanError(
            f"{where}.surface_m2 : nombre positif avec un point (ex. 51.2), ou null"
        )

    arr = annonce["arrondissement"]
    if isinstance(arr, bool) or not isinstance(arr, int) or not 1 <= arr <= 20:
        raise ScanError(f"{where}.arrondissement : entier de 1 à 20")

    for key in ("emplacement", "vendeur"):
        if not isinstance(annonce[key], str):
            raise ScanError(f"{where}.{key} : texte (ou chaîne vide)")

    if annonce["meuble"] not in MEUBLES:
        allowed = ", ".join(MEUBLES)
        raise ScanError(f"{where}.meuble : une valeur parmi {allowed}")

    lien = annonce["lien"]
    if not isinstance(lien, str) or not lien.startswith("https://") or any(
        ch.isspace() for ch in lien
    ):
        raise ScanError(f"{where}.lien : URL https sans espace")

    return annonce


def validate_scan(data: object, path: Path) -> dict:
    where = path.name
    if not isinstance(data, dict):
        raise ScanError(f"{where} : la racine doit être un objet JSON")
    require_keys(data, SCAN_REQUIRED, SCAN_KEYS, where)

    raw_date = data["date"]
    if not isinstance(raw_date, str):
        raise ScanError(f"{where}.date : chaîne AAAA-MM-JJ")
    try:
        parsed = date.fromisoformat(raw_date)
    except ValueError as exc:
        raise ScanError(f"{where}.date : date invalide ({raw_date})") from exc
    if parsed.isoformat() != raw_date:
        raise ScanError(f"{where}.date : écrire {parsed.isoformat()}")
    if path.stem != raw_date:
        raise ScanError(
            f"{where} : le nom du fichier ({path.stem}) doit être égal à date ({raw_date})"
        )

    if not isinstance(data["criteres"], str) or not data["criteres"].strip():
        raise ScanError(f"{where}.criteres : texte obligatoire")

    if "resume" in data:
        resume = data["resume"]
        if not isinstance(resume, str) or not resume.strip():
            raise ScanError(f"{where}.resume : texte non vide, ou omettre le champ")

    for key in ("sites_lus", "sites_non_lus"):
        sites = data[key]
        if not isinstance(sites, list) or not all(
            isinstance(item, str) and item.strip() for item in sites
        ):
            raise ScanError(f"{where}.{key} : liste de textes")

    annonces = data["annonces"]
    if not isinstance(annonces, list):
        raise ScanError(f"{where}.annonces : liste")
    for index, annonce in enumerate(annonces):
        validate_annonce(annonce, f"{where} annonces[{index}]")
    return data


def load_scans() -> list[dict]:
    if not SCANS_DIR.is_dir():
        raise ScanError(f"Dossier introuvable : {SCANS_DIR.relative_to(ROOT)}")
    paths = sorted(SCANS_DIR.glob("*.json"))
    scans = []
    seen_dates: set[str] = set()
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ScanError(f"{path.name} : JSON invalide ({exc})") from exc
        scan = validate_scan(data, path)
        if scan["date"] in seen_dates:
            raise ScanError(f"Deux fichiers pour la date {scan['date']}")
        seen_dates.add(scan["date"])
        scan["_path"] = path
        scans.append(scan)
    scans.sort(key=lambda scan: scan["date"], reverse=True)
    return scans


def search_blob(annonce: dict) -> str:
    parts = [
        annonce["titre"],
        annonce.get("emplacement") or "",
        annonce.get("vendeur") or "",
        annonce["meuble"],
        arr_label(annonce["arrondissement"]),
        loyer_text(annonce),
        surface_label(annonce.get("surface_m2")),
        annonce.get("source") or "",
        annonce.get("note") or "",
        date_court(annonce["date_publication"])
        if isinstance(annonce.get("date_publication"), str)
        and annonce["date_publication"] != "immédiate"
        else (annonce.get("date_publication") or ""),
        "immédiate"
        if annonce.get("date_disponibilite") == "immédiate"
        else (
            date_court(annonce["date_disponibilite"])
            if isinstance(annonce.get("date_disponibilite"), str)
            else ""
        ),
    ]
    chambres = annonce.get("chambres")
    if isinstance(chambres, int) and not isinstance(chambres, bool):
        parts.append(n_label(chambres, "chambre", "chambres"))
    return norm(" ".join(parts))


def titre_html(annonce: dict) -> str:
    extra = []
    chambres = annonce.get("chambres")
    if isinstance(chambres, int) and not isinstance(chambres, bool):
        extra.append(esc(n_label(chambres, "chambre", "chambres")))
    note = annonce.get("note")
    if isinstance(note, str) and note.strip():
        extra.append(esc(note.strip()))
    detail = f'<span class="meta-ligne">{" · ".join(extra)}</span>' if extra else ""
    return f'{esc(annonce["titre"])}{detail}'


def vendeur_html(annonce: dict) -> str:
    vendeur = annonce.get("vendeur") or "non précisé"
    html_vendeur = esc(vendeur)
    source = annonce.get("source")
    if isinstance(source, str) and source.strip():
        html_vendeur += f' <span class="source">{esc(source.strip())}</span>'
    return html_vendeur


def annonce_row(annonce: dict, scan: dict, *, show_meuble: bool, show_scan: bool, depth: int) -> str:
    cells = [f'<th scope="row">{titre_html(annonce)}</th>']
    cells.append(f'<td data-label="Loyer" class="num">{esc(loyer_text(annonce))}</td>')
    cells.append(
        f'<td data-label="Surface" class="num">{esc(surface_label(annonce.get("surface_m2")))}</td>'
    )
    cells.append(f'<td data-label="Arrondissement">{arr_html(annonce["arrondissement"])}</td>')
    cells.append(
        '<td data-label="Mise en ligne" class="date">'
        f'{date_valeur_html(annonce.get("date_publication"), allow_immediate=False)}</td>'
    )
    cells.append(
        '<td data-label="Disponible" class="date">'
        f'{date_valeur_html(annonce.get("date_disponibilite"), allow_immediate=True)}</td>'
    )
    if show_meuble:
        cells.append(f'<td data-label="Ameublement">{badge(annonce["meuble"])}</td>')
    emplacement = annonce.get("emplacement") or "non précisé"
    cells.append(f'<td data-label="Emplacement">{esc(emplacement)}</td>')
    cells.append(f'<td data-label="Vendeur">{vendeur_html(annonce)}</td>')
    if show_scan:
        href = root_href(depth, f"scans/{scan['date']}/")
        cells.append(
            "<td data-label=\"Scan\">"
            f'<a href="{href}"><time datetime="{scan["date"]}">{esc(date_court(scan["date"]))}</time></a>'
            "</td>"
        )
    cells.append(
        '<td data-label="Lien">'
        f'<a href="{esc(annonce["lien"])}" target="_blank" rel="noopener noreferrer">'
        "Voir l'annonce<span class=\"sr-only\"> (nouvel onglet)</span></a></td>"
    )
    surface = "" if annonce.get("surface_m2") is None else annonce["surface_m2"]
    attrs = " ".join(
        [
            'class="annonce"',
            f'data-loyer="{esc(annonce["loyer"])}"',
            f'data-surface="{esc(surface)}"',
            f'data-arr="{int(annonce["arrondissement"])}"',
            f'data-meuble="{esc(annonce["meuble"])}"',
            f'data-date="{scan["date"]}"',
            f'data-titre="{esc(annonce["titre"])}"',
            f'data-search="{esc(search_blob(annonce))}"',
        ]
    )
    return f"<tr {attrs}>{''.join(cells)}</tr>"


def table(rows: list[str], *, caption: str, show_meuble: bool, show_scan: bool) -> str:
    heads = ["Titre", "Loyer", "Surface", "Arr.", "Mise en ligne", "Disponible"]
    if show_meuble:
        heads.append("Ameublement")
    heads.extend(["Emplacement", "Vendeur"])
    if show_scan:
        heads.append("Scan")
    ths = "".join(f'<th scope="col">{esc(head)}</th>' for head in heads)
    ths += '<th scope="col"><span class="sr-only">Lien</span></th>'
    body = "\n".join(rows) if rows else ""
    return (
        '<div class="table-wrap">'
        '<table class="listings">'
        f'<caption class="sr-only">{esc(caption)}</caption>'
        f"<thead><tr>{ths}</tr></thead>"
        f"<tbody>\n{body}\n</tbody>"
        "</table></div>"
    )


def layout(*, title: str, description: str, depth: int, canonical_path: str, active: str, body: str, scripts: str = "") -> str:
    prefix = "../" * depth
    home = root_href(depth, "")
    annonces = root_href(depth, "annonces/")
    current_home = ' aria-current="page"' if active == "rapports" else ""
    current_all = ' aria-current="page"' if active == "annonces" else ""
    canonical = BASE_URL + canonical_path
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <link rel="canonical" href="{esc(canonical)}">
  <meta name="color-scheme" content="light">
  <meta name="theme-color" content="#1c1915">
  <link rel="icon" href="{prefix}assets/favicon.svg" type="image/svg+xml">
  <link rel="stylesheet" href="{prefix}assets/style.css">
</head>
<body class="page-{esc(active)}">
  <a class="skip" href="#contenu">Aller au contenu</a>
  <header class="site-header">
    <div class="wrap header-inner">
      <a class="brand" href="{home}">
        <span class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 32 32" width="22" height="22" focusable="false">
            <path fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" d="M6 14.5 16 6l10 8.5V26H6Z"/>
            <path fill="currentColor" d="M13 26v-7h6v7"/>
          </svg>
        </span>
        <span class="brand-text">
          <span class="brand-title">Locations Paris</span>
          <span class="brand-sub">Scans d'appartements</span>
        </span>
      </a>
      <nav aria-label="Navigation">
        <a href="{home}"{current_home}>Rapports</a>
        <a href="{annonces}"{current_all}>Toutes les annonces</a>
      </nav>
    </div>
  </header>
  <main id="contenu" class="wrap">
{body}
  </main>
  <footer class="site-footer">
    <div class="wrap">
      <p>Veille locative publiée pour Adama. Chaque lien ouvre la fiche d'origine, chez l'agence ou le particulier.</p>
    </div>
  </footer>
{scripts}
</body>
</html>
"""


def counts_by_meuble(annonces: list[dict]) -> dict[str, int]:
    counts = {key: 0 for key in MEUBLES}
    for annonce in annonces:
        counts[annonce["meuble"]] += 1
    return counts


def load_zones() -> list[dict]:
    if not ZONES_PATH.is_file():
        raise ScanError(f"Fichier introuvable : {ZONES_PATH.relative_to(ROOT)}")
    try:
        raw = json.loads(ZONES_PATH.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ScanError(f"zones.json : JSON invalide ({exc})") from exc
    zones_raw = raw.get("zones") if isinstance(raw, dict) else None
    if not isinstance(zones_raw, list) or not zones_raw:
        raise ScanError("zones.json : liste « zones » obligatoire")
    zones = []
    seen_ids: set[str] = set()
    claimed: set[int] = set()
    catch_all = 0
    for index, zone in enumerate(zones_raw):
        where = f"zones.json zones[{index}]"
        if not isinstance(zone, dict):
            raise ScanError(f"{where} : objet attendu")
        zone_id = zone.get("id")
        titre = zone.get("titre")
        court = zone.get("court")
        numbers = zone.get("arrondissements")
        if not isinstance(zone_id, str) or not zone_id.isascii() or not zone_id.replace("-", "").isalnum():
            raise ScanError(f"{where}.id : identifiant simple, ex. centre")
        if zone_id in seen_ids:
            raise ScanError(f"{where}.id : doublon {zone_id}")
        seen_ids.add(zone_id)
        if not isinstance(titre, str) or not titre.strip():
            raise ScanError(f"{where}.titre : texte obligatoire")
        if not isinstance(court, str) or not court.strip():
            raise ScanError(f"{where}.court : texte obligatoire")
        autres = numbers is None
        nums: list[int] = []
        if autres:
            catch_all += 1
        elif isinstance(numbers, list) and numbers:
            for number in numbers:
                if isinstance(number, bool) or not isinstance(number, int) or not 1 <= number <= 20:
                    raise ScanError(f"{where}.arrondissements : entiers de 1 à 20")
                if number in claimed:
                    raise ScanError(f"{where} : l'arrondissement {number} est déjà dans une zone")
                claimed.add(number)
                nums.append(number)
        else:
            raise ScanError(f"{where}.arrondissements : liste d'entiers, ou null pour le reste")
        zones.append(
            {
                "id": zone_id,
                "titre": titre.strip(),
                "court": court.strip(),
                "autres": autres,
                "nums": nums,
            }
        )
    if catch_all != 1:
        raise ScanError("zones.json : une seule zone doit avoir arrondissements null")
    return zones


def zone_for(arrondissement: int) -> dict:
    for zone in ZONES:
        if not zone["autres"] and arrondissement in zone["nums"]:
            return zone
    for zone in ZONES:
        if zone["autres"]:
            return zone
    raise ScanError(f"Aucune zone pour l'arrondissement {arrondissement}")


def liste_fr(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " et " + items[-1]


def zone_arrondissements(zone: dict) -> str:
    if not zone["autres"]:
        return liste_fr([arr_label(number) for number in zone["nums"]])
    claimed = {number for item in ZONES if not item["autres"] for number in item["nums"]}
    others = [arr_label(number) for number in range(1, 21) if number not in claimed]
    return ", ".join(others) + ", et tout autre arrondissement"


def counts_by_zone(annonces: list[dict]) -> dict[str, int]:
    counts = {zone["id"]: 0 for zone in ZONES}
    for annonce in annonces:
        counts[zone_for(annonce["arrondissement"])["id"]] += 1
    return counts


def badges_html(annonces: list[dict]) -> str:
    counts = counts_by_meuble(annonces)
    parts = []
    for key in MEUBLES:
        one, many = MEUBLE_PLURAL[key]
        parts.append(f'<span class="{MEUBLE_BADGE[key]}">{esc(n_label(counts[key], one, many))}</span>')
    return " ".join(parts)


def all_annonces(scans: list[dict]) -> list[tuple[dict, dict]]:
    pairs = [(annonce, scan) for scan in scans for annonce in scan["annonces"]]
    pairs.sort(key=lambda pair: (pair[0]["loyer"], pair[0]["titre"], pair[1]["date"]))
    return pairs


def render_home(scans: list[dict]) -> str:
    total = sum(len(scan["annonces"]) for scan in scans)
    loyers = [annonce["loyer"] for scan in scans for annonce in scan["annonces"]]
    stats = [
        f"<li><strong>{len(scans)}</strong> {esc('rapport' if len(scans) == 1 else 'rapports')}</li>",
        f"<li><strong>{total}</strong> {esc('annonce' if total == 1 else 'annonces')}</li>",
    ]
    if loyers:
        stats.append(
            f"<li><strong>{esc(euro(min(loyers)))}</strong> loyer le plus bas</li>"
        )
    if not scans:
        report_list = '<p class="empty">Aucun rapport pour l\'instant. Le prochain fichier déposé dans data/scans/ apparaîtra ici.</p>'
    else:
        items = []
        for scan in scans:
            count = len(scan["annonces"])
            resume = scan.get("resume")
            resume_html = (
                f'<span class="scan-resume">{esc(resume)}</span>'
                if isinstance(resume, str) and resume.strip()
                else ""
            )
            zone_counts = counts_by_zone(scan["annonces"])
            zone_links = "".join(
                "<li>"
                f'<a href="scans/{scan["date"]}/#zone-{zone["id"]}">'
                f'{esc(zone["court"])} {zone_counts[zone["id"]]}</a></li>'
                for zone in ZONES
            )
            items.append(
                "<li>"
                '<article class="scan-card">'
                f'<h3 class="scan-date"><a href="scans/{scan["date"]}/">'
                f'<time datetime="{scan["date"]}">{esc(date_fr(scan["date"]))}</time></a></h3>'
                f'<p class="scan-count">{esc(n_label(count, "annonce", "annonces"))}</p>'
                f'<p class="scan-badges">{badges_html(scan["annonces"])}</p>'
                f"{resume_html}"
                f'<ul class="zone-counts">{zone_links}</ul>'
                f'<a class="scan-go" href="scans/{scan["date"]}/">Voir le rapport</a>'
                "</article></li>"
            )
        report_list = f'<ol class="scan-list">{"".join(items)}</ol>'

    legend = "".join(
        "<li>"
        f"<h3>{esc(zone['titre'])}</h3>"
        f"<p>{esc(zone_arrondissements(zone))}</p>"
        "</li>"
        for zone in ZONES
    )
    carte = f"""
    <section class="zones-panel" aria-labelledby="titre-zones">
      <h2 id="titre-zones" class="sr-only">Zones</h2>
      <figure class="carte">
        <img src="assets/paris-arrondissements.png" width="316" height="316" alt="Carte des arrondissements de Paris, du 1er au 20e.">
      </figure>
      <ol class="zone-legend">{legend}</ol>
    </section>
"""

    body = f"""
    <section class="hero">
      <p class="kicker">Veille locative · lundi, mercredi, vendredi</p>
      <h1>Scans d'appartements à Paris</h1>
      <p class="lede">Relevés des locations de 3 pièces / 2 chambres, jusqu'à 2&nbsp;500&nbsp;€ par mois, à Paris intra-muros. Les rapports les plus récents sont en premier. Toutes les annonces sont aussi réunies dans une liste à filtrer.</p>
      <ul class="pills" aria-label="Critères habituels">
        <li>3 pièces</li>
        <li>2 chambres</li>
        <li>≤ 2&nbsp;500&nbsp;€ / mois</li>
        <li>Paris intra-muros</li>
      </ul>
      <p class="hero-actions"><a class="button" href="annonces/">Toutes les annonces</a></p>
      <ul class="stats">{"".join(stats)}</ul>
      {carte}
    </section>
    <section class="block" aria-labelledby="titre-rapports">
      <h2 id="titre-rapports">Rapports</h2>
      {report_list}
    </section>
"""
    return layout(
        title="Scans d'appartements à Paris",
        description="Rapports de veille des locations 3 pièces à Paris, 2 500 € maximum, intra-muros.",
        depth=0,
        canonical_path="",
        active="rapports",
        body=body,
    )


def render_scan(scan: dict) -> str:
    annonces = scan["annonces"]
    when = date_fr(scan["date"])
    loyers = [annonce["loyer"] for annonce in annonces]
    surfaces = [annonce["surface_m2"] for annonce in annonces if annonce.get("surface_m2") is not None]
    if loyers:
        fourchette = f"Loyers de {euro(min(loyers))} à {euro(max(loyers))}."
    else:
        fourchette = "Aucune annonce dans ce rapport."
    if surfaces:
        fourchette += f" Surfaces de {surface_label(min(surfaces))} à {surface_label(max(surfaces))}."

    sites_lus = "".join(f"<li>{esc(site)}</li>" for site in scan["sites_lus"]) or "<li>Aucun</li>"
    sites_non = "".join(f"<li>{esc(site)}</li>" for site in scan["sites_non_lus"]) or "<li>Aucun</li>"
    resume = scan.get("resume")
    resume_html = (
        f'<p class="resume">{esc(resume)}</p>'
        if isinstance(resume, str) and resume.strip()
        else ""
    )

    zone_counts = counts_by_zone(annonces)
    jump = "".join(
        f'<a href="#zone-{zone["id"]}">{esc(zone["court"])} {zone_counts[zone["id"]]}</a>'
        for zone in ZONES
    )
    sections = []
    for zone in ZONES:
        group_all = [
            annonce
            for annonce in annonces
            if zone_for(annonce["arrondissement"])["id"] == zone["id"]
        ]
        blocks = []
        for key in MEUBLES:
            group = [annonce for annonce in group_all if annonce["meuble"] == key]
            if not group:
                continue
            rows = [
                annonce_row(annonce, scan, show_meuble=False, show_scan=False, depth=2)
                for annonce in group
            ]
            title = MEUBLE_SECTION[key]
            blocks.append(
                f"<h3>{esc(title)} <span class=\"section-count\">{len(group)}</span></h3>"
                + table(
                    rows,
                    caption=f"Annonces « {title} », {zone['titre']}, du {when}",
                    show_meuble=False,
                    show_scan=False,
                )
            )
        if not blocks:
            blocks.append('<p class="empty">Aucune annonce dans cette zone.</p>')
        sections.append(
            f'<section class="block zone-block" id="zone-{zone["id"]}">'
            f"<h2>{esc(zone['titre'])} <span class=\"section-count\">{len(group_all)}</span></h2>"
            f"<p class=\"zone-arr\">{esc(zone_arrondissements(zone))}</p>"
            + "".join(blocks)
            + "</section>"
        )

    body = f"""
    <nav class="breadcrumb" aria-label="Fil d'Ariane">
      <a href="../../">Rapports</a>
      <span aria-hidden="true">/</span>
      <span aria-current="page">{esc(when)}</span>
    </nav>
    <header class="page-intro">
      <p class="kicker">Rapport de scan</p>
      <h1>Scan du {esc(when)}</h1>
      <p class="lede">{esc(n_label(len(annonces), "annonce", "annonces"))}. {esc(fourchette)}</p>
      {resume_html}
      <p class="scan-badges">{badges_html(annonces)}</p>
      <nav class="zone-jump" aria-label="Zones de ce rapport">{jump}</nav>
      <p class="hero-actions"><a class="button button-ghost" href="../../annonces/?scan={scan["date"]}">Filtrer ces annonces</a></p>
    </header>
    <div class="meta-grid">
      <section class="panel">
        <h2>Critères</h2>
        <p>{esc(scan["criteres"])}</p>
      </section>
      <section class="panel">
        <h2>Sites consultés</h2>
        <ul>{sites_lus}</ul>
      </section>
      <section class="panel">
        <h2>Sites non consultés</h2>
        <ul>{sites_non}</ul>
      </section>
    </div>
    {"".join(sections)}
"""
    return layout(
        title=f"Scan du {when} — Locations Paris",
        description=f"Scan du {when} : {len(annonces)} annonces, 3 pièces, Paris.",
        depth=2,
        canonical_path=f"scans/{scan['date']}/",
        active="rapports",
        body=body,
    )


def render_annonces(scans: list[dict]) -> str:
    pairs = all_annonces(scans)
    rows = [
        annonce_row(annonce, scan, show_meuble=True, show_scan=True, depth=1)
        for annonce, scan in pairs
    ]
    arrs = sorted({annonce["arrondissement"] for annonce, _scan in pairs})
    options = ['<option value="">Tous les arrondissements</option>']
    options.extend(
        f'<option value="{arr}">{esc(arr_label(arr))}</option>' for arr in arrs
    )
    scan_options = ['<option value="">Tous les rapports</option>']
    for scan in scans:
        scan_options.append(
            f'<option value="{scan["date"]}">{esc(date_fr(scan["date"]))}</option>'
        )
    total = len(pairs)
    compteur = n_label(total, "annonce", "annonces")
    noscript = (
        "<noscript><p class=\"hint\">Sans JavaScript, la liste complète s'affiche "
        "par loyer croissant. Les filtres demandent JavaScript ; chaque rapport "
        "reste lisible sans.</p></noscript>"
    )
    body = f"""
    <header class="page-intro">
      <p class="kicker">Tous les rapports</p>
      <h1>Toutes les annonces</h1>
      <p class="lede">Chaque ligne est une annonce vue lors d'un scan. Une même fiche peut revenir dans un rapport suivant. Le tri et les filtres se font dans le navigateur.</p>
    </header>
    <form id="filtres" class="filters" action="#" aria-label="Filtrer les annonces">
      <div class="field grow">
        <label for="recherche">Recherche</label>
        <input id="recherche" type="search" placeholder="Titre, quartier, vendeur…" autocomplete="off">
      </div>
      <div class="field">
        <label for="arr">Arrondissement</label>
        <select id="arr">{"".join(options)}</select>
      </div>
      <div class="field">
        <label for="scan">Rapport</label>
        <select id="scan">{"".join(scan_options)}</select>
      </div>
      <div class="field">
        <label for="loyer-min">Loyer min. (€)</label>
        <input id="loyer-min" type="number" inputmode="numeric" min="0" step="10" placeholder="0">
      </div>
      <div class="field">
        <label for="loyer-max">Loyer max. (€)</label>
        <input id="loyer-max" type="number" inputmode="numeric" min="0" step="10" placeholder="2500">
      </div>
      <fieldset class="field meubles">
        <legend>Ameublement</legend>
        <div class="checks">
          <label><input type="checkbox" name="meuble" value="non meublé" checked> Non meublé</label>
          <label><input type="checkbox" name="meuble" value="non précisé" checked> Non précisé</label>
          <label><input type="checkbox" name="meuble" value="meublé" checked> Meublé</label>
        </div>
      </fieldset>
      <div class="field">
        <label for="tri">Trier par</label>
        <select id="tri">
          <option value="loyer-asc" selected>Loyer croissant</option>
          <option value="loyer-desc">Loyer décroissant</option>
          <option value="surface-desc">Surface décroissante</option>
          <option value="surface-asc">Surface croissante</option>
          <option value="arr-asc">Arrondissement</option>
          <option value="date-desc">Scan le plus récent</option>
        </select>
      </div>
      <button type="reset" class="button button-ghost">Réinitialiser</button>
    </form>
    <p id="filtre-hint" class="hint" hidden></p>
    {noscript}
    <p id="compteur" class="compteur" aria-live="polite">{esc(compteur)}</p>
    <p id="vide" class="empty" hidden>Aucune annonce ne correspond à ces filtres.</p>
    {table(rows, caption="Toutes les annonces relevées", show_meuble=True, show_scan=True)}
"""
    script = '  <script src="../assets/filtres.js"></script>\n'
    return layout(
        title="Toutes les annonces — Locations Paris",
        description="Toutes les annonces relevées, à filtrer par arrondissement, loyer et ameublement.",
        depth=1,
        canonical_path="annonces/",
        active="annonces",
        body=body,
        scripts=script,
    )


def render_404() -> str:
    home = esc(BASE_URL)
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Page introuvable — Locations Paris</title>
  <style>
    body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: #f3efe6; color: #1c1915;
      font-family: Inter, "Segoe UI", "Noto Sans", sans-serif; padding: 1.5rem; }}
    main {{ max-width: 28rem; }}
    h1 {{ font-family: "Liberation Serif", Georgia, serif; font-size: 2rem; margin-bottom: 0.5rem; }}
    a {{ color: #9c2f2f; }}
  </style>
</head>
<body>
  <main>
    <p>Locations Paris</p>
    <h1>Cette page n'existe pas.</h1>
    <p><a href="{home}">Retour aux rapports</a></p>
  </main>
</body>
</html>
"""


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if not content.endswith("\n"):
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\n")


def check_site(scans: list[dict]) -> None:
    home = (SITE / "index.html").read_text(encoding="utf-8")
    combined = (SITE / "annonces" / "index.html").read_text(encoding="utf-8")
    positions = []
    for scan in scans:
        marker = f'datetime="{scan["date"]}"'
        position = home.find(marker)
        if position < 0:
            raise ScanError(f"Le rapport {scan['date']} n'est pas sur l'accueil")
        positions.append(position)
        page = SITE / "scans" / scan["date"] / "index.html"
        html_page = page.read_text(encoding="utf-8")
        found = html_page.count('class="annonce"')
        if found != len(scan["annonces"]):
            raise ScanError(
                f"{scan['date']} : {found} lignes générées, {len(scan['annonces'])} dans le JSON"
            )
        for annonce in scan["annonces"]:
            href = f'href="{esc(annonce["lien"])}"'
            if href not in html_page or href not in combined:
                raise ScanError(f"Lien absent du site : {annonce['lien']}")
        if "< 300" in html_page or "< 300" in combined:
            raise ScanError("Un « < » n'a pas été échappé")
        zone_counts = counts_by_zone(scan["annonces"])
        if sum(zone_counts.values()) != len(scan["annonces"]):
            raise ScanError(f"{scan['date']} : les zones ne couvrent pas toutes les annonces")
        for zone in ZONES:
            anchor = f'id="zone-{zone["id"]}"'
            link = f'href="scans/{scan["date"]}/#zone-{zone["id"]}"'
            label = f'{zone["court"]} {zone_counts[zone["id"]]}'
            if anchor not in html_page or link not in home or label not in home:
                raise ScanError(f"{scan['date']} : zone {zone['titre']} absente")
    if positions != sorted(positions):
        raise ScanError("Les rapports ne sont pas triés du plus récent au plus ancien")
    expected = sum(len(scan["annonces"]) for scan in scans)
    if combined.count('class="annonce"') != expected:
        raise ScanError("La liste combinée n'a pas toutes les annonces")
    if "&lt; 300 m" not in combined and any(
        "<" in (annonce.get("emplacement") or "")
        for scan in scans
        for annonce in scan["annonces"]
    ):
        raise ScanError("L'emplacement avec « < » devrait apparaître échappé")


def build() -> list[dict]:
    global ZONES
    if not MAP_PATH.is_file():
        raise ScanError(f"Image manquante : {MAP_PATH.relative_to(ROOT)}")
    ZONES = load_zones()
    scans = load_scans()
    if SITE.exists():
        shutil.rmtree(SITE)
    write(SITE / "index.html", render_home(scans))
    write(SITE / "annonces" / "index.html", render_annonces(scans))
    write(SITE / "404.html", render_404())
    for scan in scans:
        write(SITE / "scans" / scan["date"] / "index.html", render_scan(scan))
    shutil.copytree(ASSETS_DIR, SITE / "assets")
    data_out = SITE / "data" / "scans"
    data_out.mkdir(parents=True)
    for scan in scans:
        shutil.copy2(scan["_path"], data_out / scan["_path"].name)
    if SCHEMA_PATH.is_file():
        shutil.copy2(SCHEMA_PATH, SITE / "data" / "scan.schema.json")
    check_site(scans)
    return scans


def main() -> int:
    try:
        scans = build()
    except ScanError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    total = sum(len(scan["annonces"]) for scan in scans)
    print(f"{n_label(len(scans), 'rapport', 'rapports')}, {n_label(total, 'annonce', 'annonces')}")
    print(f"Site écrit dans {SITE.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
