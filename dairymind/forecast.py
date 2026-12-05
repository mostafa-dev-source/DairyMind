
"""Pooled demand and sales forecasts with time-ordered model selection."""
import os
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge

from .dataset import connect, seasonal_event
from .domain import COMPANIES, FINISHED, PRODUCTS, SEED

def features(day, company, product, temperature, promo, price, inventory, lag):
    phase = day.timetuple().tm_yday / 365 * 2 * np.pi
    event = seasonal_event(day)
    return [
        temperature, promo, price, inventory, lag[0], lag[1], np.mean(lag),
        day.weekday(), np.sin(phase), np.cos(phase), event == "ramadan", event == "holiday",
        *(company == region for region in COMPANIES), *(product == key for key in FINISHED),
    ]

def metrics(actual, prediction):
    error = np.asarray(prediction) - np.asarray(actual)
    total = max(1, np.sum(actual))
    return {
        "mae": round(float(np.mean(np.abs(error))), 2),
        "rmse": round(float(np.sqrt(np.mean(error ** 2))), 2),
        "wape": round(float(100 * np.sum(np.abs(error)) / total), 2),
        "bias": round(float(100 * error.sum() / total), 2),
    }

class Forecasts:
    def __init__(self, db_path):
        with connect(db_path) as conn:
            records = conn.execute("""SELECT s.*,w.max_c FROM sales s JOIN weather w ON s.day=w.day
                ORDER BY s.day,s.company,s.product""").fetchall()
        self.history = {}
        x, y, days = [], [], []
        for row in records:
            key = row["company"], row["product"]
            observations = self.history.setdefault(key, [])
            day = date.fromisoformat(row["day"])
            if len(observations) >= 7:
                lag = [observations[-1]["sold"], observations[-7]["sold"]]
                x.append(features(day, *key, row["max_c"], row["promotion"], row["price"], row["opening_inventory"], lag))
                y.append((row["demand"], row["sold"]))
                days.append(day)
            observations.append({"date": row["day"], "sold": row["sold"], "demand": row["demand"], "surplus": row["surplus"]})
        self.first_day, self.last_day = days[0], days[-1]
        self.x, self.y = np.array(x), np.array(y)
        self.days = np.array(days)
        self.model_dir = Path(db_path).parent / "models"
        self.model_dir.mkdir(exist_ok=True)
        self.models = self.train()

    def train(self):
        from sklearn import __version__
        from xgboost import XGBRegressor, __version__ as xgb_version

        path = self.model_dir / f"forecast-{SEED}-{self.last_day}-v5-{__version__}-{xgb_version}.joblib"
        # Only load artifacts produced in this local, trusted runtime directory.
        if path.exists():
            return joblib.load(path)
        validation = self.last_day - timedelta(days=100)
        test = self.last_day - timedelta(days=50)
        train_mask = self.days <= validation
        val_mask = (self.days > validation) & (self.days <= test)
        test_mask = self.days > test
        results = {}
        for target, column in (("demand", 0), ("sales", 1)):
            estimators = {
                "Seasonal naive": None,
                "Linear regression": LinearRegression(),
                "Random forest": RandomForestRegressor(n_estimators=34, min_samples_leaf=6, random_state=SEED, n_jobs=1),
                "Histogram gradient boosting": HistGradientBoostingRegressor(max_iter=90, max_leaf_nodes=23, random_state=SEED),
                "Autoregressive ridge": Ridge(alpha=250.),
                "XGBoost": XGBRegressor(n_estimators=70, max_depth=4, learning_rate=.1, n_jobs=1, random_state=SEED),
            }
            scorecards, intervals = {}, {}
            for name, model in estimators.items():
                if model is not None:
                    model.fit(self.x[train_mask], self.y[train_mask, column])
                estimate = self.predict(model, self.x[val_mask])
                intervals[name] = float(np.quantile(np.abs(self.y[val_mask, column] - estimate), .9))
                scorecards[name] = {
                    "validation": metrics(self.y[val_mask, column], estimate),
                    "test": metrics(self.y[test_mask, column], self.predict(model, self.x[test_mask])),
                }
            selected = min(scorecards, key=lambda name: scorecards[name]["validation"]["wape"])
            if estimators[selected] is not None:
                known = self.days <= test
                estimators[selected].fit(self.x[known], self.y[known, column])
            results[target] = {
                "selected": selected, "model": estimators[selected], "metrics": scorecards,
                "interval": intervals[selected], "train_through": str(validation),
                "validation_through": str(test), "test_through": str(self.last_day),
            }
        with NamedTemporaryFile(dir=self.model_dir, suffix=".joblib", delete=False) as cache:
            temporary = Path(cache.name)
        try:
            joblib.dump(results, temporary)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        return results

    @staticmethod
    def predict(model, matrix):
        return np.maximum(0, matrix[:, 5] if model is None else model.predict(matrix))

    @lru_cache(maxsize=128)
    def predict_company(self, company, day, temperature_path, demand_multiplier):
        products = {}
        for product in FINISHED:
            observations = self.history[company, product]
            prior = [row["sold"] for row in observations[-7:]]
            gap = max(0, (day - self.last_day).days - 1)
            prior = prior[gap % 7:] + prior[:gap % 7]
            predictions = []
            for offset in range(30):
                forecast_day = day + timedelta(days=offset)
                price = PRODUCTS[product]["price"]
                lag = [prior[-1], prior[-7]]
                inventory = observations[-1]["surplus"]
                temperature = temperature_path[min(len(temperature_path) - 1, offset)] if offset < len(temperature_path) else 34 + 10.5 * np.cos((forecast_day.timetuple().tm_yday - 206) * 2 * np.pi / 365)
                row = np.array([features(forecast_day, company, product, temperature, 0, price, inventory, lag)])
                latent = self.models["demand"]
                expected = round(float(self.predict(latent["model"], row)[0] * demand_multiplier))
                sales = round(float(self.predict(self.models["sales"]["model"], row)[0] * demand_multiplier))
                spread = round(latent["interval"] * demand_multiplier * (1 + .035 * offset))
                sales_spread = round(self.models["sales"]["interval"] * demand_multiplier * (1 + .035 * offset))
                predictions.append({
                    "date": str(forecast_day), "demand": expected, "forecast_sales": min(expected, sales),
                    "low": max(0, expected - spread), "high": expected + spread,
                    "sales_low": max(0, min(expected, sales) - sales_spread), "sales_high": min(expected, sales) + sales_spread,
                })
                prior.append(min(expected, sales) / demand_multiplier)
            sums = {}
            for name, length in (("daily", 1), ("weekly", 7), ("monthly", 30)):
                sums[name] = {key: sum(row[key] for row in predictions[:length]) for key in ("demand", "forecast_sales", "low", "high", "sales_low", "sales_high")}
            median = float(np.median([row["demand"] for row in observations[-28:]]))
            products[product] = {
                "days": predictions, "history": observations[-28:], "horizons": sums,
                "unexpected": abs(predictions[0]["demand"] - median) > max(1, median) * .2,
            }
        return products

    def card(self):
        return {key: {k: v for k, v in item.items() if k != "model"} for key, item in self.models.items()}
