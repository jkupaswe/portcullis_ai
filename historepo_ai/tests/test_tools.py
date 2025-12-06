import pytest
from src.tools.github_tools import fetch_commit_data
from src.tools.history_tools import format_commit_history

def test_fetch_commit_data(mocker):
    mock_response = {
        "commit": {
            "message": "Initial commit",
            "author": {
                "name": "John Doe",
                "email": "john.doe@example.com"
            }
        }
    }
    mocker.patch('src.tools.github_tools.requests.get', return_value=mock_response)
    
    result = fetch_commit_data("repo_owner", "repo_name", "commit_sha")
    assert result['message'] == "Initial commit"
    assert result['author']['name'] == "John Doe"

def test_format_commit_history():
    commits = [
        {"sha": "abc123", "message": "First commit"},
        {"sha": "def456", "message": "Second commit"}
    ]
    formatted_history = format_commit_history(commits)
    assert len(formatted_history) == 2
    assert formatted_history[0] == "abc123: First commit"
    assert formatted_history[1] == "def456: Second commit"