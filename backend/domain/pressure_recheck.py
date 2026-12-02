"""Re-judge one loose-wiring suspect point with remeasured values and the original references."""
from typing import Annotated

from pydantic import BaseModel, Field

from core.errors import DomainError
from core.jobs import enqueue
from domain import kernel_pressure, pressure_review, seat_inventory, static_maps

STATES = ("empty", "loaded")


class RemeasureInput(BaseModel):
    load_state: static_maps.LoadState
    tray_ref: seat_inventory.Code
    meter_value: Annotated[float, Field(ge=0, le=1000)]


def _profile(conn, fitting):
    return conn.execute(
        "SELECT profile FROM rental_hulls WHERE code=%s", (fitting["hull"],)
    ).fetchone()["profile"]


def _references(conn, profile, state):
    return conn.execute(
        "SELECT ref,meter_points FROM pressure_references WHERE profile=%s AND load_state=%s "
        "ORDER BY ref LIMIT 160",
        (profile, state),
    ).fetchall()


def _over_line(conn, code):
    fits = pressure_review.scores(conn, code)
    return len(fits) == 2 and any(f["relative_residual"] > f["maximum_residual"] for f in fits)


def case(conn, code):
    return conn.execute("SELECT * FROM pressure_rechecks WHERE fitting=%s", (code,)).fetchone()


def recheck_scores(conn, code):
    return conn.execute(
        "SELECT * FROM pressure_recheck_fits WHERE fitting=%s ORDER BY load_state", (code,)
    ).fetchall()


def queue_scan(conn, row):
    code = row["code"]
    if not _over_line(conn, code):
        raise DomainError(409, "Only a fitting judged outside the reference line can be scanned")
    if case(conn, code) is not None:
        raise DomainError(409, "A suspect point case is already recorded for this fitting")
    return enqueue(conn, "locate_suspect_point", {"code": code})


def scan(conn, code):
    fitting = seat_inventory.load(conn, code, lock=True, phase="assessed")
    if not _over_line(conn, code):
        raise DomainError(409, "Only a fitting judged outside the reference line can be scanned")
    if case(conn, code) is not None:
        raise DomainError(409, "A suspect point case is already recorded for this fitting")
    profile = _profile(conn, fitting)
    trials = {trial["load_state"]: trial["meter_points"] for trial in static_maps.tests(conn, code)}
    passing = []
    for point in range(6):
        clears = True
        for state in STATES:
            history = [
                {"ref": row["ref"], "meter_points": row["meter_points"][:point] + row["meter_points"][point + 1:]}
                for row in _references(conn, profile, state)
            ]
            actual = trials[state][:point] + trials[state][point + 1:]
            _, _, residual, threshold, _ = kernel_pressure.reconstruct(history, actual)
            if residual > threshold:
                clears = False
                break
        if clears:
            passing.append(point)
    if len(passing) != 1:
        raise DomainError(409, f"Masked retraining must clear exactly one shared point, found {len(passing)}")
    conn.execute(
        "INSERT INTO pressure_rechecks(fitting,masked_point) VALUES (%s,%s)", (code, passing[0])
    )
    return {"masked_point": passing[0]}


def submit(conn, row, data, actor):
    code = row["code"]
    open_case = conn.execute(
        "SELECT * FROM pressure_rechecks WHERE fitting=%s FOR UPDATE", (code,)
    ).fetchone()
    if open_case is None:
        raise DomainError(409, "No unique suspect point is open for remeasurement")
    stored = conn.execute(
        "INSERT INTO pressure_remeasurements(fitting,load_state,tray_ref,meter_value,witnessed_by) "
        "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (fitting,load_state) DO NOTHING RETURNING *",
        (code, data.load_state.value, data.tray_ref, data.meter_value, actor),
    ).fetchone()
    if stored is None:
        return conn.execute(
            "SELECT * FROM pressure_remeasurements WHERE fitting=%s AND load_state=%s",
            (code, data.load_state.value),
        ).fetchone()
    collected = conn.execute(
        "SELECT count(*) AS n FROM pressure_remeasurements WHERE fitting=%s", (code,)
    ).fetchone()["n"]
    if collected == 2:
        moved = conn.execute(
            "UPDATE pressure_rechecks SET phase='queued' WHERE fitting=%s AND phase='collecting' RETURNING fitting",
            (code,),
        ).fetchone()
        if moved is not None:
            enqueue(conn, "recheck_seat_pressure", {"code": code})
    return stored


def recheck(conn, code):
    fitting = seat_inventory.load(conn, code, lock=True, phase="assessed")
    open_case = conn.execute(
        "SELECT * FROM pressure_rechecks WHERE fitting=%s AND phase='queued' FOR UPDATE", (code,)
    ).fetchone()
    if open_case is None:
        raise DomainError(409, "Remeasured fitting is not waiting for re-judgment")
    profile = _profile(conn, fitting)
    point = open_case["masked_point"]
    trials = {trial["load_state"]: trial["meter_points"] for trial in static_maps.tests(conn, code)}
    remeasured = {
        row["load_state"]: row["meter_value"]
        for row in conn.execute(
            "SELECT * FROM pressure_remeasurements WHERE fitting=%s", (code,)
        ).fetchall()
    }
    if set(remeasured) != set(STATES):
        raise DomainError(409, "Both empty and loaded remeasurements must be collected first")
    for state in STATES:
        corrected = list(trials[state])
        corrected[point] = remeasured[state]
        projected = kernel_pressure.reconstruct(_references(conn, profile, state), corrected)
        conn.execute(
            "INSERT INTO pressure_recheck_fits(fitting,load_state,corrected_points,reconstructed,kernel_axes,"
            "relative_residual,maximum_residual,training_digest) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (code, state, corrected, *projected),
        )
    conn.execute("UPDATE pressure_rechecks SET phase='assessed' WHERE fitting=%s", (code,))
    return {"states": recheck_scores(conn, code)}


def detail(conn, code):
    open_case = case(conn, code)
    if open_case is None:
        return None
    point = open_case["masked_point"]
    original = {
        trial["load_state"]: trial["meter_points"][point] for trial in static_maps.tests(conn, code)
    }
    remeasurements = conn.execute(
        "SELECT * FROM pressure_remeasurements WHERE fitting=%s ORDER BY load_state", (code,)
    ).fetchall()
    return {
        "case": open_case,
        "original_values": original,
        "remeasurements": remeasurements,
        "fits": recheck_scores(conn, code),
    }
