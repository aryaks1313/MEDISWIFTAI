"""Search a small set of sourced product labels, separate from orderable stock."""

from dataclasses import asdict, dataclass
import re

from backend.services.local_catalogue import rank_catalogue_candidates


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


def search_medicine_labels(question):
    text = question.casefold()
    queries = [re.findall(r"\w+", part) for part in re.split(r"\bor\b", text)]
    term_groups = [set(tokens) - QUERY_WORDS for tokens in queries]
    known_terms = {keyword for label in LABELS for keyword in label.keywords}
    if not all(terms and terms <= known_terms for terms in term_groups):
        return {"matches": [], "source": "no_match"}
    candidates = [
        {"id": index, "name": label.name, "generic_name": label.active_ingredient,
         "uses": label.uses}
        for index, label in enumerate(LABELS) if any(matches_label(terms, label) for terms in term_groups)
    ]
    if not candidates:
        return {"matches": [], "source": "no_match"}

    # Only recognized search terms reach the local model. Return curated facts
    # directly from the label records, regardless of what the model generates.
    query = " or ".join(" ".join(token for token in tokens if token in terms)
                        for tokens, terms in zip(queries, term_groups))
    ranked, source = rank_catalogue_candidates(
        query,
        candidates,
        fields=("id", "name", "generic_name", "uses"),
        matching_rule="Rank references by relevance to the search terms in the listed product names and labeled uses.",
    )
    matches = []
    for item in ranked:
        record = asdict(LABELS[item["id"]])
        del record["keywords"]
        matches.append(record)
    return {"matches": matches, "source": "ollama" if source == "ollama" else "label_lookup"}
