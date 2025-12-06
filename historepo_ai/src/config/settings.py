# settings.py

import os

class Config:
    DEBUG = os.getenv('DEBUG', 'False') == 'True'
    API_KEY = os.getenv('API_KEY', 'your_api_key_here')
    GITHUB_API_URL = os.getenv('GITHUB_API_URL', 'https://api.github.com')
    COPILOT_API_URL = os.getenv('COPILOT_API_URL', 'https://api.github.com/copilot')
    MODEL_NAME = os.getenv('MODEL_NAME', 'default_model')
    TIMEOUT = int(os.getenv('TIMEOUT', 30))

class DevelopmentConfig(Config):
    DEBUG = True

class ProductionConfig(Config):
    DEBUG = False

config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
}