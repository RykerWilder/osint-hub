class _Client:
    async def aclose(self):
        pass


def get_httpx_client():
    return _Client()
