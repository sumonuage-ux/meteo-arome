# meteo-arome

La prévision AROME de Météo-France pour quelques points, en fichiers JSON de quelques kilo-octets.
Les fichiers d'origine couvrent toute la France et pèsent environ 1 Go par prévision.

**À lire ici :** https://raw.githubusercontent.com/sumonuage-ux/meteo-arome/donnees/reims.json

- Une ligne par heure, sur 51 heures. Heures en temps universel (UTC).
- Remis à jour après chaque prévision de Météo-France, jusqu'à 8 fois par jour.
- Lisible depuis une page web ou une application, sans clé ni compte.

| Champ | Unité |
| --- | --- |
| `nuages`, `nuages_bas`, `nuages_moyens`, `nuages_hauts` | % du ciel |
| `pluie_mm` | mm dans l'heure écoulée (pluie, neige et grésil) |
| `temperature_c`, `humidite` | °C et %, à 2 m |
| `vent_kmh`, `rafales_kmh` | km/h, à 10 m |

## Ajouter un lieu

Ajouter une ligne dans `lieux.json` : le fichier `<nom>.json` apparaît quelques minutes après.
Ce dépôt est public : n'y mettre que des lieux que tout le monde peut connaître.

## Source et licence des données

Source : Météo-France, modèle AROME 0,025° ([data.gouv.fr](https://www.data.gouv.fr/datasets/donnees-arome-resolution-0-025deg)),
sous [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence). L'heure de la prévision est dans chaque fichier (`prevision`).
Les valeurs sont celles du point de grille le plus proche. Ce dépôt n'est pas un service de Météo-France.
