class InstaloaderException(Exception):
    pass


class ConnectionException(InstaloaderException):
    pass


class LoginRequiredException(InstaloaderException):
    pass


class PrivateProfileNotFollowedException(InstaloaderException):
    pass


class ProfileNotExistsException(InstaloaderException):
    pass


class QueryReturnedForbiddenException(ConnectionException):
    pass


class TooManyRequestsException(ConnectionException):
    pass
