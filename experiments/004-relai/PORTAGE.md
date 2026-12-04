# Porter une opération sur deux octets vers WebAssembly

Relai prend la table des sorties d’une fonction déterministe à deux entrées de 8 bits et produit un module WebAssembly autonome. Ce module expose `apply(x, y)` et peut s’exécuter dans un moteur WebAssembly sans Python, Pillow ni interprète Relai. Un développeur peut ainsi déplacer un filtre existant vers un autre environnement en prenant son comportement actuel comme référence.

## Utilisation

Le fichier `.lut` contient exactement 65 536 octets. L’octet à l’indice `256*x + y` donne le résultat attendu. Le porteur lui-même nécessite uniquement Node.js 22 ou plus récent. La génération du corpus de démonstration utilise Pillow. Les valeurs d’entrée des modules sont des entiers i32 dont seuls les huit bits faibles sont utilisés.

Depuis le dossier de l’expérience, ces commandes créent les tables, portent les 24 opérations dans l’ordre des noms de fichiers, puis exécutent le masque de changement de seuil 24.

```bash
python3 examples/pillow_tables.py tables
node src/port.mjs --out wasm --total-work 4000000 \
  --literal 8 --literal 24 --literal 64 --literal 128 tables/*.lut
node --input-type=module <<'JS'
import { readFileSync } from 'node:fs';
const { instance } = await WebAssembly.instantiate(readFileSync('wasm/15-change_24.wasm'));
const changed = instance.exports.apply;
console.log(changed(40, 64), changed(40, 65)); // 0 1
JS
```

Pour porter une table personnelle, `node src/port.mjs --out wasm filtre.lut` suffit. Les constantes optionnelles orientent la recherche. En mode lot, le porteur démarre avec un répertoire vide et utilise les éléments acquis sur les fichiers précédents de la commande. Chaque ligne JSON sur la sortie standard décrit un fichier livré. Le porteur remplace chaque module après vérification. Si un fichier ultérieur est invalide, les modules précédemment livrés restent utilisables.

Pour traiter deux images en niveaux de gris de mêmes dimensions, exporter leurs pixels en octets bruts dans le même ordre, puis exécuter la commande ci-dessous. Elle produit un octet par pixel. Cet appel a été vérifié sur deux images synthétiques de 1 920 × 1 080 pixels (dégradé et dégradé modifié par une ellipse). Les 2 073 600 valeurs produites sont identiques à celles de la différence Pillow suivie d’une correction gamma de 2,2.

```bash
node examples/apply_frame.mjs wasm/21-gamma_difference.wasm avant.gray apres.gray > resultat.gray
```

## Ce qui est vérifié

Le solveur commence avec six couples de pixels. Lorsqu’un programme Relai reproduit ces exemples, le porteur cherche une différence avec la table complète. La première différence devient un nouvel exemple et la recherche reprend avec le budget restant. Un programme exact peut rejoindre le répertoire comme base de nouvelles opérations.

Pour un filtre ultérieur, le mode `palette` teste une hypothèse simple. Chaque fois que l’ancien programme donne la même valeur sur deux paires de pixels, le nouveau filtre doit aussi donner la même valeur sur ces paires. Si cette propriété tient partout, le porteur a construit une palette de 256 octets et peut embarquer l’ancien calcul avec cette palette. Cette propriété accepte par exemple une correction gamma arbitraire de l’écart entre deux pixels. Le processus garde la table de référence de chaque programme composé admis au répertoire (64 Kio par entrée) pendant le lot.

Si la recherche ne trouve aucune représentation compacte dans son budget, le module embarque la table complète. Dans les trois cas, le porteur instancie le binaire WebAssembly final et compare ses sorties à la table sur les 65 536 paires avant d’écrire le fichier. L’accord porte sur la table fournie, y compris si celle-ci reproduit un défaut de l’implémentation source.

## Essai mesuré

**Hypothèse.** Réutiliser des calculs trouvés lors d’un portage devrait réduire la taille des modules suivants sous un budget global d’acquisition et de recherche. Le corpus comprend 12 opérations de Pillow en niveaux de gris, huit masques à seuil et quatre traitements supplémentaires (gamma, postérisation et sélection d’une bande). Les entrées forment une grille exhaustive synthétique. Le premier essai sur 20 tables a révélé que réutiliser toutes les opérations pouvait empêcher la découverte de l’addition saturée. La stratégie par palette et les quatre derniers traitements ont été ajoutés ensuite. Ces traitements ont été choisis pour exercer la factorisation. [Opérations ImageChops de Pillow](https://pillow.readthedocs.io/en/stable/reference/ImageChops.html)

Chaque stratégie commence à zéro. Les constantes 0, 1, 255 et les quatre seuils sont disponibles pour toutes les recherches. Le plafond est de 250 000 unités par port et de 4 000 000 pour le lot. Une unité représente une instruction élémentaire sur un exemple ou une comparaison de deux cellules pour construire une palette. La vérification finale obligatoire et les vérifications intermédiaires sont comptées séparément. Le temps écoulé inclut le démarrage de Node, les acquisitions, les recherches, toutes les vérifications et les lectures/écritures. La génération initiale des tables est commune et exclue. Les temps sont les médianes de trois passages locaux et dépendent de la machine.

| Stratégie, primitives fournies avant les traitements dérivés | Modules sans table complète | Unités utilisées | Octets Wasm au total | Octets gzip au total | Temps de portage |
|---|---:|---:|---:|---:|---:|
| Embarquer les tables directement | 0/24 | 0 | 1 574 640 | 66 587 | 204 ms |
| Synthétiser chaque port isolément | 5/24 | 3 999 998 | 1 246 985 | 61 121 | 572 ms |
| Réutiliser les programmes comme opérateurs | 8/24 | 4 000 000 | 1 050 523 | 60 273 | 530 ms |
| Chercher une palette sur les calculs acquis | **17/24** | **2 823 502** | **464 153** | **56 701** | **428 ms** |

Les 24 modules de chaque stratégie passent 1 572 864 comparaisons finales. Les octets gzip sont la somme des tailles des modules compressés individuellement au niveau 9, comme pour des téléchargements séparés. Le portage direct est le plus rapide. La factorisation économise environ 15 % d’octets après gzip par rapport au portage direct, et 7 % par rapport à la synthèse isolée. La taille sur disque et la mémoire à l’exécution sont différentes. Tout module contenant une palette ou une table réserve une page mémoire WebAssembly de 64 Kio.

Les sept tables complètes restantes correspondent à la multiplication, à la superposition négative (`screen`), aux deux opérations modulo et aux trois mélanges `hard_light`, `soft_light` et `overlay`. Relai conserve leurs valeurs exactes. Sur ce lot, la seule opération gamma appliquée à l’écart occupe 370 octets en WebAssembly autonome.

**Sensibilité à l’ordre.** En mélangeant les mêmes 24 tâches avec la graine 421, la stratégie par palette produit 13 modules sans table complète (725 097 octets, 57 695 après gzip). Les stratégies isolée et par opérateurs en produisent chacune cinq. Un calcul acquis tardivement ne profite qu’aux tâches encore à venir. Les deux ordres proviennent du même corpus.

Pour reproduire les deux comparaisons, lancer `python3 examples/bench_port.py tables` après la génération des tables. Mesures observées avec Node.js 24.22.3 et Pillow 13.0.0. Les tests de régression du porteur sont indépendants de Pillow.

## Décision

Le cas d’usage démontré est le portage exact d’opérations locales sur deux octets. Une sortie sur toutes les entrées doit être accessible et le coût de sa collecte peut devenir décisif pour une source lente. Les essais mesurent la taille et la compilation. Le débit de traitement des pixels, le temps humain économisé et un gain pour les LLM restent à mesurer. La prochaine décision d’extension dépend d’un essai sur un corpus choisi en dehors de cette expérience, avec mesure du débit sur des images et comparaison à une implémentation écrite à la main.
