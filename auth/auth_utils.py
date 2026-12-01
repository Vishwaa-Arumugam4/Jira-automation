from constants import *
import requests


class AuthUtils:

    def get_access_token(self, client_id, client_secret):
        print(client_id, client_secret)
        response = requests.post(AUTH_URL, data={"grant_type": "client_credentials"}, auth=(client_id, client_secret), headers={"Accept": "application/json"})
        response.raise_for_status()
        return response.json()["access_token"]

    def get_auth_headers(self, access_token):

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
            "Content-Type": "application/json"
        }
        return headers