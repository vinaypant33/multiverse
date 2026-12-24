class WebhandError(Exception):
    pass


class BrowserNotFoundError(WebhandError):
    pass


class BrowserLaunchError(WebhandError):
    pass


class NavigationError(WebhandError):
    pass


class CdpError(WebhandError):
    def __init__(self, method: str, code: int, message: str) -> None:
        super().__init__(f"{method} failed ({code}): {message}")
        self.method = method
        self.code = code


class CdpTimeoutError(WebhandError):
    pass


class CdpDisconnectedError(WebhandError):
    pass


class ProfileError(WebhandError):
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


class FrameGoneError(WebhandError):
    pass


class StoppedError(WebhandError):
    pass


class ToolError(WebhandError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class ModelError(WebhandError):
    pass


class VisionError(ModelError):
    pass


class VoiceError(WebhandError):
    pass
