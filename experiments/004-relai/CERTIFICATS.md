# Vérifier un calcul reçu sans lancer de solveur

Relai savait déjà vérifier deux binaires sur les 2⁶⁴ paires d’entiers de 32 bits. Cette étape permet de transmettre le résultat de la recherche sous une forme vérifiable. L’émetteur livre un binaire et un certificat. Le destinataire utilise sa propre copie de la référence et vérifie chaque étape du certificat. Il lui suffit de Python et de Wasmtime.

**Hypothèse.** Les trois équivalences déjà établies dans Relai devraient pouvoir être vérifiées sans Z3, sans solveur SAT et sans parcourir le domaine d’entrée. Un destinataire devrait refuser le certificat si le programme diffère de la référence, même après réécriture de l’empreinte dans l’en-tête.

## Produire et contrôler un certificat

Depuis le dossier de l’expérience, avec Node.js 22+ et Python 3.11 ou 3.13, créer un environnement pour la recherche et un autre pour la réception. Le premier utilise Z3 pour retrouver le seuil et Glucose pour construire la preuve.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-proof.txt -r requirements-certificate.txt
sortie=$(mktemp -d)

node transfer.mjs learn | node src/lift32.mjs > "$sortie/distance.wasm"
.venv/bin/python src/verify32.py fit examples/u32/alert.wat "$sortie/distance.wasm" \
  --out "$sortie/alerte.wasm"
.venv/bin/python src/make_certificate.py examples/u32/alert.wat "$sortie/alerte.wasm" \
  --out "$sortie/alerte.jsonl"

python3 -m venv "$sortie/recepteur"
"$sortie/recepteur/bin/python" -m pip install wasmtime==37.0.0
"$sortie/recepteur/bin/python" src/check_certificate.py examples/u32/alert.wat \
  "$sortie/alerte.wasm" "$sortie/alerte.jsonl"
```

Le contrôle renvoie `verified` (code 0) ou `rejected` (code 2). L’émetteur renvoie le témoin rejoué dans Wasmtime s’il trouve un désaccord (code 1). Si la recherche atteint son budget ou que le certificat dépasse la taille admise, aucun nouveau certificat n’est écrit. L’option `--conflicts` fixe le budget de conflits de Glucose.

## Ce que contrôle le destinataire

Le vérificateur valide le sous-ensemble WebAssembly décrit dans [l’essai sur 32 bits](VERIFICATION32.md). Il traduit les deux fonctions en portes booléennes. Chaque clause de la formule contraint une porte ou exige que les deux sorties diffèrent. Si cette formule est insatisfaisable, aucune paire des 2⁶⁴ entrées possibles ne distingue les deux fonctions.

L’émetteur transmet une suite d’étapes RUP (*Reverse Unit Propagation*). Pour chaque nouvelle clause, le destinataire suppose que tous ses littéraux sont faux. Il suit les clauses citées par l’émetteur. Chacune force soit une valeur, soit une contradiction. Une contradiction impose la nouvelle clause. La dernière étape impose la clause vide, qui rend le désaccord impossible. Le destinataire reconstruit toutes les clauses de départ à partir des deux programmes et n’accepte que des références aux clauses déjà disponibles.

L’en-tête JSON contient la version du format et les deux empreintes SHA-256, calculées sur les binaires. Chaque ligne suivante contient deux listes d’entiers, les littéraux signés de la clause et les numéros positifs de ses étapes. Les clauses sont numérotées à partir de 1, dans l’ordre où elles sont reconstruites ou admises. Le vérificateur limite les binaires à 64 Kio, la formule à 100 000 variables et le certificat à 16 Mio.

## Résultats

Mesures locales avec les exemples synthétiques de l’essai sur 32 bits. Temps médians sur cinq lancements indépendants du récepteur, chargement, assemblage quand le fichier de référence est en WAT et lecture compris. Python 3.13.5 et Wasmtime 37.0.0 étaient installés dans cet environnement. Z3 et PySAT en étaient absents. Les tailles gzip correspondent à une compression séparée de chaque certificat.

| Calcul | Binaire proposé | Certificat JSONL | Certificat gzip | Vérification |
|---|---:|---:|---:|---:|
| Écart absolu appris, porté sur 32 bits | 80 octets | 114 331 octets | 27 699 octets | 63 ms |
| Alerte au seuil de 65 537 | 87 octets | 543 994 octets | 170 549 octets | 111 ms |
| Moyenne entière sans élargissement à 64 bits | 48 octets | 97 689 octets | 31 371 octets | 65 ms |

Pour l’alerte, retirer les étapes inutilisées a fait passer le certificat de 2 435 874 à 543 994 octets avant compression. Le contrôle a rejeté un certificat tronqué, un certificat suivi d’une étape superflue et la substitution de la moyenne qui se trompe sur une seule paire d’entrées. Remplacer l’empreinte dans l’en-tête ne permet pas de faire accepter cette substitution. Refaire la recherche sur cette variante renvoie la paire `(305419896, 2596069104)`, dont le désaccord est rejoué dans Wasmtime.

## Portée et décision

Le destinataire peut contrôler une réécriture en CI en conservant la référence approuvée de son côté. Il doit faire confiance à Wasmtime pour la validation des modules, ainsi qu’à la traduction Wasm → clauses et aux règles du vérificateur. Ce dernier contrôle la preuve fournie par le solveur. Les tests comparent aussi le circuit généré à Wasmtime sur des entrées limites, dont les décalages de 32 ou 64 positions. La référence reste la définition du comportement voulu.

La taille des preuves domine celle des modules sur ces trois cas. Les verdicts portent sur un sous-ensemble sans appels, boucles ou mémoire. Je retiens ce format pour un usage de vérification après réception et pour l’archivage des réécritures. Pour une bibliothèque de calculs échangés entre agents, l’étape suivante est de mesurer combien de nouvelles réécritures peuvent réutiliser un résultat déjà vérifié, avec un budget qui inclut la transmission des certificats.
