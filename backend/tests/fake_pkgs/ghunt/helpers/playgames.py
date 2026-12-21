from types import SimpleNamespace as NS


async def search_player(ghunt_creds, as_client, query):
    if query == "broken@gmail.com":
        raise RuntimeError("Play Games answered 500")
    if query == "jane.doe@gmail.com":
        return [NS(name="JaneDoe", id="g1234567890", avatar_url="https://lh3.googleusercontent.com/avatar")]
    return []
