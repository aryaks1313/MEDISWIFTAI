import json
import logging
import os
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


def catalogue_candidates(typed_names, catalogue):
    normalized = " ".join(re.findall(r"\w+", typed_names.casefold()))
    candidates = []
    for item in catalogue:
        for field in ("name", "generic_name", "brand_name"):
            term = " ".join(re.findall(r"\w+", (item[field] or "").casefold()))
            if term and f" {term} " in f" {normalized} ":
                candidates.append(item)
                break
    return candidates


def rank_catalogue_candidates(
    typed_names,
    candidates,
    *,
    fields=("id", "name", "brand_name", "strength", "dosage_form"),
    matching_rule="Rank catalogue entries by how literally their name, brand, strength and form match the supplied text.",
):
    """The local model can rank literal matches, without adding or dropping any."""
    model = os.getenv("MEDISWIFT_OLLAMA_MODEL")
    if not model or not candidates:
        return candidates, "local_text_match"

    messages = [
        {"role": "system", "content": (
            f'{matching_rule} Return {{"ids": [integer IDs]}} in descending order. '
            'Never provide medical advice, recommend substitutes, or invent records.'
        )},
        {"role": "user", "content": json.dumps({
            "typed_names": typed_names,
            "catalogue": [{key: item[key] for key in fields} for item in candidates[:20]],
        })},
    ]
    try:
        ranks = ollama_json(model, messages, max_tokens=256)["ids"]
        if not isinstance(ranks, list):
            raise ValueError("Invalid catalogue ranking")
        positions = {item_id: position for position, item_id in enumerate(ranks) if type(item_id) is int}
        if not positions.keys() & {item["id"] for item in candidates[:20]}:
            raise ValueError("No matching catalogue IDs in the ranking")
        return sorted(candidates, key=lambda item: positions.get(item["id"], len(ranks))), "ollama"
    except (URLError, TimeoutError, ValueError, TypeError, KeyError):
        logger.info("Local catalogue ranking unavailable; using literal matches")
        return candidates, "local_text_match"


def ollama_json(model, messages, *, max_tokens, schema=None):
    request = Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps({
            "model": model,
            "stream": False,
            "format": schema or "json",
            "options": {"temperature": 0, "num_predict": max_tokens},
            "messages": messages,
        }).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=20) as response:
        result = json.load(response)
    return json.loads(result["message"]["content"])
