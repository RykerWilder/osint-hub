from datetime import datetime, timezone
from types import SimpleNamespace as NS


def _event(day, title, hours, location="", creator="Jane D."):
    start = datetime(2024, 5, day, 9, 0, tzinfo=timezone.utc)
    end = start.replace(hour=9 + hours)
    return NS(
        summary=title,
        description="",
        location=location,
        html_link=f"https://www.google.com/calendar/event?eid=e{day}",
        start=NS(date_time=start),
        end=NS(date_time=end),
        creator=NS(email="jane.doe@gmail.com", display_name=creator),
    )


async def fetch_all(ghunt_creds, as_client, email_address):
    if email_address != "jane.doe@gmail.com":
        return False, None, None
    cal = NS(id=email_address, summary=email_address, time_zone="Europe/Rome")
    items = [_event(1, "Gym", 1), _event(2, "Dentist", 1, "Via Roma 1, Milano"), _event(3, "Team offsite", 8, creator="Jane Doe")]
    return True, cal, NS(items=items)
