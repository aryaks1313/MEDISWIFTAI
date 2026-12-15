"""Search a small set of sourced product labels, separate from orderable stock."""

from dataclasses import dataclass
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import UUID

from backend.services.local_catalogue import ollama_json


@dataclass(frozen=True)
class ProductLabel:
    name: str
    active_ingredient: str
    display_name: str
    uses: str
    source_url: str
    keywords: tuple[str, ...]


LABELS = (
    ProductLabel(
        "Tylenol Regular Strength 325 mg tablet",
        "Acetaminophen",
        "Paracetamol (acetaminophen)",
        "Temporarily relieves minor aches and pains and reduces fever.",
        "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=1622f694-4d63-4c56-8737-fae31f0ecfb7",
        ("tylenol", "regular", "strength", "acetaminophen", "paracetamol", "325", "fever", "temperature",
         "minor", "pain", "pains", "ache", "aches", "headache", "headaches", "toothache", "toothaches"),
    ),
    ProductLabel(
        "Claritin 10 mg tablet",
        "Loratadine",
        "Loratadine (Claritin)",
        "Temporarily relieves allergy symptoms such as sneezing, a runny nose, and itchy or watery eyes.",
        "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=acf2d393-53d7-062f-e053-2995a90a0d60",
        ("claritin", "loratadine", "10", "hay", "fever", "allergy", "allergies", "sneeze", "sneezing",
         "runny", "nose", "itchy", "watery", "eye", "eyes"),
    ),
    ProductLabel(
        "Metformin hydrochloride tablets",
        "Metformin",
        "Metformin",
        "Metformin helps manage blood sugar in type 2 diabetes alongside diet and exercise.",
        "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=286d959a-51cb-4dbd-a3e8-1ea2f00b54c7",
        ("metformin", "hydrochloride", "type", "2", "diabetes"),
    ),
    ProductLabel(
        "Advil 200 mg coated tablets",
        "Ibuprofen",
        "Ibuprofen (Advil)",
        "Ibuprofen temporarily relieves minor pain and reduces fever.",
        "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=3ca752d8-957c-21b4-e063-6294a90a5285",
        ("ibuprofen", "advil", "200", "minor", "pain", "fever", "headache", "toothache"),
    ),
    ProductLabel(
        "Lipitor (atorvastatin calcium tablets)",
        "Atorvastatin",
        "Atorvastatin (Lipitor)",
        "Atorvastatin is used with diet to lower LDL cholesterol in people with certain lipid disorders.",
        "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=a60cc18b-0631-4cf0-b021-9f52224ece65",
        ("atorvastatin", "lipitor", "calcium", "ldl", "cholesterol"),
    ),
)

QUERY_WORDS = frozenset(
    "a an and about are can do does for from give general help information is label labeled "
    "labelled list listed me medicine medicines mg of on or product products relief relieve relieves "
    "purpose reduce reduces search show symptoms tablet tablets tell the to usage use used uses what which with".split()
)


def matches_label(terms, label):
    if label.active_ingredient == "Loratadine" and terms & {"fever", "hay"}:
        # "Hay fever" is a label term. Fever on its own is a different use.
        if not {"hay", "fever"} <= terms:
            return False
    return bool(terms) and terms <= set(label.keywords)


def bundled_labels(question):
    groups = [set(re.findall(r"\w+", part)) - QUERY_WORDS
              for part in re.split(r"\bor\b", question.casefold())]
    known_terms = {keyword for label in LABELS for keyword in label.keywords}
    if not all(terms and terms <= known_terms for terms in groups):
        return []
    return [label for label in LABELS if any(matches_label(terms, label) for terms in groups)]


def medicine_name(question):
    """Accept a short name or a general-use question containing that name."""
    text = question.strip().casefold().rstrip("?.!").strip()
    text = re.sub(r"^what (?:is|are) (.+?) (?:used for|for)$", r"\1", text)
    text = re.sub(r"^(?:what (?:is|are) the )?(?:uses?|usage|purpose) of ", "", text)
    if not re.fullmatch(r"[a-z][a-z0-9-]*(?: [a-z0-9][a-z0-9-]*){0,4}", text):
        return None
    if set(text.split()) & (QUERY_WORDS | {"i", "my", "take", "dose", "side", "effects", "how", "much", "pregnant"}):
        return None
    return text


def fetch_us_label(name):
    # Search with openFDA's quoted terms, then confirm an exact name locally.
    search = f'(openfda.brand_name:"{name}" OR openfda.generic_name:"{name}" OR openfda.substance_name:"{name}")'
    params = urlencode({"search": search, "limit": 20, "sort": "effective_time:desc"})
    try:
        with urlopen(f"https://api.fda.gov/drug/label.json?{params}", timeout=8) as response:
            records = json.load(response).get("results", [])
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    for record in records:
        info = record.get("openfda", {})
        brands = info.get("brand_name", [])
        ingredients = info.get("generic_name", [])
        substances = info.get("substance_name", [])
        names = brands + ingredients + (substances if len(substances) == 1 else [])
        if name not in {text.casefold().strip() for text in names}:
            continue
        if not set(info.get("product_type", [])) & {"HUMAN PRESCRIPTION DRUG", "HUMAN OTC DRUG"}:
            continue
        if any("UNAPPROVED" in value.upper() or "HOMEOPATHIC" in value.upper()
               for value in info.get("marketing_category", [])):
            continue
        sections = record.get("indications_and_usage") or record.get("purpose")
        if not sections or not record.get("set_id"):
            continue
        try:
            identifier = UUID(record["set_id"])
        except ValueError:
            continue
        label_name = (brands or ingredients)[0]
        evidence = " ".join(sections[0].split())
        evidence = re.sub(r"^uses?\s*[:.]?\s+(?=temporarily|treats|relieves|reduces)", "", evidence, flags=re.I)
        if evidence:
            evidence = evidence[0].upper() + evidence[1:]
            if evidence[-1] not in ".!?":
                evidence += "."
            return ProductLabel(label_name, (ingredients or [label_name])[0], label_name, evidence,
                                f"https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid={identifier}", ())
    return None


def short_excerpts(text):
    # Only accept complete source sentences. Do not truncate an indication
    # mid-sentence or allow the model to drop its qualifying words.
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    return [
        sentence for sentence in sentences
        if 12 <= len(sentence) <= 200 and sentence.endswith(".")
        and not re.search(r"^(?:take|apply|swallow|inject)\b|\b(?:dosage|\d+\s*(?:mg|ml)|times daily)\b", sentence, re.I)
    ][:12]


def generate_use(label):
    candidates = short_excerpts(label.uses)
    fallback = label.uses if len(label.uses) <= 200 else "Open the source label to read the full indications."
    if not candidates:
        return fallback, False
    model = os.getenv("MEDISWIFT_OLLAMA_MODEL") or "qwen2.5:3b"
    messages = [
        {"role": "system", "content": (
            'Write a one-sentence answer about what the product is used for. '
            'Return a JSON object with key "answer". Copy exactly one complete sentence from the available '
            'source sentences. Keep all qualifications. If none states a general use, return an empty answer. '
            'Do not provide dose, directions, or advice.'
        )},
        {"role": "user", "content": json.dumps({"product": label.name, "source_sentences": candidates})},
    ]
    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string", "enum": [*candidates, ""]}},
        "required": ["answer"],
        "additionalProperties": False,
    }
    try:
        answer = ollama_json(model, messages, max_tokens=160, schema=schema)["answer"]
    except (URLError, TimeoutError, ValueError, TypeError, KeyError):
        return fallback, False
    if not isinstance(answer, str) or answer.strip() not in candidates:
        return fallback, False
    return answer.strip(), True


def search_medicine_labels(question):
    labels = bundled_labels(question)
    if not labels:
        name = medicine_name(question)
        if name:
            try:
                label = fetch_us_label(name)
            except (URLError, TimeoutError, ValueError):
                return {"matches": [], "source": "reference_unavailable"}
            if label:
                labels = [label]
    if not labels:
        return {"matches": [], "source": "no_match"}

    matches = []
    for label in labels:
        answer, generated = generate_use(label)
        matches.append({
            "name": label.name,
            "active_ingredient": label.active_ingredient,
            "display_name": label.display_name,
            "uses": answer,
            "source_url": label.source_url,
            "source": "ollama" if generated else "label_lookup",
        })
    source = "ollama" if all(item["source"] == "ollama" for item in matches) else "label_lookup"
    return {"matches": matches, "source": source}
