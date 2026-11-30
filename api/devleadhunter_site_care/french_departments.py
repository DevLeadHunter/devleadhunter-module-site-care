"""The départements of mainland France and Corsica, the zones a search on the open map is cut into."""

from __future__ import annotations

from typing import ClassVar


class FrenchDepartments:
    """
    Names the French départements a search on the open map goes through.

    ``NEAREST_TO_RENNES_FIRST`` is the order the nightly search follows: every département once, by the distance
    of its main town to Rennes, where the module's first owner works.
    """

    COUNTRY_CODE: ClassVar[str] = "FR"
    NAMES: ClassVar[dict[str, str]] = {
        "01": "Ain",
        "02": "Aisne",
        "03": "Allier",
        "04": "Alpes-de-Haute-Provence",
        "05": "Hautes-Alpes",
        "06": "Alpes-Maritimes",
        "07": "Ardèche",
        "08": "Ardennes",
        "09": "Ariège",
        "10": "Aube",
        "11": "Aude",
        "12": "Aveyron",
        "13": "Bouches-du-Rhône",
        "14": "Calvados",
        "15": "Cantal",
        "16": "Charente",
        "17": "Charente-Maritime",
        "18": "Cher",
        "19": "Corrèze",
        "2A": "Corse-du-Sud",
        "2B": "Haute-Corse",
        "21": "Côte-d’Or",
        "22": "Côtes-d’Armor",
        "23": "Creuse",
        "24": "Dordogne",
        "25": "Doubs",
        "26": "Drôme",
        "27": "Eure",
        "28": "Eure-et-Loir",
        "29": "Finistère",
        "30": "Gard",
        "31": "Haute-Garonne",
        "32": "Gers",
        "33": "Gironde",
        "34": "Hérault",
        "35": "Ille-et-Vilaine",
        "36": "Indre",
        "37": "Indre-et-Loire",
        "38": "Isère",
        "39": "Jura",
        "40": "Landes",
        "41": "Loir-et-Cher",
        "42": "Loire",
        "43": "Haute-Loire",
        "44": "Loire-Atlantique",
        "45": "Loiret",
        "46": "Lot",
        "47": "Lot-et-Garonne",
        "48": "Lozère",
        "49": "Maine-et-Loire",
        "50": "Manche",
        "51": "Marne",
        "52": "Haute-Marne",
        "53": "Mayenne",
        "54": "Meurthe-et-Moselle",
        "55": "Meuse",
        "56": "Morbihan",
        "57": "Moselle",
        "58": "Nièvre",
        "59": "Nord",
        "60": "Oise",
        "61": "Orne",
        "62": "Pas-de-Calais",
        "63": "Puy-de-Dôme",
        "64": "Pyrénées-Atlantiques",
        "65": "Hautes-Pyrénées",
        "66": "Pyrénées-Orientales",
        "67": "Bas-Rhin",
        "68": "Haut-Rhin",
        "69": "Rhône",
        "70": "Haute-Saône",
        "71": "Saône-et-Loire",
        "72": "Sarthe",
        "73": "Savoie",
        "74": "Haute-Savoie",
        "75": "Paris",
        "76": "Seine-Maritime",
        "77": "Seine-et-Marne",
        "78": "Yvelines",
        "79": "Deux-Sèvres",
        "80": "Somme",
        "81": "Tarn",
        "82": "Tarn-et-Garonne",
        "83": "Var",
        "84": "Vaucluse",
        "85": "Vendée",
        "86": "Vienne",
        "87": "Haute-Vienne",
        "88": "Vosges",
        "89": "Yonne",
        "90": "Territoire de Belfort",
        "91": "Essonne",
        "92": "Hauts-de-Seine",
        "93": "Seine-Saint-Denis",
        "94": "Val-de-Marne",
        "95": "Val-d’Oise",
    }
    # The open map cuts the Rhône in two since Lyon became its own territory: both halves make the département.
    _OPEN_MAP_CODES: ClassVar[dict[str, tuple[str, ...]]] = {"69": ("69D", "69M")}
    NEAREST_TO_RENNES_FIRST: ClassVar[tuple[str, ...]] = (
        "35", "53", "22", "56", "44", "49", "50", "61", "72", "14", "85", "29",
        "37", "79", "17", "86", "27", "41", "28", "76", "45", "78", "36", "95",
        "92", "16", "75", "91", "60", "94", "93", "77", "18", "87", "23", "80",
        "33", "24", "58", "89", "62", "19", "03", "02", "10", "59", "63", "51",
        "47", "46", "15", "40", "08", "52", "55", "21", "82", "32", "12", "71",
        "64", "43", "42", "81", "31", "69", "65", "48", "01", "39", "54", "25",
        "70", "57", "88", "07", "26", "09", "11", "90", "74", "73", "38", "34",
        "30", "68", "84", "67", "66", "05", "04", "13", "83", "06", "2B", "2A",
    )  # fmt: skip

    @classmethod
    def label_of(cls, code: str) -> str:
        """
        A département as the dashboard writes it.

        Args:
            code: Its code (« 35 », « 2A »).

        Returns:
            « Ille-et-Vilaine (35) », or the code alone when it is unknown.
        """
        name: str | None = cls.NAMES.get(code)
        return f"{name} ({code})" if name else code

    @classmethod
    def open_map_codes_of(cls, code: str) -> tuple[str, ...]:
        """
        The codes the open map knows a département's territory under.

        Args:
            code: The département's code.

        Returns:
            Its code, or the codes of its parts when the map splits it.
        """
        return cls._OPEN_MAP_CODES.get(code, (code,))
