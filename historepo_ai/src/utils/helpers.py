def format_commit_message(commit):
    return f"{commit['message']} (by {commit['author']})"

def extract_commit_data(commit):
    return {
        'id': commit['id'],
        'message': commit['message'],
        'author': commit['author'],
        'date': commit['date'],
    }

def calculate_commit_statistics(commits):
    return {
        'total_commits': len(commits),
        'authors': len(set(commit['author'] for commit in commits)),
    }