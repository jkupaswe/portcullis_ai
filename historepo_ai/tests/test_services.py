import pytest
from src.services.git_service import fetch_commits, fetch_commit_diff
from src.services.analysis_service import analyze_commits

def test_fetch_commits(mocker):
    mock_repo = "test_repo"
    mock_commits = [{"sha": "abc123", "message": "Initial commit"}]
    mocker.patch('src.services.git_service.get_commits_from_repo', return_value=mock_commits)

    commits = fetch_commits(mock_repo)
    assert commits == mock_commits

def test_fetch_commit_diff(mocker):
    mock_repo = "test_repo"
    mock_sha = "abc123"
    mock_diff = "diff --git a/file.txt b/file.txt"
    mocker.patch('src.services.git_service.get_commit_diff', return_value=mock_diff)

    diff = fetch_commit_diff(mock_repo, mock_sha)
    assert diff == mock_diff

def test_analyze_commits(mocker):
    mock_commits = [{"sha": "abc123", "message": "Initial commit"}]
    expected_analysis = {"total_commits": 1, "messages": ["Initial commit"]}
    mocker.patch('src.services.analysis_service.perform_analysis', return_value=expected_analysis)

    analysis = analyze_commits(mock_commits)
    assert analysis == expected_analysis