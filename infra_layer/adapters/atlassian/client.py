from dataclasses import dataclass, field
from .auth import AuthUtils

@dataclass
class BaseOauth2Client:
    auth_utils : AuthUtils = field(default_factory=AuthUtils)
    auth_token : str = field(init=False)
    headers : dict = field(init=False)

    def __post_init__(self):
        self.auth_token = self.auth_utils.get_access_token(self.client_id, self.client_secret)
        self.headers = self.auth_utils.get_auth_headers(self.auth_token)

    def get_headers(self) -> dict:
        return self.headers

@dataclass
class JiraClient(BaseOauth2Client):
    client_id: str = "ajGZ6sJIQqw1UF5cg4zdqxrC3pPwIEte"
    client_secret : str = "ATOA86aiTb8zhvX1cFnx1iu8hgdB7d8RLD1rQfWouN6FcHBB0pgIrMwVNk4wESnddeKq7203A4B4"
    

@dataclass
class ConfluenceClient(BaseOauth2Client):
    client_id: str = "5cRkZrchBBIELDCUUlUnqw9zTndfOnuB"
    client_secret: str = "ATOAz3wSQz7oVhf8AuPjQo3v1gzdFbjc4EUH_HKsr40cfd8W2D1_dUR_kp9diw0-zuV-A36EAA4E"