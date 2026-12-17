# Entretien de sites — contrat HTTP du module

Toutes les routes vivent sous `/api/v1/site-care`. Elles répondent 404 « Module désactivé » tant que le module est
coupé. Sauf la page publique, chaque route demande l'utilisateur connecté (jeton du dashboard) et ne voit que ses
données. Les dates sont en UTC naïf, sans `Z` (contrat du cœur). Les libellés affichés sont écrits par l'API : le
dashboard ne recompose aucune phrase.

## Vocabulaire

- **Site** : une entreprise qui a déjà un site, entrée dans le module. C'est la ligne de « Mes prospects ».
- **Point** : une des douze choses regardées sur un site. État : `fix` (à corriger), `watch` (à surveiller), `ok`,
  `unknown` (pas visible de l'extérieur).
- **Type de souci** (`kind`) : `hack` Site piraté, `security` Sécurité, `risk` Version à risque, `late` Mise à jour en
  retard, `mail` E-mails, `mobile` Sur téléphone, `contact` Coordonnées, `dated` Site daté, `google` Dans Google,
  plus `ok` (rien à signaler) et `review` (site à revoir) pour l'étiquette d'une ligne.

```ts
type PointKey =
  | 'https' | 'php' | 'cms' | 'hacked' | 'contact_mail' | 'spf'
  | 'dmarc' | 'google_phone' | 'tel_link' | 'year' | 'mobile' | 'search'
type IssueKind = 'hack' | 'security' | 'risk' | 'late' | 'mail' | 'mobile' | 'contact' | 'dated' | 'google'
type LeadKind = IssueKind | 'ok' | 'review'
type Tone = 'red' | 'amber' | 'green' | 'neutral' | 'ink' | 'violet'
type SiteTab = 'to_write' | 'written' | 'no_email' | 'nothing' | 'review'
// outdated : version à risque ou mise à jour en retard, sans piratage
type ContactIssue = 'all' | 'outdated' | IssueKind
```

## Objets

### `SiteLead`

```ts
type SiteLead = {
  kind: LeadKind
  kind_label: string
  tone: Tone
  tech: string | null // null quand aucune technologie n'est à nommer
  sentence: string
}
```

```json
{ "kind": "risk", "kind_label": "Version à risque", "tone": "amber", "tech": "PHP 7.4", "sentence": "Plus de correctif de sécurité depuis 2022" }
```

### `SiteState`

```ts
type SiteState = {
  key: 'to_write' | 'no_email' | 'written' | 'replied' | 'care' | 'nothing' | 'review' | 'do_not_contact'
  label: string
  tone: Tone
}
```

```json
{ "key": "to_write", "label": "À écrire", "tone": "ink" }
```

### `SiteListItem`

```ts
type SiteListItem = {
  id: number
  business_name: string
  trade_label: string
  city: string | null
  country: string // code du pays, deux lettres
  domain: string
  website: string
  email: string | null
  tab: SiteTab // l'onglet où le site est rangé
  state: SiteState
  lead: SiteLead
  also: string | null // les autres soucis du site, null quand il n'y en a qu'un
  price_label: string | null // « 190 € » ou « Sur devis », null sans message à écrire
  checked_at: string
}
```

```json
{
  "id": 12,
  "business_name": "Jardins Guillot",
  "trade_label": "Paysagiste",
  "city": "Moulins-lès-Metz",
  "country": "FR",
  "domain": "jardins-guillot.example",
  "website": "https://www.jardins-guillot.example/",
  "email": "contact@jardins-guillot.example",
  "tab": "to_write",
  "state": { "key": "to_write", "label": "À écrire", "tone": "ink" },
  "lead": { "kind": "risk", "kind_label": "Version à risque", "tone": "amber", "tech": "PHP 7.1", "sentence": "Plus de correctif de sécurité depuis 2019" },
  "also": "Aussi : version à risque (WordPress 4.9), e-mails",
  "price_label": "190 €",
  "checked_at": "2026-11-11T15:40:00"
}
```

### `SitePoint`

```ts
type SitePoint = {
  key: PointKey
  kind: IssueKind
  kind_label: string
  tone: Tone // la couleur du type de souci ; neutral pour un point à surveiller
  tech: string | null
  fact: string
}
```

```json
{ "key": "php", "kind": "risk", "kind_label": "Version à risque", "tone": "amber", "tech": "PHP 7.4", "fact": "Le site tourne avec PHP 7.4, qui ne reçoit plus de correctifs de sécurité depuis novembre 2022." }
```

### `SiteDetail`

```ts
type SiteDetail = {
  id: number
  business_name: string
  trade_label: string
  city: string | null
  country: string
  domain: string
  website: string
  email: string | null
  tab: SiteTab
  state: SiteState
  lead: SiteLead
  also: string | null
  price_label: string | null
  checked_at: string
  email_source_label: string | null // « Trouvée sur son site », null quand on ne sait pas
  phone: string | null
  google_rating: number | null
  google_reviews_count: number | null
  google_maps_url: string | null
  unread_text: string | null // la phrase affichée quand le site est à revoir (tab = review)
  fixes: SitePoint[]
  watches: SitePoint[]
  good_points: string[] // les points bons, un par ligne : « Le cadenas », « Aucun piratage »
  good_line: string | null
  hidden_line: string | null
  evidence: { title: string; items: string[] }[] // ce qui prouve le point en tête : liens cachés, Ctrl + F
  offer: { label: string; price_label: string }[]
  monthly_label: string
  message: { subject: string; paragraphs: string[]; paragraphs_with_link: string[] } | null
  page_url: string | null
  can_send: boolean
  send_refusal: string | null // pourquoi l'envoi est refusé, en clair
  scheduled_message_label: string | null // quand part le premier message programmé (« lundi 30 novembre à 9 h »)
  sent_messages: {
    kind: 'first' | 'report'
    kind_label: string
    subject: string
    sent_at: string
    status_label: string
  }[]
  care_plan: { id: number; monthly_price_cents: number; started_at: string } | null
  place_label: string // « Paysagiste · Moulins-lès-Metz »
  title: string // ce qui a été vu, en une ligne : « PHP 7.4, plus de correctif de sécurité depuis 2022 »
  offer_label: string | null // la correction proposée, null sans souci à corriger
  stage: 'to_contact' | 'scheduled' | 'contacted' | 'other'
  timeline: { label: string; when_label: string | null; state: 'done' | 'bad' | 'waiting' }[]
  mails: { kind: 'first' | 'followup'; label: string | null; recipient_email: string; subject: string; body: string }[]
  can_follow_up: boolean // la relance peut s'écrire
  scheduled_follow_up_label: string | null // quand part la relance programmée (« demain à 9 h »)
}
```

```json
{
  "id": 12,
  "business_name": "Jardins Guillot",
  "trade_label": "Paysagiste",
  "city": "Moulins-lès-Metz",
  "country": "FR",
  "domain": "jardins-guillot.example",
  "website": "https://www.jardins-guillot.example/",
  "email": "contact@jardins-guillot.example",
  "tab": "written",
  "state": { "key": "written", "label": "Écrit le 9 nov.", "tone": "neutral" },
  "lead": { "kind": "risk", "kind_label": "Version à risque", "tone": "amber", "tech": "PHP 7.4", "sentence": "Plus de correctif de sécurité depuis 2022" },
  "also": null,
  "price_label": "190 €",
  "checked_at": "2026-11-11T15:40:00",
  "phone": "02 99 00 00 00",
  "google_rating": 4.7,
  "google_reviews_count": 31,
  "google_maps_url": "https://maps.google.com/?cid=1",
  "unread_text": null,
  "fixes": [
    { "key": "php", "kind": "risk", "kind_label": "Version à risque", "tone": "amber", "tech": "PHP 7.4", "fact": "Le site tourne avec PHP 7.4, qui ne reçoit plus de correctifs de sécurité depuis novembre 2022." }
  ],
  "watches": [],
  "good_points": ["Le cadenas", "Le logiciel du site", "Aucun piratage", "L’adresse e-mail", "L’expéditeur des e-mails", "La protection du nom", "Le numéro de la fiche Google", "Le numéro cliquable", "L’année en bas de page", "La lecture sur téléphone", "La présentation dans Google"],
  "good_line": "11 points sont bons : le cadenas, le logiciel du site, aucun piratage, l’adresse e-mail, l’expéditeur des e-mails, la protection du nom, le numéro de la fiche Google, le numéro cliquable, l’année en bas de page, la lecture sur téléphone, la présentation dans Google.",
  "hidden_line": null,
  "evidence": [
    { "title": "Pour le vérifier vous-même", "items": ["Demandez à votre hébergeur quelle version de PHP fait tourner votre site."] }
  ],
  "offer": [ { "label": "Passage à une version de PHP suivie", "price_label": "190 €" } ],
  "monthly_label": "100 € par mois",
  "message": {
    "subject": "La version de PHP de votre site",
    "paragraphs": [
      "Bonjour,",
      "Je suis Camille Morel, développeur web à Rennes. En regardant le site de Jardins Guillot, j’ai vu que le site tourne avec PHP 7.4, qui ne reçoit plus de correctifs de sécurité depuis novembre 2022.",
      "Vous pouvez le vérifier vous-même : demandez à votre hébergeur quelle version de PHP fait tourner votre site.",
      "J’ai regardé le reste de votre site, comme un visiteur : 11 points sur 12 sont bons.",
      "La correction coûte 190 €, une seule fois. Si cela ne vous intéresse pas, dites-le-moi et je ne vous recontacte plus.",
      "Bonne journée,"
    ],
    "paragraphs_with_link": [
      "Bonjour,",
      "Je suis Camille Morel, développeur web à Rennes. En regardant le site de Jardins Guillot, j’ai vu que le site tourne avec PHP 7.4, qui ne reçoit plus de correctifs de sécurité depuis novembre 2022.",
      "Vous pouvez le vérifier vous-même : demandez à votre hébergeur quelle version de PHP fait tourner votre site.",
      "J’ai regardé le reste de votre site, comme un visiteur. Tout est noté sur cette page : https://demo.dibodev.fr/bilan/jardins-guillot",
      "La correction coûte 190 €, une seule fois. Si cela ne vous intéresse pas, dites-le-moi et je ne vous recontacte plus.",
      "Bonne journée,"
    ]
  },
  "page_url": "https://demo.dibodev.fr/bilan/jardins-guillot",
  "can_send": false,
  "send_refusal": "Déjà écrit le 9 novembre.",
  "scheduled_message_label": null,
  "sent_messages": [
    { "kind": "first", "kind_label": "Premier message", "subject": "La version de PHP de votre site", "sent_at": "2026-11-09T09:20:00", "status_label": "Ouvert" }
  ],
  "care_plan": null
}
```

- Quand le site est à revoir (`tab = review`), `fixes`, `watches` et `offer` sont vides et `message` vaut `null`.
- `can_send` est faux quand il n'y a pas d'adresse, que son domaine n'a pas de serveur de mail, que le message est
  déjà parti, ou que le cœur interdit le contact.
- `stage` dit où en est le site : à contacter (`to_contact`), son premier mail attend son heure (`scheduled`), ou il
  a été écrit (`contacted`) ; `other` pour un site sans rien à écrire ou sans adresse. `timeline` et `mails` ne sont
  remplis que pour `scheduled` et `contacted`.
- `timeline` va de la plus ancienne étape à la plus récente : « Mail reçu » (ou « Mail envoyé » tant que la boîte ne
  l'a pas pris), « Lien ouvert » ou « Pas encore ouvert », « Relance envoyée » ou « Relance programmée », puis « A
  répondu » ou « Pas encore de réponse » ; « Adresse en erreur » (`bad`) clôt la frise d'un mail refusé.
- `mails` : le premier mail puis sa relance, tels qu'ils sont partis ou qu'ils attendent ; le texte d'un mail parti
  avant la v1.15.0 est relu dans le journal d'envoi du cœur.
- Une seule relance par site : `can_follow_up` est vrai quand le premier mail est parti, qu'aucune relance n'est
  partie ni programmée, que l'entreprise n'a pas répondu, et que le cœur permet encore de lui écrire.

### `SiteMatch`

Un site trouvé par la recherche de tout le dashboard (Ctrl K), sur `GET /site-care/sites/matching`.

```ts
{
  id: number
  business_name: string
  city: string | null
  phone: string | null // le numéro de sa fiche Google
  is_contacted: boolean // vrai une fois son premier mail parti ou programmé : sa fiche s'ouvre dans « Contactés »
}
```

### Recherche par numéro de téléphone

Le `q` des listes (`/sites`, `/sites/matching`, `/to-contact`, `/writing-batch`) trouve aussi un site par le numéro
de sa fiche Google, écrit de n'importe quelle façon : « 06 12 34 56 78 », « 0612345678 », « +33 6 12 34 56 78 »,
« 0033 6 12 » et « 34 56 78 » trouvent le numéro enregistré « 06.12.34.56.78 » comme « +33 6 12 34 56 78 ».

- Un numéro enregistré sans indicatif se lit dans le pays du site : « +41 79 » trouve le « 079 … » d'un site suisse,
  pas celui d'un site français.
- Le Luxembourg et le Québec composent sans « 0 » : « 0621 » ne trouve pas « +352 621 … », « 621 » le trouve.
- Des chiffres qui ne commencent ni par « 0 » ni par « + » sont cherchés partout dans le numéro, à partir de trois.
- Les règles sont celles du cœur (`api/services/phone_number_search.py`), testées sur les cas de son
  `api/tests/phone_number_search_cases.json` ; le dashboard suit les mêmes dans les listes qu'il filtre lui-même.

## Routes

### Sites et fiches

Depuis la v1.15.0, le dashboard lit ses listes sur les routes des « Écrans du téléphone » (plus bas) ;
`GET /site-care/sites`, l'ancienne liste « Mes prospects », reste pour les applications qui la lisent encore.

| Méthode et chemin | Corps ou paramètres | Réponse |
| --- | --- | --- |
| `GET /site-care/sites` | `tab` (défaut `to_write` ; `all` = tous les onglets), `trade` (clé de métier), `kind`, `q`, `watch_date` (la clé d'une date de la veille : ne garde que ses sites ; une date qui ne concerne plus aucun site est ignorée), `limit` (défaut 100, max 500), `offset` | `SiteListResponse` |
| `GET /site-care/sites/matching` | `q` (mots d'un nom, d'une ville ou d'une adresse, ou un numéro de téléphone ; 120 caractères au plus), `limit` (défaut 6, max 20) | `{ sites: SiteMatch[] }` : les sites de tous les onglets qui répondent, les plus pressants d'abord ; la recherche de tout le dashboard (Ctrl K) les montre |
| `GET /site-care/sites/{id}` | | `SiteDetail` |
| `PATCH /site-care/sites/{id}` | `{ "email": "contact@exemple.fr" }` (une adresse vide retire celle du site) | `SiteDetail` |
| `POST /site-care/sites/{id}/find-email` | | `SiteDetail` (son `email` est rempli quand une adresse est trouvée) |
| `POST /site-care/sites/{id}/recheck` | | `SiteDetail` |
| `POST /site-care/sites/{id}/send` | `SiteSendBody` : le message du module, ou un mail relu ailleurs (`subject` et `body`), maintenant ou à `send_at` | `SiteDetail` ; 409 avec la raison en `detail` quand l'envoi est refusé (dont « Un mail est programmé pour … »). Un site contrôlé il y a plus de 12 heures est relu avant le premier mail : le mail ne part pas quand le site ne montre plus tout ce que sa fiche annonçait (un point à corriger ou à surveiller disparu, une autre version), ni quand la relecture n'a rien pu trancher (site qui ne répond pas, réglages du domaine sans réponse, piratage resté un doute) ; dans ce second cas la fiche reste comme elle était. Un mail relu ailleurs, écrit avant qu'un contrôle fasse perdre un point à la fiche (site changé, ou site qui n'a pas pu être lu), est refusé tant qu'un autre n'a pas été écrit |
| `DELETE /site-care/sites/{id}/scheduled-email` | | `SiteDetail` (le message est de nouveau à écrire) ; 409 quand aucun mail n'attend de partir |
| `POST /site-care/sites/{id}/email-draft/stream` | `SiteEmailDraftBody` : `{}` pour le mail gardé (le premier mail quand aucun ne l'est), `rewrite` pour en écrire un autre, ou la remarque sur le précédent | `text/event-stream` : `recipient` (`SiteEmailDraftRecipient`), des `progress` (`SiteEmailDraftProgress`), puis `draft` (`SiteEmailDraft`) ou `failure` (`SiteEmailDraftFailure`) ; le mail gardé arrive tout de suite après `recipient`, sans `progress` ; 409 quand aucun mail ne peut partir |
| `PUT /site-care/sites/{id}/email-draft` | `SiteEmailDraftChanges` : le mail gardé tel que l'utilisateur l'a retouché | 204 ; 409 quand aucun mail n'a été écrit |
| `POST /site-care/sites/{id}/follow-up/draft/stream` | `SiteEmailDraftBody`, comme le premier mail | `text/event-stream`, mêmes événements que le premier mail : l'unique relance, écrite par Claude, qui répond au premier mail (son objet est toujours « Re : » suivi du premier objet) ; 409 quand aucune relance ne peut partir |
| `POST /site-care/sites/{id}/follow-up/send` | `SiteFollowUpBody` | `SiteDetail` ; 409 avec la raison quand la relance ne peut pas partir |
| `DELETE /site-care/sites/{id}/follow-up/scheduled` | | `SiteDetail` (la relance est de nouveau à écrire) ; 409 quand aucune relance n'attend de partir |
| `GET /site-care/sites/{id}/proof` | | `SiteProof` : la photo qui prouve le piratage, la même que celle de sa notification et de sa page ; prise quand le site n'en a pas encore |
| `GET /site-care/sites/{id}/screenshots` | | `NotificationCaseScreenshots` du cœur : `pending` pendant la prise (la page relit toutes les 5 s), `ready` avec la photo du problème d'un site piraté puis l'ordinateur et le téléphone, `failed` avec la raison |
| `DELETE /site-care/sites/{id}` | | 204 (le site sort de la liste) |

```ts
type SiteListResponse = {
  counts: { total: number; with_email: number; to_fix: number; written: number } // tous les sites de l'utilisateur
  summary_line: string | null // la phrase sous le titre, null sans aucun site
  writing_queue_label: string | null // « Traiter les 11 sites », null sans site à écrire
  watch_date_label: string | null // la date de la veille qui restreint la liste, null sans `watch_date` retenu
  tab_counts: Record<SiteTab | 'all', number> // tous les sites de l'utilisateur
  trades: { key: string; label: string }[] // les métiers présents, pour le filtre
  matching_count: number // l'onglet et les filtres demandés
  sites: SiteListItem[]
}
```

```json
{
  "counts": { "total": 136, "with_email": 67, "to_fix": 32, "written": 9 },
  "summary_line": "136 sites regardés de l’extérieur. 11 méritent un message.",
  "writing_queue_label": "Traiter les 11 sites",
  "watch_date_label": null,
  "tab_counts": { "to_write": 11, "written": 9, "no_email": 12, "nothing": 89, "review": 15, "all": 136 },
  "trades": [ { "key": "paysagiste", "label": "Paysagistes" } ],
  "matching_count": 11,
  "sites": [ SiteListItem ]
}
```

```ts
type SiteSendBody = {
  with_page_link?: boolean // false par défaut
  subject?: string | null // 1 à 300 caractères ; absent : le message du module
  body?: string | null // 1 à 12 000 caractères, paragraphes séparés par une ligne vide
  send_at?: string | null // UTC sans `Z` ; absent : envoi immédiat
}

type SiteEmailDraftBody = {
  rewrite?: boolean // true : un nouveau mail à la place du mail gardé
  feedback?: string | null // 1 à 500 caractères ; absent : le mail gardé, sinon le premier mail
  previous_subject?: string
  previous_body?: string // 12 000 caractères au plus
}

type SiteEmailDraftChanges = { subject: string; body: string } // 1 à 300 et 1 à 12 000 caractères

type SiteEmailDraftRecipient = { recipient_email: string; recipient_name: string; signature_name: string | null }
type SiteEmailDraftProgress = { subject: string; body: string } // le mail écrit jusque-là
type SiteEmailDraft = {
  subject: string
  body: string
  is_written_by_model: boolean // false : message du module
  signature_name: string | null // la signature par défaut ajoutée en bas, null sans signature
}
type SiteEmailDraftFailure = { detail: string }

type SiteFollowUpBody = {
  subject: string // 1 à 300 caractères
  body: string // 1 à 12 000 caractères, paragraphes séparés par une ligne vide ; part tel quel
  send_at?: string | null // UTC sans `Z` ; absent : envoi immédiat
}

type SiteProof = {
  status: 'none' | 'pending' | 'ready' | 'failed' // none : le site n'est pas piraté ; pending : photo en cours de prise
  title: string | null // ce que montre la photo
  url: string | null // le haut de la page photographiée
  full_url: string | null // la page entière, null quand seul le haut est gardé
  caption: string | null // « Photo prise cette nuit à 2 h 14 »
}
```

```json
{
  "subject": "La version de PHP de votre site",
  "body": "Bonjour,\n\nLe site de Jardins Guillot tourne avec PHP 7.4, sans correctif de sécurité depuis 2022. La correction coûte 190 €.\n\nBonne journée,",
  "send_at": "2026-11-30T08:00:00"
}
```

```text
event: recipient
data: {"recipient_email":"contact@jardins-guillot.example","recipient_name":"Jardins Guillot","signature_name":"Signature principale"}

event: progress
data: {"subject":"La version de PHP de votre site","body":"Bonjour,"}

event: draft
data: {"subject":"La version de PHP de votre site","body":"Bonjour,\n\nLe site de Jardins Guillot tourne avec PHP 7.4, sans correctif de sécurité depuis 2022. La correction coûte 190 €.\n\nBonne journée,","is_written_by_model":true,"signature_name":"Signature principale"}
```

### Écrans du téléphone

Depuis la v1.15.0 : l'accueil, « À contacter », les mails écrits à la suite et « Contactés ». Chaque liste a la même
ligne, l'entreprise et un fait en dessous ; l'API écrit tous les libellés.

| Méthode et chemin | Corps ou paramètres | Réponse |
| --- | --- | --- |
| `GET /site-care/home` | | `SiteHomeResponse` |
| `GET /site-care/to-contact` | `issue` (`ContactIssue`, défaut `all`), `q` (mots d'un nom ou d'une ville, sans compter les accents ni les majuscules, ou un numéro de téléphone, voir « Recherche par numéro de téléphone » ; 120 caractères au plus), `limit` (défaut 30, max 200), `offset` | `ToContactResponse` |
| `GET /site-care/writing-batch` | `issue`, `q` | `WritingBatchResponse` : les sites les plus récents du choix, dix au plus, dont les mails s'écrivent à la suite |
| `POST /site-care/writing-batch` | `{ "site_ids": [12, 31] }` (1 à 50, dans l'ordre de la relecture) | `WritingBatchResponse` : parmi les sites préparés par l'assistant, ceux à qui un mail peut encore partir |
| `GET /site-care/contacted` | | `ContactedResponse` |

Un site est **à contacter** quand il mérite un message, qu'il a une adresse, qu'aucun mail n'attend son heure et que
l'entreprise n'a pas demandé qu'on la laisse tranquille. Les listes montrent d'abord le plus récent : la date d'un
site (`found_at`) est celle où il est devenu un site à regarder (apporté par une recherche, trouvé piraté ou devenu
digne d'un message à une relecture, ou enfin pourvu d'une adresse).

```ts
type SiteRow = { id: number; business_name: string; fact: string } // fact : ce qui a été vu, ou ce qu'est devenu le mail

type HomeBlock = {
  key: 'hacked' | 'outdated' | 'contacted' | 'care'
  label: string // « Sites piratés », « Sites pas à jour », « Contactés », « Clients en suivi »
  count_label: string // le nombre, écrit à la française (« 2 426 »)
  pill: { label: string; tone: 'neutral' | 'green' } | null // ce qui est nouveau
  rows: SiteRow[] // les trois plus récents
  writing_label: string | null // « Écrire aux 10 plus récents » ; seuls les sites piratés en ont un
}

type SiteHomeResponse = {
  night_note: string | null // « Pas de recherche cette nuit, reprise ce soir » quand la recherche de la nuit a échoué
  blocks: HomeBlock[] // « Clients en suivi » n'apparaît qu'avec un premier client
}

type ToContactResponse = {
  issue: ContactIssue // le choix retenu
  main_issues: { key: string; label: string }[] // « Tous les soucis (52) », « Sites piratés (48) », « Sites pas à jour (4) »
  precise_issues_label: string // « Plus précis »
  precise_issues: { key: string; label: string }[] // un type de souci chacun : « Sécurité (3) »
  matching_count: number // le choix et les mots tapés
  writing_label: string | null // « Écrire aux 10 plus récents », « Écrire au plus récent » ; null sans site ou pendant une recherche
  empty_label: string | null // « Aucun site à contacter », « Aucun résultat » ; null quand la page a des lignes
  rows: (SiteRow & { day_label: string })[] // day_label : « Cette nuit », « Aujourd’hui », « Dimanche 6 décembre »
}

type WritingBatchResponse = { rows: SiteRow[] }

type ContactedResponse = {
  groups: {
    key: 'replied' | 'scheduled' | 'opened' | 'unopened' | 'bounced' // dans cet ordre ; un groupe vide n'est pas rendu
    label: string // « Ont ouvert le lien · 4 »
    rows: SiteRow[] // fact : « Samedi à 9 h · relancé » ; pour un mail programmé, quand il part
    shown_count: number // les lignes montrées avant « et 13 autres »
    more_label: string | null
  }[]
  empty_label: string | null // « Aucun mail parti pour l’instant »
}
```

```json
// SiteHomeResponse
{
  "night_note": null,
  "blocks": [
    { "key": "hacked", "label": "Sites piratés", "count_label": "48", "pill": { "label": "+2 cette nuit", "tone": "neutral" },
      "rows": [ { "id": 37, "business_name": "Fromagerie Le Bihan", "fact": "Liens cachés vers des sites de casino" } ],
      "writing_label": "Écrire aux 10 plus récents" },
    { "key": "contacted", "label": "Contactés", "count_label": "9", "pill": { "label": "4 ont ouvert le lien", "tone": "green" },
      "rows": [ { "id": 12, "business_name": "Jardins Guillot", "fact": "A ouvert le lien samedi à 9 h" } ], "writing_label": null }
  ]
}
```

Le badge d'un bloc de sites à contacter compte ceux de la nuit (« +2 cette nuit »), sinon ceux du jour ; celui de
« Contactés » dit la meilleure nouvelle : une réponse, sinon un mail programmé, sinon un lien ouvert.

### Assistant

| Méthode et chemin | Corps ou paramètres | Réponse |
| --- | --- | --- |
| `GET /site-care/assistant` | | `AssistantHome` : la phrase sous « Assistant » et les questions proposées |
| `POST /site-care/assistant/questions` | `{ "question": "Les sites piratés à contacter", "history": [{ "question", "answer", "context" }] }` (question de 1 à 500 caractères, douze échanges passés au plus) | `SiteCareAssistantAnswer` : la réponse (`text`), ses premières lignes (`rows`, trois au plus, des `AssistantRow` du cœur qui ouvrent la fiche du site) et `rest_label` (« et 7 autres »), le bouton qui continue sur une page (`action`, « Écrire les mails de ces 4 sites »), les sites trouvés (`cards`, des `SiteListItem`, pour les applications d'avant la v1.15.0), un graphique (`chart`) ou l'encadré à regarder d'abord (`highlight`), les mails à relire (`email_review`, un `AssistantEmailReview` ou `null`), les questions pour continuer (`next_questions`) et `context`, le résumé de ce qui a été lu, que la page renvoie tel quel dans `history` |

Les questions proposées mènent toutes quelque part : « Écris à 10 sites piratés » vient d'abord, avec le nombre de
sites qu'elle ouvre (« Écris aux 3 sites piratés », « Écris au site piraté »), et disparaît quand plus aucun site
piraté n'attend de mail ; puis « Les sites pas à jour de la semaine », « Qui a ouvert son mail ? » et « Combien de
sites par type de souci ? ». Les questions pour continuer suivent la même règle. Le cœur garde les conversations
(`/api/v1/module-assistant/site-care/conversations`, voir `docs/PRODUCT_MODULES.md` du cœur).

```ts
type AssistantEmailReview = {
  label: string // « 2 mails »
  record_ids: number[] // les `id` des sites, dans l'ordre de la relecture
}
```

```json
{ "label": "2 mails", "record_ids": [12, 31] }
```

Claude tient la conversation et choisit parmi sept outils : chercher des sites, préparer leurs mails, les répartir, le suivi des messages, la fiche d'un site, la veille, les clients en suivi. « Préparer les mails » garde jusqu'à dix sites à qui un premier mail peut partir et rend `action` : son bouton ouvre la page qui écrit leurs mails à la suite (`POST /site-care/writing-batch`, puis `email-draft/stream` pour chacun), un par un, à valider ou à réécrire d'après une remarque, puis à envoyer maintenant ou à programmer ; la fin de la série ramène à la conversation. Elle rend aussi `email_review` pour les applications d'avant la v1.15.0. Une réponse qui montre des sites à contacter porte le même bouton que leur liste (« Écrire aux 10 plus récents »). Il écrit la phrase ; les sites, le graphique et l'encadré viennent des outils, jamais du modèle, et une réponse qui cite un nombre qu'aucun outil n'a donné est redemandée puis remplacée. Sans clé `ANTHROPIC_API_KEY`, ou si Claude ne répond pas, les mots de la question choisissent un seul outil.

### Nouvelle recherche

| Méthode et chemin | Corps | Réponse |
| --- | --- | --- |
| `GET /site-care/search-options` | | `SearchOptions` |
| `POST /site-care/searches` | `SearchCreateBody` | `Search` ; 409 quand une recherche tourne déjà ou qu'OpenStreetMap est demandé sans département ; 422 pour un département, une famille ou un choix inconnu |
| `GET /site-care/searches/current` | | `Search` ou `null` (la recherche en cours, sinon la dernière) |
| `POST /site-care/searches/current/stop` | | `Search` ou `null` : la recherche en cours est arrêtée, ce qu'elle a gardé reste dans la liste |

Une recherche a une source : `base` (les entreprises que les recherches du cœur ont écartées parce qu'elles ont un
site) ou `open_map` (les entreprises qu'OpenStreetMap liste avec un site, par département). Dans la base, tout site lu
entre dans la liste. Sur OpenStreetMap, `keep_rule` dit lesquels entrent, et `count` est le nombre de sites gardés au plus.

```ts
type LabelledChoice = { key: string; label: string; hint: string | null }

type SearchOptions = {
  sources: LabelledChoice[] // base, open_map ; `hint` dit d'où viennent les entreprises
  countries: { code: string; label: string; available_count: number }[] // la base
  trades: { key: string; label: string; available_by_country: Record<string, number> }[] // la base, par code de pays
  max_count: number // la base : 300
  open_map: {
    departments: LabelledChoice[] // les 96 départements de métropole et de Corse
    families: LabelledChoice[] // craft, shop, office, food, lodging
    keep_rules: LabelledChoice[] // security, issues, all ; `hint` explique chacun
    max_count: number // 2000
    max_departments: number // 20
    credit: string // la ligne que la licence des données demande d'afficher
  }
}

type SearchCreateBody =
  | {
      source?: 'base' // par défaut
      trades: string[] // vide = tous les métiers
      country: string
      cities: string[] // vide = toutes les villes du pays
      count: number // de 1 à 300
    }
  | {
      source: 'open_map'
      departments: string[] // codes (« 35 », « 2A »), 20 au plus
      families: string[] // vide = toutes les familles
      keep_rule: 'all' | 'issues' | 'security'
      count: number // sites gardés au plus, de 1 à 2000
    }

type Search = {
  id: number
  status: 'pending' | 'running' | 'completed' | 'failed'
  status_label: string
  source: 'base' | 'open_map'
  source_label: string
  keep_rule_label: string
  requested_count: number
  checked_count: number // sites lus
  imported_count: number // sites entrés dans la liste
  progress_label: string // l'avancement en mots
  trades_label: string // les métiers de la base, ou les familles d'OpenStreetMap
  zone_label: string
  note: string | null // pourquoi la recherche a ramené moins de sites, a été arrêtée ou a échoué
  origin_label: string | null // « Recherche de la nuit » quand le module l'a lancée seul, null pour une recherche à la main
  created_at: string
  completed_at: string | null
}
```

```json
// SearchOptions
{
  "sources": [ { "key": "open_map", "label": "OpenStreetMap", "hint": "Toutes les entreprises d’un département qui ont un site : artisans, commerces, bureaux, restaurants, hébergements." } ],
  "countries": [ { "code": "FR", "label": "France", "available_count": 1153 } ],
  "trades": [ { "key": "paysagiste", "label": "Paysagiste", "available_by_country": { "FR": 512, "CH": 340 } } ],
  "max_count": 300,
  "open_map": {
    "departments": [ { "key": "35", "label": "Ille-et-Vilaine (35)", "hint": null } ],
    "families": [ { "key": "craft", "label": "Artisans", "hint": null } ],
    "keep_rules": [ { "key": "security", "label": "Les sites qui ont un souci de sécurité", "hint": "Site piraté, pas de cadenas, PHP ou WordPress qui n’est plus suivi, ou dont le suivi s’arrête bientôt." } ],
    "max_count": 2000,
    "max_departments": 20,
    "credit": "Données © les contributeurs d’OpenStreetMap, sous licence ODbL."
  }
}
// SearchCreateBody
{ "trades": ["paysagiste"], "country": "FR", "cities": ["Reims"], "count": 50 }
{ "source": "open_map", "departments": ["35", "22"], "families": [], "keep_rule": "security", "count": 300 }
// Search
{ "id": 4, "status": "running", "status_label": "En cours", "source": "open_map", "source_label": "OpenStreetMap",
  "keep_rule_label": "Les sites qui ont un souci de sécurité", "requested_count": 300, "checked_count": 1240, "imported_count": 86,
  "progress_label": "1240 sites lus, 86 gardés sur 300 demandés", "trades_label": "Toutes les entreprises",
  "zone_label": "Ille-et-Vilaine (35), Côtes-d’Armor (22)", "note": null, "origin_label": null, "created_at": "2026-11-11T16:00:00", "completed_at": null }
```

### Veille

`GET /site-care/watch` → `WatchResponse`

Trois colonnes : les soucis apparus depuis la lecture d'avant (un site par carte), les dates après lesquelles des
sites auront un souci (une date par carte), les sites qui ne répondent plus. Un changement n'est montré que sept
jours, et seulement tant qu'il tient encore (site toujours piraté, toujours muet, point toujours à corriger).

```ts
type WatchSiteChange = {
  key: string
  site_id: number // la carte ouvre la page de ce site
  kind: LeadKind // choisit l'icône de l'étiquette
  kind_label: string // « Site piraté », « Site disparu »
  tone: Tone
  tech: string | null // « PHP 7.4 »
  sentence: string // ce qui a été vu, en une phrase courte
  business_name: string
  trade_label: string // vide quand le métier est inconnu
  city: string | null
  seen_label: string // « Vu il y a 3 jours »
  state: SiteState // où en est l'utilisateur avec ce site : « À écrire », « Sans email », « Écrit le 9 nov. »
}

type WatchDate = {
  key: string // « php-8.2 », « certificates » : la valeur de `watch_date` sur `GET /site-care/sites`
  kind: LeadKind
  kind_label: string
  tone: Tone
  title: string // « PHP 8.2 s’arrête le 31 décembre 2026 »
  detail: string // ce que la date change pour ses sites, sans leur nombre
  countdown_label: string // « Dans 46 jours »
  sites_label: string // « 339 sites, dont 212 avec une adresse email » ; le nom de l'entreprise pour un seul site
  action_label: string // « Voir ce prospect », « Voir les sites à contacter »
  site_id: number | null // le seul site concerné : la carte ouvre sa page ; sinon « À contacter » sur son type de souci
}

type WatchResponse = {
  summary_line: string | null // la phrase sous le titre, null sans aucun site
  new_issues: WatchSiteChange[] // les sites piratés d'abord
  upcoming_dates: WatchDate[] // la plus proche d'abord
  gone_sites: WatchSiteChange[]
  today: WatchEvent[] // les mêmes changements en lignes, lus par les applications d'avant la v1.6.0
  deadlines: WatchEvent[] // les mêmes dates en lignes, lues par les applications d'avant la v1.6.0
}

// Ancienne forme, lue par les applications PC d'avant la v1.6.0.
type WatchEvent = {
  key: string
  kind: LeadKind
  tone: Tone
  title: string
  detail: string
  when_label: string
  site_count: number
  action_label: string
  target: {
    site_id: number | null // ouvre la fiche de ce site
    tab: SiteTab | 'all' | null // sinon, « Mes prospects » sur cet onglet
    kind: IssueKind | null // et ce type de souci
  }
}
```

```json
// WatchResponse
{
  "summary_line": "2865 sites relus ces sept derniers jours. 5 nouveaux soucis, 3 sites disparus. Prochaine date dans 7 jours.",
  "new_issues": [ WatchSiteChange ],
  "upcoming_dates": [ WatchDate ],
  "gone_sites": [ WatchSiteChange ],
  "today": [ WatchEvent ],
  "deadlines": [ WatchEvent ]
}
// WatchSiteChange
{ "key": "hacked-12", "site_id": 12, "kind": "hack", "kind_label": "Site piraté", "tone": "red", "tech": null,
  "sentence": "Des liens cachés vers des casinos sur la page d’accueil", "business_name": "Bellanger Électricité",
  "trade_label": "Électricien", "city": "Mulhouse", "seen_label": "Vu aujourd’hui",
  "state": { "key": "to_write", "label": "À écrire", "tone": "ink" } }
// WatchDate
{ "key": "php-8.2", "kind": "late", "kind_label": "Mise à jour en retard", "tone": "amber",
  "title": "PHP 8.2 s’arrête le 31 décembre 2026", "detail": "Après cette date, ces sites ne reçoivent plus de correctifs de sécurité.",
  "countdown_label": "Dans 46 jours", "sites_label": "339 sites, dont 212 avec une adresse email",
  "action_label": "Voir les sites à contacter", "site_id": null }
```

### Suivis

| Méthode et chemin | Corps | Réponse |
| --- | --- | --- |
| `GET /site-care/care-plans` | | `CarePlanListResponse` |
| `POST /site-care/sites/{id}/care-plan` | `{ "monthly_price_cents": 10000 }` | `SiteDetail` |
| `DELETE /site-care/care-plans/{id}` | | 204 (le suivi s'arrête) |
| `POST /site-care/care-plans/{id}/report` | | `CarePlan` (le rapport du mois est parti) ; 409 avec la raison sinon |

```ts
type CarePlan = {
  id: number
  site_id: number
  business_name: string
  trade_label: string
  city: string | null
  domain: string
  last_check_summary: string
  last_checked_label: string
  report_state: 'due' | 'sent'
  report_label: string
  report_detail: string
  monthly_label: string
  since_label: string
  can_send_report: boolean
}

type CarePlanListResponse = {
  stats: { client_count: number; monthly_revenue_label: string; reports_due_count: number }
  summary_line: string | null // la phrase sous le titre, null sans aucun client
  plans: CarePlan[]
}
```

```json
// CarePlanListResponse
{ "stats": { "client_count": 3, "monthly_revenue_label": "350 €", "reports_due_count": 1 },
  "summary_line": "3 clients, 350 € par mois. 1 rapport attend d’être envoyé.", "plans": [ CarePlan ] }
// CarePlan
{ "id": 3, "site_id": 12, "business_name": "Quéré Espaces Verts", "trade_label": "Paysagiste", "city": "Cébazat", "domain": "quere-espaces-verts.example",
  "last_check_summary": "Tout est en ordre.", "last_checked_label": "Regardé le 10 novembre",
  "report_state": "due", "report_label": "Rapport à envoyer", "report_detail": "Premier rapport le 1er décembre",
  "monthly_label": "100 € par mois", "since_label": "Depuis le 10 novembre", "can_send_report": true }
```

### Réglages

`GET /site-care/settings` et `PUT /site-care/settings` (même forme, `PUT` renvoie les réglages enregistrés) :

```ts
type Settings = {
  prices: {
    key: 'cleanup' | 'cleanup_update' | 'php' | 'cms' | 'https' | 'mail' | 'search' | 'touchup' | 'mobile'
    label: string
    price_cents: number | null // null pour une correction sur devis
  }[]
  monthly_price_cents: number
  trigger: 'fix' | 'watch' // écrire dès qu'un point est à corriger, ou aussi quand trois points sont à surveiller
  points: { key: PointKey; family_label: string; label: string; is_enabled: boolean }[]
  presenter: {
    name: string // lu dans le profil
    role: string // suit « je suis {name}, » dans le message et sur la page
    tagline: string // la phrase qui le présente sur la page
    site_url: string // lu dans le profil (site web de l'entreprise)
    photo_url: string // lu dans le profil (photo de profil, adresse publique)
  }
  sender_email: string | null // en lecture seule, null quand l'envoi n'est pas configuré
  night_search: {
    is_enabled: boolean // une recherche part chaque nuit ; vrai par défaut
    departments_per_night: number // de 1 à 8, 4 par défaut
    label: string // en lecture seule, comme les quatre champs suivants
    hint: string
    departments_label: string
    department_count_choices: number[]
    next_zone_label: string // « Prochaine nuit : Sarthe (72), Orne (61). »
  }
}
```

Le nom, le site et la photo viennent du profil, commun à tous les modules : un `PUT` les ignore et n'enregistre que
`role` et `tagline`. Un site ou une photo saisis dans le module avant la version 1.2 servent encore tant que le profil
n'en a pas.

De `night_search`, un `PUT` n'enregistre que `is_enabled` et `departments_per_night` (422 hors de 1 à 8). Un `PUT`
sans `night_search` (une application d'avant la recherche de nuit) garde ce qui est enregistré.

```json
{
  "prices": [
    { "key": "cleanup", "label": "Nettoyage et sécurisation du site après piratage", "price_cents": 19000 },
    { "key": "cleanup_update", "label": "Nettoyage, sécurisation et mise à jour du site après piratage", "price_cents": 39000 }
  ],
  "monthly_price_cents": 10000,
  "trigger": "fix",
  "points": [ { "key": "https", "family_label": "Sécurité", "label": "Cadenas de sécurité (https)", "is_enabled": true } ],
  "presenter": { "name": "Camille Morel", "role": "développeur web à Rennes", "tagline": "Je travaille seul, à distance, pour des entreprises comme la vôtre.", "site_url": "https://camille-morel.example", "photo_url": "" },
  "sender_email": "camille@mail.example.com",
  "night_search": { "is_enabled": true, "departments_per_night": 4, "label": "Chercher de nouveaux sites chaque nuit", "hint": "À partir de 23 h 30, le module parcourt les départements suivants, du plus proche de Rennes au plus lointain, et garde les sites qui ont un souci de sécurité. Vous êtes prévenu de ce que la nuit a apporté.", "departments_label": "Départements par nuit", "department_count_choices": [1, 2, 3, 4, 5, 6, 7, 8], "next_zone_label": "Prochaine nuit : Sarthe (72), Orne (61), Calvados (14), Vendée (85)." }
}
```

### Page pour le prospect (publique)

`GET /site-care/public/pages/{slug}` → `PublicPage` ; 404 quand la page n'existe pas.

Tant qu'aucun message n'est parti, la page suit le dernier contrôle du site. Quand le premier message part, elle est
gardée telle quelle (`site_care_sites.first_message_page`) : le lien de ce message montre toujours ce que le message
annonçait, même si un contrôle suivant ne retrouve plus le souci. L'introduction nomme le jour du contrôle. La page
gardée lit sa propre copie de la photo de la preuve (`services/kept_proof_photo.py`) : le cœur efface la sienne quand
il la reprend. Une photo prise pour un autre problème du site (le signe du piratage a changé) n'est pas montrée.

```ts
type PublicPage = {
  business_name: string
  domain: string
  title: { start: string; mark: string; end: string }
  intro: string // contient le domaine, que la page met en gras
  seen: { label: string; lead: string; rest: string }
  changes: string[]
  proof_photo: { url: string; full_url: string; caption: string } | null // site piraté : la photo prise pour une notification
  proof_steps: string[]
  offer: {
    label: string
    price_label: string
    note: string
    tag_label: string | null // null pour une correction sur devis
    reassurances: string[] // changent avec la correction : sur le site, ou sur les réglages du nom de domaine
  }
  goods: string[]
  other_fixes: string[]
  watches: string[]
  other_points_count: number
  presenter: { name: string; tagline: string; site_url: string; site_label: string; photo_url: string }
  reply_mailto: string // vide quand aucune adresse de réponse n'est connue
  forward_mailto: string
}
```

```json
{
  "business_name": "Élagage Renaud",
  "domain": "elagage-renaud.example",
  "title": { "start": "Le moteur de votre site n’est plus corrigé ", "mark": "depuis 2022", "end": "." },
  "intro": "Bonjour, je suis Camille Morel, développeur web à Rennes. J’ai regardé votre site elagage-renaud.example comme le ferait un visiteur, sans rien y toucher.",
  "seen": { "label": "Point à corriger", "lead": "Votre site tourne avec PHP 7.4, une version qui n’est plus corrigée.", "rest": "PHP est le logiciel qui fait fonctionner votre site. La version 7.4 ne reçoit plus aucun correctif de sécurité depuis novembre 2022." },
  "changes": ["Une faille découverte aujourd’hui dans cette version ne sera jamais réparée. C’est une des portes d’entrée habituelles des pirates.", "Votre hébergeur peut retirer cette version. Le site s’arrêterait alors du jour au lendemain."],
  "proof_photo": null,
  "proof_steps": ["Appelez votre hébergeur, ou écrivez-lui.", "Demandez-lui : « Quelle version de PHP fait tourner mon site ? »"],
  "offer": { "label": "Je passe votre site sur une version de PHP suivie.", "price_label": "190 €", "note": "Une seule fois. Vous payez après la correction.", "tag_label": "Prix fixe", "reassurances": ["Je fais d’abord une sauvegarde complète.", "Je travaille sur une copie, pas sur votre site.", "Votre site garde la même présentation."] },
  "goods": ["Le cadenas de sécurité est en place."],
  "other_fixes": ["La page n’est pas prévue pour les téléphones : elle s’y affiche en tout petit."],
  "watches": ["Google n’a pas de fiche à lire sur votre entreprise."],
  "other_points_count": 3,
  "presenter": { "name": "Camille Morel", "tagline": "Développeur web à Rennes. Je travaille seul, à distance, pour des entreprises comme la vôtre.", "site_url": "https://camille-morel.example", "site_label": "camille-morel.example", "photo_url": "" },
  "reply_mailto": "mailto:camille@mail.example.com?subject=Re%3A%20La%20version%20de%20PHP%20de%20votre%20site",
  "forward_mailto": "mailto:camille@mail.example.com?subject=Re%3A%20La%20version%20de%20PHP%20de%20votre%20site&body=Bonjour%2C%0A%0ACe%20n%E2%80%99est%20pas%20moi%20qui%20g%C3%A8re%20le%20site.%20La%20personne%20%C3%A0%20contacter%20est%20%3A%20"
}
```

La page signale son ouverture par le beacon du cœur : `POST /api/v1/demo-events` avec
`{ "demo_slug": "<slug>", "event": "site_care_page_opened" }`, puis `site_care_page_reply_clicked` et
`site_care_page_forward_clicked` au clic sur ses deux boutons. Tant que le premier message du site n'est pas parti,
seul le propriétaire du compte a le lien : ces événements sont alors ignorés. Ensuite, une notification part à la
première ouverture, puis à chaque retour après une demi-heure sans ouverture (un rechargement ne compte pas), et à
chaque clic sur un des deux boutons.
