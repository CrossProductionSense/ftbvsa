# free signals: https://194-242-56-10.sslip.io/m/gh
"""Daily pipeline: fetch all sources → AI processing → generate report."""
from datetime import datetime
from sqlalchemy import func

from ..time_utils import beijing_today, to_beijing_naive
from ..database import SessionLocal
from ..models import Article, FetchLog


def run_daily_pipeline():
    """Run the full daily pipeline: fetch → classify → report."""
    db = SessionLocal()
    try:
        from .email_fetcher import fetch_all_emails
        from .web_fetcher import fetch_all_web
        from .classifier import process_unclassified

        email_new = fetch_all_emails(db, lookback_days=2)
        web_new = fetch_all_web(db, lookback_days=7)

        unclassified = db.query(Article).filter(
            Article.domains == [],
            Article.relevance_score == 0,
        ).count()

        processed = process_unclassified(db)

        # Generate daily report
        if email_new + web_new + processed > 0:
            from ..routers.daily_report import do_generate_report
            do_generate_report(db, beijing_today())

        print(f"[{datetime.now()}] Pipeline done: email={email_new}, web={web_new}, "
              f"processed={processed}")

    except Exception as e:
        print(f"[{datetime.now()}] Pipeline error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

def run_catchup_pipeline(fetch_lookback_days: int | None = None, report_backfill_days: int | None = None):
    """Run a wider catch-up pass after downtime and rebuild recent reports."""
    db = SessionLocal()
    try:
        from .email_fetcher import fetch_all_emails
        from .web_fetcher import fetch_all_web
        from .classifier import process_unclassified
        from ..routers.daily_report import backfill_missing_reports

        downtime_days = _days_since_latest_activity(db)
        fetch_days = fetch_lookback_days or downtime_days
        fetch_days = min(max(fetch_days, 3), 90)

        email_new = fetch_all_emails(db, lookback_days=fetch_days)
        web_new = fetch_all_web(db, lookback_days=fetch_days)
        processed = 0
        for _ in range(10):
            n = process_unclassified(db)
            if n == 0:
                break
            processed += n
        rebuilt = backfill_missing_reports(db)

        print(
            f"[{datetime.now()}] Catch-up done: days={fetch_days}, email={email_new}, web={web_new}, "
            f"processed={processed}, reports={len(rebuilt)}"
        )
    except Exception as e:
        print(f"[{datetime.now()}] Catch-up pipeline error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()


def _days_since_latest_activity(db) -> int:
    """Return catch-up days based on the most recent article/fetch activity."""
    today = beijing_today()
    latest_article = db.query(func.max(Article.fetched_at)).scalar()
    latest_fetch = db.query(func.max(FetchLog.fetched_at)).scalar()

    candidates = [to_beijing_naive(value) for value in (latest_article, latest_fetch)]
    candidates = [value for value in candidates if value is not None]
    if not candidates:
        return 90

    latest = max(candidates)
    return max(1, min(90, (today - latest.date()).days + 1))
