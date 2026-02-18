import datetime as dt


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def today_date() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d")
