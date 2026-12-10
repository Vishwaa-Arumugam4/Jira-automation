from dataclasses import dataclass, field
from string import hexdigits
from typing import List, Optional, Tuple
from app.validation import InputValidationError, validate_issue_key, validate_text
from app.strategies.branch.feature_strategy import FeatureStrategy
from app.strategies.branch.bug_strategy import BugStrategy
from app.strategies.branch.epic_strategy import EpicStrategy


@dataclass
class ParsedCommit:
    raw: str
    commit_hash: str
    pr_number: int
    owner: str
    branch_name: str
    category: str
    issue_key: Optional[str]
    message: str
    author: Optional[str] = None


@dataclass
class PRProcessingResult:
    features: FeatureStrategy
    epics: EpicStrategy
    bugs: BugStrategy
    commits: List[ParsedCommit]


def _split_author(line: str) -> Tuple[str, Optional[str]]:
    message, separator, suffix = line.rpartition(" (author:")
    if not separator:
        return line, None
    if not suffix.endswith(")"):
        raise InputValidationError("Invalid commit author suffix; expected '(author: name)'.")

    author = suffix[:-1].strip()
    if len(author.splitlines()) != 1:
        raise InputValidationError("Invalid commit author suffix; provide a non-empty author.")
    return message, author


def _parse_merge_message(message: str) -> Tuple[int, str]:
    prefix = "Merge pull request #"
    if not message.startswith(prefix):
        raise InputValidationError("Invalid merge commit message; expected 'Merge pull request #N from owner/branch'.")
    pr_number, _, source = message[len(prefix):].partition(" from ")
    if not source:
        raise InputValidationError("Invalid merge commit message; missing ' from owner/branch'.")
    if not pr_number.isascii() or not pr_number.isdecimal():
        raise InputValidationError("Invalid commit PR number; expected a positive integer.")
    try:
        number = int(pr_number)
    except ValueError as error:
        raise InputValidationError("Invalid commit PR number; integer is too large.") from error
    if number <= 0:
        raise InputValidationError("Invalid commit PR number; expected a positive integer.")
    return number, source


def _find_issue_key(ticket: str) -> Optional[str]:
    project, _, remainder = ticket.partition("-")
    number = remainder.partition("-")[0]
    try:
        return validate_issue_key(f"{project}-{number}")
    except InputValidationError:
        return None


def _parse_branch(source: str) -> Tuple[str, str, str, str]:
    parts = source.split("/")
    if len(parts) < 3 or not all(parts):
        raise InputValidationError("Invalid merge commit branch; expected owner/category/ticket.")
    invalid_characters = any(char.isspace() or char in "~^:?*[\\" for char in source)
    invalid_parts = any(part.startswith(".") or part.endswith(".lock") for part in parts)
    invalid_sequence = ".." in source or "@{" in source or source.endswith(".")
    if invalid_characters or invalid_parts or invalid_sequence:
        raise InputValidationError("Invalid merge commit branch; use a valid Git branch path.")

    owner, _, branch_name = source.partition("/")
    return owner, branch_name, parts[1], parts[2]


def _parse_commit(commit: str) -> ParsedCommit:
    if not isinstance(commit, str):
        raise InputValidationError("commit must be a non-empty string.")
    line = validate_text(commit.strip(), "commit")
    line, author = _split_author(line)
    header = line.split(maxsplit=1)
    if len(header) != 2:
        raise InputValidationError("Invalid merge commit; expected '<hash> Merge pull request #N from owner/branch'.")
    commit_hash, message = header
    if not 4 <= len(commit_hash) <= 64 or not set(commit_hash).issubset(hexdigits):
        raise InputValidationError("Invalid merge commit hash; expected 4 to 64 hexadecimal characters.")

    pr_number, source = _parse_merge_message(message)
    owner, branch_name, category, ticket = _parse_branch(source)

    return ParsedCommit(
        raw=commit,
        commit_hash=commit_hash,
        pr_number=pr_number,
        owner=owner,
        branch_name=branch_name,
        category=category,
        issue_key=_find_issue_key(ticket),
        message=message,
        author=author,
    )


@dataclass
class PRProcessor:
    """Extract merge metadata and group issue keys without contacting Jira."""

    commits: List[str] = field(default_factory=list)

    def process(self) -> PRProcessingResult:
        """Return groups and metadata; unrelated categories stay out of Jira groups.

        Input is Git's one-line merge message with owner/category/ticket branches.
        An optional trailing "(author: ...)" is stored separately from the message.
        Branch names exclude the owner. Original lines and input order are preserved.
        Invalid inputs raise InputValidationError (a ValueError) with a 1-based
        commit position. No partial results are returned; an empty list is valid.
        """
        if not isinstance(self.commits, list):
            raise InputValidationError("commits must be a list of merge commit strings.")
        feature_ids = []
        epic_ids = []
        bug_ids = []
        parsed_commits = []

        # Later categories take priority, matching the original feature/epic/bug order.
        destinations = dict.fromkeys(BugStrategy.category, bug_ids)
        destinations.update(dict.fromkeys(EpicStrategy.category, epic_ids))
        destinations.update(dict.fromkeys(FeatureStrategy.category, feature_ids))

        for index, commit in enumerate(self.commits, start=1):
            try:
                parsed = _parse_commit(commit)
                target = destinations.get(parsed.category)
                if target is not None:
                    if parsed.issue_key is None:
                        raise InputValidationError("Missing or invalid Jira issue key in commit.")
                    target.append(parsed.issue_key)
            except InputValidationError as error:
                raise InputValidationError(f"Invalid commit {index}: {error}") from error
            parsed_commits.append(parsed)

        return PRProcessingResult(
            features=FeatureStrategy(feature_ids=feature_ids),
            epics=EpicStrategy(epic_ids=epic_ids),
            bugs=BugStrategy(bug_ids=bug_ids),
            commits=parsed_commits,
        )