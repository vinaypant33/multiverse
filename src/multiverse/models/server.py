"""Talk to a local model server that uses the OpenAI format, such as LM Studio."""

from __future__ import annotations

import logging
from ipaddress import ip_address
from typing import Any
from urllib.parse import urlsplit

import httpx

from multiverse.errors import ModelError

logger = logging.getLogger(__name__)


def is_this_computer(url: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    if parts.hostname == "localhost":
        return True
    try:
        return ip_address(parts.hostname).is_loopback
    except ValueError:
        return False


class ModelServer:
    """One model on one server."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        context_length: int,
        request_timeout: float,
        load_timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._url = base_url.rstrip("/")
        self._root = self._url.removesuffix("/v1")
        self._model = model
        self._request_timeout = request_timeout
        self._load_timeout = load_timeout
        self._http = httpx.AsyncClient(transport=transport, trust_env=False)
        self._loaded_by_us: str | None = None
        # What the loaded model really offers, which can differ from the request.
        self.context_length = context_length

    async def ensure_loaded(self) -> None:
        """Load the model in LM Studio first.

        LM Studio can hang when a normal request has to load the model, so it
        is loaded explicitly. Other servers do not offer this and are skipped.
        """
        try:
            response = await self._http.get(f"{self._root}/api/v1/models", timeout=10)
        except httpx.HTTPError as error:
            raise ModelError(
                "The local model server is not running. Start the server in LM Studio."
            ) from error
        if response.status_code != 200:
            return
        try:
            models = response.json()["models"]
            for model in models:
                for item in model["loaded_instances"]:
                    if item.get("id") == self._model:
                        length = item.get("config", {}).get("context_length")
                        self.context_length = length or self.context_length
                        return
            known = any(model["key"] == self._model for model in models)
        except (ValueError, KeyError, TypeError, AttributeError):
            return  # a different server that happens to use the same address
        if not known:
            raise ModelError(f"LM Studio does not have the model '{self._model}'.")
        logger.info("Loading the local model.")
        try:
            answer = await self._http.post(
                f"{self._root}/api/v1/models/load",
                json={"model": self._model, "context_length": self.context_length},
                timeout=self._load_timeout,
            )
        except httpx.TimeoutException as error:
            raise ModelError("LM Studio did not load the model in time.") from error
        except httpx.HTTPError as error:
            raise ModelError("LM Studio could not load the model.") from error
        if answer.status_code != 200:
            raise ModelError("LM Studio could not load the model. It may need more memory.")
        self._loaded_by_us = answer.json().get("instance_id", self._model)

    async def chat(self, messages: list[dict[str, Any]], **options: Any) -> dict[str, Any]:
        """Send one request and return the message the model wrote."""
        try:
            response = await self._http.post(
                f"{self._url}/chat/completions",
                json={"model": self._model, "temperature": 0, "messages": messages, **options},
                timeout=self._request_timeout,
            )
            response.raise_for_status()
            message = response.json()["choices"][0]["message"]
        except httpx.TimeoutException as error:
            raise ModelError("The local model did not answer in time.") from error
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            raise ModelError("The request to the local model failed.") from error
        if not isinstance(message, dict):
            raise ModelError("The request to the local model failed.")
        return message

    async def close(self) -> None:
        """Free the memory again if this object loaded the model."""
        try:
            if self._loaded_by_us:
                await self._http.post(
                    f"{self._root}/api/v1/models/unload",
                    json={"instance_id": self._loaded_by_us},
                    timeout=20,
                )
        except httpx.HTTPError:
            logger.warning("The model could not be unloaded.")
        finally:
            self._loaded_by_us = None
            await self._http.aclose()
