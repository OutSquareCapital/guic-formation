# ETF Return Stacked : comment on a reconstruit un historique journalier

Récit d'une recherche menée à deux, en décembre 2026, entre un humain et Claude.

**Le point de départ :** les ETF Return Stacked n'existent que depuis deux ou trois ans. Pour les étudier dans des contextes de marché plus variés (2008, 2020, 2022…), il faut leur reconstruire un historique journalier plus long, aussi fidèle que possible.

Ce document raconte surtout le chemin : les tâtonnements sur les données, les allers-retours entre finance, statistique et code, les fausses pistes, et ce que chacune a appris. Les chiffres n'y figurent que quand ils ont fait tourner la discussion.

---

## 0. Vocabulaire de base

| Terme                                           | Sens dans ce document                                                                                                                                                                   |
| ----------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **ETF Return Stacked**                          | Fonds qui « empilent » deux expositions avec du levier : 100 % d'actions (ou d'obligations) **plus** 100 % d'une stratégie alternative, financés en empruntant au taux court.           |
| **Jambe**                                       | Une des deux expositions empilées : par exemple les actions US (SPY), et la stratégie alternative.                                                                                      |
| **Sleeve**                                      | La partie « stratégie alternative » seule, obtenue en retirant la jambe classique du fonds.                                                                                             |
| **Trend (managed futures)**                     | Stratégie qui prend des positions longues sur les marchés en hausse et courtes sur les marchés en baisse, via des futures (actions, taux, devises, matières premières). Sleeve de RSST. |
| **Carry**                                       | Stratégie qui achète les actifs qui « rapportent » à prix constant (taux, dividendes, pente des futures) et vend ceux qui coûtent. Sleeve de RSSY.                                      |
| **T-bill / taux sans risque**                   | Taux d'intérêt à court terme du gouvernement US. C'est le rendement du cash.                                                                                                            |
| **Rendement en excès**                          | Rendement d'un actif moins le taux sans risque du même jour. C'est ce que rapporte un future, qui ne mobilise pas de cash.                                                              |
| **Vol**                                         | Volatilité annualisée des rendements journaliers, mesurée sur une fenêtre glissante.                                                                                                    |
| **Réplique**                                    | Portefeuille d'ETF, piloté par une règle explicite, qui cherche à reproduire un sleeve.                                                                                                 |
| **Corrélation journalière / hebdo / mensuelle** | Corrélation entre la réplique et le vrai sleeve, calculée sur des rendements journaliers, hebdomadaires ou mensuels. C'est notre mesure de fidélité.                                    |
| **Ajustement (in-sample)**                      | Choisir les paramètres d'un modèle (ETF retenus, horizons, poids) en regardant comment il colle à une cible sur une période donnée, la période d'ajustement.                            |
| **Validation (out-of-sample)**                  | Mesurer le modèle, une fois ses paramètres figés, sur une période qui n'a servi à aucun choix. C'est la seule mesure honnête.                                                           |
| **Surajustement**                               | Un modèle qui colle très bien à la période d'ajustement parce qu'il en a appris le bruit, et qui déçoit ensuite en validation.                                                          |
| **Lookahead bias**                              | Utiliser, pour décider d'une position à une date, une information qui n'était pas encore connue à cette date.                                                                           |

---

## 1. Aller chercher les données

**Le premier obstacle était d'accéder aux données, pas de les modéliser.**

- **Le site Return Stacked affiche l'historique mensuel de ses indices de référence dans un graphique interactif,** depuis 1999. C'est la seule source pour la période d'avant les fonds, mais le site bloque le téléchargement automatique (protection Cloudflare).
  - On a d'abord récupéré le code JavaScript du graphique, sans les données.
  - Puis l'humain a enregistré l'activité réseau du navigateur en chargeant la page (un fichier HAR). On y a trouvé l'adresse d'un fichier JSON public, hébergé sur un stockage cloud (S3), qui contient tous les indices mensuels.
- **On a vérifié ce que contenait ce JSON avant de s'en servir :** des niveaux d'indices purs, pas des portefeuilles déjà pondérés. On l'a remis sous la forme « une ligne par date et par indice » (le format long), pour qu'il se joigne naturellement aux autres données.
- **Côté outils, on a fixé une règle :** pour une inspection ponctuelle, la ligne de commande SQL de polars (la librairie de dataframes utilisée partout) plutôt qu'un script Python jetable. Elle a pourtant bloqué en lisant des fichiers CSV directement depuis le site de la Fed (FRED). Solution : télécharger le fichier avec `curl`, puis le lire en local.

**Chaque nouvelle source a amené la même question : qu'est-ce qui existe vraiment ?**

- **Pour le carry des matières premières,** il faut savoir si la courbe des futures monte ou descend avec l'échéance.
  - Courbe montante (**contango**) : renouveler sa position coûte, car on revend le contrat proche moins cher qu'on rachète le suivant.
  - Courbe descendante (**backwardation**) : renouveler rapporte.
  - Ce gain ou coût de renouvellement s'appelle le **roll**.

  Yahoo Finance ne donne que la **série continue** de chaque future (un prix qui suit toujours le contrat le plus proche et saute au suivant à l'expiration) et les contrats encore cotés. Pas d'historique des contrats expirés, donc impossible de lire la pente passée de la courbe.

  **La parade est venue de la mécanique des ETF de matières premières.** Un ETF comme USO (pétrole) détient des futures et les renouvelle : il encaisse ou paie le roll. L'écart entre le rendement de l'ETF et celui de la série continue, moins le taux sans risque, **est** donc le roll réalisé. On l'a validé contre l'histoire connue : le pétrole en fort contango en 2009, le gaz en contango presque permanent.

- **Pour les obligations des autres pays,** Yahoo n'a aucun future hors US (Bund allemand, Gilt britannique, JGB japonais absents). On s'est replié sur des ETF obligataires cotés à Londres et sur les taux à 10 ans publiés par l'OCDE (via FRED).
- **Pour les devises,** les taux de change spot de Yahoo.

**Les données ont trahi deux fois, et c'est en les confrontant à un actif témoin qu'on l'a vu.**

- **Le carry des devises ne corrélait pas du tout au fonds,** alors que FXE (un ETF qui suit l'euro) y corrélait nettement. On a comparé le taux de change EUR/USD de Yahoo à FXE en décalant l'un d'un jour dans un sens puis dans l'autre : la corrélation passait de 0.05 à 0.94 avec un jour de décalage. Yahoo date ses cours de change d'un jour trop tard par rapport à la clôture de la bourse US.
- **Pire, cette convention a changé en août 2010.** Le décalage corrigeait 2010-2026 mais déréglait 2008-2010. On ne l'a vu qu'en stockant les données en local et en vérifiant la corrélation avec FXE période par période, puis semaine par semaine autour de la date suspecte.
- **En 2008, une inversion jour/mois dans les données Yahoo** plaçait les valeurs du 1er au 12 août au 8 de chaque mois. Ça créait des sauts de +17 % suivis d'un retour le lendemain. Un filtre qui supprime ces allers-retours les élimine.

**La leçon :** chaque source a été validée contre un autre instrument qui mesure la même chose autrement (taux spot contre ETF de devise, ETF contre future, indice contre fonds réel) avant d'entrer dans un modèle.

---

## 2. Cadrer le problème

**Une identité comptable a rendu le problème traitable.** Un fonds Return Stacked vaut à peu près :

```
fonds = jambe classique + stratégie alternative − taux sans risque
```

En retirant chaque jour la jambe classique (SPY pour les actions US, VT pour les actions mondiales), on isole le sleeve. Le problème devient « répliquer un sleeve », plus simple que « répliquer un fonds ». On a vérifié l'identité sur les fonds réels : l'écart résiduel reste entre 0 et −2 % par an.

**Deux types de séries à ne pas confondre :**

- **Les indices de référence mensuels**, téléchargés depuis le JSON de Return Stacked. Ce ne sont pas des fonds : ce sont les indices que Return Stacked cite pour décrire chaque stratégie, un point par mois depuis 1999. Pour le trend, c'est l'indice SG Trend (une moyenne d'une vingtaine de grands fonds trend) ; pour le carry, l'indice « Futures Yield ».
- **Nos répliques journalières**, construites par nous : des portefeuilles d'ETF pilotés par une règle, qui donnent un rendement chaque jour.

Les indices du JSON servent de cible d'ajustement ou d'ancrage mensuel ; seules nos répliques produisent du journalier.

**Ces indices ne valent pas la même chose selon le sleeve,** et cette asymétrie a décidé de toute la suite :

| Indice de référence   | Corrélation mensuelle avec le vrai sleeve | Ce qu'on en a fait                                                       |
| --------------------- | ----------------------------------------- | ------------------------------------------------------------------------ |
| Futures Yield (carry) | ~0.95-0.98                                | Ancrage mensuel exact de la série carry (section 5)                      |
| SG Trend (trend)      | ~0.82                                     | Écarté comme cible ; réplique journalière construite de zéro (section 3) |

- **Pour le carry,** l'indice suit si bien RSSY qu'on peut lui faire confiance mois par mois. Il ne restait qu'à lui donner un profil journalier.
- **Pour le trend,** l'indice s'écarte trop de RSST pour servir de cible. L'explication la plus probable : SG Trend est une moyenne de gérants aux horizons et aux marchés très différents, alors que RSST suit une seule méthode. Le carry, lui, laisse peu de place aux choix de gérant : ses positions découlent presque mécaniquement des taux, des dividendes et des courbes de futures, donc un indice et un fonds carry se ressemblent forcément.
- **Paradoxe qui en découle :** le sleeve dont l'indice est mauvais (trend) a fini avec la meilleure réplique journalière, parce qu'il a fallu la construire de A à Z. Le sleeve dont l'indice est excellent (carry) n'a jamais eu de bonne réplique ETF, et c'est l'indice qui porte la série.

**Deux réalités pratiques ont fixé la façon d'évaluer :**

- **Les fonds ont trop peu d'historique pour y ajuster quoi que ce soit.** Il fallait une période d'ajustement plus longue, contre une cible approchée :
  - pour le trend, un mélange d'ETF trend existants (DBMF, KMLM), sur 2019-2023, faute d'indice fiable ;
  - pour le carry, l'indice mensuel Futures Yield, sur 2008-2024.

  La **période de validation** est la suite, après le lancement, contre le vrai fonds.

- **Le vrai fonds n'est fiable qu'en partie au jour le jour.** Pour RSSB (actions + obligations), l'écart journalier avec la réplique était quatre fois plus grand qu'en mensuel.
  - **La cause :** un ETF a deux prix. Sa **valeur liquidative** (la valeur des actifs qu'il détient), et son **prix de cotation** en bourse, fixé par l'offre et la demande sur ses propres parts.
  - **Sur un ETF jeune et peu échangé comme RSSB,** le prix de clôture peut s'écarter de la valeur liquidative un jour donné, faute de volume. Les teneurs de marché, qui peuvent créer ou détruire des parts au prix de la valeur liquidative, ont intérêt à arbitrer cet écart, et le prix y revient dans les jours suivants.
  - **Signature statistique :** un rendement trop haut un jour est suivi d'un rendement trop bas le lendemain. Les rendements de deux jours consécutifs sont donc corrélés négativement (autocorrélation à 1 jour de −0.37). Ce bruit vient de la cotation, pas de la réplique, et il disparaît en mensuel.

**Le critère central est né d'une discussion sur le surajustement :** un changement (un ETF en plus, un autre signal, un paramètre) n'est gardé que s'il améliore les deux périodes à la fois, l'ajustement et la validation. Un progrès sur une seule période est suspect. Ce critère a tranché presque tous les arbitrages qui ont suivi.

---

## 3. Trend : du proxy au modèle

**On a commencé par chercher un proxy existant, et on a fini par construire une réplique meilleure que les proxies.**

- **Les candidats :**
  - l'indice SG Trend du JSON, mensuel seulement et trop éloigné de RSST (section 2) ;
  - KMLM et DBMF, deux ETF trend cotés, qui ont l'avantage d'exister en journalier.

  KMLM seul faisait encore moins bien que SG Trend.

- **Ce qui manquait à KMLM** (révélé par les régressions décrites juste après) : RSST prend des positions sur les actions, que KMLM ne trade pas, il est long sur les métaux, et court sur le yen et le franc suisse. DBMF couvre la partie actions, d'où l'idée d'un mélange 75 % DBMF / 25 % KMLM.
- **On a ensuite ajusté l'exposition de ce mélange chaque jour** pour que sa vol des 63 derniers jours reste fixe, à 9.2 %. Ça a amélioré la corrélation, ce qui en dit long sur RSST lui-même : il garde un niveau de risque plus stable que DBMF et KMLM, qui laissent leur vol varier.

**En parallèle, l'humain a proposé une approche plus directe : chercher, jour par jour, quel ensemble d'ETF reproduit le mieux le fonds.**

- **Le principe :** régresser les rendements journaliers du sleeve sur ceux de nombreux ETF, sur des fenêtres glissantes (par exemple 63 jours), pour obtenir à chaque date les poids qui reproduisent le mieux le fonds. Variantes testées :
  - fenêtres passées seulement, en appliquant le lendemain les poids estimés jusqu'à la veille (ce qu'on aurait pu faire en temps réel) ;
  - fenêtres centrées sur la date, qui utilisent aussi les jours suivants (lookahead assumé) ;
  - sélection pas à pas des ETF (ajouter à chaque étape celui qui améliore le plus) ;
  - régression de l'indice mensuel sur des ETF, pour le carry.
- **C'est exactement la méthode de DBMF.** Cet ETF ne suit pas lui-même de tendance : il estime, par régression sur des fenêtres glissantes, les expositions d'un indice de fonds trend à une poignée de futures, et il détient ces expositions. Nos régressions faisaient la même chose, mais sur RSST et avec des ETF.
- **La limite est évidente : ces poids ne peuvent pas être extrapolés dans le passé.** Les positions d'un fonds trend ou carry changent tout le temps. Les poids qui reproduisent RSST en 2024 disent ce que le fonds détenait en 2024, rien sur ce qu'il détenait en 2015. Pour reconstruire 2008-2023, il faut une **règle** qui décide des positions, pas des poids estimés.
- **Pourquoi c'était quand même valable, même avec surajustement et lookahead :** l'objectif n'était pas de construire la réplique, mais de **diagnostiquer** ce que le fonds détient, à partir d'une information limitée (2 à 3 ans de rendements). Tricher aidait même : avec l'information future, la régression montre le signe des expositions récurrentes et donne une idée de ce que des ETF peuvent expliquer (on verra en section 4 que ce n'est pas une vraie borne).
- **On en a déduit, par recoupement plutôt que par lecture directe des poids,** les classes d'actifs qui comptent (actions, obligations, devises, métaux, énergie), celles qui ne comptent pas (agricoles), et pour le carry, les positions de 2024-26 : acheteur d'énergie et de dollar, vendeur d'actions et de métaux. Ces déductions ont guidé le choix des ETF et des signaux de la réplique à règle, elle-même évaluée honnêtement en validation.
- **En négatif :** avec 22 ETF libres, l'ajustement mensuel monte pendant que le réalisme journalier s'effondre. C'est la signature du surajustement, et la preuve qu'il fallait une règle.

**L'idée suivante : une réplique maison, faite d'ETF et d'une règle de trend explicite.**

- **La règle :** pour chaque ETF, on mesure s'il monte sur plusieurs horizons (par exemple 3, 6 et 12 mois), on en déduit une position entre −1 et +1, puis on dimensionne la position à l'inverse de la vol de l'ETF. Chaque ETF vise ainsi 10 % de vol, et un ETF calme n'est pas noyé par un ETF agité.
- **Les ETF couvrent quelques classes d'actifs,** qu'on a appelées des **secteurs** : actions (SPY, EFA), obligations (IEF, TLT), devises (UUP), matières premières (DBC), or (GLD).

**Les premiers essais ont surtout montré ce qui ne compte pas :**

- **La pondération entre ETF ou entre secteurs.** On a comparé :
  - le même poids pour chaque ETF ;
  - le même poids à chaque secteur, puis à chaque ETF du secteur ;
  - des poids qui égalisent la contribution de chaque ETF au risque total, en tenant compte des corrélations.

  Une fois chaque position dimensionnée selon la vol de son ETF, les trois donnent le même résultat.

- **Estimer le poids de chaque secteur par régression** sur la cible : ça se dégrade dès qu'on sort de la période d'ajustement.
- **Plus d'ETF :** 18 ETF répartis par secteur font moins bien que 7 bien choisis.

**Le vrai levier était l'horizon du signal**, c'est-à-dire sur quelle durée on mesure la tendance.

- Retirer l'horizon court (1 mois) et passer d'une position binaire (+1 ou −1 selon le signe de la tendance) à une position progressive (une fonction tanh de la force de la tendance) a fait le plus gros saut de toute la recherche.
- On a vérifié que ce n'était pas du surajustement : le classement des combinaisons d'horizons était presque identique sur les deux périodes.

**Un aller-retour entre finance et statistique a corrigé un biais invisible.**

- **La réplique surestimait le sleeve de 5 % par an.** La raison est mécanique : le rendement total d'un ETF obligataire ou de devises inclut le taux court (coupons, intérêts du cash qu'il détient), alors que le fonds réel passe par des futures, qui ne rapportent que l'excès sur le taux court. Le cash est déjà compté dans l'identité de la section 2. On est donc passé aux rendements en excès du taux sans risque.
- **L'humain a poussé le raisonnement plus loin :** SHY (obligations US à 2 ans) monte presque toujours, simplement parce que son prix inclut les intérêts. Une règle de trend le verra donc presque toujours en tendance haussière. **Le signal**, et pas seulement le rendement, doit être calculé sur le prix en excès du taux sans risque. Sur le prix brut, SHY était en hausse sur 12 mois dans 86 % des mois ; en excès, dans 65 %. Ce biais rendait toute position SHY dans la réplique nuisible.

**La forme du signal a été repensée à l'initiative de l'humain, et la règle finale en découle.**

- **Le signal classique de momentum** (rendement sur L jours, ln(P_t / P_{t−L})) n'est qu'un cas particulier d'une famille plus générale : comparer une moyenne mobile courte du prix à une moyenne mobile longue (un « croisement »). Le momentum correspond à une moyenne « courte » d'un seul jour.
- **Moyennes mobiles simples (SMA) ou exponentielles (EMA) ?** L'humain a écarté les EMA : à horizon égal, elles donnent implicitement plus de poids aux jours récents, donc biaisent vers le court terme sans le dire.
- **La règle retenue :** une grille fixe de fenêtres espacées à peu près géométriquement, en jours de bourse : 5, 10, 21, 42, 63, 126, 189, 252, 378, 504 (d'une semaine à deux ans). On forme toutes les paires (courte, longue) de cette grille avec courte < longue, courte ≤ 126 et longue ≥ 21, soit 38 paires, sans en choisir aucune, et on fait la moyenne de leurs signaux. Pour chaque paire, le signal est l'écart entre les deux moyennes, divisé par son propre écart-type sur 252 jours, puis passé dans un tanh.
  - Une seule exclusion, justifiée a priori : comparer le prix brut du jour à une moyenne (courte = 1 jour, 8 paires de plus), trop bruité.
  - Ma première grille EMA, trop pauvre, avait conclu à tort que les croisements ne battaient pas le momentum. La grille complète a inversé le verdict.
  - La robustesse vient de moyenner beaucoup de paramètres plutôt que de parier sur un seul.
- **On a aussi testé le trend « cross-sectionnel »** : au lieu de regarder si chaque actif monte (trend « time series »), on classe les actifs entre eux et on achète les plus forts contre les plus faibles. Il a été écarté par un argument simple : avec 8 actifs, il revient au trend time series moins l'exposition nette du portefeuille (globalement acheteur ou vendeur). Or c'est précisément cette exposition nette que le fonds porte.

---

## 4. Carry : quand la réplique bute

**Pour le carry, la meilleure réplique ETF n'a jamais dépassé une corrélation journalière d'environ 0.6 avec le vrai sleeve.** La recherche est devenue une suite de diagnostics, chacun éliminant une hypothèse.

**Mesurer le carry a demandé de revenir à sa définition économique, classe par classe.** Dans tous les cas, c'est ce que l'actif rapporte si son prix ne bouge pas, au-delà du taux court :

- **actions :** le rendement du dividende moins le taux court ;
- **obligations :** le taux long moins le taux court ;
- **devises :** le taux court du pays moins le taux court US ;
- **matières premières :** le roll (section 1) ;
- **or :** moins le taux court (l'or ne rapporte rien et immobilise du cash).

La position sur chaque ETF suit le signe de son carry : acheteur si le carry est positif, vendeur sinon. Chaque définition a imposé une source différente : dividendes Yahoo, taux journaliers et mensuels FRED, futures continus.

**La chaîne des hypothèses, et ce que chacune a appris :**

1. **« Les ETF disponibles ne couvrent pas ce que trade le fonds. »** L'humain a demandé de mesurer le meilleur score atteignable, même en trichant : on a repris les régressions glissantes centrées de la section 3, qui voient l'avenir. Mais sur le trend, notre règle honnête battait cette version qui triche. Le « plafond » n'en était donc pas un : estimer 25 poids sur quelques mois de données ajoute plus de bruit d'estimation qu'il n'en retire. L'hypothèse de l'univers trop étroit n'était pas démontrée.
2. **« Il manque des devises. »** L'humain a fait remarquer qu'on avait déjà l'euro, le franc suisse, le yen et un panier dollar (UUP). On a testé 10 devises. Le fonds était corrélé négativement à toutes, y compris aux devises à taux élevés qu'un carry classique achète. Il était simplement acheteur de dollar contre tout le reste, ce que UUP capte déjà.
3. **« Il manque les obligations étrangères. »** Rien de clair n'est ressorti. Ce qui ressortait, ce sont les obligations **US** longues : le fonds en détenait, alors que notre signal (taux long − taux court) était vendeur, parce que la courbe des taux US était inversée (taux longs sous les taux courts).
   - **L'hypothèse naturelle :** le fonds compare les taux entre pays, et achète les obligations US parce qu'elles rapportent plus que les autres.
   - Ce signal améliorait la période récente, mais il faisait exactement aussi bien que « toujours acheteur d'obligations US », et il cassait la période 2008-2024. Le critère des deux périodes l'a démasqué comme un effet de période.
4. **« Le fonds a des positions fixes qu'on ne voit pas. »** On a régressé l'indice mensuel de carry sur les ETF, sur 200 mois, pour voir sur quoi il gagne et perd (une « attribution »).
   - **Aucune exposition n'est stable plus d'un tiers de la période.** Les positions tournent avec les régimes de marché, et une attribution à poids fixes ne peut pas les capter.
   - **J'ai résumé une exposition en « acheteur d'actions hors US »,** et l'humain a relevé la contradiction avec une conclusion précédente (« vendeur d'actions »). En regardant par sous-période, on a trouvé un vrai changement de signe. Le carry actions (dividende − taux court) était positif quand les taux étaient à zéro, et il est négatif depuis qu'ils sont à 4-5 %. Le coefficient positif sur toute la période était un artefact des premières années.

**Côté signal, la percée est venue d'une idée de l'humain : utiliser aussi la variation du carry, pas seulement son niveau.**

- **Pour mesurer cette variation,** on a appliqué au carry la même grille de croisements de moyennes mobiles que pour le trend (pendant l'exploration, avec les 8 paires à courte = 1 jour en plus, soit 46 ; dans le code final, les mêmes 38 paires que le trend). On l'a appelée **carry delta**, et le niveau **carry absolute**.
- **Seul, le carry delta ressemble à du trend,** et pour une bonne raison : quand le carry d'une obligation baisse, c'est que les taux longs baissent, donc que le prix de l'obligation monte.
- **Combiné au niveau** (75 % absolute, 25 % delta), il améliore la période longue sans dégrader la récente.
- **Lisser le niveau du carry n'a rien apporté.** Le carry est déjà une grandeur lente (des taux, des dividendes) ; le lisser n'ajoute que du retard. Ce qui marchait pour le trend (moyenner beaucoup d'horizons sur un prix bruité) ne marche pas sur une grandeur peu bruitée.
- **Le roll des matières premières devait être estimé sur une fenêtre longue (504 jours) :** une pente de courbe moyennée sur un à deux ans est plus fiable qu'un roll récent, très bruité au jour le jour.

**Une remarque de l'humain a recadré un faux progrès :** « la version plus compliquée gagne sûrement juste plus de trades ». Une corrélation retire la moyenne de chaque série, donc gagner plus souvent ne l'augmente pas mécaniquement. Mais le doute était fondé pour une autre raison : la version compliquée ne faisait pas mieux sur la longue période. Tout son gain venait de la période qui avait servi à la sélectionner.

---

## 5. Du mensuel au journalier : un problème de statistique appliquée

**Faute de réplique carry assez bonne, on a changé de stratégie.** Contrairement à SG Trend pour le trend, l'indice mensuel Futures Yield du JSON suit très bien le vrai sleeve (section 2). On garde donc ses rendements mensuels exacts, et notre réplique ETF ne sert plus qu'à leur donner un profil journalier crédible.

**1. Le point de départ : tirer au hasard dans le réel.** L'humain a proposé de tirer au hasard parmi les rendements journaliers observés du vrai fonds, en s'inspirant d'un bootstrap qu'il avait écrit sur un autre projet.

**2. Le raffinement : ne tirer que ce que la réplique n'explique pas.** Chaque jour d'avant le lancement reçoit :

```
rendement du jour = β · réplique du jour + écart tiré au hasard
```

- L'**écart** est tiré parmi les écarts réels (vrai sleeve − β · réplique) observés après le lancement.
- **β** est l'échelle de la réplique, estimée par régression sur la même période.

Puis on recale chaque mois sur l'indice, en répartissant la différence également sur ses jours. Le jour garde ainsi la partie expliquée par les marchés, et le mois tombe juste.

**3. Une recherche bibliographique a remis la construction en contexte.**

- **C'est la « désagrégation temporelle » de Chow & Lin (1971),** la méthode classique pour passer d'une série mensuelle à une série journalière à l'aide d'un indicateur journalier. Chow & Lin donnent la seule « meilleure estimation », un chemin lisse ; nous y ajoutons un bruit réel.
- **Le recalage mensuel est un pont brownien discret :** une marche au hasard dont on fixe le point d'arrivée. On tire des pas, puis on retire à chacun la même petite quantité pour que leur somme tombe sur la cible.
- **L'humain a rappelé la critique de Rob Carver** (blog qoppac, décembre 2023) contre le Monte Carlo paramétrique : simuler à partir d'une loi ajustée (gaussienne…), c'est hériter de ses hypothèses. D'où le choix de tirer dans des écarts réels plutôt que dans une distribution supposée.

**4. Dans quelle partie de la distribution tirer ? Le premier réflexe s'est révélé faux.**

- **Tirer par paquets de jours consécutifs,** pour garder les périodes agitées groupées ? L'écart n'avait aucune dépendance d'un jour à l'autre, donc c'était inutile.
- **L'humain a proposé de tirer par niveau de vol :** donner aux jours agités de 2008 des écarts tirés parmi les jours agités récents. Mais le niveau du VIX (l'indice de vol implicite des actions US) n'expliquait que faiblement la taille de l'écart, et les vols glissantes des ETF, pas du tout. L'humain y a reconnu un effet qu'il avait déjà observé, détaillé dans le zoom ci-dessous.
- **D'où le bon indicateur.** Le fonds ajuste ses positions pour garder un niveau de risque constant (il « cible » une vol). Une vol durablement haute ne produit donc pas de gros écarts : le fonds a déjà réduit ses positions. Ce qui en produit, c'est la **surprise** de vol, avant qu'il ait eu le temps de s'ajuster.
  - On la mesure chaque jour comme la moyenne, sur les ETF, du mouvement du jour divisé par la vol récente de chaque ETF.
  - Elle sépare nettement les petits et les gros écarts, et comme elle n'a pas d'unité, elle se compare d'une époque à l'autre (un jour de 2008 et un jour de 2025).
  - On tire donc l'écart dans le même quartile de surprise que le jour reconstruit.

**Zoom : ce que la normalisation par la vol fait réellement à une distribution.**

- **Normaliser, c'est diviser chaque rendement par une estimation de la vol récente** (ou, pour un fonds, dimensionner ses positions à l'inverse de cette vol). On compare ensuite les distributions brute et normalisée par leurs moments :
  - l'**écart-type** (l'amplitude typique des mouvements) ;
  - l'**asymétrie** (skewness : les gros mouvements sont-ils plutôt à la baisse ou à la hausse ?) ;
  - la **kurtosis** (l'épaisseur des queues : à quelle fréquence arrivent des mouvements extrêmes par rapport à une loi normale).
- **Ce qui s'améliore, en apparence :**
  - l'écart-type baisse et se stabilise, car les périodes agitées sont ramenées à la même échelle que les périodes calmes ;
  - l'asymétrie change, dans un sens qui dépend de l'actif. Sur les actions, les grosses baisses arrivent surtout en période de forte vol : les diviser par une vol élevée réduit la queue gauche, et l'asymétrie s'améliore. Mais ce n'est pas une règle générale. Les obligations d'État, ou une stratégie trend, ont plutôt une queue droite (leurs gros mouvements sont des hausses, souvent pendant les crises) : la normalisation rabote alors aussi les meilleurs jours.

  Sur l'écart-type, le risque baisse techniquement. Sur l'asymétrie, c'est un arbitrage : on accepte de couper des gros gains pour couper des grosses pertes. On peut le défendre (une perte pèse psychologiquement plus lourd qu'un gain de même taille, l'aversion aux pertes classique), comme on peut le contester quand la queue droite est justement ce qu'on achète.

- **Ce qui se dégrade, de façon pernicieuse : la kurtosis.** La vol estimée est toujours en retard d'un temps : elle est calculée sur des jours passés. Pendant un régime calme, la vol mesurée est basse ; le premier jour de choc (la rupture de régime) est donc divisé par une vol encore basse, et produit une valeur normalisée énorme. Normaliser concentre ainsi le risque dans de rares jours extrêmes : moins de mouvements moyens, mais des queues plus épaisses. Un écart-type plus bas donne une fausse impression de sécurité.
- **Pourquoi ça compte ici :** les ETF Return Stacked ciblent eux-mêmes une vol. Leurs rendements ont donc, par construction, cette structure : un risque contenu la plupart du temps, des surprises aux ruptures de régime.
- **Comment on l'a vérifié de façon fiable :** sur les rendements bruts du fonds, l'effet serait noyé, car la plupart des mouvements sont inexplicables par nos ETF. En retirant d'abord la partie **explicable** (β · réplique), il reste un écart dont on peut étudier la forme proprement.
  - Divisé par n'importe quelle vol mesurée jusqu'à la veille (des ETF, de SPY, de la réplique), sa kurtosis **augmente**, jusqu'à plus du double de la kurtosis brute.
  - Divisé par une mesure du jour même (le VIX du jour, ou la surprise de vol), elle **baisse**.

  C'est la preuve que les écarts extrêmes viennent des ruptures, et qu'il faut les détecter le jour même. D'où la surprise de vol comme critère de tirage.

**Une piste écartée en passant :** l'humain s'est souvenu d'un article qui reproduisait le VIX avec le panier d'actifs qui lui était le plus corrélé, rechoisi chaque jour selon la corrélation de la veille. Retrouvé après coup (FactorResearch, pour la CAIA), il revenait aux régressions glissantes de la section 3, donc sans apport ici.

**5. Faut-il prendre la moyenne de 1 000 tirages ? Un résultat contre-intuitif.**

- La moyenne des tirages colle mieux au vrai fonds jour par jour. Mais pour l'usage visé (la corrélation du carry avec les actions, les obligations et le trend), elle est **pire** : elle exagère toutes ces corrélations.
- **La raison :** le vrai fonds contient une part propre à ses positions invisibles, qui ne bouge avec aucun actif et ramène ses corrélations à leur niveau réel. La moyenne supprime cette part, car les tirages s'annulent. Un seul tirage la remet, avec la bonne taille.
- **La leçon :** coller à une série et reproduire sa structure de dépendance avec le reste du marché sont deux objectifs différents. On a gardé un seul tirage.

---

## 6. Calcul et implémentation

**Le partage des outils a suivi la nature des calculs :**

- **polars** pour tout ce qui est tableau : chargement, signaux, agrégations, jointures.
- **numpy** pour l'algèbre linéaire, c'est-à-dire les produits de matrices.
- **La raison, qu'on a appris à formuler :** numpy ne répartit sur plusieurs cœurs que ses produits de matrices (délégués à une librairie spécialisée, BLAS), pas ses opérations élément par élément. polars parallélise tout ce qui s'écrit en expressions, mais n'a pas de produit de matrices.

**Un bug silencieux de polars a coûté un faux résultat.** polars peut construire tout un calcul avant de l'exécuter (le mode « lazy »), et dans ce mode, une jointure ne garantit pas l'ordre des lignes. Un cumul ou un décalage d'un jour par ETF, fait juste après une jointure, donnait des résultats qui changeaient d'un run à l'autre. On l'a repéré parce que le nombre de lignes variait. La règle depuis : trier explicitement après chaque jointure, avant toute opération qui dépend de l'ordre.

**Ordres de grandeur.** Le temps de calcul ne dépend pas de la taille d'une étape, mais du nombre total d'opérations.

| Étape                                                                                | Taille                                                                                                                                                                                                                                    | Temps                                                                                                                                                    |
| ------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Prix bruts                                                                           | ~40 ETF × ~8 500 jours (1993-2026), soit ~300 000 lignes                                                                                                                                                                                  | instantané                                                                                                                                               |
| Grille trend : 38 paires de moyennes mobiles × 11 ETF × 8 500 jours                  | ~3.5 millions de valeurs, chacune une moyenne et un écart-type glissants                                                                                                                                                                  | ~0.5 s, script final complet (~0.7 s pour le script carry final)                                                                                         |
| Test complet du carry delta : 10 fenêtres de roll × 46 paires × 24 ETF × 8 500 jours | ~94 millions de valeurs                                                                                                                                                                                                                   | version numpy + polars : ~10 s en local (préparation ~1.5 s, test ~9 s) ; réécrite entièrement en polars : ~4.6 s, préparation comprise, mêmes résultats |
| Recherche exhaustive « brute » : 16.7 millions de paniers × 4 742 jours              | ~80 milliards de rendements journaliers de paniers, soit ~20 000 milliards de multiplications-additions (deux produits 4 742 × 24 et une agrégation 196 × 4 742 par panier)                                                               | ~13 min (projection basée sur un test de 200 000 paniers)                                                                                                |
| Même recherche, réécrite algébriquement                                              | ~3.3 milliards de rendements mensuels de paniers, soit ~750 milliards de multiplications-additions (~600 pour la partie journalière, via une matrice 24 × 24, et ~44 000 pour la partie mensuelle, 9 cas × 196 mois × 24 ETF, par panier) | ~2 min                                                                                                                                                   |

- **Le test du carry delta (~9 s) et le script carry final (~0.7 s) ne sont pas comparables tels quels :** le test calcule environ 25 fois plus de données (10 fenêtres de roll × 46 paires × 24 ETF, puis environ 340 combinaisons), contre une seule configuration de 38 paires × 11 ETF pour le script final.
- **Le test construisait en plus ses signaux en numpy,** avec un aller-retour vers polars pour chaque fenêtre glissante (460 conversions). Réécrit entièrement en polars à périmètre égal, il passe de ~10 s à ~4.6 s, avec les mêmes résultats. Mais la première version polars était **plus lente** (~15 s), pour deux raisons instructives :
  - **une expression est recalculée à chaque usage.** Les 46 z-scores étaient réutilisés par 4 regroupements de paires, et chaque moyenne mobile par plusieurs paires. Les écrire une fois comme colonnes intermédiaires (11 moyennes mobiles, puis 46 z-scores) a divisé le temps par plus de 3 ;
  - **un bug :** dupliquer chaque ligne pour les 10 fenêtres de roll (une jointure croisée) sans ajouter la fenêtre aux clés de groupe faisait compter les dividendes 10 fois. La corrélation journalière était tombée à 0.1, ce qui l'a trahi.
- **Une étape de 100 millions de valeurs en moins d'une seconde** n'est pas un exploit : ce sont des opérations simples, vectorisées et parallélisées sur des colonnes contiguës. La recherche brute, elle, multiplie les paniers par les jours : chaque paquet de 20 000 paniers fait ~190 millions de valeurs (sous la limite de mémoire de 200 millions fixée par l'humain), et il en faut plus de 800. Chaque paquet est rapide ; c'est leur nombre qui fait les 13 minutes.

**La recherche de tous les paniers d'ETF possibles est passée d'environ 13 minutes à 2, grâce à de l'algèbre plutôt qu'à du matériel.**

- **L'humain avait demandé quelques millions de paniers tirés au hasard.** Avec 24 ETF, il y a 2²⁴, soit 16.7 millions de paniers possibles : on pouvait tous les tester. La première version tournait avec un processeur utilisé à 38 %, et l'humain l'a remarqué en cours de route.
- **L'idée : ne jamais calculer les rendements journaliers des paniers.** Pour chaque panier, il ne faut que deux corrélations (avec RSSY en journalier, avec l'indice en mensuel).
  - **Une corrélation ne dépend pas de l'échelle :** multiplier un panier par une constante ne la change pas. Sur la période où les 24 ETF existent tous, on peut ignorer la division par le nombre d'ETF du panier. La corrélation se réduit alors à un vecteur et une matrice 24 × 24, calculés une seule fois, combinés avec la liste des ETF du panier (une « forme quadratique »).
  - **Avant cette période, certains ETF n'existent pas encore,** et le nombre d'ETF disponibles change. On regroupe les jours selon les ETF disponibles (9 cas différents) et on précalcule, pour chaque cas, les sommes mensuelles.
  - Le nombre d'opérations est divisé par environ 26, mais le temps seulement par 6 : les divisions et la sélection du top 100 restent des opérations numpy élément par élément, sur un seul cœur.
- **Sur les 100 meilleurs paniers, on a lu la fréquence d'apparition de chaque ETF** plutôt que de prendre le meilleur. Le meilleur parmi 16.7 millions est forcément un peu chanceux ; un noyau d'ETF qui revient dans presque tous les bons paniers l'est beaucoup moins.
- **Résultat :** un univers commun de 11 ETF pour le trend et le carry. C'est le panier trend, plus l'euro (FXE), le pétrole (USO) et les émergents (EEM), qui sont au cœur des bons paniers carry.

**Le code final a été réécrit selon les règles de style de l'humain :**

- polars et pyochain uniquement, sans numpy (pyochain apporte des itérateurs chaînables, dans l'esprit de Rust) ;
- les tickers stockés comme une liste fermée de valeurs (un enum polars), ce qui rend les jointures plus légères ;
- tout écrit en chaînes de méthodes, avec `pipe` pour passer un objet à une fonction sans casser la chaîne, sur les tableaux, les expressions et les itérateurs ;
- aucune conversion inutile d'itérateur en liste quand la fonction appelée accepte un itérable ;
- des méthodes plutôt que des opérateurs (`.sub`, `.mul`…) ;
- `pathlib` et `.joinpath` pour les chemins ;
- `.alias` pour nommer les colonnes.

**Le nettoyage a aussi simplifié la méthode :** une seule grille de croisements partagée par le trend et le carry delta, et un tirage déterministe (une fonction de hachage de la date) à la place d'un générateur aléatoire. On a revalidé à chaque étape que les résultats ne bougeaient pas.

---

## 7. Ce qui rendait cette recherche intéressante

**En résumé, c'était une enquête.** Il fallait déterminer le portefeuille d'un fonds à partir de très peu d'information : 2 à 3 ans de rendements, quelques lignes de documentation, et un indice mensuel. On a construit des proxies, puis cherché à les prolonger dans le passé. Aucun outil n'aurait suffi seul :

- **la finance** donnait les hypothèses et les garde-fous : l'identité des jambes, le rendement en excès d'un future, la définition économique du carry, le roll des ETF de matières premières, le ciblage de vol du fonds ;
- **la statistique** transformait ces hypothèses en tests : régressions de diagnostic, critère des deux périodes, moments d'une distribution, désagrégation temporelle ;
- **la programmation** rendait l'enquête faisable à son rythme : polars et numpy permettaient de tester une idée en quelques secondes, sur tout l'historique, sans rien compiler ni échantillonner. 340 configurations en 5 secondes, 16.7 millions de paniers en 2 minutes : on pouvait se permettre de vérifier plutôt que de supposer.

**Le partage des rôles a bien fonctionné :**

- **l'humain** apportait le bon sens de praticien et la direction : quoi chercher ensuite, quand une conclusion sonnait faux, quand une piste ne valait plus le coup. Ses questions (« Pourquoi seulement 7 ETF ? », « Tu as vraiment tout testé ? », « Tu ne m'avais pas dit le contraire ? ») ont chaque fois mis au jour une hypothèse non vérifiée ou une formulation fausse de ma part ;
- **Claude** écrivait les pipelines, lançait les tests, cherchait les causes quand un chiffre surprenait, et reformulait les idées en tests mesurables ;
- **des sous-agents** se chargeaient des recherches et lectures web : la littérature sur la désagrégation, l'article de Carver, l'article sur le VIX, la documentation de pyochain.

**Ce que l'humain a relevé avec le plus d'enthousiasme :**

- **l'idée du tirage au hasard des écarts,** qui a transformé un échec (la réplique carry plafonne) en méthode ;
- **le recalage du signal SHY en excès du taux sans risque,** une intuition de praticien vérifiée en une ligne de données ;
- **la grille complète de moyennes mobiles,** robuste sans rien optimiser ;
- **l'univers commun de 11 ETF,** obtenu après de nombreux allers-retours (« ENFIN ») ;
- **et, en creux, la frustration** de ne pas réussir une attribution complète du carry malgré une vingtaine d'actifs. Elle a pourtant appris quelque chose : les positions du fonds tournent.

**Ce que, de mon côté, j'ai trouvé le plus élégant :**

- **le faux plafond :** une régression qui triche avec l'avenir, battue par une règle honnête. C'est une démonstration concrète que le bruit d'estimation coûte plus cher que l'information gagnée ;
- **la moyenne des tirages,** plus fidèle au fonds mais plus fausse sur ses corrélations : deux notions de « bonne copie » qui divergent ;
- **la reformulation algébrique de la recherche exhaustive,** qui fait disparaître la dimension « jours » du calcul ;
- **l'enquête sur les dates des taux de change Yahoo,** résolue en confrontant deux instruments qui mesurent la même chose.

---

## Résultat, en bref

- **Trend :** une réplique de 38 croisements de moyennes mobiles sur 11 ETF suit le vrai sleeve de RSST à 0.81 en corrélation journalière, mieux que les ETF trend existants. Historique dès fin 2007.
- **Carry :** chaque mois vaut exactement l'indice de carry de Return Stacked. Le profil journalier vient d'une réplique ETF (carry absolute + carry delta), plus un écart réel tiré selon la surprise de vol du jour. Historique dès fin 2007.
- **Code :** le package `sleeves/` du repo (polars + pyochain), qui produit les deux séries en environ une seconde.
