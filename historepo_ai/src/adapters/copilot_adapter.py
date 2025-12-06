from abc import ABC, abstractmethod
import requests

class CopilotAdapter(ABC):
    def __init__(self, api_key):
        self.api_key = api_key
        self.base_url = "https://api.github.com/copilot"

    @abstractmethod
    def generate_code(self, prompt):
        pass

class GitHubCopilotAdapter(CopilotAdapter):
    def generate_code(self, prompt):
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        data = {
            "prompt": prompt,
            "max_tokens": 150
        }
        response = requests.post(f"{self.base_url}/generate", headers=headers, json=data)
        response.raise_for_status()
        return response.json().get("code", "")