
import requests
import json
import sys
from constants import *
from jira.jira import JiraAPICaller

def main():
    try:
        jira_caller = JiraAPICaller(CLIENT_ID, CLIENT_SECRET)
        jira_caller.run(input="throughput")

    except requests.exceptions.RequestException as error:
        print(f"Jira API error: {error}")
        sys.exit(1)

    except Exception as error:
        print(f"Error: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
 