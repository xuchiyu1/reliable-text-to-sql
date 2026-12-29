# Build docs/metric_tags.tsv: one line per metric tag that exists in latest_facts, with SEC's own label and
# description (tag.txt) and how many companies use it. Run again after loading new SEC packages.
# Usage: python src/build_metric_index.py
import csv

from db import run_sql
from load_data import RAWS

OUT = "docs/metric_tags.tsv"


def main():
    counts = dict(run_sql("SELECT tag, COUNT(DISTINCT cik) FROM latest_facts GROUP BY tag"))
    texts = {}
    for raw in RAWS:                                   # oldest first, so the newest description wins
        with open(f"{raw}/tag.txt", encoding="utf-8") as f:
            for row in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
                if row["tag"] in counts:
                    texts[row["tag"]] = (row["tlabel"], row["doc"])
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(["tag", "companies", "label", "doc"])
        for tag in sorted(counts):
            label, doc = texts.get(tag, ("", ""))
            writer.writerow([tag, counts[tag], label, doc])
    print(f"{OUT}: {len(counts)} tags, {sum(1 for t in counts if t not in texts)} without a description")


if __name__ == "__main__":
    main()
