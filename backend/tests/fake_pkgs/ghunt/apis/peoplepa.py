from datetime import datetime
from types import SimpleNamespace as NS


def _person(gaia, email, *, containers=("PROFILE",), custom_photo=True, services=()):
    c = "PROFILE"
    photo = NS(url="https://lh3.googleusercontent.com/a-/photo", isDefault=not custom_photo)
    return NS(
        personId=gaia,
        sourceIds={k: NS(lastUpdated=datetime(2024, 3, 9, 14, 5)) for k in containers},
        emails={c: NS(value=email)} if c in containers else {},
        names={c: NS(fullname="")},
        profileInfos={c: NS(userTypes=["GOOGLE_USER", "UNKNOWN_TYPE"])} if c in containers else {},
        profilePhotos={c: photo} if c in containers else {},
        coverPhotos={},
        inAppReachability={c: NS(apps=list(services))} if services else {},
        extendedData=NS(dynamiteData=NS(entityType="PERSON", customerId=""), gplusData=NS(isEntrepriseUser=False)),
    )


PEOPLE = {
    "jane.doe@gmail.com": _person("108123456789012345678", "jane.doe@gmail.com", services=("Youtube", "Gmail")),
    "plain@gmail.com": _person("109000000000000000001", "plain@gmail.com", custom_photo=False),
    "broken@gmail.com": _person("109000000000000000002", "broken@gmail.com"),
    "contact@example.com": _person("109000000000000000003", "contact@example.com", containers=("CONTACT",)),
}


class PeoplePaHttp:
    def __init__(self, creds):
        self.creds = creds

    async def people_lookup(self, as_client, email, params_template="just_gaia_id"):
        assert params_template == "max_details"
        p = PEOPLE.get(email)
        return (p is not None), p
