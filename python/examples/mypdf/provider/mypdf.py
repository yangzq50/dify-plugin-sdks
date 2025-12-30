from dify_plugin import ToolProvider
from dify_plugin.errors.tool import ToolProviderCredentialValidationError
import requests

class MyPDFProvider(ToolProvider):
    def _validate_credentials(self, credentials: dict) -> None:
        secret = credentials.get("convertapi_secret")
        if secret:
            try:
                # Simple validation call to check user info
                response = requests.get(f"https://v2.convertapi.com/user?Secret={secret}", timeout=10)
                if response.status_code != 200:
                     raise ToolProviderCredentialValidationError(f"Invalid ConvertAPI Secret: {response.text}")
            except Exception as e:
                # Ignore connection errors for validation to allow soft failure or rethrow?
                # Best to warn user.
                raise ToolProviderCredentialValidationError(f"Error validating Request: {e}")
