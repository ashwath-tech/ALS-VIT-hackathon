"""Record confirmed activities and generate local daily or monthly AAC reports."""

import argparse
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from continuum.alerts import Journal
from continuum.gemini_report import fictional_commentary
from continuum.reporting import ACTIVITY_LABELS, aggregate, period_bounds, save_report, seed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Use the small synthetic journal")
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("report", help="Generate one daily or monthly report")
    report.add_argument("period", nargs="?", default=date.today().isoformat(), help="YYYY-MM-DD or YYYY-MM")
    report.add_argument("--gemini", action="store_true", help="Add cloud commentary to a fictional report")
    catch_up = commands.add_parser("catch-up", help="Generate reports for completed days with records")
    catch_up.add_argument("--missing-only", action="store_true")
    log = commands.add_parser("log", help="Record a caregiver-confirmed activity now")
    log.add_argument("activity", choices=ACTIVITY_LABELS)
    log.add_argument("--ml", type=int, help="Documented water volume in mL")
    args = parser.parse_args()
    demo = args.demo
    path = ROOT / ("data/testing/report-demo.db" if demo else "data/continuum.db")
    output = ROOT / ("data/testing/reports" if demo else "data/reports")
    use_gemini = getattr(args, "gemini", False)
    if use_gemini and not demo:
        parser.error("--gemini requires --demo")
    try:
        if args.command == "log":
            if demo:
                parser.error("Manual entries belong in the local journal. The demo fixture is fixed.")
            detail = {"activity": args.activity}
            if args.ml is not None:
                if args.activity != "WATER_CONSUMED" or args.ml <= 0:
                    parser.error("--ml requires WATER_CONSUMED and a positive integer")
                detail["quantity_ml"] = args.ml
            with closing(Journal(path)) as journal:
                journal.record("ACTIVITY_CONFIRMED", None, **detail)
            print("Confirmed activity saved locally.")
            return 0
        if args.command == "report":
            period_bounds(args.period)
        if demo:
            seed(path)
        if not path.is_file():
            raise ValueError("No local journal yet. Start the AAC board or run with --demo.")
        with closing(sqlite3.connect(path)) as db:
            if args.command == "catch-up":
                dates = {
                    datetime.fromtimestamp(stamp).date()
                    for (stamp,) in db.execute("SELECT at_utc FROM events WHERE demo=?", (demo,))
                }
                for day in sorted(dates):
                    if day < date.today() and (
                        not args.missing_only or
                        not all((output / f"{day}.{suffix}").is_file() for suffix in ("json", "html"))
                    ):
                        report_summary = aggregate(db, day.isoformat(), fictional=demo)
                        save_report(db, report_summary, output)
                print(f"Reports saved in {output}")
                return 0
            summary = aggregate(db, args.period, fictional=demo)
            document = save_report(db, summary, output)
            code = 0
            if use_gemini:
                try:
                    first_stamp = db.execute("SELECT min(at_utc) FROM events").fetchone()[0]
                    fixture_day = datetime.fromtimestamp(first_stamp).date() + timedelta(days=1)
                    narrative = fictional_commentary(
                        args.period, expected=summary, fixture_day=fixture_day
                    )
                except (RuntimeError, ValueError) as error:
                    print(f"{error}. Local report saved.", file=sys.stderr)
                    code = 1
                else:
                    document = save_report(db, summary, output, narrative)
            print(document)
            print(f"JSON and printable HTML saved in {output}")
            return code
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
