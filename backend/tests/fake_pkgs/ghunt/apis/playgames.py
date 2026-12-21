from datetime import datetime
from types import SimpleNamespace as NS


class PlayGames:
    def __init__(self, creds):
        self.creds = creds

    async def get_profile(self, as_client, player_id):
        return True, NS(
            profile_settings=NS(profile_visible=True),
            gamertag="JaneD",
            title="Explorer",
            experience_info=NS(current_level=NS(level=42), total_unlocked_achievements=310),
            last_played_app=NS(app_name="Chess Online", timestamp_millis=datetime(2024, 6, 1, 20, 0)),
        )
