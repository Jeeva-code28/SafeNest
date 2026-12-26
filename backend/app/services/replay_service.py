from __future__ import annotations

import asyncio
import logging
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from fastapi import WebSocket
from sqlalchemy.orm import Session

from app.core.config import get_settings, load_safety_rules
from app.core.database import get_session_factory
from app.ml.baseline import CausalBaselineTracker
from app.ml.features import extract_window_feature_dict
from app.ml.inference import SafeNestPredictor
from app.ml.validator import validate_dataframe
from app.models import Child, Dataset, ReplaySession, SensorReading, WindowPrediction, Zone
from app.schemas import LiveMessage
from app.services.alert_service import create_alert
from app.services.baseline_service import sync_baseline_to_db
from app.services.notification_service import dispatch_emergency_alert_notifications

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Tracks live WebSocket subscribers keyed by child_id."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, child_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.setdefault(child_id, set()).add(websocket)

    async def disconnect(self, child_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            conns = self._connections.get(child_id)
            if conns:
                conns.discard(websocket)
                if not conns:
                    self._connections.pop(child_id, None)

    async def broadcast(self, child_id: str, payload: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._connections.get(child_id, ()))
        if not targets:
            return
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                conns = self._connections.get(child_id)
                if conns:
                    for ws in dead:
                        conns.discard(ws)


ws_manager = ConnectionManager()


def _clean_float(val: Any, decimals: int = 2) -> float | None:
    if val is None:
        return None
    f = float(val)
    return round(f, decimals) if np.isfinite(f) else None


class ReplayService:
    """Replays an uploaded 1 Hz CSV like a live wearable stream with simulated battery."""

    def __init__(self, manager: ConnectionManager) -> None:
        self.manager = manager
        self.rules = load_safety_rules()
        self.settings = get_settings()
        self.predictor = SafeNestPredictor()

        self._task: asyncio.Task[None] | None = None
        self._pause_event = asyncio.Event()
        self._pause_event.set()
        self._stop_flag = False

        self.session_id: str | None = None
        self.dataset_id: str | None = None
        self.child_filter: str | None = None
        self.state: str = "idle"
        self.speed: float = float(self.settings.replay_default_speed)
        self.current_index: int = 0
        self.total_rows: int = 0
        self.current_timestamp: datetime | None = None
        self.battery_level: float = float(self.settings.replay_initial_battery)

        self._buffers: dict[str, deque[dict[str, Any]]] = {}
        self._consecutive_risky: dict[str, int] = {}
        self._time_outside: dict[str, float] = {}
        self._baseline_tracker = CausalBaselineTracker()
        self._last_assessment: dict[str, dict[str, Any]] = {}
        self._active_alert_id: dict[str, str | None] = {}
        self._last_status: dict[str, str] = {}

    def reload_predictor(self) -> bool:
        return self.predictor.reload()

    def _schedule_emergency_dispatch(self, alert_id: str) -> None:
        """Run Emergency SMS/Telegram delivery in a background thread so 1 Hz replay never blocks."""
        def _worker() -> None:
            session = get_session_factory()()
            try:
                from app.models import Alert

                alert = session.query(Alert).filter(Alert.id == alert_id).first()
                if alert is not None:
                    dispatch_emergency_alert_notifications(session, alert)
            except Exception as exc:
                logger.exception("Emergency notification dispatch failed for %s: %s", alert_id, exc)
            finally:
                session.close()

        threading.Thread(target=_worker, daemon=True).start()

    def get_status(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "dataset_id": self.dataset_id,
            "child_id": self.child_filter,
            "state": self.state,
            "is_test": True,
            "test_phone_number": self.settings.test_phone_number.strip() or None,
            "speed": self.speed,
            "current_index": self.current_index,
            "total_rows": self.total_rows,
            "current_timestamp": self.current_timestamp,
            "battery_level": round(self.battery_level, 1),
        }

    def _update_session_row(self, db: Session) -> None:
        if not self.session_id:
            return
        row = db.query(ReplaySession).filter(ReplaySession.id == self.session_id).first()
        if row:
            row.state = self.state
            row.speed = self.speed
            row.current_index = self.current_index
            row.total_rows = self.total_rows
            row.current_timestamp = self.current_timestamp
            row.battery_level = round(self.battery_level, 1)
            db.add(row)
            db.commit()

    def _drain_battery(self, activity: str, seconds: float = 1.0) -> float:
        base_per_sec = float(self.settings.replay_battery_drain_per_hour) / 3600.0
        mult = 1.35 if activity in {"running", "playing"} else (1.1 if activity == "walking" else 0.9)
        self.battery_level = max(0.0, self.battery_level - base_per_sec * mult * seconds)
        return round(self.battery_level, 2)

    def _build_live_message(
        self,
        row: dict[str, Any],
        status: str,
        reason: str,
        alert_id: str | None,
        hr_usual_min: float,
        hr_usual_max: float,
        battery: float,
    ) -> dict[str, Any]:
        sensor_contact = bool(row.get("sensor_contact", True))
        gps_valid = bool(row.get("gps_valid", False))
        ts: datetime = row["timestamp"]
        msg = LiveMessage(
            child_id=str(row["child_id"]),
            timestamp=ts.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            status=status,  # type: ignore[arg-type]
            reason=reason,
            alert_id=alert_id,
            # Strict rule #2: when band not worn, send vitals as null
            heart_rate=_clean_float(row.get("heart_rate")) if sensor_contact else None,
            hr_usual_min=round(float(hr_usual_min), 1),
            hr_usual_max=round(float(hr_usual_max), 1),
            spo2=_clean_float(row.get("spo2")) if sensor_contact else None,
            skin_temp=_clean_float(row.get("skin_temp")) if sensor_contact else None,
            activity=str(row.get("activity") or "unknown"),
            latitude=_clean_float(row.get("latitude"), 6) if gps_valid else None,
            longitude=_clean_float(row.get("longitude"), 6) if gps_valid else None,
            gps_valid=gps_valid,
            sensor_contact=sensor_contact,
            battery=round(float(battery), 2),
            # Test Mode is unconditionally enabled for all CSV replay streams
            is_test=True,
            test_phone_number=get_settings().test_phone_number.strip() or None,
        )
        return msg.model_dump()

    def process_single_row(
        self,
        db: Session,
        row: dict[str, Any],
        dataset_id: str | None = None,
    ) -> dict[str, Any]:
        """Process one 1 Hz validated sensor row synchronously (used by replay loop and tests)."""
        child_id = str(row["child_id"])
        ts: datetime = row["timestamp"]
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
            row["timestamp"] = ts

        child = db.query(Child).filter(Child.id == child_id).first()
        age = float(row["age"]) if row.get("age") is not None and np.isfinite(row["age"]) else (float(child.age) if child else 7.0)
        activity = str(row.get("activity") or "unknown")
        sensor_contact = bool(row.get("sensor_contact", True))
        gps_valid = bool(row.get("gps_valid", False))
        battery = self._drain_battery(activity, seconds=1.0)

        # Persist 1 Hz reading
        reading = SensorReading(
            child_id=child_id,
            dataset_id=dataset_id,
            timestamp=ts,
            age=age,
            heart_rate=_clean_float(row.get("heart_rate")) if sensor_contact else None,
            spo2=_clean_float(row.get("spo2")) if sensor_contact else None,
            skin_temp=_clean_float(row.get("skin_temp")) if sensor_contact else None,
            acc_mean=_clean_float(row.get("acc_mean")),
            acc_std=_clean_float(row.get("acc_std")),
            acc_max=_clean_float(row.get("acc_max")),
            jerk_max=_clean_float(row.get("jerk_max")),
            gyro_mean=_clean_float(row.get("gyro_mean")),
            latitude=_clean_float(row.get("latitude"), 6),
            longitude=_clean_float(row.get("longitude"), 6),
            gps_valid=gps_valid,
            activity=activity,
            sensor_contact=sensor_contact,
            is_valid=bool(row.get("is_valid", True)),
            quality_flags=list(row.get("quality_flags") or []),
            battery=battery,
            label=str(row["label"]) if row.get("label") is not None else None,
            label_source=str(row["label_source"]) if row.get("label_source") is not None else None,
        )
        db.add(reading)

        window_seconds = int(self.rules["alert_policy"]["window_seconds"])
        step_seconds = int(self.rules["alert_policy"]["step_seconds"])
        impact_thr = float(self.rules["global_rules"]["impact_acc_warning_min"]) - 2.0

        buf = self._buffers.setdefault(child_id, deque(maxlen=window_seconds))
        buf.append(row)

        # Baseline usual range for live message (even before first full window)
        b_stats = self._baseline_tracker.get(child_id, age, activity, ts.hour)
        hr_u_min, hr_u_max = b_stats.hr_usual_range()

        # Run full windowed inference every step_seconds once we have >= 1 full step (or 30s)
        run_eval = (len(buf) >= window_seconds and (self.current_index % step_seconds == 0)) or (
            child_id not in self._last_assessment and len(buf) >= min(5, window_seconds)
        )

        if run_eval:
            zones_db = db.query(Zone).filter(Zone.child_id == child_id, Zone.active == True).all()  # noqa: E712
            zones = [
                {
                    "latitude": z.latitude,
                    "longitude": z.longitude,
                    "radius_meters": z.radius_meters,
                    "active": z.active,
                    "zone_type": z.zone_type,
                }
                for z in zones_db
            ]
            win_df = pd.DataFrame(list(buf))
            prev_t_out = self._time_outside.get(child_id, 0.0)
            feat, new_t_out = extract_window_feature_dict(
                window_df=win_df,
                child_id=child_id,
                age=age,
                baseline_tracker=self._baseline_tracker,
                zones=zones,
                prev_time_outside=prev_t_out,
                step_seconds=float(step_seconds),
                impact_threshold=impact_thr,
            )
            self._time_outside[child_id] = new_t_out

            consec_before = self._consecutive_risky.get(child_id, 0)
            assessment = self.predictor.assess_window(
                window_features=feat,
                age=age,
                consecutive_risky_before=consec_before,
            )

            if assessment.status in {"Warning", "Emergency"} and assessment.triggered_by != "band_not_worn":
                consec_after = consec_before + 1
            else:
                consec_after = 0
            self._consecutive_risky[child_id] = consec_after

            # Create alert when policy triggers (avoid spamming duplicate alert every 5 s in same episode)
            prev_status = self._last_status.get(child_id, "Safe")
            active_alert_id = self._active_alert_id.get(child_id)
            alert_id: str | None = None
            if assessment.should_alert:
                should_create_new = (
                    active_alert_id is None
                    or (assessment.status == "Emergency" and prev_status != "Emergency")
                )
                if should_create_new:
                    gps_ok = bool(feat.get("gps_valid", False))
                    alert = create_alert(
                        db=db,
                        child_id=child_id,
                        timestamp=ts,
                        severity=assessment.status,
                        source=assessment.triggered_by,
                        rule_name=assessment.triggered_rule,
                        reason=assessment.reason,
                        is_test=True,
                        latitude=_clean_float(feat.get("latitude"), 6) if gps_ok else None,
                        longitude=_clean_float(feat.get("longitude"), 6) if gps_ok else None,
                    )
                    active_alert_id = alert.id
                    if assessment.status == "Emergency":
                        self._schedule_emergency_dispatch(alert.id)
                alert_id = active_alert_id
            else:
                active_alert_id = None
                alert_id = None

            self._active_alert_id[child_id] = active_alert_id
            self._last_status[child_id] = assessment.status

            # Update baseline ONLY from Safe windows with sensor_contact == True
            updated_stats = self._baseline_tracker.update_if_safe(
                child_id=child_id,
                age=age,
                activity=feat["activity"],
                hour=int(feat["hour"]),
                status=assessment.status,
                hr_mean=_clean_float(feat.get("hr_mean")),
                spo2_median=_clean_float(feat.get("spo2_median")),
                temp_mean=_clean_float(feat.get("skin_temp_mean")),
                sensor_contact=feat["sensor_contact"],
            )
            hr_u_min, hr_u_max = updated_stats.hr_usual_range()
            if assessment.status == "Safe" and feat["sensor_contact"]:
                sync_baseline_to_db(db, child_id, feat["activity"], int(feat["hour"]), updated_stats)

            pred_row = WindowPrediction(
                child_id=child_id,
                window_start=feat["window_start"],
                window_end=feat["window_end"],
                activity=feat["activity"],
                hour=int(feat["hour"]),
                hr_mean=_clean_float(feat.get("hr_mean")),
                hr_slope=_clean_float(feat.get("hr_slope")),
                hr_diff_from_baseline=_clean_float(feat.get("hr_diff_from_baseline")),
                hr_usual_min=hr_u_min,
                hr_usual_max=hr_u_max,
                spo2_min=_clean_float(feat.get("spo2_min")),
                temp_diff=_clean_float(feat.get("temp_diff")),
                acc_max=_clean_float(feat.get("acc_max")),
                jerk_max=_clean_float(feat.get("jerk_max")),
                stillness_after_impact=_clean_float(feat.get("stillness_after_impact")),
                geofence_distance=round(float(feat["geofence_distance"]), 2),
                time_outside=round(float(feat["time_outside"]), 2),
                speed=round(float(feat["speed"]), 2),
                anomaly_score=assessment.anomaly_score,
                predicted_status=assessment.status,
                model_probabilities=assessment.probabilities,
                triggered_by=assessment.triggered_by,
                triggered_rule=assessment.triggered_rule,
                reason=assessment.reason,
                top_shap_features=assessment.top_shap_features,
                consecutive_risky_count=consec_after,
                alert_id=alert_id,
                latitude=_clean_float(feat.get("latitude"), 6),
                longitude=_clean_float(feat.get("longitude"), 6),
                gps_valid=bool(feat["gps_valid"]),
                sensor_contact=bool(feat["sensor_contact"]),
                battery=battery,
            )
            db.add(pred_row)
            self._last_assessment[child_id] = {
                "status": assessment.status,
                "reason": assessment.reason,
                "alert_id": alert_id,
                "hr_usual_min": hr_u_min,
                "hr_usual_max": hr_u_max,
            }

        db.commit()

        # Immediate band-not-worn safeguard on every 1 Hz tick (never emit Safe when band off)
        cached = self._last_assessment.get(
            child_id,
            {
                "status": "Safe",
                "reason": "All vitals and location look normal for this activity.",
                "alert_id": None,
                "hr_usual_min": hr_u_min,
                "hr_usual_max": hr_u_max,
            },
        )
        out_status = cached["status"]
        out_reason = cached["reason"]
        out_alert_id = cached["alert_id"]

        if not sensor_contact and out_status != "Emergency":
            out_status = "Warning"
            out_reason = self.rules["band_not_worn"]["reason"]
            out_alert_id = None

        self.current_timestamp = ts
        return self._build_live_message(
            row=row,
            status=out_status,
            reason=out_reason,
            alert_id=out_alert_id,
            hr_usual_min=cached["hr_usual_min"],
            hr_usual_max=cached["hr_usual_max"],
            battery=battery,
        )

    async def start(
        self,
        db: Session,
        actor_id: str,
        dataset_id: str | None = None,
        child_id: str | None = None,
        speed: float | None = None,
    ) -> dict[str, Any]:
        # If paused and no new dataset requested, simply resume
        if self.state == "paused" and dataset_id is None and self._task is not None and not self._task.done():
            if speed is not None:
                self.set_speed(speed, db)
            self.state = "running"
            self._pause_event.set()
            self._update_session_row(db)
            return self.get_status()

        # Stop any prior replay cleanly
        await self.stop(db)

        q = db.query(Dataset).order_by(Dataset.created_at.desc())
        dataset = q.filter(Dataset.id == dataset_id).first() if dataset_id else q.first()
        if dataset is None:
            raise ValueError("No uploaded dataset found to replay.")

        csv_path = Path(dataset.storage_path)
        if not csv_path.exists():
            raise ValueError("Dataset CSV file no longer exists on disk.")

        self.dataset_id = dataset.id
        self.child_filter = child_id
        self.speed = min(float(self.settings.replay_max_speed), max(0.1, float(speed or self.settings.replay_default_speed)))
        self.current_index = 0
        self.total_rows = int(dataset.row_count)
        self.current_timestamp = None
        self.battery_level = float(self.settings.replay_initial_battery)
        self._buffers.clear()
        self._consecutive_risky.clear()
        self._time_outside.clear()
        self._last_assessment.clear()
        self._active_alert_id.clear()
        self._last_status.clear()
        self._baseline_tracker = CausalBaselineTracker()
        self._stop_flag = False
        self._pause_event.set()
        self.state = "running"

        session = ReplaySession(
            dataset_id=dataset.id,
            child_id=child_id,
            state="running",
            is_test=True,
            speed=self.speed,
            current_index=0,
            total_rows=self.total_rows,
            battery_level=self.battery_level,
            started_by=actor_id,
        )
        db.add(session)
        db.commit()
        db.refresh(session)
        self.session_id = session.id

        self._task = asyncio.create_task(self._run_loop(csv_path, dataset.id, child_id))
        return self.get_status()

    async def pause(self, db: Session) -> dict[str, Any]:
        if self.state == "running":
            self.state = "paused"
            self._pause_event.clear()
            self._update_session_row(db)
        return self.get_status()

    async def stop(self, db: Session) -> dict[str, Any]:
        self._stop_flag = True
        self._pause_event.set()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self.state = "stopped" if self.session_id else "idle"
        self._update_session_row(db)
        return self.get_status()

    def set_speed(self, speed: float, db: Session) -> dict[str, Any]:
        self.speed = min(float(self.settings.replay_max_speed), max(0.1, float(speed)))
        self._update_session_row(db)
        return self.get_status()

    async def _run_loop(self, csv_path: Path, dataset_id: str, child_filter: str | None) -> None:
        session_factory = get_session_factory()
        try:
            for chunk in pd.read_csv(csv_path, chunksize=5000):
                clean, _ = validate_dataframe(chunk, rules=self.rules)
                if child_filter:
                    clean = clean[clean["child_id"].astype(str) == child_filter]
                clean = clean.dropna(subset=["timestamp"])

                for row in clean.to_dict(orient="records"):
                    if self._stop_flag:
                        return
                    await self._pause_event.wait()
                    if self._stop_flag:
                        return

                    db = session_factory()
                    try:
                        live_msg = self.process_single_row(db, row, dataset_id=dataset_id)
                        self.current_index += 1
                        if self.current_index % 10 == 0:
                            self._update_session_row(db)
                    finally:
                        db.close()

                    await self.manager.broadcast(live_msg["child_id"], live_msg)
                    delay = 1.0 / max(self.speed, 0.1)
                    await asyncio.sleep(delay)

            self.state = "completed"
            db = session_factory()
            try:
                self._update_session_row(db)
            finally:
                db.close()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Replay loop crashed: %s", exc)
            self.state = "stopped"
            db = session_factory()
            try:
                self._update_session_row(db)
            finally:
                db.close()


replay_service = ReplayService(ws_manager)
