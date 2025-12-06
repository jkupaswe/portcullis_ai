from typing import List

class PromptTemplates:
    def __init__(self):
        self.templates = {
            "greeting": "Hello! How can I assist you today?",
            "commit_summary": "Please provide a summary of the recent commits.",
            "repository_info": "Can you give me details about the repository?",
            "error_handling": "I'm sorry, but I couldn't process your request. Could you please rephrase it?"
        }

    def get_template(self, key: str) -> str:
        return self.templates.get(key, "Template not found.")

    def list_templates(self) -> List[str]:
        return list(self.templates.keys())