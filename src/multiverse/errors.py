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


class FrameGoneError(MultiverseError):
    """A page or frame was replaced while it was being used."""


class StoppedError(MultiverseError):
    """The user stopped everything."""


class ToolError(MultiverseError):
    """A tool could not do its job. The code tells a program what to do next."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class ModelError(MultiverseError):
    """The local model is not available or gave no usable answer."""


class VisionError(ModelError):
    """The vision model or real mouse control is not available."""


class VoiceError(MultiverseError):
    """The microphone, speech recognition or the voice is not available."""
