"""
ml_baseline.py - a traditional ML baseline for the blind personality test.

Question: can the seven personalities be told apart from surface language alone
(word and character patterns), without an LLM interpreting their motivations?

Input:  a log from blind_role_test.py (logs/blind_role_test_<time>.json).
        Each row holds one contestant's six anonymized lines, one per scenario.
Model:  TF-IDF features (word unigrams + character 3-5 grams), then two classic
        classifiers, written in plain Python so nothing new needs installing:
          - nearest centroid (cosine similarity to each personality's average)
          - multinomial Naive Bayes
Split:  leave-one-scenario-out. Train on five scenarios, test on the sixth,
        rotate through all six. A test line's scenario is never seen in training,
        so the model can't just memorize what each character says in that scenario.

Run:    python ml_baseline.py logs/blind_role_test_<time>.json
        python ml_baseline.py logs/<file>.json --version +fields --output logs/ml_baseline.json
Prints accuracy against the 1-in-7 chance rate with an exact binomial p-value,
a confusion matrix, and the most telling words for each personality.
"""

import argparse
import json
import math
import re
from collections import Counter, defaultdict

CHANCE = 1 / 7
WORD = re.compile(r"[a-z']+")


# ---------- data ----------

def load_examples(rows, version):
    """[(role, scenario, trial, line)] for one version of the profiles. Uses the masked
    lines (names hidden) so a character saying its own name can't give it away."""
    examples = []
    for row in rows:
        if row.get("version") != version or "situation" in row:  # skip rejudge rows
            continue
        lines = row.get("masked_lines") or row.get("lines") or []
        for scenario, line in enumerate(lines, start=1):
            if isinstance(line, str) and line.strip():
                examples.append((row["role"], scenario, row.get("trial", 1), line.strip()))
    return examples


# ---------- features ----------

def tokens(line):
    text = line.lower()
    words = ["w:" + w for w in WORD.findall(text)]
    padded = f" {re.sub(r'\s+', ' ', text)} "
    chars = ["c:" + padded[i:i + n] for n in (3, 4, 5) for i in range(len(padded) - n + 1)]
    return words + chars


def fit_idf(docs):
    df = Counter()
    for doc in docs:
        df.update(set(doc))
    total = len(docs)
    return {term: math.log((1 + total) / (1 + count)) + 1 for term, count in df.items()}


def tfidf(doc, idf):
    counts = Counter(t for t in doc if t in idf)
    vector = {t: (1 + math.log(c)) * idf[t] for t, c in counts.items()}
    norm = math.sqrt(sum(v * v for v in vector.values())) or 1.0
    return {t: v / norm for t, v in vector.items()}


def cosine(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(t, 0.0) for t, v in a.items())


# ---------- classifiers ----------

def nearest_centroid(train, test_docs, roles):
    idf = fit_idf([doc for _, doc in train])
    sums = {role: defaultdict(float) for role in roles}
    for role, doc in train:
        for t, v in tfidf(doc, idf).items():
            sums[role][t] += v
    centroids = {}
    for role, total in sums.items():
        norm = math.sqrt(sum(v * v for v in total.values())) or 1.0
        centroids[role] = {t: v / norm for t, v in total.items()}
    guesses = []
    for doc in test_docs:
        vector = tfidf(doc, idf)
        guesses.append(max(roles, key=lambda r: (cosine(vector, centroids[r]), r)))
    return guesses


def naive_bayes(train, test_docs, roles, alpha=0.5):
    counts = {role: Counter() for role in roles}
    docs_per_role = Counter()
    for role, doc in train:
        counts[role].update(doc)
        docs_per_role[role] += 1
    vocab = set().union(*counts.values())
    totals = {role: sum(c.values()) for role, c in counts.items()}
    guesses = []
    for doc in test_docs:
        def score(role):
            prior = math.log((docs_per_role[role] + 1) / (len(train) + len(roles)))
            denom = totals[role] + alpha * len(vocab)
            return prior + sum(math.log((counts[role][t] + alpha) / denom) for t in doc if t in vocab)
        guesses.append(max(roles, key=lambda r: (score(r), r)))
    return guesses


CLASSIFIERS = {"nearest centroid": nearest_centroid, "naive Bayes": naive_bayes}


# ---------- evaluation ----------

def leave_one_scenario_out(examples, classify):
    """Every line gets a guess from a model that never saw its scenario."""
    roles = sorted({role for role, *_ in examples})
    results = []
    for held_out in sorted({scenario for _, scenario, _, _ in examples}):
        train = [(role, tokens(line)) for role, scenario, _, line in examples if scenario != held_out]
        test = [(role, line) for role, scenario, _, line in examples if scenario == held_out]
        if not train or not test:
            continue
        guesses = classify(train, [tokens(line) for _, line in test], roles)
        results += [(role, guess, held_out) for (role, _), guess in zip(test, guesses)]
    return results


def binomial_p_value(correct, n, p=CHANCE):
    """Exact one-sided chance of getting at least this many right by guessing."""
    return sum(math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(correct, n + 1))


def confusion(results):
    table = defaultdict(Counter)
    for real, guess, _ in results:
        table[real][guess] += 1
    return table


def telling_words(examples, top=5):
    """The words each personality uses far more than the others (smoothed log-odds)."""
    by_role = defaultdict(Counter)
    for role, _, _, line in examples:
        by_role[role].update(WORD.findall(line.lower()))
    everyone = Counter()
    for c in by_role.values():
        everyone.update(c)
    words = {}
    for role, mine in by_role.items():
        others = everyone - mine
        n_mine, n_others = sum(mine.values()) or 1, sum(others.values()) or 1
        scored = {w: math.log((mine[w] + 0.5) / n_mine) - math.log((others[w] + 0.5) / n_others)
                  for w in mine if mine[w] >= 2}
        words[role] = [w for w, _ in sorted(scored.items(), key=lambda kv: -kv[1])[:top]]
    return words


def evaluate(rows, version):
    examples = load_examples(rows, version)
    if not examples:
        return None
    report = {"version": version, "lines": len(examples),
              "scenarios": len({s for _, s, _, _ in examples}),
              "chance": round(CHANCE, 3), "classifiers": {}}
    for name, classify in CLASSIFIERS.items():
        results = leave_one_scenario_out(examples, classify)
        correct = sum(real == guess for real, guess, _ in results)
        report["classifiers"][name] = {
            "correct": correct, "n": len(results),
            "accuracy": round(correct / len(results), 3) if results else None,
            "p_value_vs_chance": binomial_p_value(correct, len(results)) if results else None,
            "confusion": {real: dict(c) for real, c in confusion(results).items()},
        }
    report["telling_words"] = telling_words(examples)
    return report


def print_report(report, names=None):
    names = names or {}
    show = lambda role: names.get(role, role)
    print(f"\n=== {report['version']}: {report['lines']} lines, "
          f"{report['scenarios']} scenarios, leave-one-scenario-out ===")
    print(f"Chance: {report['chance']:.1%}")
    for name, r in report["classifiers"].items():
        print(f"  {name}: {r['correct']}/{r['n']} = {r['accuracy']:.1%}  (p = {r['p_value_vs_chance']:.2g} vs chance)")
    best = max(report["classifiers"].values(), key=lambda r: r["accuracy"] or 0)
    roles = sorted(best["confusion"])
    print("\n  Confusion (rows = real, columns = guessed), best classifier:")
    print("  " + " " * 12 + "".join(f"{show(r)[:7]:>8}" for r in roles))
    for real in roles:
        print(f"  {show(real)[:12]:<12}" + "".join(f"{best['confusion'][real].get(g, 0):>8}" for g in roles))
    mixups = Counter()
    for real in roles:
        for guess, count in best["confusion"][real].items():
            if guess != real:
                mixups[tuple(sorted((real, guess)))] += count
    if mixups:
        print("\n  Most confused pairs: " + "; ".join(
            f"{show(a)} & {show(b)} ({n})" for (a, b), n in mixups.most_common(3)))
    print("\n  Most telling words:")
    for role, words in report["telling_words"].items():
        print(f"    {show(role):<12} {', '.join(words) or '-'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log", help="a logs/blind_role_test_<time>.json file")
    parser.add_argument("--version", help="one profile version (default: every version in the log)")
    parser.add_argument("--output", help="save the full report as JSON")
    args = parser.parse_args()
    with open(args.log, encoding="utf-8") as f:
        rows = json.load(f)
    versions = [args.version] if args.version else list(dict.fromkeys(r.get("version") for r in rows if "version" in r))
    try:
        from agents import SHOW_NAMES
    except Exception:
        SHOW_NAMES = {}
    reports = [r for r in (evaluate(rows, v) for v in versions) if r]
    if not reports:
        raise SystemExit("No usable lines found in that log.")
    for report in reports:
        print_report(report, SHOW_NAMES)
    print("\nA surface-language baseline: it shows whether the personalities differ in wording,"
          " not whether they reason differently. Small samples; treat as exploratory.")
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(reports, f, indent=2)
        print(f"Saved to {args.output}")


if __name__ == "__main__":
    main()
