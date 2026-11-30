"""
The words written to a business owner about the point that leads his site's check: the message and the page.

One entry per point and state that can lead. Each says the same thing in the same order: what was seen, what it
changes for him, how he can check it himself, what is offered. No jargon is left unexplained.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar

from devleadhunter_site_care.catalog import HackSignKind, PointKey, PointState
from devleadhunter_site_care.services.site_points import SitePoint


@dataclass(frozen=True)
class LeadWording:
    """
    How one leading point is told to the owner.

    Attributes:
        subject: The subject of the message.
        title: The page's title in three parts, the middle one highlighted.
        seen_label: The label of the finding card.
        seen_lead: The finding in one sentence.
        seen_rest: Its explanation.
        changes: What it changes for the owner.
        proof_steps: How he can check it himself.
        proof_sentence: The same check in one sentence, for the message.
        offer_label: What is offered, in the first person.
    """

    subject: str
    title: tuple[str, str, str]
    seen_label: str
    seen_lead: str
    seen_rest: str
    changes: tuple[str, ...]
    proof_steps: tuple[str, ...]
    proof_sentence: str
    offer_label: str


_TO_FIX: str = "Point à corriger"
_TO_WATCH: str = "Point à surveiller"
_DATE_COMING_UP: str = "Date qui approche"
_QUICK_FIX: str = "La correction prend quelques minutes."
_HOSTER_SETTING: str = "Le réglage se fait une fois, chez l’hébergeur du nom de domaine."
_PHP_PROOF_STEPS: tuple[str, ...] = (
    "Appelez votre hébergeur, ou écrivez-lui.",
    "Demandez-lui : « Quelle version de PHP fait tourner mon site ? »",
)
_PHP_PROOF_SENTENCE: str = "Demandez à votre hébergeur quelle version de PHP fait tourner votre site."
_CMS_PROOF_STEPS: tuple[str, ...] = (
    "Connectez-vous à l’administration de votre site.",
    "Ouvrez « Mises à jour » : la version y est écrite.",
)
_CMS_PROOF_SENTENCE: str = "Dans l’administration de votre site, ouvrez « Mises à jour » : la version y est écrite."
_MAIL_OFFER: str = "Je règle les e-mails de votre nom de domaine."
_TOUCHUP_OFFER: str = "Je corrige les petites choses qui datent sur votre site."


class LeadWordings:
    """Finds the wording of a leading point."""

    @classmethod
    def of(cls, point: SitePoint, domain: str, *, outdated_software: SitePoint | None = None) -> LeadWording:
        """
        The wording of the point that leads a site.

        Args:
            point: The leading point, with what the check read (a version, a date).
            domain: The site's address without « www. », for the checks the owner types.
            outdated_software: The site's software left without security fixes, which the cleaning of a hacked site
                updates to close the way in; None when it is up to date.

        Returns:
            The wording, the point's own facts filled in.
        """
        data: dict[str, Any] = point.data
        if point.key == PointKey.HACKED:
            return cls._hacked(data, outdated_software, domain)
        builders = {
            PointKey.HTTPS: cls._https,
            PointKey.PHP: cls._php,
            PointKey.CMS: cls._cms,
            PointKey.CONTACT_MAIL: cls._contact_mail,
            PointKey.SPF: cls._spf,
            PointKey.DMARC: cls._dmarc,
            PointKey.GOOGLE_PHONE: cls._google_phone,
            PointKey.TEL_LINK: cls._tel_link,
            PointKey.YEAR: cls._year,
            PointKey.MOBILE: cls._mobile,
            PointKey.SEARCH: cls._search,
        }
        return builders[point.key](point.state, data, domain)

    @staticmethod
    def _hacked(data: dict[str, Any], outdated_software: SitePoint | None, domain: str) -> LeadWording:
        update_clause: str = ""
        if outdated_software is not None and outdated_software.key == PointKey.PHP:
            update_clause = ", en passant votre site sur une version de PHP suivie"
        elif outdated_software is not None:
            software: str = str(outdated_software.data.get("name", "")).split(" ")[0] or "le logiciel du site"
            update_clause = f", en mettant à jour {software} et ses extensions"
        if data.get("sign"):
            return HackSignWordings.of(data, domain, update_clause)
        search_word: object = data.get("search_word")
        proof_steps: tuple[str, ...] = (
            (
                "Sur un ordinateur, ouvrez votre site.",
                f"Appuyez en même temps sur les touches Ctrl et F (⌘ et F sur un Mac), puis tapez « {search_word} ».",
                "Votre navigateur compte des résultats, alors que le mot n’apparaît nulle part à l’écran : c’est le "
                "texte caché.",
            )
            if isinstance(search_word, str) and search_word
            else (
                "Transmettez cette page à la personne qui s’occupe de votre site : elle retrouvera le bloc caché dans "
                "le code de la page d’accueil.",
            )
        )
        proof_sentence: str = (
            f"Sur un ordinateur, ouvrez votre site, appuyez sur Ctrl et F, puis tapez « {search_word} » : votre "
            "navigateur le trouve alors qu’il n’apparaît nulle part à l’écran."
            if isinstance(search_word, str) and search_word
            else "La personne qui s’occupe de votre site retrouvera le bloc caché dans le code de la page d’accueil."
        )
        return LeadWording(
            subject="Des liens de casino sur votre site",
            title=("Votre site contient ", "des liens vers des casinos", ". Ce n’est pas vous qui les avez mis."),
            seen_label="À corriger sans attendre",
            seen_lead="Votre page d’accueil contient des liens cachés vers des sites de casino.",
            seen_rest=(
                "Quelqu’un est entré dans votre site, sans votre accord, pour les y mettre. Celui qui a pu les ajouter "
                "peut aussi modifier le reste de votre site."
            ),
            changes=(
                "Google repère ce genre de liens. Il peut écrire « Ce site a peut-être été piraté » sous votre nom, "
                "ou retirer votre site de ses résultats : vos clients ne vous trouveraient plus.",
                "Tant que l’accès du pirate reste ouvert, il peut revenir : remettre des liens, ajouter des pages, ou "
                "envoyer vos visiteurs vers d’autres sites.",
            ),
            proof_steps=proof_steps,
            proof_sentence=proof_sentence,
            offer_label=(
                f"Je retire ces liens, je trouve par où le pirate est entré et je referme cet accès{update_clause}. "
                "Google n’a plus de raison de signaler votre site."
            ),
        )

    @staticmethod
    def _https(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        variant: str = data.get("variant", "absent")
        if variant == "expiring":
            end_date: str = data.get("end_date", "")
            return LeadWording(
                subject="Le cadenas de sécurité de votre site",
                title=("Le cadenas de sécurité de votre site ", f"expire le {end_date}", "."),
                seen_label=_DATE_COMING_UP,
                seen_lead=f"Le certificat de sécurité de votre site expire le {end_date}.",
                seen_rest="Il se renouvelle d’habitude tout seul, un mois avant. Ici, il ne l’a pas été.",
                changes=(
                    "Le jour de l’expiration, le navigateur affichera un avertissement à vos visiteurs.",
                    "Un renouvellement fait à temps ne se voit pas : rien ne change pour eux.",
                ),
                proof_steps=(
                    "Ouvrez votre site et appuyez sur le cadenas, à gauche de l’adresse.",
                    "Lisez la date de fin du certificat.",
                ),
                proof_sentence=(
                    "Ouvrez votre site, appuyez sur le cadenas à gauche de l’adresse et lisez la date de fin du "
                    "certificat."
                ),
                offer_label="Je renouvelle le cadenas et je règle son renouvellement automatique.",
            )
        if variant == "invalid":
            return LeadWording(
                subject="L’avertissement de sécurité sur votre site",
                title=("Votre site affiche ", "un avertissement de sécurité", " avant de s’ouvrir."),
                seen_label=_TO_FIX,
                seen_lead="Le certificat de sécurité de votre site n’est pas valable.",
                seen_rest=(
                    "Avant d’ouvrir la page, le navigateur prévient le visiteur que la connexion n’est pas sûre."
                ),
                changes=(
                    "La plupart des visiteurs ferment la page quand ils voient cet avertissement.",
                    "Google met en avant les sites dont le cadenas est en règle.",
                ),
                proof_steps=("Ouvrez votre site dans un navigateur.", "Lisez l’avertissement affiché avant la page."),
                proof_sentence="Ouvrez votre site dans un navigateur et lisez l’avertissement affiché avant la page.",
                offer_label="Je remets le cadenas de sécurité en règle.",
            )
        return LeadWording(
            subject="L’avertissement de sécurité sur votre site",
            title=("Votre site s’ouvre avec la mention ", "« Non sécurisé »", "."),
            seen_label=_TO_FIX,
            seen_lead="Votre site n’a pas le cadenas de sécurité (https).",
            seen_rest="À gauche de votre adresse, le navigateur écrit « Non sécurisé » à chaque visiteur.",
            changes=(
                "Un visiteur qui lit « Non sécurisé » hésite à vous appeler ou à vous écrire. Certains repartent.",
                "Google met en avant les sites qui ont le cadenas.",
            ),
            proof_steps=(
                "Ouvrez votre site sur votre téléphone.",
                "Regardez à gauche de l’adresse : « Non sécurisé ».",
            ),
            proof_sentence=(
                "Ouvrez votre site et regardez à gauche de l’adresse : un cadenas, ou la mention « Non sécurisé »."
            ),
            offer_label="Je mets le cadenas de sécurité en place.",
        )

    @staticmethod
    def _php(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        version: str = data.get("version", "")
        if state == PointState.WATCH:
            end_date: str = data.get("end_date", "")
            return LeadWording(
                subject="La version de PHP de votre site",
                title=("Le moteur de votre site ne sera plus corrigé ", f"après le {end_date}", "."),
                seen_label=_DATE_COMING_UP,
                seen_lead=f"Votre site tourne avec PHP {version}, dont les correctifs s’arrêtent le {end_date}.",
                seen_rest=(
                    "PHP est le logiciel qui fait fonctionner votre site. Après cette date, la version "
                    f"{version} ne reçoit plus de correctif de sécurité."
                ),
                changes=(
                    "Après cette date, une faille découverte dans cette version ne sera plus réparée.",
                    "Changer de version avant la date se fait sans urgence, au moment que vous choisissez.",
                ),
                proof_steps=_PHP_PROOF_STEPS,
                proof_sentence=_PHP_PROOF_SENTENCE,
                offer_label="Je passe votre site sur une version de PHP suivie.",
            )
        end_year: str = data.get("end_year", "")
        return LeadWording(
            subject="La version de PHP de votre site",
            title=("Le moteur de votre site n’est plus corrigé ", f"depuis {end_year}", "."),
            seen_label=_TO_FIX,
            seen_lead=f"Votre site tourne avec PHP {version}, une version qui n’est plus corrigée.",
            seen_rest=(
                f"PHP est le logiciel qui fait fonctionner votre site. La version {version} ne reçoit plus aucun "
                f"correctif de sécurité depuis {data.get('end_month_year', end_year)}."
            ),
            changes=(
                "Une faille découverte aujourd’hui dans cette version ne sera jamais réparée. C’est une des portes "
                "d’entrée habituelles des pirates.",
                "Votre hébergeur peut retirer cette version. Le site s’arrêterait alors du jour au lendemain.",
            ),
            proof_steps=_PHP_PROOF_STEPS,
            proof_sentence=_PHP_PROOF_SENTENCE,
            offer_label="Je passe votre site sur une version de PHP suivie.",
        )

    @staticmethod
    def _cms(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        name: str = data.get("name", "une ancienne version de son logiciel")
        software: str = name.split(" ")[0]
        if state == PointState.WATCH:
            return LeadWording(
                subject="La version de votre site",
                title=("Le logiciel de votre site ", "a des mises à jour en attente", "."),
                seen_label=_TO_WATCH,
                seen_lead=f"Votre site utilise {name}, alors que la version actuelle est la {data.get('current', '')}.",
                seen_rest=(
                    f"{software} est le logiciel qui sert à gérer votre site. Chaque mise à jour corrige des "
                    "failles de sécurité."
                ),
                changes=(
                    "Les failles corrigées depuis votre version sont publiques : elles deviennent faciles à exploiter.",
                    "Une mise à jour faite régulièrement prend peu de temps.",
                ),
                proof_steps=_CMS_PROOF_STEPS,
                proof_sentence=_CMS_PROOF_SENTENCE,
                offer_label="Je mets à jour votre site et ses extensions.",
            )
        return LeadWording(
            subject="La version de votre site",
            title=("Le logiciel de votre site ", "n’est plus mis à jour", "."),
            seen_label=_TO_FIX,
            seen_lead=f"Votre site utilise {name}, une version qui n’est plus suivie.",
            seen_rest=(
                f"{software} est le logiciel qui sert à gérer votre site. Seules ses versions récentes reçoivent "
                "les correctifs de sécurité."
            ),
            changes=(
                "Les failles connues de cette version restent ouvertes. Des robots les cherchent en permanence.",
                "Plus la mise à jour attend, plus elle est longue à faire.",
            ),
            proof_steps=_CMS_PROOF_STEPS,
            proof_sentence=_CMS_PROOF_SENTENCE,
            offer_label="Je mets à jour votre site et ses extensions.",
        )

    @staticmethod
    def _contact_mail(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        return LeadWording(
            subject="L’adresse e-mail de votre site",
            title=("L’adresse e-mail affichée sur votre site ", "ne reçoit pas les messages", "."),
            seen_label=_TO_FIX,
            seen_lead="L’adresse e-mail affichée sur votre site ne peut pas recevoir de messages.",
            seen_rest=(
                "Son nom de domaine n’a pas de messagerie : un message envoyé à cette adresse revient à son expéditeur."
            ),
            changes=(
                "Un client qui vous écrit à cette adresse n’a jamais de réponse.",
                "Il suffit d’afficher une adresse qui fonctionne, ou de rebrancher la messagerie.",
            ),
            proof_steps=(
                "Depuis une autre boîte, écrivez à l’adresse affichée sur votre site.",
                "Regardez si le message arrive.",
            ),
            proof_sentence="Écrivez à l’adresse affichée sur votre site depuis une autre boîte.",
            offer_label=_MAIL_OFFER,
        )

    @staticmethod
    def _spf(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        return LeadWording(
            subject="Les e-mails de votre nom de domaine",
            title=("Vos e-mails risquent d’arriver ", "dans les indésirables", "."),
            seen_label=_TO_FIX,
            seen_lead="Votre nom de domaine envoie des e-mails sans dire qui en a le droit.",
            seen_rest=(
                "Les messageries comme Gmail vérifient ce réglage, appelé SPF. Sans lui, vos messages peuvent être "
                "classés en indésirables ou refusés."
            ),
            changes=(
                "Un devis ou une facture envoyés à un client peuvent ne jamais arriver dans sa boîte de réception.",
                _HOSTER_SETTING,
            ),
            proof_steps=(
                "Envoyez-vous un e-mail vers une adresse Gmail.",
                "Ouvrez-le, puis « Afficher l’original » : lisez la ligne SPF.",
            ),
            proof_sentence="Envoyez-vous un e-mail vers une adresse Gmail, puis ouvrez « Afficher l’original ».",
            offer_label=_MAIL_OFFER,
        )

    @staticmethod
    def _dmarc(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        return LeadWording(
            subject="Les e-mails de votre nom de domaine",
            title=("N’importe qui peut envoyer des e-mails ", "à votre nom", "."),
            seen_label=_TO_WATCH,
            seen_lead="Rien n’empêche quelqu’un d’envoyer des e-mails au nom de votre domaine.",
            seen_rest=(
                "Un réglage appelé DMARC dit aux messageries de refuser ces faux messages. Il n’est pas en place."
            ),
            changes=("Un escroc peut écrire à vos clients avec votre adresse d’expéditeur.", _HOSTER_SETTING),
            proof_steps=(
                "Envoyez-vous un e-mail vers une adresse Gmail.",
                "Ouvrez-le, puis « Afficher l’original » : lisez la ligne DMARC.",
            ),
            proof_sentence="Envoyez-vous un e-mail vers une adresse Gmail, puis ouvrez « Afficher l’original ».",
            offer_label=_MAIL_OFFER,
        )

    @staticmethod
    def _google_phone(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        return LeadWording(
            subject="Le numéro affiché sur votre site",
            title=("Le numéro de votre fiche Google ", "n’est pas celui de votre site", "."),
            seen_label=_TO_WATCH,
            seen_lead="Le numéro de votre fiche Google n’apparaît pas sur votre page d’accueil.",
            seen_rest="Votre page en affiche un autre. Un client ne sait pas lequel appeler.",
            changes=("Un des deux numéros est peut-être ancien : des appels se perdent.", _QUICK_FIX),
            proof_steps=(
                "Cherchez votre entreprise dans Google.",
                "Comparez le numéro de la fiche et celui de votre page d’accueil.",
            ),
            proof_sentence="Comparez le numéro de votre fiche Google et celui de votre page d’accueil.",
            offer_label="Je corrige les coordonnées de votre site.",
        )

    @staticmethod
    def _tel_link(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        if data.get("variant") == "no_number":
            return LeadWording(
                subject="Le numéro de téléphone sur votre site",
                title=("Votre page d’accueil ", "n’affiche aucun numéro de téléphone", "."),
                seen_label=_TO_WATCH,
                seen_lead="Aucun numéro de téléphone n’apparaît sur votre page d’accueil.",
                seen_rest="Un visiteur qui veut vous appeler doit le chercher ailleurs.",
                changes=("Chaque geste en plus fait perdre des appels.", _QUICK_FIX),
                proof_steps=("Ouvrez votre site.", "Cherchez votre numéro sur la page d’accueil."),
                proof_sentence="Ouvrez votre site et cherchez votre numéro sur la page d’accueil.",
                offer_label="Je corrige les coordonnées de votre site.",
            )
        return LeadWording(
            subject="Le numéro affiché sur votre site",
            title=("Sur téléphone, votre numéro ", "ne se compose pas d’un appui", "."),
            seen_label=_TO_WATCH,
            seen_lead="Sur un téléphone, il faut recopier votre numéro pour vous appeler.",
            seen_rest="Un appui sur le numéro devrait lancer l’appel. Ce n’est pas le cas sur votre page d’accueil.",
            changes=("Chaque geste en plus fait perdre des appels.", _QUICK_FIX),
            proof_steps=("Ouvrez votre site sur votre téléphone.", "Appuyez sur votre numéro."),
            proof_sentence="Sur votre téléphone, appuyez sur le numéro affiché sur votre site.",
            offer_label="Je corrige les coordonnées de votre site.",
        )

    @staticmethod
    def _year(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        year: str = str(data.get("year", ""))
        return LeadWording(
            subject="Le bas de page de votre site",
            title=("Le bas de votre site affiche encore ", f"« © {year} »", "."),
            seen_label=_TO_WATCH,
            seen_lead=f"Le bas de votre page d’accueil affiche « © {year} ».",
            seen_rest=(
                "Un visiteur en déduit que le site n’est plus tenu à jour, et se demande si l’entreprise travaille "
                "encore."
            ),
            changes=("Un site qui paraît à l’abandon fait perdre des demandes.", _QUICK_FIX),
            proof_steps=("Ouvrez votre site.", "Regardez tout en bas de la page d’accueil."),
            proof_sentence="Regardez tout en bas de votre page d’accueil.",
            offer_label=_TOUCHUP_OFFER,
        )

    @staticmethod
    def _mobile(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        return LeadWording(
            subject="Votre site sur téléphone",
            title=("Votre site ", "ne s’adapte pas aux téléphones", "."),
            seen_label=_TO_FIX,
            seen_lead="Votre page d’accueil n’est pas prévue pour les téléphones.",
            seen_rest="Elle s’y affiche en tout petit : il faut zoomer pour lire et pour appuyer sur un lien.",
            changes=(
                "Plus d’une visite sur deux se fait depuis un téléphone. Ces visiteurs repartent vite.",
                "Google classe moins bien les sites qui ne s’adaptent pas aux téléphones.",
            ),
            proof_steps=("Ouvrez votre site sur votre téléphone.", "Essayez de lire un texte sans zoomer."),
            proof_sentence="Ouvrez votre site sur votre téléphone.",
            offer_label="J’adapte votre site aux téléphones.",
        )

    @staticmethod
    def _search(state: PointState, data: dict[str, Any], domain: str) -> LeadWording:
        if data.get("variant") == "structured":
            seen_lead: str = "Il manque à votre site la fiche d’entreprise lue par Google et les IA."
            seen_rest: str = (
                "Cette fiche, invisible pour un visiteur, leur donne votre métier, votre adresse et vos horaires."
            )
        else:
            seen_lead = "Il manque à votre site la description que Google affiche sous son titre."
            seen_rest = "Sans elle, Google écrit lui-même ce texte, à partir de morceaux de la page."
        return LeadWording(
            subject="Votre site dans Google",
            title=("Google n’a pas ", "tout ce qu’il lui faut", " pour présenter votre site."),
            seen_label=_TO_WATCH,
            seen_lead=seen_lead,
            seen_rest=seen_rest,
            changes=(
                "Un texte clair sous votre nom donne envie de cliquer.",
                "Les assistants comme ChatGPT s’appuient sur ces informations pour citer une entreprise.",
            ),
            proof_steps=("Ouvrez Google.", f"Tapez : site:{domain} et lisez le texte sous votre titre."),
            proof_sentence=f"Dans Google, tapez « site:{domain} » et regardez le texte sous votre titre.",
            offer_label="Je rédige la présentation de votre site pour Google.",
        )


@dataclass(frozen=True)
class SeenHackSign:
    """
    What a hack point keeps of its leading sign, ready to be worded.

    Attributes:
        kind: The sign.
        seen: What was seen, in a line (a title, a link, an address); empty when nothing was kept.
        search_word: A word the browser's page search finds on the home page, None when there is none.
        domain: The site's address without « www. », for the checks the owner types.
        update_clause: What the cleaning comes with when the site's software has no security fixes any more.
    """

    kind: HackSignKind
    seen: str
    search_word: str | None
    domain: str
    update_clause: str

    @property
    def closes_the_way_in(self) -> str:
        """The end of an offer: finding where the hacker came in and closing it."""
        return f"je trouve par où le pirate est entré et je referme cet accès{self.update_clause}."


class HackSignWordings:
    """Words a hacked site's sign to its owner: each sign has its own finding and its own way to check it."""

    _SEEN_LABEL: ClassVar[str] = "À corriger sans attendre"
    _SOMEONE_ENTERED: ClassVar[str] = "Quelqu’un est entré dans votre site, sans votre accord, pour"
    _CAN_CHANGE_THE_REST: ClassVar[str] = "Celui qui a pu le faire peut aussi modifier le reste de votre site."
    _HE_CAN_COME_BACK: ClassVar[str] = (
        "Tant que l’accès du pirate reste ouvert, il peut revenir : remettre des liens, ajouter des pages, ou "
        "envoyer vos visiteurs vers d’autres sites."
    )
    _GOOGLE_NOTICES_HIDDEN_CONTENT: ClassVar[str] = (
        "Google repère ce qui est caché dans une page. Il peut écrire « Ce site a peut-être été piraté » sous "
        "votre nom, ou retirer votre site de ses résultats : vos clients ne vous trouveraient plus."
    )
    _GOOGLE_FILES_PAGES_UNDER_YOUR_NAME: ClassVar[str] = (
        "Google enregistre ces pages sous votre nom. Dans ses résultats, votre site peut apparaître avec des "
        "titres qui n’ont rien à voir avec votre activité, ou en disparaître : vos clients ne vous trouveraient "
        "plus."
    )
    _ASK_WHO_RUNS_THE_SITE: ClassVar[str] = "Transmettez cette page à la personne qui s’occupe de votre site"

    @classmethod
    def of(cls, data: dict[str, Any], domain: str, update_clause: str) -> LeadWording:
        """
        The wording of the sign that leads a hacked site.

        Args:
            data: What the hack point keeps of its leading sign: its kind, what was seen, a word to search.
            domain: The site's address without « www. », for the checks the owner types.
            update_clause: What the cleaning comes with when the site's software is left without security fixes.

        Returns:
            The wording, with what was seen filled in.
        """
        details: list[str] = [str(detail) for detail in data.get("details") or []]
        search_word: object = data.get("search_word")
        sign: SeenHackSign = SeenHackSign(
            kind=HackSignKind(str(data["sign"])),
            seen=details[0] if details else "",
            search_word=search_word if isinstance(search_word, str) and search_word else None,
            domain=domain,
            update_clause=update_clause,
        )
        wordings = {
            HackSignKind.OTHER_PAGE_FOR_GOOGLE: cls._pages_for_google,
            HackSignKind.GHOST_PAGE_FOR_GOOGLE: cls._pages_for_google,
            HackSignKind.SENT_ELSEWHERE_FROM_GOOGLE: cls._sent_elsewhere,
            HackSignKind.HIDDEN_LINKS: cls._hidden_in_the_home_page,
            HackSignKind.HIDDEN_TEXT: cls._hidden_in_the_home_page,
            HackSignKind.SPAM_POSTS: cls._spam_posts,
            HackSignKind.MINING_SCRIPT: cls._mining_script,
            HackSignKind.SIGNED_BY_HACKER: cls._signed_by_hacker,
            HackSignKind.SPAM_SITEMAPS: cls._spam_sitemaps,
        }
        return wordings[sign.kind](sign)

    @classmethod
    def _pages_for_google(cls, sign: SeenHackSign) -> LeadWording:
        return LeadWording(
            subject="Ce que Google voit de votre site",
            title=("Votre site montre ", "d’autres pages à Google", ". Ce n’est pas vous qui les avez mises."),
            seen_label=cls._SEEN_LABEL,
            seen_lead=(
                "Quand Google visite votre site, il ne reçoit pas votre page d’accueil mais une autre page : "
                f"« {sign.seen} »."
                if sign.kind == HackSignKind.OTHER_PAGE_FOR_GOOGLE
                else f"Votre site sert à Google des pages que vous n’avez jamais créées, par exemple « {sign.seen} »."
            ),
            seen_rest=(
                f"{cls._SOMEONE_ENTERED} y ajouter ces pages. Vous ne les voyez pas en ouvrant votre site comme "
                "d’habitude : elles sont faites pour Google."
            ),
            changes=(cls._GOOGLE_FILES_PAGES_UNDER_YOUR_NAME, cls._HE_CAN_COME_BACK),
            proof_steps=(
                "Ouvrez Google.",
                f"Dans la recherche, tapez « site:{sign.domain} ».",
                "Si des résultats ne parlent pas de votre activité, ils viennent de ces pages.",
            ),
            proof_sentence=(
                f"Dans Google, tapez « site:{sign.domain} » : si des résultats ne parlent pas de votre activité, ils "
                "viennent de ces pages."
            ),
            offer_label=(f"Je retire ces pages, {sign.closes_the_way_in} Je demande ensuite à Google de les oublier."),
        )

    @classmethod
    def _sent_elsewhere(cls, sign: SeenHackSign) -> LeadWording:
        return LeadWording(
            subject="Vos visiteurs envoyés vers un autre site",
            title=("Depuis Google, votre site ", "envoie vos visiteurs ailleurs", "."),
            seen_label=cls._SEEN_LABEL,
            seen_lead=(
                "Un visiteur qui trouve votre site dans Google, sur son téléphone, arrive sur un autre site : "
                f"{sign.seen}."
            ),
            seen_rest=(
                f"{cls._SOMEONE_ENTERED} y ajouter ce renvoi. En tapant vous-même l’adresse de votre site, vous ne "
                "le voyez pas."
            ),
            changes=("Les clients qui vous cherchent dans Google n’arrivent plus chez vous.", cls._HE_CAN_COME_BACK),
            proof_steps=(
                "Sur un téléphone, cherchez le nom de votre entreprise dans Google.",
                "Appuyez sur le lien de votre site.",
                "Regardez l’adresse de la page qui s’ouvre : ce n’est pas la vôtre.",
            ),
            proof_sentence=(
                "Sur un téléphone, cherchez votre entreprise dans Google et appuyez sur le lien de votre site : la "
                "page qui s’ouvre n’est pas la vôtre."
            ),
            offer_label=f"Je retire ce renvoi, {sign.closes_the_way_in}",
        )

    @classmethod
    def _hidden_in_the_home_page(cls, sign: SeenHackSign) -> LeadWording:
        hides_links: bool = sign.kind == HackSignKind.HIDDEN_LINKS
        hidden: str = "des liens cachés" if hides_links else "un texte caché"
        put_there: str = "les y mettre" if hides_links else "l’y mettre"
        proof_steps, proof_sentence = cls._page_search_proof(sign.search_word, "le bloc caché")
        return LeadWording(
            subject=f"{hidden.capitalize()} sur votre site",
            title=("Votre site contient ", hidden, ". Ce n’est pas vous qui l’avez voulu."),
            seen_label=cls._SEEN_LABEL,
            seen_lead=(
                "Votre page d’accueil contient des liens cachés vers des sites qui n’ont rien à voir avec votre "
                "activité."
                if hides_links
                else "Votre page d’accueil contient un texte caché qui n’a rien à voir avec votre activité."
            ),
            seen_rest=f"{cls._SOMEONE_ENTERED} {put_there}. {cls._CAN_CHANGE_THE_REST}",
            changes=(cls._GOOGLE_NOTICES_HIDDEN_CONTENT, cls._HE_CAN_COME_BACK),
            proof_steps=proof_steps,
            proof_sentence=proof_sentence,
            offer_label=(
                f"Je retire ce qui est caché, {sign.closes_the_way_in} Google n’a plus de raison de signaler votre "
                "site."
            ),
        )

    @classmethod
    def _spam_posts(cls, sign: SeenHackSign) -> LeadWording:
        post_title, _, post_address = sign.seen.partition(" → ")
        return LeadWording(
            subject="Des articles que vous n’avez pas écrits sur votre site",
            title=("Votre site publie ", "des articles qui ne sont pas de vous", "."),
            seen_label=cls._SEEN_LABEL,
            seen_lead=f"Votre site publie des articles que vous n’avez pas écrits, par exemple {post_title}.",
            seen_rest=f"{cls._SOMEONE_ENTERED} les publier. {cls._CAN_CHANGE_THE_REST}",
            changes=(
                "Google lit ces articles et les range sous votre nom. Votre site peut perdre sa place dans les "
                "résultats, ou y apparaître avec ces titres.",
                cls._HE_CAN_COME_BACK,
            ),
            proof_steps=(
                f"Ouvrez cette adresse : {post_address}",
                "La page est sur votre site, et ce n’est pas vous qui l’avez écrite.",
            ),
            proof_sentence=(
                f"Ouvrez {post_address} : la page est sur votre site, et ce n’est pas vous qui l’avez écrite."
            ),
            offer_label=f"Je retire ces articles, {sign.closes_the_way_in}",
        )

    @classmethod
    def _mining_script(cls, sign: SeenHackSign) -> LeadWording:
        loaded_from: str = f", chargé depuis {sign.seen}" if sign.seen else ""
        return LeadWording(
            subject="Un programme caché sur votre site",
            title=("Votre site fait tourner ", "un programme caché", ". Ce n’est pas vous qui l’avez mis."),
            seen_label=cls._SEEN_LABEL,
            seen_lead=(
                "Votre page d’accueil charge un programme qui fait travailler l’ordinateur de vos visiteurs pour "
                "fabriquer de la cryptomonnaie."
            ),
            seen_rest=f"{cls._SOMEONE_ENTERED} l’y mettre. {cls._CAN_CHANGE_THE_REST}",
            changes=(
                "Pendant qu’un visiteur lit votre page, son ordinateur ou son téléphone chauffe et ralentit. Les "
                "antivirus et Google signalent les sites qui font cela.",
                cls._HE_CAN_COME_BACK,
            ),
            proof_steps=(
                f"{cls._ASK_WHO_RUNS_THE_SITE} : elle retrouvera ce programme dans le code de la page "
                f"d’accueil{loaded_from}.",
            ),
            proof_sentence=(
                "La personne qui s’occupe de votre site retrouvera ce programme dans le code de la page "
                f"d’accueil{loaded_from}."
            ),
            offer_label=f"Je retire ce programme, {sign.closes_the_way_in}",
        )

    @classmethod
    def _signed_by_hacker(cls, sign: SeenHackSign) -> LeadWording:
        proof_steps, proof_sentence = cls._page_search_proof(sign.search_word, "cette signature")
        return LeadWording(
            subject="Votre site porte la signature d’un pirate",
            title=("Votre site porte ", "la signature d’un pirate", "."),
            seen_label=cls._SEEN_LABEL,
            seen_lead=f"Votre page d’accueil affiche {sign.seen}.",
            seen_rest=f"{cls._SOMEONE_ENTERED} le signer. {cls._CAN_CHANGE_THE_REST}",
            changes=(
                "Un visiteur qui lit cela ne vous fait plus confiance, et Google peut signaler votre site.",
                cls._HE_CAN_COME_BACK,
            ),
            proof_steps=proof_steps,
            proof_sentence=proof_sentence,
            offer_label=f"Je retire cette signature, {sign.closes_the_way_in}",
        )

    @classmethod
    def _spam_sitemaps(cls, sign: SeenHackSign) -> LeadWording:
        return LeadWording(
            subject="Des traces de piratage sur votre site",
            title=("Votre site garde ", "les traces d’un piratage", "."),
            seen_label=cls._SEEN_LABEL,
            seen_lead=(
                f"Un fichier de votre site, robots.txt, annonce à Google {sign.seen or 'des plans de site'} que vous "
                "n’avez pas créés."
            ),
            seen_rest=(
                "Ces lignes sont la marque d’un piratage connu, qui ajoute à un site des milliers de pages de "
                f"vente. {cls._SOMEONE_ENTERED} les écrire."
            ),
            changes=(
                "Google suit ces lignes pour chercher ces pages sous votre nom. Votre site peut perdre sa place "
                "dans les résultats.",
                cls._HE_CAN_COME_BACK,
            ),
            proof_steps=(
                f"Ouvrez cette adresse : {sign.domain}/robots.txt",
                "Les lignes qui commencent par « Sitemap » et finissent par un numéro ne viennent pas de vous.",
            ),
            proof_sentence=(
                f"Ouvrez {sign.domain}/robots.txt : les lignes « Sitemap » qui finissent par un numéro ne viennent "
                "pas de vous."
            ),
            offer_label=(
                "Je retire ces lignes, je vérifie que le pirate n’a rien laissé d’autre et je referme son "
                f"accès{sign.update_clause}."
            ),
        )

    @classmethod
    def _page_search_proof(cls, search_word: str | None, hidden_thing: str) -> tuple[tuple[str, ...], str]:
        """How the owner finds a hidden thing himself: with his browser's page search, else through who runs the site."""
        if search_word is not None:
            return (
                (
                    "Sur un ordinateur, ouvrez votre site.",
                    "Appuyez en même temps sur les touches Ctrl et F (⌘ et F sur un Mac), puis tapez "
                    f"« {search_word} ».",
                    "Votre navigateur compte des résultats que vous n’avez jamais écrits.",
                ),
                f"Sur un ordinateur, ouvrez votre site, appuyez sur Ctrl et F, puis tapez « {search_word} » : votre "
                "navigateur le trouve alors que vous ne l’avez jamais écrit.",
            )
        return (
            (f"{cls._ASK_WHO_RUNS_THE_SITE} : elle retrouvera {hidden_thing} dans le code de la page d’accueil.",),
            f"La personne qui s’occupe de votre site retrouvera {hidden_thing} dans le code de la page d’accueil.",
        )
