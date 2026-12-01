import os
from dotenv import load_dotenv

load_dotenv()

#AUTH DETIALS
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
JIRA_CLOUD_ID = os.getenv("JIRA_CLOUD_ID")

#URL DETAILS
AUTH_URL = "https://auth.atlassian.com/oauth/token"
JIRA_SEARCH_URL = (f"https://api.atlassian.com/ex/jira/{JIRA_CLOUD_ID}/rest/api/3/search/jql")

#THROUGHPUT CONSTANTS
STORY_TYPES = '("Story", "Bug")'
THROUGHPUT_PERIOD = "-30d"
PAGE_SIZE = 100

#PROJECT CONSTANTS
PROJECT_KEY = "Content Platform Erebus"