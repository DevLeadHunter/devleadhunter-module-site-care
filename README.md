# DevLeadHunter · module Entretien de sites

Module produit optionnel de DevLeadHunter (clé `site-care`, libellé « Entretien de sites »). Il s'adresse aux
entreprises qui ont déjà un site : le site est regardé de l'extérieur, comme le ferait un visiteur, et son propriétaire
reçoit un message sur le point qui mérite une correction, avec le moyen de le vérifier lui-même et le prix. Le module
vend deux choses : une correction à prix fixe et un suivi mensuel.

## État : installé, désactivé par défaut

- `enabled_by_default = False` : l'interrupteur `site-care` reste à `false` dans `product_modules` tant que le super
  admin ne l'allume pas (Paramètres → Administration → Modules). Coupé, ses routes répondent 404 et sa boucle de fond
  est arrêtée.
- Il ne vend rien par les campagnes : chaque message part à la main, depuis la page d'un site.

## Ce que fait le module

| Écran | Rôle |
| --- | --- |
| Accueil (`/dashboard/site-care`) | Pensé pour un iPhone ; sur une page large (ordinateur), les blocs se rangent côte à côte, les listes prennent la largeur de la page et la fiche d'un site piraté ou contacté passe en deux colonnes. Trois blocs : les sites piratés, les sites pas à jour, les contactés (et les clients en suivi dès le premier). Chacun donne son nombre, ce qui est nouveau (« +2 cette nuit », « 4 ont ouvert le lien ») et ses trois dernières lignes ; les sites piratés ont « Écrire aux 10 plus récents ». |
| À contacter (`/dashboard/site-care/sites`) | Les sites qui méritent un mail et ont une adresse, les plus récents d'abord, rangés par jour (« Cette nuit », « Dimanche 6 décembre »). Un sélecteur (tous les soucis, sites piratés, sites pas à jour, puis un type de souci précis, chacun avec son nombre) et une recherche par nom ou ville, sans compter les accents. « Écrire aux 10 plus récents » ouvre la série. |
| Écrire à la suite (`/dashboard/site-care/sites/writing`, et `/assistant/writing` depuis l'assistant) | Les mails de dix sites au plus, écrits en direct par l'IA, un par écran : « Valider », ou « Pas comme ça » avec une remarque pour le réécrire, ou « Ne pas contacter ce site ». À la fin, la liste des mails validés et le choix de l'envoi : « Programmer pour demain à 9 h » d'abord, « Envoyer maintenant » ensuite. Une série lancée par l'assistant ramène à la conversation. |
| Un site à contacter (`/dashboard/site-care/sites/<id>`) | Le souci en une ligne, la photo qui prouve un piratage (la même que celle de la notification et de la page du prospect), la correction et son prix, l'adresse (corrigeable) et le site. Le bouton du bas porte l'action du moment : « Écrire le mail » (le mail s'écrit en direct, puis se valide et part, ou se programme), « Chercher son e-mail », « Recontrôler le site » ou « Annuler l'envoi » d'un mail programmé. Sous la fiche : passer en suivi mensuel ou l'arrêter, « Ne pas contacter ce site ». |
| Contactés (`/dashboard/site-care/contacted`, et `/<id>` pour la fiche) | Les sites écrits, par groupe : ont répondu, programmés, ont ouvert le lien, pas encore ouvert, adresse en erreur ; cinq lignes par groupe, puis « et 13 autres ». La fiche d'un site contacté montre ce que sont devenus ses mails (reçu, lien ouvert, relance, réponse), leur texte et celui de sa réponse, et propose l'unique relance (« Écrire une relance », qui répond au premier mail, ou « Annuler la relance » programmée). |
| Nouvelle recherche (`/dashboard/site-care/search`) | Fait entrer des entreprises dans le module, en trois étapes résumées à droite : où chercher (la base du compte ou OpenStreetMap), la zone (pays, métiers, villes ; ou départements et types d'entreprises), puis les sites à garder et leur nombre. |
| Veille (`/dashboard/site-care/watch`) | Trois colonnes de cartes : les nouveaux soucis (un site piraté passe en premier), les dates qui approchent et les sites disparus. Une date qui concerne plusieurs sites ouvre « À contacter » sur son type de souci. La page n'est plus dans le menu : l'assistant y mène quand on lui parle de la veille. Chaque site est relu une fois par semaine, pendant la nuit. Une notification part dès qu'une relecture trouve un site piraté ou un nouveau point à corriger : toujours pour un piratage, 5 sites par jour au plus pour les points, puis une seule qui renvoie à cette page. Un point que le contrôle précédent n'a pas pu lire (site muet ce jour-là) n'est pas compté comme nouveau. La page de la notification montre le site en bref (pour un site piraté, la photo de ce que sa page d'accueil cache, puis les captures sur ordinateur et téléphone, liens cachés, adresse, prix) et propose le premier message, écrit par le cœur avec Claude et relu avant l'envoi, ou pas de mail. Ce message reste gardé tel qu'il a été relu jusqu'à son envoi ; le bouton « Réécrire » en demande un autre. |
| Assistant (`/dashboard/site-care/assistant`) | Le bouton central de la barre du bas. Une conversation sur les sites, en mots simples : chaque réponse montre ses trois premières lignes (qui ouvrent la fiche) et, quand il y a des mails à écrire, le bouton qui ouvre la série (« Écrire les mails de ces 4 sites »). Les questions proposées mènent toutes quelque part : « Écris à 10 sites piratés » (avec le nombre de sites qui restent, et absente quand il n'en reste aucun), les sites pas à jour de la semaine, qui a ouvert son mail, le nombre de sites par type de souci. Les conversations sont gardées par le cœur, rangées par jour, avec une recherche dans leurs questions, leurs réponses et les sites qu'elles citent ; « Nouvelle » en commence une autre. |
| Clients en suivi (`/dashboard/site-care/care-plans`) | Les clients en suivi mensuel ; le rapport du mois à envoyer est en tête. |
| Réglages (`/dashboard/settings/site-care`) | Quatre onglets : les prix, quand écrire (avec le métier qui suit « Je suis … » dans le message), les points regardés, la recherche de nuit. Le nom, le site et la photo viennent du profil, commun à tous les modules. |
| Page pour le prospect (`/bilan/<adresse>` sur l'hôte des démos) | Ce qui a été vu sur son site, en clair. Pour un site piraté, la photo du problème prise pour la notification, avec une légende qui dit ce qu'elle montre, et une vérification que tout le monde peut faire (Ctrl + F sur un mot que seul le texte caché contient). Facultative : le message part sans lien, sauf demande. |

### D'où viennent les entreprises

Une recherche puise dans l'une de ces deux sources.

**La base du compte.** La recherche du cœur écarte une entreprise dès qu'elle a un site en ligne
(`prospect_search_candidates`, raison `has_website`). Ces entreprises sont déjà nommées, situées, avec leur fiche
Google : la recherche du module les fait entrer, toutes. Chaque recherche du module Sites web en apporte de nouvelles.

**OpenStreetMap.** La carte libre liste, département par département, les entreprises qui ont un site : artisans,
commerces, bureaux et services, restaurants et cafés, hébergements. Le module lui pose une question par département
(serveur public Overpass) et n'en garde que le nom, le métier, la ville, le téléphone, l'email et le site
(`site_care_map_businesses`). Sont laissés de côté : les enseignes (étiquette de marque), une adresse qui pointe à
l'intérieur d'un site (« …/magasins/rennes »), un site partagé par trois entreprises ou plus du département, les
organismes publics et les associations. La recherche lit ensuite chaque site et garde ce que
l'utilisateur a choisi : tous les sites, ceux qui ont un souci, ou ceux qui ont un souci de sécurité (site piraté, pas
de cadenas, PHP ou WordPress qui n'est plus suivi ou qui s'arrête bientôt). Un site lu n'est jamais relu par une
recherche suivante, gardé ou non. La ville qui manque sur la carte est retrouvée par la position (geo.api.gouv.fr),
pour les sites gardés seulement ; quand ce service ne répond pas, le travail de fond la rattrape entre deux recherches.
Les données d'OpenStreetMap sont sous licence ODbL : l'écran crédite ses contributeurs. Les départements
d'outre-mer ne sont pas proposés.

Dans les deux cas, un site de réseau, une page Facebook ou un mini-site d'annuaire sont laissés de côté, et un site
gardé sans adresse e-mail reçoit celle de l'entreprise, cherchée sur ses pages (voir « L'adresse e-mail d'un site »).

### La recherche de chaque nuit

Un utilisateur qui a lancé une recherche au moins une fois en reçoit une chaque nuit, sans rien faire : à partir de
23 h 30 (heure de Paris), s'il ne cherche pas déjà, le module lance une recherche sur OpenStreetMap, toutes les
familles d'entreprises, en gardant les sites qui ont un souci de sécurité. Elle parcourt les départements suivants :
d'abord ceux qui ont encore des entreprises listées et jamais lues, puis ceux jamais parcourus, du plus proche de
Rennes au plus lointain (`FrenchDepartments.NEAREST_TO_RENNES_FIRST`). Quatre départements par nuit par défaut, de un
à huit ; l'interrupteur et ce nombre sont dans les Réglages (`NightSearchService`).

Une recherche de la nuit se suit et s'arrête comme une autre. Encore en cours à 7 h, elle est arrêtée : les
entreprises qu'elle n'a pas lues attendent la nuit suivante. Quand elle se termine, l'utilisateur reçoit une
notification : « Cette nuit : 196 sites lus, 28 gardés, dont 2 piratés. »

### Le travail de fond, à part de l'API

Lire des milliers de sites ne se fait pas dans l'API : une page mal faite peut occuper une lecture plusieurs
secondes, et l'API ne répondrait plus pendant ce temps. Le travail tourne dans un processus à lui
(`python -m devleadhunter_site_care.background_process`) : les recherches d'abord, puis les contrôles vieux de plus
de sept jours, puis les villes qui manquent, et il s'arrête quand il ne reste rien. Tout ce qui reste à faire est en
base : relancé, il reprend où le précédent s'est arrêté.

La boucle du module dans l'API (`SiteCareWorker`) ne lit plus aucun site. Toutes les vingt secondes, elle lance les
recherches de la nuit, annonce celles qui sont finies et démarre le processus s'il y a du travail : une recherche à
toute heure, les contrôles à refaire pendant la nuit seulement. Le processus hérite du dossier, de l'environnement
et de l'interpréteur de l'API, donc de la même base. Il se met à la priorité la plus basse, un seul travaille sur
une base à la fois (verrou de fichier), et il s'arrête de lui-même quand sa mémoire dépasse son plafond (500 Mo par
défaut, `SITE_CARE_BACKGROUND_MEMORY_MB`, lu sous Linux) ou quand l'API qui l'a lancé a disparu. Module coupé ou API
arrêtée : la boucle l'arrête. Après un arrêt sur erreur, la boucle attend dix minutes avant d'en relancer un.

« Recontrôler » et « Chercher son email », sur la fiche d'un site, restent dans l'API : un seul site, à la demande.
Une notification levée par le processus (site piraté, point à corriger) est enregistrée et poussée comme les autres ;
ses photos sont prises par le processus, ou à l'ouverture de la notification s'il s'est arrêté avant.

Une entreprise ne vit que dans le module (`site_care_sites`) jusqu'au premier message. À ce moment elle devient un
prospect du cœur : par le chemin du cœur lui-même (« garder à la main » un candidat écarté) quand elle vient de la
base, par une création de prospect quand elle vient d'OpenStreetMap. Les règles du cœur s'appliquent alors à elle
comme à tout prospect (« ne plus contacter », verrou entre modules, désinscription, capture des réponses).

### Ce qui est lu sur un site

La page d'accueil lue comme un visiteur, et les réglages publics du nom de domaine (MX, SPF, DMARC). Un site piraté
a l'air intact pour son propriétaire : la page d'accueil est donc relue sous deux autres identités (le robot de
Google, puis un téléphone qui arrive de Google), une adresse qui n'existe pas est demandée comme le robot, et deux
fichiers publics sont ouverts, `robots.txt` et, sur un site WordPress, son flux `/feed/`. Huit demandes au plus par
lecture, page d'accueil comprise. Rien n'est envoyé au site, aucun dossier caché n'est demandé, aucune connexion n'est essayée. Les requêtes ne
sortent que vers l'internet public (`PublicOnlyAsyncTransport` du cœur). Douze points en sortent, en quatre familles : sécurité
(cadenas, moteur PHP, logiciel du site, piratage), e-mails (adresse affichée, expéditeur reconnu, protection du nom),
coordonnées (numéro de la fiche Google, numéro cliquable, année en bas de page), visibilité (lecture sur téléphone,
présentation dans Google). La recherche d'une adresse e-mail ouvre quelques pages publiques de plus (voir plus bas).

Un site trop lent à répondre est rangé « à revoir », jamais annoncé comme disparu.

Le nettoyage d'un site piraté (190 € par défaut) devient « nettoyage, sécurisation et mise à jour » (390 € par
défaut) quand son PHP ou son logiciel n'a plus de correctifs de sécurité : la mise à jour referme la porte du pirate.

Un piratage est retenu sur l'un de ces signes (`HackSignKind`, lus par `services/site_hack_signs.py`) :

- des liens ou un texte **cachés au visiteur** (bloc non affiché, de taille nulle ou poussé hors de l'écran) qui vendent
  ce que les pirates ajoutent : jeux d'argent, médicaments, contrefaçons, sites pour adultes, devoirs à acheter. Le mot
  « casino » seul ne suffit pas. Les liens d'un bloc qu'un script codé (Base64, codes de caractères) pousse hors de
  l'écran suffisent, quels que soient leurs mots ;
- une **autre page servie au robot de Google** qu'au visiteur, ou une page servie à une adresse qui n'existe pas ;
- un visiteur **envoyé vers un autre site** quand il arrive de Google sur son téléphone ;
- des **articles** publiés sur le site qui vendent la même chose ;
- un **programme de minage**, la **signature** d'un pirate, ou des **plans de site numérotés** dans `robots.txt`.

Un signe est sûr quand ce qui a été ajouté ne peut pas venir de l'entreprise : des jeux d'argent, des contrefaçons ou
une boutique écrits pour un autre pays, un autre alphabet, ou une page que le robot reçoit et que le visiteur ne peut
pas ouvrir. Tout ce qu'une entreprise honnête pourrait avoir écrit reste un doute : une différence entre deux
lecteurs (autre langue, page de commande, pare-feu), une phrase en français, le nom d'un médicament (une pharmacie
écrit sur le tramadol), un lien caché vers le casino de la ville, huit articles ou plus publiés en une semaine au
cours des trois derniers mois.
Un doute n'est pas retenu quand le visiteur n'a pas reçu le site lui-même (page dessinée par un script, refus d'un
pare-feu) : la page servie à Google peut alors être celle de l'entreprise. Le modèle de langage du cœur dit si ce
qui a été trouvé n'a rien à voir avec l'entreprise (`services/hack_judge.py`, 300 questions au plus par lancement du
processus) ; sans réponse, le doute est gardé avec la lecture et n'est jamais dit au propriétaire. Chaque signe a sa preuve : la recherche « site:domaine » dans Google, Ctrl + F, l'adresse
de l'article, le fichier `robots.txt`, et une photo de ce qui est caché, de ce que Google reçoit, des articles
publiés ou des lignes ajoutées à `robots.txt`.

Un piratage ne quitte pas une fiche sur une seule lecture : quand la relecture d'un site trouvé piraté ne le montre
plus, le site est relu une seconde fois dans la foulée (un fichier que le serveur refuse une fois ne suffit pas).
La seconde lecture ne remplace la première que si elle en dit au moins autant : un site qui ne répond plus à ce
moment-là, ou un doute qu'elle ne retrouve pas, ne font rien perdre. Le piratage ne sort pas non plus de la fiche
tant que la relecture garde un doute que le juge n'a pas tranché.

Avant un premier mail, un site contrôlé il y a plus de 12 heures est relu. Le mail ne part pas quand la relecture
ne tranche rien (site muet, réglages du domaine sans réponse, piratage resté un doute) : la fiche reste alors comme
elle était. Il ne part pas non plus quand la fiche a perdu un point à corriger ou à surveiller, ou change de
version.

Dès qu'un contrôle (cette relecture, la veille, « Recontrôler le site ») fait qu'une fiche n'annonce plus un point
qu'elle annonçait, parce que le site a changé ou parce qu'il n'a pas pu être lu, le mail gardé pour le site est
oublié et un mail écrit avant est refusé d'où qu'il vienne (écran resté ouvert, mail programmé, notification). Un
mail réécrit depuis part : pour une notification, le cœur donne l'heure d'écriture de son mail.

Ce qui est montré ouvertement dit autre chose : l'adresse renvoie vers un site de jeux sur un autre domaine, le titre
de la page vend des jeux ou est écrit dans un autre alphabet, un lien de casino est laissé visible, ou la page
d'accueil n'est plus en français et montre ce que les pirates ajoutent. Le nom de domaine a alors sans doute été
repris (nom expiré racheté, site refait par un vendeur de liens). Ces sites sont rangés « à revoir » avec ce qui a été
vu, sans message : rien de ce qui se lit là ne peut être reproché à l'entreprise.

**Ce dépôt est public : aucun vrai site n'y est associé à ce qui a été vu chez lui.** Les tests n'utilisent que des
noms et des domaines inventés ; aucun fichier de résultats réels n'est commité (`data/` est ignoré).

### L'adresse e-mail d'un site

Un site prend l'adresse que sa page d'accueil montre. Quand elle n'en montre pas, une même recherche
(`SiteEmailFinder`) sert le site gardé par une recherche et « Chercher son email » d'une fiche : elle relit la page
d'accueil, puis les pages qu'elle nomme par leur adresse ou par les mots du lien (deux pages de contact, deux pages
de mentions légales, puis deux pages parmi la politique de confidentialité et les conditions générales),
puis les adresses que ces pages ont d'habitude (`/contact`, `/mentions-legales`…). Des pages publiques seulement, lues
l'une après l'autre, une minute au plus par site. La boîte du recrutement (« rh@… », « recrutement@… ») passe après
toute autre adresse du domaine du site, et un site gardé par une recherche dont l'accueil ne montre qu'elle voit tout
de même ses pages lues.

Une adresse est lue même quand le site l'écrit pour échapper aux robots : « contact [at] domaine.fr », caractères
codés, protection de Cloudflare, script qui l'écrit à l'affichage ou l'assemble en morceaux (protection de Joomla
comprise), données structurées de la page.

Elle n'est gardée que si elle est celle de l'entreprise : sur le nom de domaine du site, sur un domaine du même nom
(« atelier-morel.fr » pour « atelier-morel.com », tirets et ordre des mots à part), sur une messagerie publique
(gmail, orange…), ou sur un domaine dont la page d'accueil renvoie vers le site. L'adresse de l'agence, de
l'hébergeur ou d'un siège n'est jamais prise, ni la boîte d'un délégué à la protection des données (« dpo@… »), ni
un exemple laissé dans un formulaire (« info@gmail.com »), ni une adresse dont le domaine n'a pas de serveur de
mail. Quand le site est désormais servi sous un autre nom (réseau, plateforme, nom de domaine repris), seule une
adresse au nom du site est gardée.

Quand le site ne donne aucune adresse, « Chercher son email » regarde ailleurs (`EmailAwayFromSiteFinder`) : la page
Facebook que le site lie, si elle porte le nom du site ou de l'entreprise (jamais celle de l'agence), puis les
recherches du cœur (page Facebook de l'entreprise, recherche plus large jugée, numéro de téléphone dans les
annuaires), puis Google pour « @domaine » : une adresse sur le domaine du site, citée par un annuaire ou une
publication, est la sienne. La fiche dit d'où vient l'adresse : « Trouvée sur sa page Facebook » ou « Trouvée par une
recherche sur Internet ». Ces lectures passent par Bright Data ; sans sa clé, rien n'est cherché hors du site.

Avant qu'un premier mail parte ou soit programmé, le serveur de mail de l'adresse est interrogé (`mailbox_check.py`,
sans rien envoyer) : s'il répond que la boîte n'existe pas, le mail est refusé avec sa raison. Un serveur qui ne
répond rien de sûr laisse partir le mail. Un premier mail que son adresse refuse ensuite (rebond) ne compte pas comme
écrit : l'adresse est écartée pour de bon, et une notification mène à la fiche du site, qui attend une autre adresse.
Un premier mail que Resend n'a pas pu envoyer (quota du jour atteint) ne compte pas non plus : le site revient dans
« À contacter » avec son adresse.

## Contenu

| Dossier | Rôle |
| --- | --- |
| `api/` | Paquet Python `devleadhunter-site-care` (`devleadhunter_site_care/`) : `catalog.py` (les douze points, les types de souci, les corrections et leurs prix), `services/` (lecture d'un site, points, résumé, textes, liste, recherche, envoi, veille, suivis, boucle de fond), `routes/`, `schemas/`, `models/`, `migrations/`, `module.py` (`SiteCareModule`). |
| `web/` | Layer Nuxt du dashboard (`$meta.name: site-care`) : ses écrans, le sélecteur de module, la page de réglages. |
| `demo-host/` | Layer Nuxt de l'hôte des démos : la page pour le prospect, `/bilan/[slug]`. |
| `docs/API.md` | Le contrat HTTP du module, que suivent les deux layers. |

## Branchement au cœur

Le contrat est décrit dans `docs/PRODUCT_MODULES.md` du cœur : le cœur n'importe jamais le module, il le découvre.

- **API** : le `pyproject.toml` déclare l'entry point `devleadhunter.product_modules` :
  `site-care = "devleadhunter_site_care.module:SiteCareModule"`. Le module fournit ses routers, sa boucle de fond
  (`SiteCareWorker`, qui surveille le travail fait dans un processus à part : voir « Le travail de fond, à part de
  l'API »), ses migrations (`SiteCareModule.MIGRATION_NAMES`, après celles du cœur) et le traitement du beacon de sa
  page (`site_care_page_opened`).
  Il n'ajoute aucune dépendance : `httpx` et `dnspython` sont déjà dans `api/requirements.txt` du cœur.
- **Envoi** : `SendService` passe par `EmailSendingService.send_via_user_identity` du cœur (expéditeur du compte,
  signature par défaut, pied de désinscription, adresse de réponse captée, journal `email_logs`). Avant d'écrire, il
  applique lui-même ce que la file des campagnes applique d'habitude : « ne plus contacter », prospect écarté, adresse
  en erreur, verrou de 45 jours entre modules, désinscription.
- **Web et démos** : `web/` et `demo-host/` du cœur étendent les layers (`productModuleLayers`). Dans un layer, les
  imports vers le cœur restent en `~/…`, ceux entre fichiers du module sont relatifs.

## Développer et tester

Cloner ce dépôt à côté du cœur, puis depuis le dossier `api/` du cœur, dans son venv :

```bash
pip install -e ../../devleadhunter-module-site-care/api
python -m pytest ../../devleadhunter-module-site-care/api/tests -q
python -m ruff check ../../devleadhunter-module-site-care/api
python -m ruff format --check ../../devleadhunter-module-site-care/api
```

Les tests réutilisent les fixtures du cœur (`tests/conftest.py` du cœur, base SQLite en mémoire) : leur dossier n'a
pas de `__init__.py`, pour que `tests` reste le paquet de tests du cœur. Le module y est installé et coupé, comme en
production ; un test qui le veut allumé demande la fixture `site_care_module_switched_on`. Aucun test ne lit un vrai
site : un contrôle reçoit la lecture qu'il aurait faite (`reading_of` dans `tests/conftest.py`).

Pour les layers : `DLH_PRODUCT_MODULES_DIR` pointe sur le dossier qui contient les clones, et une jonction
`web/node_modules` (et `demo-host/node_modules`) vers celles du cœur résout les dépendances. Sous Windows, la retirer
avec `cmd /c rmdir`, jamais `rm -rf`.
