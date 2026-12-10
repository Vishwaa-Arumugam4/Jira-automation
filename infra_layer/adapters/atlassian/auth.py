import requests
from app.constants import AUTH_URL
from app.validation import validate_text

class AuthUtils:

    def get_access_token(self, client_id, client_secret):
        validate_text(client_id, "client_id")
        validate_text(client_secret, "client_secret")
        response = requests.post(AUTH_URL, data={"grant_type": "client_credentials"}, auth=(client_id, client_secret), headers={"Accept": "application/json"}, timeout=60)
        response.raise_for_status()
        return response.json()["access_token"]

    def get_auth_headers(self, access_token):
        validate_text(access_token, "access_token")

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
            "Content-Type": "application/json"
        }
        return headers