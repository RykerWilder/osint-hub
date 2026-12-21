async def get_reviews(as_client, gaia_id):
    print("Getting statistics")
    if gaia_id == "108123456789012345678":
        return "", {"Reviews": 12, "Ratings": 30, "Photos": 4, "Videos": 0}
    if gaia_id == "109000000000000000001":
        return "failed", {}
    return "empty", {}
