"""Predictive daily demand forecasting & stockout estimation service."""

from __future__ import annotations

import math
import warnings
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
from sqlalchemy import func
from sqlalchemy.orm import Session
from statsmodels.tsa.holtwinters import ExponentialSmoothing, SimpleExpSmoothing

from backend.models.entities import Batch, ConsumptionLog, Facility, Medicine
from backend.models.schemas import ForecastPointOut, StockoutForecastOut

SAFETY_STOCK_DAYS = 14
CRITICAL_DAYS_THRESHOLD = 7.0
SURPLUS_DAYS_THRESHOLD = 28.0


@dataclass
class SeriesForecastResult:
    dates: list[date]
    predicted: list[float]
    lower: list[float]
    upper: list[float]
    model_used: str
    confidence: str
    avg_historical: float
    avg_forecast: float


def _moving_average_forecast(
    arr: np.ndarray, horizon_days: int
) -> tuple[np.ndarray, float, str]:
    window = min(14, len(arr))
    level = float(np.mean(arr[-window:])) if window > 0 else 0.0
    preds = np.full(horizon_days, max(0.0, level), dtype=float)
    residuals = arr - level
    sigma = float(np.std(residuals)) if len(arr) > 1 else 0.1 * level
    return preds, sigma, "moving_average"


def forecast_series(
    dates: list[date],
    values: list[float],
    horizon_days: int = 30,
    demand_multiplier: float = 1.0,
    start_date: date | None = None,
) -> SeriesForecastResult:
    """Forecast daily demand with Holt-Winters, SES fallback, or moving average."""
    if not values:
        base_date = start_date or date.today()
        zeros = [0.0] * horizon_days
        f_dates = [base_date + timedelta(days=i) for i in range(horizon_days)]
        return SeriesForecastResult(
            dates=f_dates,
            predicted=zeros,
            lower=zeros,
            upper=zeros,
            model_used="moving_average",
            confidence="Low",
            avg_historical=0.0,
            avg_forecast=0.0,
        )

    arr = np.asarray(values, dtype=float)
    mean_val = float(np.mean(arr))
    std_val = float(np.std(arr))
    base_date = start_date or (dates[-1] + timedelta(days=1))
    f_dates = [base_date + timedelta(days=i) for i in range(horizon_days)]

    model_used = "moving_average"
    raw_preds: np.ndarray | None = None
    sigma = 0.0

    # Constant or very short series -> clean moving average without solver warnings
    if std_val < 1e-6 or len(arr) < 7:
        raw_preds, sigma, model_used = _moving_average_forecast(arr, horizon_days)
    elif len(arr) >= 21:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                fit = ExponentialSmoothing(
                    arr,
                    trend=None,
                    seasonal="add",
                    seasonal_periods=7,
                    initialization_method="heuristic",
                ).fit(optimized=True, use_brute=False)
                candidate = np.asarray(fit.forecast(horizon_days), dtype=float)
                fitted = np.asarray(fit.fittedvalues, dtype=float)
            if (
                np.all(np.isfinite(candidate))
                and np.max(candidate) <= max(float(np.max(arr)) * 2.5, mean_val * 2.5 + 5.0)
            ):
                raw_preds = np.clip(candidate, 0.0, None)
                sigma = float(np.sqrt(np.mean((arr - fitted) ** 2)))
                model_used = "holt_winters"
        except Exception:
            raw_preds = None

    if raw_preds is None and len(arr) >= 7 and std_val >= 1e-6:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                fit = SimpleExpSmoothing(arr, initialization_method="estimated").fit(
                    optimized=True
                )
                candidate = np.asarray(fit.forecast(horizon_days), dtype=float)
                fitted = np.asarray(fit.fittedvalues, dtype=float)
            if np.all(np.isfinite(candidate)):
                raw_preds = np.clip(candidate, 0.0, None)
                sigma = float(np.sqrt(np.mean((arr - fitted) ** 2)))
                model_used = "simple_exp_smoothing"
        except Exception:
            raw_preds = None

    if raw_preds is None:
        raw_preds, sigma, model_used = _moving_average_forecast(arr, horizon_days)

    # Apply scenario demand multiplier and build 90% prediction band
    scaled_preds = np.clip(raw_preds * demand_multiplier, 0.0, None)
    effective_sigma = max(sigma, 0.05 * mean_val) * demand_multiplier

    predicted: list[float] = []
    lower: list[float] = []
    upper: list[float] = []
    z_score = 1.645  # ~90% interval
    for h_idx, val in enumerate(scaled_preds):
        margin = z_score * effective_sigma * math.sqrt(1.0 + h_idx / 14.0)
        p = round(float(val), 2)
        lo = round(max(0.0, float(val) - margin), 2)
        hi = round(float(val) + margin, 2)
        predicted.append(p)
        lower.append(lo)
        upper.append(hi)

    cv = (sigma / max(mean_val, 0.1)) if len(arr) > 0 else 1.0
    if len(arr) >= 28 and cv <= 0.25:
        confidence = "High"
    elif len(arr) >= 14 and cv <= 0.55:
        confidence = "Medium"
    else:
        confidence = "Low"

    avg_forecast = round(float(np.mean(scaled_preds[: min(14, len(scaled_preds))])), 2)
    return SeriesForecastResult(
        dates=f_dates,
        predicted=predicted,
        lower=lower,
        upper=upper,
        model_used=model_used,
        confidence=confidence,
        avg_historical=round(mean_val, 2),
        avg_forecast=avg_forecast,
    )


def compute_days_to_stockout(
    current_stock: int, daily_rates: list[float]
) -> float | None:
    """Simulate cumulative consumption against current_stock with fractional depletion day."""
    if current_stock <= 0:
        return 0.0
    if not daily_rates:
        return None

    remaining = float(current_stock)
    for idx, rate in enumerate(daily_rates):
        if rate > 1e-6 and remaining <= rate:
            return round(idx + (remaining / rate), 1)
        remaining -= max(0.0, rate)

    tail_window = daily_rates[-min(7, len(daily_rates)) :]
    tail_rate = sum(tail_window) / len(tail_window)
    if tail_rate <= 1e-4:
        return None
    return round(len(daily_rates) + (remaining / tail_rate), 1)


def _classify_stock_status(days_to_stockout: float | None, current_stock: int) -> str:
    if days_to_stockout is None:
        return "surplus" if current_stock > 0 else "critical"
    if days_to_stockout <= CRITICAL_DAYS_THRESHOLD:
        return "critical"
    if days_to_stockout < SAFETY_STOCK_DAYS:
        return "warning"
    if days_to_stockout >= SURPLUS_DAYS_THRESHOLD:
        return "surplus"
    return "healthy"


def _build_series_points(
    hist_dates: list[date],
    hist_values: list[float],
    forecast_res: SeriesForecastResult,
    current_stock: int,
    history_days: int,
) -> list[ForecastPointOut]:
    points: list[ForecastPointOut] = []
    start_idx = max(0, len(hist_dates) - history_days)
    for d, v in zip(hist_dates[start_idx:], hist_values[start_idx:]):
        points.append(ForecastPointOut(date=d, actual=round(v, 2)))

    running_stock = float(current_stock)
    for d, p, lo, hi in zip(
        forecast_res.dates,
        forecast_res.predicted,
        forecast_res.lower,
        forecast_res.upper,
    ):
        running_stock = max(0.0, running_stock - p)
        points.append(
            ForecastPointOut(
                date=d,
                predicted=p,
                lower=lo,
                upper=hi,
                projected_stock=round(running_stock, 1),
            )
        )
    return points


def _build_pair_output(
    dataset: str,
    facility: Facility,
    medicine: Medicine,
    current_stock: int,
    hist_dates: list[date],
    hist_values: list[float],
    horizon_days: int,
    history_days: int,
    demand_multiplier: float,
    reference_date: date | None,
    include_series: bool,
) -> StockoutForecastOut:
    anchor_date = reference_date or (
        (hist_dates[-1] + timedelta(days=1)) if hist_dates else date.today()
    )
    res = forecast_series(
        dates=hist_dates,
        values=hist_values,
        horizon_days=horizon_days,
        demand_multiplier=demand_multiplier,
        start_date=anchor_date,
    )

    days_mid = compute_days_to_stockout(current_stock, res.predicted)
    # Higher demand (upper bound) -> earlier stockout (low); lower demand -> later stockout (high)
    days_low = compute_days_to_stockout(current_stock, res.upper)
    days_high = compute_days_to_stockout(current_stock, res.lower)

    predicted_date = (
        anchor_date + timedelta(days=int(round(days_mid)))
        if days_mid is not None
        else None
    )
    safety_units = int(math.ceil(res.avg_forecast * SAFETY_STOCK_DAYS))
    status = _classify_stock_status(days_mid, current_stock)
    series = (
        _build_series_points(hist_dates, hist_values, res, current_stock, history_days)
        if include_series
        else []
    )

    return StockoutForecastOut(
        dataset=dataset,
        facility_id=facility.id,
        facility_code=facility.code,
        facility_name=facility.name,
        facility_type=facility.type,
        medicine_id=medicine.id,
        medicine_code=medicine.code,
        medicine_name=medicine.name,
        medicine_unit=medicine.unit,
        criticality=medicine.criticality,
        supplier_lead_time_days=medicine.supplier_lead_time_days,
        current_stock=current_stock,
        avg_daily_demand=res.avg_historical,
        forecast_daily_demand=res.avg_forecast,
        days_to_stockout=days_mid,
        days_to_stockout_low=days_low,
        days_to_stockout_high=days_high,
        predicted_stockout_date=predicted_date,
        safety_stock_units=safety_units,
        stock_status=status,
        model_used=res.model_used,
        confidence=res.confidence,
        series=series,
    )


def forecast_all_pairs(
    db: Session,
    dataset: str = "demo",
    facility_id: str | None = None,
    medicine_id: str | None = None,
    horizon_days: int = 30,
    history_days: int = 30,
    demand_multiplier: float = 1.0,
    reference_date: date | None = None,
    include_series: bool = False,
) -> list[StockoutForecastOut]:
    """Compute stockout forecasts across all matching (facility, medicine) pairs."""
    fac_q = db.query(Facility).filter(Facility.dataset == dataset)
    if facility_id:
        fac_q = fac_q.filter(Facility.id == facility_id)
    facilities = fac_q.order_by(Facility.code).all()

    med_q = db.query(Medicine).filter(Medicine.dataset == dataset)
    if medicine_id:
        med_q = med_q.filter(Medicine.id == medicine_id)
    medicines = med_q.order_by(Medicine.code).all()

    if not facilities or not medicines:
        return []

    batch_q = (
        db.query(
            Batch.facility_id,
            Batch.medicine_id,
            func.coalesce(func.sum(Batch.quantity), 0),
        )
        .filter(Batch.dataset == dataset)
    )
    if facility_id:
        batch_q = batch_q.filter(Batch.facility_id == facility_id)
    if medicine_id:
        batch_q = batch_q.filter(Batch.medicine_id == medicine_id)
    stock_map: dict[tuple[str, str], int] = {
        (fid, mid): int(qty or 0)
        for fid, mid, qty in batch_q.group_by(Batch.facility_id, Batch.medicine_id).all()
    }

    log_q = db.query(ConsumptionLog).filter(ConsumptionLog.dataset == dataset)
    if facility_id:
        log_q = log_q.filter(ConsumptionLog.facility_id == facility_id)
    if medicine_id:
        log_q = log_q.filter(ConsumptionLog.medicine_id == medicine_id)
    logs = log_q.order_by(ConsumptionLog.date).all()

    hist_map: dict[tuple[str, str], tuple[list[date], list[float]]] = defaultdict(
        lambda: ([], [])
    )
    for row in logs:
        d_list, v_list = hist_map[(row.facility_id, row.medicine_id)]
        d_list.append(row.date)
        v_list.append(float(row.units_used))

    results: list[StockoutForecastOut] = []
    for fac in facilities:
        for med in medicines:
            key = (fac.id, med.id)
            h_dates, h_values = hist_map.get(key, ([], []))
            current_stock = stock_map.get(key, 0)
            results.append(
                _build_pair_output(
                    dataset=dataset,
                    facility=fac,
                    medicine=med,
                    current_stock=current_stock,
                    hist_dates=h_dates,
                    hist_values=h_values,
                    horizon_days=horizon_days,
                    history_days=history_days,
                    demand_multiplier=demand_multiplier,
                    reference_date=reference_date,
                    include_series=include_series,
                )
            )

    results.sort(
        key=lambda item: (
            item.days_to_stockout is None,
            item.days_to_stockout if item.days_to_stockout is not None else float("inf"),
            item.facility_code,
            item.medicine_code,
        )
    )
    return results


def forecast_facility_medicine(
    db: Session,
    dataset: str,
    facility_id: str,
    medicine_id: str,
    horizon_days: int = 30,
    history_days: int = 30,
    demand_multiplier: float = 1.0,
    reference_date: date | None = None,
) -> StockoutForecastOut | None:
    """Compute a detailed forecast (with chart series) for one (facility, medicine) pair."""
    rows = forecast_all_pairs(
        db=db,
        dataset=dataset,
        facility_id=facility_id,
        medicine_id=medicine_id,
        horizon_days=horizon_days,
        history_days=history_days,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
        include_series=True,
    )
    return rows[0] if rows else None
