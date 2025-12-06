def format_commit_history(commit_data):
    formatted_history = []
    for commit in commit_data:
        formatted_commit = {
            "hash": commit["sha"],
            "author": commit["commit"]["author"]["name"],
            "date": commit["commit"]["author"]["date"],
            "message": commit["commit"]["message"],
        }
        formatted_history.append(formatted_commit)
    return formatted_history

def filter_commits_by_author(commit_data, author_name):
    return [commit for commit in commit_data if commit["commit"]["author"]["name"] == author_name]

def get_commit_summary(commit_data):
    return {
        "total_commits": len(commit_data),
        "authors": set(commit["commit"]["author"]["name"] for commit in commit_data),
    }