class MultiverseError(Exception):
    pass


class BrowserNotFoundError(MultiverseError):
    pass


class BrowserLaunchError(MultiverseError):
    pass


class NavigationError(MultiverseError):
    pass


class CdpError(MultiverseError):
    def __init__(self, method: str, code: int, message: str) -> None:
        super().__init__(f"{method} failed ({code}): {message}")
        self.method = method
        self.code = code


class CdpTimeoutError(MultiverseError):
    pass


class CdpDisconnectedError(MultiverseError):
    pass


class ProfileError(MultiverseError):
    pass


class InvalidProfileNameError(ProfileError):
    pass


class ProfileExistsError(ProfileError):
    pass


class ProfileNotFoundError(ProfileError):
    pass


class ProfileInUseError(ProfileError):
    pass


class ConfirmationRequiredError(ProfileError):
    pass


class FrameGoneError(MultiverseError):
    pass


class StoppedError(MultiverseError):
    pass


class ToolError(MultiverseError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class ModelError(MultiverseError):
    pass


class VisionError(ModelError):
    pass


class VoiceError(MultiverseError):
    pass
