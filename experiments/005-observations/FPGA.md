# Transférer une loi apprise entre deux FIFO indépendantes

Expérience 005 · Décembre 2026

**Hypothèse.** Une règle apprise sur les traces RTL d’une FIFO devrait permettre de synthétiser une modification pour une autre FIFO. Si elle permet de remplacer le mot le plus ancien en un seul cycle, il faut vérifier l’ordre des données et mesurer le coût du nouveau circuit après placement et routage.

Une FIFO est une file de mots. Le premier mot écrit est le premier lu. Quand elle est pleine, une lecture libère une case. Dans le circuit étudié, cette case peut être réutilisée sur le même front d’horloge, à condition de servir l’ancien mot au lecteur avant d’y écrire le nouveau.

## Apprentissage et transfert

Le programme simule le module `sfifo` de ZipCPU avec ses paramètres de base et collecte **16 166 transitions**. Une trace contient le niveau avant et après le front d’horloge et deux événements binaires observés. Le moteur cherche une loi affine entière avec coefficients et constante de −2 à 2. Il trouve une solution unique, `niveau_après = niveau_avant + écritures_acceptées − lectures_acceptées`. [Source ZipCPU à la révision mesurée](https://github.com/ZipCPU/wb2axip/blob/2e8d3bc2d26ddc33d1881022a2a2b9d3f0c16b9b/rtl/sfifo.v)

Le récepteur met cette loi à l’épreuve dans `cc_fifo` de PULP Platform, un circuit développé séparément. Je lui ai fourni la correspondance des ports, l’emplacement de la règle d’admission et la capacité physique. L’outil énumère 16 tables de décision sur le signal « file physiquement pleine » et la demande de lecture. Il conserve les deux tables qui respectent la capacité à chaque niveau et continuent d’admettre les écritures lorsque de la place est disponible. La plus permissive génère cette expression pour le refus d’écriture :

```verilog
physically_full && !pop_i
```

L’outil insère l’expression dans une copie temporaire de PULP. L’original bloquait l’écriture dès que le compteur indiquait une file pleine. La variante expose sur `full_o` un refus d’écriture dépendant de `pop_i`. Un appelant qui veut connaître l’occupation physique doit utiliser le compteur. Le chemin de la demande de lecture vers le refus d’écriture devient combinatoire. Les deux configurations testées ont une capacité strictement positive, un seul domaine d’horloge et le mode *fall-through* désactivé. [Source PULP à la révision mesurée](https://github.com/pulp-platform/common_cells/blob/e73baaec2ca665cd80c3c384e9258e35242b829c/src/cc_fifo.sv)

## Résultat et coût

Icarus Verilog mesure le nombre de cycles et confronte chaque lecture et chaque niveau à une file de référence. L’essai des échanges part du même niveau utile. Chaque transaction doit livrer l’ancien mot et accepter le nouveau avant que la suivante débute. La variante « case libre » garde le circuit PULP d’origine et ajoute une case à la capacité physique. Elle peut donc lancer l’échange sans atteindre sa limite physique. Elle expose une capacité différente en dehors de ce scénario.

Sur iCE40 HX8K, Yosys synthétise chaque RTL et nextpnr le place et le route avec cinq graines. Le même banc ajoute des registres aux ports avant et après la FIFO pour inclure la propagation du signal de refus dans les chemins synchrones. Les cellules logiques incluent ce banc. Le débit par seconde est estimé en multipliant le débit observé par cycle par la fréquence maximale médiane calculée par nextpnr. [Mesures brutes](examples/fpga_fifo/resultats.json)

| Niveau utile, largeur | Circuit | Cases physiques | Cycles pour 2 048 échanges | Cellules logiques | Fréquence médiane | Millions d’échanges/s estimés |
|---|---|---:|---:|---:|---:|---:|
| 4 × 8 bits | PULP d’origine | 4 | 4 096 | 93 | 223,4 MHz | 111,7 |
| 4 × 8 bits | Règle transférée | 4 | 2 048 | 93 | 226,6 MHz | 226,6 |
| 4 × 8 bits | PULP avec une case libre | 5 | 2 048 | 110 | 194,6 MHz | 194,6 |
| 16 × 8 bits | PULP d’origine | 16 | 4 096 | 301 | 157,2 MHz | 78,6 |
| 16 × 8 bits | Règle transférée | 16 | 2 048 | 302 | 163,6 MHz | 163,6 |
| 16 × 8 bits | PULP avec une case libre | 17 | 2 048 | 347 | 141,0 MHz | 141,0 |

Aucune des six configurations n’utilise de bloc RAM sur cette cible. Les plages de fréquence se recouvrent entre l’original et la règle transférée. À 16 × 8, elles vont de 156,1 à 165,0 MHz pour l’original et de 153,8 à 170,3 MHz pour la variante. Le gain robuste dans cet essai est le passage de deux cycles à un par échange. L’essai de flux continu donne **un mot lu par cycle dans les six configurations**.

Chaque variante passe aussi une simulation à requêtes pseudo-aléatoires, des tentatives de dépassement et un vidage complet. Le vérificateur SAT de Yosys examine deux modèles RTL supplémentaires, l’original et la variante à quatre cases et deux bits par mot. Pour toutes les entrées symboliques sur une trace de douze pas, dont le reset initial, il vérifie les limites, les signaux de contrôle et l’ordre des mots par rapport à une file de référence. Ces vérifications démontrent des propriétés bornées. Le placement et le routage donnent une estimation pour une puce cible. La consommation, le coût d’intégration dans un autre système et les performances sur carte restent hors de la mesure.

## Reproduire

Depuis `experiments/005-observations`, avec Python 3.11 ou 3.13, Git, Icarus Verilog 12.0 (`iverilog` et `vvp`) et sv2v 0.0.13 dans le PATH. Les deux outils YoWASP sont épinglés dans le fichier de dépendances.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r examples/fpga_fifo/requirements.txt
travail=$(mktemp -d)
git clone https://github.com/ZipCPU/wb2axip.git "$travail/zipcpu"
git -C "$travail/zipcpu" checkout --detach 2e8d3bc2d26ddc33d1881022a2a2b9d3f0c16b9b
git clone https://github.com/pulp-platform/common_cells.git "$travail/pulp"
git -C "$travail/pulp" checkout --detach e73baaec2ca665cd80c3c384e9258e35242b829c
python3 examples/fpga_fifo/run.py --zipcpu "$travail/zipcpu" --pulp "$travail/pulp" \
  --out "$travail/resultats.json"
```

Les sources ZipCPU et PULP sont récupérées à leurs révisions d’origine. Elles restent dans les checkouts. Le fichier ZipCPU porte une dédicace au domaine public. PULP est distribué sous la licence Solderpad Hardware 0.51.

## Décision

Le gain a été reproduit sur un RTL indépendant en comptant les cases mémoire, les cellules logiques et la fréquence estimée. Le scénario concerné est le remplacement d’un mot à occupation maximale. ZipCPU propose déjà la même optimisation sous l’option `OPT_WRITE_ON_FULL`. Le résultat démontre que le transfert depuis les traces peut redériver et adapter une technique connue. Il reste à établir un avantage du processus de découverte lui-même face à une conception humaine à effort comparable, puis à mesurer le résultat sur une carte. [Licences et source PULP](https://github.com/pulp-platform/common_cells/tree/e73baaec2ca665cd80c3c384e9258e35242b829c)
