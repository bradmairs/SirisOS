"""How thirsty common house and garden plants are, so a cycle doesn't rest on a photo's guess alone.

Matched on whole words in the common or botanical name. The first line that matches wins, so the particular ones
("lucky bamboo", "peace lily") come before the general. A plant that isn't here takes SirisAI's reading, or the one
you pick.
"""

from __future__ import annotations

import re

# names: (thirst, light)
KNOWN: tuple[tuple[str, str, str], ...] = (
    ("christmas cactus|zygocactus|schlumbergera|rhipsalis", "medium", "Bright, out of direct sun"),
    ("string of pearls|curio|senecio rowleyanus|chain of hearts|ceropegia", "dry", "Bright, with some sun"),
    ("cactus|cacti|echinocactus|opuntia|mammillaria|succulent|echeveria|haworthia|haworthiopsis|sempervivum|sedum|aloe|agave|lithops|euphorbia|crassula|jade plant|kalanchoe", "dry", "Bright, with some sun"),
    ("snake plant|mother in laws tongue|sansevieria|dracaena trifasciata|zz plant|zanzibar gem|zamioculcas|cast iron plant|aspidistra|ponytail palm|beaucarnea|yucca", "low", "Copes with low light"),
    ("hoya|wax flower", "low", "Bright, indirect"),
    ("lucky bamboo|dracaena sanderiana|papyrus|cyperus", "high", "Bright, indirect"),
    ("peace lily|spathiphyllum", "high", "Medium, out of direct sun"),
    ("maidenhair|adiantum|boston fern|nephrolepis|birds nest fern|asplenium|fern", "high", "Shade or soft light"),
    ("calathea|goeppertia|maranta|prayer plant|stromanthe|fittonia|nerve plant", "high", "Medium, out of direct sun"),
    ("basil|ocimum|mint|mentha|parsley|petroselinum|coriander|chives|lettuce|spinach|rocket", "high", "Morning sun"),
    ("tomato|capsicum|chilli|cucumber|zucchini|strawberry|strawberries|bean|beans|pea|peas", "high", "Full sun"),
    ("hydrangea|gardenia|fuchsia|impatiens|petunia|begonia", "high", "Morning sun or part shade"),
    ("rosemary|salvia rosmarinus|lavender|lavandula|thyme|thymus|sage|oregano|origanum|bougainvillea|olive|olea|geranium|pelargonium", "low", "Full sun"),
    ("grevillea|banksia|callistemon|bottlebrush|westringia|kangaroo paw|anigozanthos|lomandra|dianella|correa|eucalyptus|wattle|acacia|leucadendron|protea", "low", "Full sun"),
    ("lemon|lime|orange|mandarin|citrus|rose|rosa|camellia|azalea|magnolia|blueberry", "medium", "Full to part sun"),
    ("monstera|swiss cheese|philodendron|pothos|devils ivy|epipremnum|scindapsus|syngonium|arrowhead|anthurium|aglaonema|chinese evergreen|dieffenbachia|dumb cane", "medium", "Bright, indirect"),
    ("fiddle leaf|ficus|rubber plant|weeping fig|umbrella tree|schefflera|dracaena|happy plant|croton|codiaeum|bird of paradise|strelitzia|money tree|pachira", "medium", "Bright, indirect"),
    ("spider plant|chlorophytum|pilea|peperomia|tradescantia|wandering dude|ivy|hedera|african violet|saintpaulia|oxalis", "medium", "Bright, indirect"),
    ("orchid|phalaenopsis|cymbidium|dendrobium", "low", "Bright, indirect"),
    ("palm|kentia|howea|parlour palm|chamaedorea|areca|dypsis|bamboo", "medium", "Bright, indirect"),
)
_COMPILED = tuple((re.compile(rf"\b(?:{names})\b"), thirst, light) for names, thirst, light in KNOWN)


def plain(text: str) -> str:
    return " ".join(re.sub(r"[^a-z ]+", " ", re.sub(r"['’]", "", text.lower())).split())


def look_up(*names: str | None) -> dict[str, str] | None:
    """{thirst, light} for a plant's names, the botanical one first, or None when it isn't here."""
    for name in names:
        words = plain(name or "")
        for pattern, thirst, light in _COMPILED if words else ():
            if pattern.search(words):
                return {"thirst": thirst, "light": light}
    return None
