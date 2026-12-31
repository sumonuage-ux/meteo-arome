"""Tire des fichiers AROME de Météo-France la prévision de quelques points, en petits fichiers JSON.

Usage : python arome.py <dossier de sortie> [adresse des fichiers déjà en ligne]
Les lieux sont dans lieux.json. Rien n'est écrit si la dernière prévision est déjà en ligne.
Seules les parties utiles des fichiers sont téléchargées (environ un quart), grâce aux en-têtes GRIB2.
"""
import datetime as dt, http.client, json, math, os, struct, sys, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
import eccodes as ec

HOTE = 'meteofrance-pnt.s3.rbx.io.cloud.ovh.net'
AGENT = {'User-Agent': 'meteo-arome/1.0'}
TRANCHES = ['00H06H', '07H12H', '13H18H', '19H24H', '25H30H', '31H36H', '37H42H', '43H48H', '49H51H']
HEURES = 51
# (catégorie, numéro, niveau) des tables GRIB2 : nom, conversion
CHAMPS = {
    (6, 1, 1): ('nuages', lambda v: v),
    (6, 3, 1): ('nuages_bas', lambda v: v),
    (6, 4, 1): ('nuages_moyens', lambda v: v),
    (6, 5, 1): ('nuages_hauts', lambda v: v),
    (1, 52, 1): ('pluie_mm', lambda v: v),              # cumul depuis le début de la prévision
    (0, 0, 103): ('temperature_c', lambda v: v - 273.15),
    (1, 1, 103): ('humidite', lambda v: v),
    (2, 1, 103): ('vent_kmh', lambda v: v * 3.6),
    (2, 22, 103): ('rafales_kmh', lambda v: v * 3.6),   # la plus forte de l'heure écoulée
}
PAQUETS = {'SP1': {(6, 1, 1), (1, 52, 1), (0, 0, 103), (1, 1, 103), (2, 1, 103), (2, 22, 103)},
           'SP2': {(6, 3, 1), (6, 4, 1), (6, 5, 1)}}
NOMS = [n for n, _ in CHAMPS.values()]


def chemin(run, paquet, tranche):
    return f'/pnt/{run}/arome/0025/{paquet}/arome__0025__{paquet}__{tranche}__{run}.grib2'


def complete(run):
    def existe(a):
        try:
            return urllib.request.urlopen(urllib.request.Request(f'https://{HOTE}{chemin(run, *a)}', method='HEAD', headers=AGENT), timeout=30).status == 200
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return False
            raise
    # la dernière tranche d'abord : inutile de regarder le reste si elle manque
    if not all(map(existe, [('SP1', TRANCHES[-1]), ('SP2', TRANCHES[-1]), ('SP2', TRANCHES[-2])])):
        return False
    with ThreadPoolExecutor(6) as ex:
        return all(ex.map(existe, [(p, t) for p in PAQUETS for t in TRANCHES]))


def en_tete(b):
    """Champ, heure de validité (depuis le début) et longueur du message, lus dans ses premiers octets."""
    assert b[:4] == b'GRIB' and b[7] == 2, 'fichier GRIB2 attendu'
    longueur, q = struct.unpack('>Q', b[8:16])[0], 16
    while q + 5 < len(b):
        l, section = struct.unpack('>IB', b[q:q + 5])
        if section == 4:
            x = b[q:q + l]
            modele = struct.unpack('>H', x[7:9])[0]
            debut = struct.unpack('>I', x[18:22])[0]
            if b[6] != 0 or modele not in (0, 8):
                return None, 0, longueur
            heure, genre = debut, None
            if modele == 8:
                genre = x[46]
                heure = debut + struct.unpack('>I', x[49:53])[0]
            cle = (x[9], x[10], x[22])
            # cumul (1) pour la pluie, maximum (2) pour les rafales, valeur instantanée pour le reste
            attendu = {(1, 52, 1): 1, (2, 22, 103): 2}.get(cle)
            return (cle if genre == attendu else None), heure, longueur
        q += l
    raise ValueError('en-tête GRIB2 incomplet')


def lire(run, paquet, tranche, lieux):
    """Valeurs {(lieu, champ, heure): valeur} d'un fichier, en ne téléchargeant que les messages utiles."""
    c, u, pos, total, sortie = http.client.HTTPSConnection(HOTE, timeout=60), chemin(run, paquet, tranche), 0, None, {}

    def morceau(a, b):
        nonlocal c
        for essai in range(3):
            try:
                c.request('GET', u, headers={**AGENT, 'Range': f'bytes={a}-{b}'})
                r = c.getresponse()
                d = r.read()
                if r.status != 206:
                    raise http.client.HTTPException(f'réponse {r.status}')
                return d, int(r.headers['Content-Range'].split('/')[1])
            except (http.client.HTTPException, OSError):
                if essai == 2:
                    raise
                c.close()
                c = http.client.HTTPSConnection(HOTE, timeout=60)

    while total is None or pos < total:
        b, total = morceau(pos, pos + 399)
        cle, heure, longueur = en_tete(b)
        if cle in PAQUETS[paquet] and 0 <= heure <= HEURES:
            m = ec.codes_new_from_message(morceau(pos, pos + longueur - 1)[0])
            manque = ec.codes_get(m, 'missingValue')
            for i, l in enumerate(lieux):
                p = ec.codes_grib_find_nearest(m, l['latitude'], l['longitude'])[0]
                if p.value != manque:
                    sortie[i, cle, heure] = CHAMPS[cle][1](p.value)
                    l['point'] = (round(p.lat, 3), round(p.lon, 3))
            ec.codes_release(m)
        pos += longueur
    return sortie


def verifier(lignes):
    for l in lignes:
        v = dict(zip(NOMS, l[1:]))
        assert all(isinstance(x, float) and math.isfinite(x) for x in v.values()), f'valeur absente : {l}'
        assert all(0 <= v[k] <= 101 for k in NOMS if k.startswith('nuages')) and 0 <= v['humidite'] <= 110, f'pourcentage impossible : {l}'
        assert -45 < v['temperature_c'] < 50 and 0 <= v['vent_kmh'] < 250 and 0 <= v['pluie_mm'] < 200, f'valeur impossible : {l}'


def main():
    dossier, en_ligne = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ''
    lieux = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lieux.json'), encoding='utf-8'))
    t = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    t -= dt.timedelta(hours=t.hour % 3)
    run = next((r for r in ((t - dt.timedelta(hours=3 * k)).strftime('%Y-%m-%dT%H:%M:%SZ') for k in range(1, 9)) if complete(r)), None)
    if not run:
        sys.exit('aucune prévision AROME complète depuis 24 heures')
    if en_ligne:
        try:
            for l in lieux:
                if json.load(urllib.request.urlopen(f"{en_ligne}/{l['nom']}.json", timeout=30))['prevision'] != run:
                    break
            else:
                return print('déjà en ligne :', run)
        except (urllib.error.URLError, ValueError, KeyError):
            pass
    V = {}
    with ThreadPoolExecutor(6) as ex:
        for v in ex.map(lambda a: lire(run, *a, lieux), [(p, g) for p in PAQUETS for g in TRANCHES]):
            V.update(v)
    debut = dt.datetime.strptime(run, '%Y-%m-%dT%H:%M:%SZ')
    os.makedirs(dossier, exist_ok=True)
    for i, l in enumerate(lieux):
        lignes = []
        for h in range(1, HEURES + 1):
            x = [V.get((i, c, h)) for c in CHAMPS]
            k = NOMS.index('pluie_mm')
            avant = V.get((i, (1, 52, 1), h - 1)) if h > 1 else 0.0
            x[k] = None if None in (x[k], avant) else max(0.0, x[k] - avant)
            lignes.append([(debut + dt.timedelta(hours=h)).strftime('%Y-%m-%dT%H:%MZ')] + [None if v is None else round(float(v), 1) for v in x])
        verifier(lignes)
        d = dict(source='Météo-France, modèle AROME 0,025°', adresse='https://www.data.gouv.fr/datasets/donnees-arome-resolution-0-025deg',
                 licence='Licence Ouverte 2.0', traitement='point de grille le plus proche, pluie ramenée à l’heure', lieu=l['nom'], latitude=l['point'][0], longitude=l['point'][1],
                 prevision=run, prepare=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ'), champs=['heure_utc'] + NOMS)
        J = lambda o: json.dumps(o, ensure_ascii=False, separators=(',', ':'))
        with open(os.path.join(dossier, l['nom'] + '.json'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(J(d)[:-1] + ',"heures":[\n' + ',\n'.join(map(J, lignes)) + '\n]}\n')
        print(l['nom'], l['point'], run, len(lignes), 'heures')


if __name__ == '__main__':
    main()
