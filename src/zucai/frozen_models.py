"""Read actual frozen forecasts and the independent Dixon–Coles experiment input.

These readers never consult the current formal-model configuration. A switched
batch can supply old experiments only through its verified old-model attachment.
"""

from pathlib import Path

from zucai.cloud_feeds import digest
from zucai.forecast_archive import MANIFEST, _path, _read, validate_dixon_coles, verify_forecasts
from zucai.forecast_publication import _validated_receipt, publication_times
from zucai.formal_model import DIXON_COLES, frozen_formal_model
from zucai.report.render import _timestamp, load_batch

OLD_MODEL_MISSING = "dixon_coles_missing"
OLD_MODEL_REASONS = frozenset(
    {
        OLD_MODEL_MISSING,
        "dixon_coles_failed",
        "dixon_coles_timeout",
        "dixon_coles_memory",
        "dixon_coles_publication_failed",
    }
)


def frozen_batch_path(forecast):
    """Accept a manifest forecast entry or its archive-relative file/directory."""
    name = forecast["path"] if isinstance(forecast, dict) else str(forecast)
    return (
        name
        if name == "forecast.json" or name.endswith("/forecast.json")
        else name.rstrip("/") + "/forecast.json"
    )


def load_frozen_batch(archive, forecast, *, allow_unknown_odds_time=False):
    """Read the actual frozen model through the existing hash-checked batch reader."""
    batch = load_batch(
        _path(Path(archive), frozen_batch_path(forecast)),
        allow_unknown_odds_time=allow_unknown_odds_time,
    )
    frozen_formal_model(batch)
    return batch


def old_batch_path(forecast, formal_batch):
    if frozen_formal_model(formal_batch).name == DIXON_COLES:
        return frozen_batch_path(forecast)
    return forecast.get("dixon_coles_path") if isinstance(forecast, dict) else None


def load_old_batch(
    archive, forecast, *, run_id, formal_batch=None, manifest=None, require_publication=False
):
    """Return ``(old_batch, None)`` or ``(None, fixed_missing_reason)``.

    A supplied formal batch must already have passed ``load_batch``. The shadow
    body is useful to the isolated experiment stage before post-push confirmation;
    prospective scoring separately checks its own publication receipt.
    """
    archive = Path(archive)
    parent = load_frozen_batch(archive, forecast) if formal_batch is None else formal_batch
    if frozen_formal_model(parent).name == DIXON_COLES:
        return parent, None
    if not isinstance(forecast, dict):
        manifest = _read(archive / MANIFEST) if manifest is None else manifest
        name = frozen_batch_path(forecast)
        forecast = next(
            (
                entry
                for entry in manifest["runs"][run_id]["forecasts"].values()
                if frozen_batch_path(entry) == name
            ),
            {"path": name.removesuffix("/forecast.json")},
        )
    path = old_batch_path(forecast, parent)
    if path is None:
        return None, OLD_MODEL_MISSING
    expected = frozen_batch_path(forecast).removesuffix("forecast.json") + "dixon_coles.json"
    if path != expected:
        raise ValueError("旧模型后台附件路径与批次不符")
    manifest = _read(archive / MANIFEST) if manifest is None else manifest
    if path not in manifest["files"] or digest(_path(archive, path)) != manifest["files"][path]:
        raise ValueError("旧模型后台附件 SHA256 不符")
    document = validate_dixon_coles(_read(_path(archive, path)), parent, run_id)
    if (
        require_publication
        and _validated_receipt(archive, forecast, path, "dixon_coles_", manifest["files"][path])
        is None
    ):
        return None, "dixon_coles_publication_failed"
    if document["status"] != "complete":
        return None, document["reason_code"]
    # This is an effective input view, never a rewrite of the formal original.
    batch = {
        "schema_version": 2,
        **{key: parent[key] for key in ("mode", "input")},
        **{
            key: document[key]
            for key in ("batch_id", "generated_utc", "as_of_utc", "models", "predictions")
        },
        "probability_type": "P2",
        "validation_status": "league_gated",
        "bet_allowed": False,
        "formal_model": DIXON_COLES,
        "formal_model_version": None,
    }
    if any("model_definition" in model for model in batch["models"]):
        batch["model_definition_schema"] = 1
    return batch, None


def load_old_forecasts(archive, as_of, *, publications=None, audit=None):
    """Load old experiment baselines, with the old artifact's own hash and clock.

    Unavailable old batches contribute no probability rows. Optional ``audit``
    receives their identities and reasons. Old/default archives retain exactly
    the existing ``load_forecasts`` result, including its publication evidence.
    """
    from zucai.scoreboard.score import instant, load_forecasts

    archive = Path(archive)
    manifest = verify_forecasts(archive)
    publications = publication_times(archive, manifest) if publications is None else publications
    actual = load_forecasts(archive, as_of, publications=publications)
    by_path = {}
    for row in actual:
        by_path.setdefault(row["forecast_path"], []).append(row)
    rows = []
    entries = {
        frozen_batch_path(entry): (run_id, entry)
        for run_id, run in (manifest or {}).get("runs", {}).items()
        for entry in run["forecasts"].values()
    }
    for name in sorted(entries):
        run_id, entry = entries[name]
        parent = load_frozen_batch(archive, entry)
        if _timestamp(parent["generated_utc"]) > instant(as_of):
            continue
        if frozen_formal_model(parent).name == DIXON_COLES:
            rows.extend(by_path.get(name, ()))
            continue
        old, reason = load_old_batch(
            archive,
            entry,
            run_id=run_id,
            formal_batch=parent,
            manifest=manifest,
            require_publication=True,
        )
        if old is None:
            if audit is not None:
                audit.append(dict(batch_id=parent["batch_id"], forecast_path=name, reason=reason))
            continue
        if _timestamp(old["generated_utc"]) > instant(as_of):
            continue
        path = old_batch_path(entry, parent)
        evidence = _validated_receipt(archive, entry, path, "dixon_coles_", manifest["files"][path])
        scope = (
            by_path[name][0]["batch_scope"]
            if by_path.get(name)
            else parent.get("input", {}).get("scope")
        )
        for prediction in old["predictions"]:
            rows.append(
                {
                    **prediction,
                    **(
                        {"model_definition_schema": old["model_definition_schema"]}
                        if "model_definition_schema" in old
                        else {}
                    ),
                    **{key: old[key] for key in ("batch_id", "generated_utc", "as_of_utc", "mode")},
                    "batch_scope": scope,
                    "published_utc": evidence["published_utc"] if evidence else None,
                    "publication_evidence": evidence,
                    "forecast_path": path,
                    "forecast_sha256": manifest["files"][path],
                }
            )
    return rows
