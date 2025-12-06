from flask import Blueprint, request, jsonify
from src.services.git_service import GitService
from src.services.analysis_service import AnalysisService

handlers_bp = Blueprint('handlers', __name__)

git_service = GitService()
analysis_service = AnalysisService()

@handlers_bp.route('/api/commit-history', methods=['POST'])
def get_commit_history():
    data = request.json
    repo_url = data.get('repo_url')
    if not repo_url:
        return jsonify({'error': 'Repository URL is required'}), 400
    
    commit_history = git_service.fetch_commit_history(repo_url)
    return jsonify(commit_history), 200

@handlers_bp.route('/api/analyze-commits', methods=['POST'])
def analyze_commits():
    data = request.json
    commits = data.get('commits')
    if not commits:
        return jsonify({'error': 'Commits data is required'}), 400
    
    analysis_results = analysis_service.analyze_commits(commits)
    return jsonify(analysis_results), 200