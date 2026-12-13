"""Step 10 check: exported records validate against the JSON record schema and
the payout list excludes flagged / failed records."""

import copy
import csv
import json
import os

import jsonschema

import quality
from conftest import SCHEMA_PATH
from export import build_record, export_completed
from helpers import FULL_PLAN, drive
from store import Store


def _schema():
    with open(SCHEMA_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_record_validates_against_schema(script):
    s = drive(script, FULL_PLAN, respondent_id="r_clean01")
    qr = quality.evaluate(s, script)
    record = build_record(s, script, qr)
    jsonschema.validate(record, _schema())


def test_export_writes_valid_records_and_filters_payouts(script, tmp_path):
    db = os.path.join(tmp_path, "t.db")
    store = Store(f"sqlite:///{db}")

    clean = drive(script, FULL_PLAN, respondent_id="r_clean01")
    store.save_session(clean, wa_phone="919000000001")

    flagged_plan = copy.deepcopy(FULL_PLAN)
    flagged_plan["AC1"] = "red"            # fails attention check
    flagged_plan["V3"] = "other@okhdfc"    # distinct UPI (not a duplicate)
    flagged = drive(script, flagged_plan, respondent_id="r_flag01")
    store.save_session(flagged, wa_phone="919000000002")

    out_dir = os.path.join(tmp_path, "out")
    summary = export_completed(store, script, out_dir)
    assert summary["records"] == 2
    assert summary["payouts"] == 1          # the flagged record is excluded

    schema = _schema()
    with open(os.path.join(out_dir, "records.json"), encoding="utf-8") as fh:
        records = json.load(fh)
    assert len(records) == 2
    for rec in records:
        jsonschema.validate(rec, schema)

    with open(os.path.join(out_dir, "payouts.csv"), encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["respondent_id"] == "r_clean01"
    assert rows[0]["upi"] == "test@okaxis"
    store.close()
