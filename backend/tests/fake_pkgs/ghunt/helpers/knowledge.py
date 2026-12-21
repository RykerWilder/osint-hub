from ghunt.errors import GHuntKnowledgeError

user_types = {"GOOGLE_USER": "The user is a Google user."}


def get_user_type_definition(type_name):
    if type_name not in user_types:
        raise GHuntKnowledgeError(type_name)
    return user_types[type_name]
