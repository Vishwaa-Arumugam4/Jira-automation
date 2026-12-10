from typing import Mapping, Optional

import requests


class ApiClient:
    """Send HTTP requests and surface failures without logging request credentials."""

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        payload: Optional[dict] = None,
        params: Optional[Mapping[str, str]] = None,
    ) -> requests.Response:
        response = requests.request(method=method, url=url, headers=headers, json=payload, params=params, timeout=60,)
        try:
            response.raise_for_status()
        except requests.HTTPError as error:
            raise requests.HTTPError(
                f"API {method} request failed for {url} (HTTP {response.status_code}): "
                f"{response.text}",
                response=response,
                request=response.request,
            ) from error
        return response

