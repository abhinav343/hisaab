from datetime import date, timedelta


def add_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 Feb
        return d.replace(year=d.year + n, day=28)


def long_term_from(buy: date) -> date:
    """First date a sale counts as long-term: held more than 12 months."""
    return add_years(buy, 1) + timedelta(days=1)


def unlocked_from(buy: date) -> date:
    """First date ELSS units can be redeemed (three-year lock-in)."""
    return add_years(buy, 3) + timedelta(days=1)
