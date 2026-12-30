"""Одномерная гребневая регрессия с хронологическим подбором на CPU."""

from dataclasses import asdict, dataclass
from math import fsum
from statistics import fmean

from .baselines import costs, digest, fixture, manifest, save_run, simulate
from .protocol import load_protocol, windows
from .splits import split
from .targets import known_examples

# Все кандидаты объявлены до первого расчёта. Наклон штрафуется, константа свободна.
ALPHAS = (0.0001, 0.001, 0.01)


@dataclass(frozen=True)
class Ridge:
    alpha: float
    intercept: float
    slope: float

    def predict(self, row):
        return self.intercept + self.slope * float(row.return_1h)


def fit(train, at, alpha):
    if not train or any(e.target.ready_at >= at or e.target.end_at >= at for e in train):
        raise ValueError("Нет готового обучения")
    xs = [float(e.features.return_1h) for e in train]
    ys = [float(e.target.return_value) for e in train]
    x, y = fmean(xs), fmean(ys)
    slope = fsum((a - x) * (b - y) for a, b in zip(xs, ys)) / (
        fsum((a - x) ** 2 for a in xs) + alpha
    )
    return Ridge(alpha, y - x * slope, slope)


def select(rows, bars, outer, config):
    variants = config.trials(ALPHAS)
    attempts = []
    for window in windows(config, outer):
        fold = split(rows, bars, window, config)
        validation = known_examples(fold.validation, bars, window.end, config)
        for alpha in variants:
            attempt = dict(fit_at=window.fit_at, end=window.end, alpha=alpha,
                           train=len(fold.train), scored=len(validation), mse=None)
            if fold.train and validation:
                model = fit(fold.train, window.fit_at, alpha)
                attempt.update(weights=asdict(model), mse=fmean(
                    (model.predict(e.features) - float(e.target.return_value)) ** 2
                    for e in validation))
            attempts.append(attempt)
    usable = [a for a in attempts if a["mse"] is not None]
    if not usable:
        raise ValueError("Недостаточно внутренних окон для подбора")
    best = min(variants, key=lambda alpha: fmean(
        a["mse"] for a in usable if a["alpha"] == alpha))
    return best, attempts


def threshold(row, config):
    c = costs(config)
    # Спред примера T06, два округления против позиции, комиссия и проскальзывание.
    return float(2 * (c.fee + c.slippage)) + 0.22 / row.current.close


def forecast(rows, bars, config, outer):
    fold = split(rows, bars, outer, config)
    alpha, attempts = select(rows, bars, outer, config)
    model = fit(fold.train, outer.fit_at, alpha)
    predictions = []
    for row in fold.validation:
        value = model.predict(row)
        limit = threshold(row, config)
        predictions.append(dict(at=row.decision_at, pair=row.current.pair,
                                snapshot=digest(asdict(row)), predicted=value, threshold=limit,
                                enter=value > limit))
    return dict(fit_at=outer.fit_at, train=len(fold.train), attempts=attempts,
                last_ready=max(e.target.ready_at for e in fold.train),
                weights=asdict(model), predictions=predictions)


def experiment():
    config, checksum = load_protocol()
    bars, rows = fixture(config)
    folds = [forecast(rows, bars, config, w) for w in windows(config)]
    index = {(p["at"], p["pair"]): p for fold in folds for p in fold["predictions"]}

    def predict(row):
        p = index[row.key]
        return p["enter"], f"Прогноз {p['predicted']:.3%}, порог {p['threshold']:.3%}"

    result = simulate("ridge", [r for r in rows if r.key in index], config, predict)
    return manifest(config, checksum, bars) | dict(model="ridge-v1", folds=folds, run=result)


if __name__ == "__main__":
    report = experiment()
    save_run("price", report)
    for fold in report["folds"]:
        print(fold["fit_at"], fold["weights"]["alpha"], len(fold["predictions"]))
