from typing import List, Dict

class AnalysisService:
    def __init__(self, git_service):
        self.git_service = git_service

    def analyze_commits(self, repo_path: str) -> List[Dict]:
        commits = self.git_service.fetch_commits(repo_path)
        insights = []

        for commit in commits:
            insight = self.generate_insight(commit)
            insights.append(insight)

        return insights

    def generate_insight(self, commit) -> Dict:
        return {
            "commit_id": commit.id,
            "author": commit.author,
            "message": commit.message,
            "date": commit.date,
            "files_changed": commit.files_changed,
            "stats": self.calculate_stats(commit)
        }

    def calculate_stats(self, commit) -> Dict:
        return {
            "additions": commit.additions,
            "deletions": commit.deletions,
            "total": commit.additions + commit.deletions
        }