# Critère fixé avant la première synthèse de la cible

Si un programme examine les fonctions locales d’un circuit complet, en déduit des regroupements de signaux réutilisables et choisit ses sites de remplacement, il devrait réduire la surface du meilleur témoin à contraintes identiques.

## Cible et contrat

Cible unique fixée à l’avance, le vérificateur AXI4-Stream Ethernet 8 bits `axis_eth_fcs_check` de verilog-ethernet, révision `77320a9471d19c7dd383914bc049e02d9f4f1ffb`. Il vérifie la séquence de contrôle de trame et gère le débit et la contre-pression. Le concepteur documente les styles LOOP et REDUCTION et leur sensibilité au compilateur. Le banc couvre le module entier sur iCE40 HX8K, boîtier CT256. Aucune hypothèse de trafic. Toutes les sorties et tous les cycles doivent être conservés, registres et état initial compris.

L’optimiseur reçoit la connectivité et les fonctions logiques élémentaires d’une netlist aplatie. Les noms RTL, le polynôme, les frontières de sous-modules, les emplacements et les combinaisons de fils à partager sont exclus de la décision. Le concepteur de l’expérience choisit la cible, les familles de décompositions et le modèle de coût.

## Budget et décision

- Chaque bras dispose de 6 propositions matérielles, 3 routages par proposition (graines 11, 23, 37), puis 3 routages de confirmation (101, 103, 107) pour son unique finaliste. Aucune adaptation aux résultats de confirmation.
- Plafond de 300 secondes CPU cumulées par bras sur une même machine, incluant la préparation de netlist, la recherche, la synthèse, la vérification d’équivalence et le routage. Publier les coûts effectivement consommés, y compris pour les variantes perdantes. Les téléchargements, l'installation des outils et les tests du logiciel sont hors compétition.
- Chaque configuration admissible doit atteindre 80 MHz à chacun de ses routages, sans bloc mémoire ni DSP et sans cycle ajouté. Minimiser les cellules logiques physiques du circuit complet (ICESTORM_LC). Départager par la pire fréquence de sélection puis l’ordre des variantes. Si le finaliste échoue en confirmation, le signaler.
- Références fixées avant mesure : les deux styles livrés par l’auteur avec trois réglages de synthèse Yosys/ABC9, puis un bras spécialisé de partage glouton de paires fréquentes de type Paar avec six ordres de départage. Le bras expérimental peut partager des groupes de deux à quatre signaux avec six départages, sur le même FPGA. Le témoin spécialisé reçoit les mêmes sites et la même extraction que le bras expérimental.
- Succès si le finaliste expérimental admissible occupe strictement moins de cellules que chacun des deux finalistes de référence admissibles. Vérifier également l'enveloppe des variantes de référence admissibles en sélection. Archiver les échecs et les égalités. Une victoire porterait sur ces implémentations, ce circuit et cette enveloppe.

[Source du vérificateur](https://github.com/alexforencich/verilog-ethernet/blob/77320a9471d19c7dd383914bc049e02d9f4f1ffb/rtl/axis_eth_fcs_check.v) · [Styles du générateur](https://github.com/alexforencich/verilog-ethernet/blob/77320a9471d19c7dd383914bc049e02d9f4f1ffb/rtl/lfsr.v)
