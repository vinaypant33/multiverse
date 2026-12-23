"""Every error Multiverse raises on purpose."""


class MultiverseError(Exception):
    """Base class for all Multiverse errors."""


class BrowserNotFoundError(MultiverseError):
    """No genuine Chrome or Edge installation was found."""


class BrowserLaunchError(MultiverseError):
    """The browser did not start or did not open its control port."""


class NavigationError(MultiverseError):
    """A page could not be opened."""


class CdpError(MultiverseError):
    """The browser rejected a command."""

    def __init__(self, method: str, code: int, message: str) -> None:
        super().__init__(f"{method} failed ({code}): {message}")
        self.method = method
        self.code = code


class CdpTimeoutError(MultiverseError):
    """The browser did not answer in time."""


class CdpDisconnectedError(MultiverseError):
    """The connection to the browser is closed."""


class ProfileError(MultiverseError):
    """Base class for profile problems."""


class InvalidProfileNameError(ProfileError):
    """The profile name is not allowed."""


class ProfileExistsError(ProfileError):
    """A profile with this name already exists."""


class ProfileNotFoundError(ProfileError):
    """There is no profile with this name."""


class ProfileInUseError(ProfileError):
    """The profile is already open."""


class ConfirmationRequiredError(ProfileError):
    """A destructive action was requested without confirmation."""
