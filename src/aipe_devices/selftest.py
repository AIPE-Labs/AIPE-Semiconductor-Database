"""Self-test of an installation: the records are present and one loss point reproduces.

Run as ``aipe-devices self-test`` from any directory. It needs no checkout and no file.
It fails when the device records are absent: a self-test that passes on an empty
database would be a defect.
"""

import math

KNOWN_DEVICE = "wolfspeed_c3m0075120k"
EXPECTED_DEVICES = 163
# Loss of the reference position below at 398.15 K, computed from the record of
# KNOWN_DEVICE (revision 1) by SwitchLossEvaluator; W.
REFERENCE = {
    "conduction_loss": 1.8028333333333333,
    "turn_off_loss": 3.9723979500000004,
    "total_loss": 5.7752312833333335,
}
TOLERANCE = 1e-9


def reference_stress():
    """A small switch stress built in memory: 100 kHz, 800 V, triangular current, soft turn-on."""
    from aipe_core import ConductionInterval, Provenance, SwitchingEvent, SwitchStress

    provenance = Provenance(
        "analytical", "ideal_switching", "aipe.semiconductor-database", "self-test"
    )
    return SwitchStress(
        "class.self-test",
        1e-5,
        800.0,
        (ConductionInterval(0.0, 5e-6, -10.0, 10.0),),
        (
            SwitchingEvent(0.0, "turn_on", 800.0, -10.0, "soft"),
            SwitchingEvent(5e-6, "turn_off", 800.0, 10.0, "hard"),
        ),
        "current_direction",
        provenance,
    )


def evaluate_reference(database=None) -> dict:
    from aipe_devices.api import Database
    from aipe_devices.repository.json_repository import JsonDeviceRepository
    from aipe_devices.services.loss.switch import SwitchLossEvaluator, operating_point

    database = database or Database()
    device = JsonDeviceRepository(database.root / "canonical").get(KNOWN_DEVICE)
    result = SwitchLossEvaluator(reference_stress()).evaluate_detailed(
        device=device, operating_point=operating_point(junction_temperature=398.15)
    )
    parts = result.breakdown()
    return {name: parts[name] for name in REFERENCE}


def run() -> dict:
    """Checks as a report; ``ok`` is False when any check fails. Raises nothing."""
    from aipe_devices import __version__
    from aipe_devices.api import Database, QueryError

    report = {"package": "aipe-devices", "version": __version__, "checks": [], "ok": False}

    def check(name, passed, detail):
        report["checks"].append({"check": name, "passed": bool(passed), "detail": detail})
        return passed

    try:
        database = Database()
    except QueryError as exc:
        check("records_present", False, exc.message)
        return report
    report["data_root"] = str(database.root)
    count = database.summary()["collections"]["canonical"]["devices"]
    present = check(
        "records_present", count == EXPECTED_DEVICES, f"{count} canonical device records"
    )
    try:
        found = database.get_device(KNOWN_DEVICE)
        looked_up = check(
            "known_device_lookup",
            found["identity"]["part_number"] == "C3M0075120K" and len(found["records"]) >= 5,
            f"{found['identity']['manufacturer']} {found['identity']['part_number']}, "
            f"{len(found['records'])} records, rights status "
            f"{found['sources'][0]['rights']['status']}",
        )
    except QueryError as exc:
        looked_up = check("known_device_lookup", False, exc.message)
    evaluated = False
    if looked_up:
        try:
            values = evaluate_reference(database)
            evaluated = check(
                "loss_point_reproduces",
                all(
                    math.isclose(values[name], REFERENCE[name], rel_tol=TOLERANCE)
                    for name in REFERENCE
                ),
                {"computed_W": values, "stored_W": REFERENCE, "relative_tolerance": TOLERANCE},
            )
        except Exception as exc:  # noqa: BLE001 - a self-test reports, it does not crash
            check("loss_point_reproduces", False, f"{type(exc).__name__}: {exc}")
    report["ok"] = bool(present and looked_up and evaluated)
    return report
