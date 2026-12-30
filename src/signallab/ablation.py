"""Проверка канала текста только на искусственных сообщениях."""

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from math import fsum, log, sqrt

from .baselines import digest, fixture, manifest, save_run, simulate
from .events import check_instant
from .model import Ridge, forecast
from .protocol import load_protocol, windows
from .splits import split


@dataclass(frozen=True)
class Post:
    id: str
    pair: str
    version: int
    published_at: datetime
    first_seen_at: datetime
    text: str

    def __post_init__(self):
        for at in (self.published_at, self.first_seen_at, self.available_at):
            check_instant(at)
        if self.published_at > self.first_seen_at:
            raise ValueError("Нарушена хронология")

    @property
    def available_at(self):
        return self.first_seen_at + timedelta(seconds=1)


def messages(rows):
    for row in rows:
        at = row.decision_at
        if at.hour % 4:
            continue
        key = row.current.event_id
        for v, seconds, title in [(1, -3, "открытие канала"), (2, 20, "ремонт канала")]:
            seen = at + timedelta(seconds=seconds)
            yield Post(key, row.current.pair, v, seen - timedelta(seconds=2), seen, title)


def context(row, posts, delay, remove):
    if delay < timedelta():
        raise ValueError("Отрицательная задержка текста")
    current = {}
    for p in posts:
        if p.pair != row.current.pair or not (
            row.decision_at - timedelta(hours=4) <= p.published_at
            and p.available_at + delay < row.decision_at
        ):
            continue
        if p.id not in current or p.version > current[p.id].version:
            current[p.id] = p
    selected = sorted(current.values(), key=lambda p: p.id)
    tokens = [] if remove else [word for p in selected for word in p.text.casefold().split()]
    return tokens, [(p.id, p.version, p.available_at + delay) for p in selected]


def text_fit(documents, residuals):
    # IDF и веса обучаются заново внутри внешнего окна, штраф фиксирован.
    df = Counter(word for doc in documents for word in sorted(set(doc)))
    idf = {w: 1 + log((1 + len(documents)) / (1 + df[w])) for w in sorted(df)}
    vectors = [vector(doc, idf) for doc in documents]
    weights = dict.fromkeys(idf, 0.0)
    errors = list(residuals)
    for _ in range(20):
        for word in idf:
            column = [v.get(word, 0) for v in vectors]
            old = weights[word]
            new = fsum(x * (e + old * x) for x, e in zip(column, errors)) / (
                1 + fsum(x * x for x in column))
            errors = [e + (old - new) * x for x, e in zip(column, errors)]
            weights[word] = new
    return idf, weights


def vector(doc, idf):
    raw = {w: n * idf[w] for w, n in Counter(doc).items() if w in idf}
    norm = sqrt(fsum(v * v for v in raw.values()))
    return {w: v / norm for w, v in raw.items()}


def demo():
    config, checksum = load_protocol()
    bars, rows = fixture(config)
    posts = tuple(messages(rows))
    scenarios = {"price": (0, True), "text": (0, False),
                 "late": (3600, False), "removed": (0, True)}
    reports = {}
    folds = [(split(rows, bars, w, config), forecast(rows, bars, config, w))
             for w in windows(config)]
    for name, (delay, remove) in scenarios.items():
        docs = {r.key: context(r, posts if name != "price" else (), timedelta(seconds=delay), remove)
                for r in rows}
        signals, fits = {}, []
        for fold, price in folds:
            model = Ridge(**price["weights"])
            idf, weights = text_fit([docs[e.features.key][0] for e in fold.train],
                                    [float(e.target.return_value) - model.predict(e.features)
                                     for e in fold.train])
            fits.append(dict(at=fold.window.fit_at, idf=idf, weights=weights, price=price["weights"]))
            for p in price["predictions"]:
                key = p["at"], p["pair"]
                words, refs = docs[key]
                correction = fsum(weights[w] * x for w, x in vector(words, idf).items())
                value = p["predicted"] + correction
                signals[key] = p | dict(predicted=value, enter=value > p["threshold"], posts=refs)

        def predict(row):
            p = signals[row.key]
            return p["enter"], f"Прогноз {p['predicted']:.3%}, порог {p['threshold']:.3%}"

        run = simulate(name, [r for r in rows if r.key in signals], config, predict)
        reports[name] = dict(fits=fits, predictions=list(signals.values()), run=run)
    return manifest(config, checksum, bars) | dict(
        historical_enabled=False, effect=None, model="synthetic-tfidf-residual-v1",
        posts_sha256=digest([asdict(p) for p in posts]), scenarios=reports,
        attempts=[price["attempts"] for _, price in folds])


if __name__ == "__main__":
    save_run("ablation", demo())
