# Transférer un calcul appris vers 32 bits et en vérifier le binaire

Une table exhaustive permettait de porter les filtres à deux entrées de 8 bits. Avec deux entrées de 32 bits et une sortie de 32 bits, une table brute demanderait 64 Eio. Nous changeons donc le contrat d’entrée du porteur. Le destinataire dispose ici d’une **référence exécutable**, fournie séparément du calcul proposé. Il peut vérifier leur équivalence sans fabriquer la table.

**Hypothèse.** Le fragment d’écart appris sur des octets devrait conserver son sens quand on étend ses opérations aux entiers non signés de 32 bits. S’il le conserve, on devrait pouvoir le réutiliser pour synthétiser une alerte dont on connaît l’implémentation de référence, puis prouver que le nouveau binaire donne toujours la même réponse.

## Reproduire le transfert

Depuis ce dossier, utiliser Python 3.11 ou 3.13 et Node.js 22 ou plus récent. La partie symbolique utilise Wasmtime et Z3. Les commandes ci-dessous écrivent les résultats dans un dossier temporaire.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-proof.txt
sortie=$(mktemp -d)

node transfer.mjs learn | node src/lift32.mjs > "$sortie/distance.wasm"
python src/verify32.py check examples/u32/distance.wat "$sortie/distance.wasm"
python src/verify32.py fit examples/u32/alert.wat "$sortie/distance.wasm" --out "$sortie/alerte.wasm"
python src/verify32.py check examples/u32/alert.wat "$sortie/alerte.wasm" --smt2 "$sortie/alerte.smt2"
z3 "$sortie/alerte.smt2"
```

Le premier processus redécouvre le fragment à partir des tâches de l’essai sur octets. Le second reprend les trois instructions du paquet de dix octets avec une arithmétique non signée de 32 bits. Le destinataire vérifie le binaire de 80 octets obtenu contre une autre formule de l’écart, écrite en WebAssembly Text.

Dans la référence d’alerte, chaque mesure est comparée à l’autre augmentée d’une marge. L’addition est effectuée sur 64 bits pour prévenir le débordement. Le destinataire cherche, dans une famille choisie à l’avance, un seuil entier `t` tel que `distance(x,y) > t` réalise cette référence. Il essaie le milieu de l’intervalle des seuils possibles. À chaque désaccord, il rejoue le couple d’entrée dans Wasmtime et utilise la réponse de référence pour exclure au moins la moitié des seuils restants. Il publie le module uniquement après avoir vérifié l’équivalence du binaire spécialisé. Une référence incompatible peut éliminer toute la famille.

## Résultats observés le 4 décembre 2026

| Cas | Observation |
|---|---|
| Fragment d’écart appris sur 8 bits, exécuté sur 32 bits | Équivalence établie sur les 2⁶⁴ paires d’entrée. |
| Alerte exprimée indépendamment en 64 bits | Seuil de 65 537 retrouvé. Le module autonome de 87 octets est équivalent sur tout le domaine. |
| Moyenne entière arrondie vers le bas | La formule sur 32 bits `(x & y) + ((x ^ y) >>> 1)` est équivalente à une somme sur 64 bits suivie d’une division par deux. |
| Moyenne avec addition sur 32 bits avant division | Le solveur trouve un débordement et le destinataire reproduit le désaccord dans Wasmtime. |
| Moyenne avec une erreur construite sur une seule paire | 100 000 essais pseudo-aléatoires (graine 421) passent. Le solveur trouve `(305419896, 2596069104)`. La référence renvoie 1 450 744 500 et le binaire modifié 1 450 744 501. |

La commande `python examples/u32/bench.py` reproduit le transfert, la synthèse, le lot aléatoire et les deux contrôles négatifs. Le nombre d’essais pour retrouver le seuil dépend des témoins choisis par le solveur (9 lors de la commande isolée, 12 dans le banc d’essai observé, plafond de 33 pour une famille réalisable avec un délai suffisant). Le contrôle à erreur unique est intentionnel et ne mesure aucune fréquence de défauts en production.

## Ce que vérifie le destinataire

Les entrées de `check` sont des modules `.wasm` ou des fichiers `.wat` assemblés avant l’analyse. Wasmtime valide le binaire. Le vérificateur traduit les instructions effectivement reçues en formules sur vecteurs de bits et demande au solveur s’il existe des entrées qui donnent deux sorties différentes. Le rapport lie les deux binaires par leurs empreintes SHA-256. Un modèle satisfaisant doit reproduire les deux sorties dans Wasmtime. Un délai dépassé donne un résultat indéterminé. Les codes de sortie sont 0 pour l’équivalence, 1 pour un désaccord ou une famille de seuils épuisée, 2 pour une indétermination ou un format hors périmètre.

L’option `--smt2` exporte la **question d’équivalence** en SMT-LIB. Le résultat attendu est `unsat` pour l’équivalence et `sat` pour un désaccord. En plus de Z3 4.15.3, nous avons rejoué les cinq formules du tableau dans cvc5 1.3.2, avec les mêmes verdicts. Les deux solveurs partagent la traduction Wasm → formule. Vérifier la sémantique de cette traduction reste une hypothèse de confiance. Les tests la confrontent à l’exécution native de Wasmtime sur des valeurs limites et des décalages supérieurs à la taille du mot. Un destinataire qui reçoit des binaires doit régénérer la formule à partir de ces binaires pour la contrôler.

## Portée et décision

Le format accepté est une fonction pure `apply(i32, i32) -> i32`, en ligne droite, avec des opérations entières 32/64 bits, des comparaisons non signées, des variables locales et `select`. L’ensemble exact des instructions figure dans [le vérificateur](src/verify32.py). Les modules avec mémoire, appels, boucles ou instructions susceptibles de piéger comme la division sortent de ce périmètre. Une référence sous forme de quelques exemples ne suffit pas à ce protocole. L’équivalence porte sur la fonction fournie, y compris si celle-ci encode une mauvaise exigence.

**Décision.** Conserver la vérification exhaustive pour les petites tables et utiliser ce nouveau chemin lorsqu’une référence symbolisable existe. Le prochain essai pourra mesurer, sur des routines choisies indépendamment de Relai, quelle proportion entre dans le périmètre et combien de temps prend la vérification. La synthèse par contre-exemples et la décision sur vecteurs de bits sont des techniques établies. Cet essai mesure leur apport au transfert d’un calcul appris.
