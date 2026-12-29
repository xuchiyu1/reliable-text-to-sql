# Metric search: find the metric tags that fit a question. The SEC data has hundreds of tags and companies
# may report the same metric under different ones, so the model can't know which tags to use from the prompt alone.
# This is keyword search (BM25): a tag scores higher when it shares rare words with the question.
# It needs no database, no API and no extra package, so it can be tested in CI.
import csv
import math
import re
from collections import Counter

INDEX_FILE = "docs/metric_tags.tsv"      # built by build_metric_index.py
K1, B = 1.5, 0.75                        # the usual BM25 constants: repeat-word limit, length correction
STOP = set("a an and are at by did do for from had has have how in is it its of on or that the this to was were "
           "what which who with much many most company companies quarter ended year months first nine".split())


def split_name(text):
    """InventoryNet -> Inventory Net"""
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", text)


def words(text):
    """Lower-case words. CamelCase is split first (InventoryNet -> inventory net) and a plural s is dropped."""
    found = re.findall(r"[a-z]+", split_name(text).lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in found if w not in STOP and len(w) > 1]


def load_index(path=INDEX_FILE):
    with open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for row in rows:
        row["companies"] = int(row["companies"])
        # the tag name and label say what the metric IS, the description mentions many related things: count them 3x
        row["words"] = Counter(words(row["tag"]) * 3 + words(row["label"]) * 3 + words(row["doc"]))
    return rows


INDEX = []

def search(question, k=10):
    """The k best tags for a question, best first. Ties go to the tag that more companies use."""
    if not INDEX:
        INDEX.extend(load_index())
    n = len(INDEX)
    average = sum(sum(r["words"].values()) for r in INDEX) / n
    query = set(words(question))
    found_in = {w: sum(w in r["words"] for r in INDEX) for w in query}
    def score(row):
        length = sum(row["words"].values())
        total = 0
        for w in query:
            tf = row["words"][w]
            if tf:
                idf = math.log(1 + (n - found_in[w] + 0.5) / (found_in[w] + 0.5))      # rare word = higher weight
                total += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * length / average))
        return total
    scored = [(score(r), r["companies"], r) for r in INDEX]
    scored = [s for s in scored if s[0] > 0]
    scored.sort(key=lambda s: (-s[0], -s[1], s[2]["tag"]))
    return [r for _, _, r in scored[:k]]


def alternate(first, second, k=10):
    """Combine two result lists by taking turns: 1st of each, 2nd of each, ... without repeats."""
    merged = {}
    for i in range(max(len(first), len(second))):
        for ranking in (first, second):
            if i < len(ranking):
                merged.setdefault(ranking[i]["tag"], ranking[i])
    return list(merged.values())[:k]


HINT = """Metric tags in this database that may fit the question (tag | companies using it | label):
{lines}
Companies may report the same metric under different tags. To compare companies, use tag IN (...) with every tag \
above that means the metric asked for. Ignore tags that mean something else."""
MAY_MISS = " The list comes from a search and can miss the right tag: if none fits, use the tag you would use without it."


def hint(question, mode, k=15):
    """Text added to the question. mode: "keyword" = the k best tags, "hybrid" = keyword + vector search (twice as
    many tags, it needs the downloaded model), "all" = every tag (the simple baseline)."""
    if mode == "keyword":
        rows = search(question, k)
    elif mode == "hybrid":
        import vectors                       # only here, so the other modes run without the model
        rows = vectors.hybrid(question, 2 * k)
    elif mode == "all":
        rows = INDEX or load_index()
    else:
        raise ValueError(f"unknown METRIC_SEARCH: {mode}")
    text = HINT.format(lines="\n".join(f"- {r['tag']} | {r['companies']} | {r['label']}" for r in rows))
    return text if mode == "all" else text + MAY_MISS
