from github import Github

class GitHubTools:
    def __init__(self, access_token):
        self.github = Github(access_token)

    def get_repo(self, repo_name):
        return self.github.get_repo(repo_name)

    def fetch_commit_data(self, repo_name, branch='main'):
        repo = self.get_repo(repo_name)
        commits = repo.get_commits(sha=branch)
        return [{'sha': commit.sha, 'message': commit.commit.message, 'author': commit.commit.author.name} for commit in commits]

    def fetch_pull_requests(self, repo_name, state='open'):
        repo = self.get_repo(repo_name)
        pull_requests = repo.get_pulls(state=state)
        return [{'number': pr.number, 'title': pr.title, 'user': pr.user.login} for pr in pull_requests]

    def fetch_issues(self, repo_name, state='open'):
        repo = self.get_repo(repo_name)
        issues = repo.get_issues(state=state)
        return [{'number': issue.number, 'title': issue.title, 'user': issue.user.login} for issue in issues]