# cti-cntdel-atlassian-automation
A modular mini service to call jira to fetch raw data

## Release profiles

Install dependencies with `python -m pip install -r requirements.txt`.
Both pipeline entry points select a registered profile from a
`<profile>-<version>` tag (case-insensitive prefix):

| Prefix | Confluence page title | Allowed Jira teams |
| --- | --- | --- |
| `Polaris` | Upcoming Polaris Release | CPES, VP |
| `PAPI` | Upcoming PAPI Release | CPES |
| `Transformers` | Upcoming Transformers Release | CPES |

```python
from app.create_release_page import main as create_page
from app.release_orchestrator import main as publish_release

# Run separately when a placeholder page is needed.
create_page("Polaris-v2.17.211")

# Run for a release, using real merge commits and a release tag.
publish_release(
    ["abc123 Merge pull request #1 from team/feature/CPES-10"],
    "Polaris-v2.17.211",
)
```

These functions make live API requests. Page creation uses only Confluence;
release publishing updates Jira first and publishes the combined notes only
after successful Jira updates. All profiles currently share the existing
Confluence space, parent page, and release template. The template contents and
repository links remain Polaris-specific; selecting another profile changes
routing and page title, not that content.

The configured title is used consistently for page creation, lookup, and updates.
An existing page titled `Polaris Upcoming Release` will not match the new
`Upcoming Polaris Release` profile title: rename the page or adjust the profile
to match before running the pipeline.

### Adding a profile or team

Profiles live in [app/models/release_profile.py](app/models/release_profile.py).
Subclass `ReleaseProfile` with a unique `profile_key`, and set the page name,
allowed teams, and `jira_project_id_mapper`. Subclasses register when their module
is imported; import any separately defined profile modules before resolving tags.
Use `field(default_factory=list)` or a factory for mutable configuration values.

Jira project IDs are distinct from Confluence space IDs. CPES is configured as
`11639`; VP is allowed by the Polaris profile but its ID is not yet configured.
Set its real ID before processing VP issues. Missing mappings raise lookup errors;
unknown profiles, malformed tags, and disallowed teams raise routing errors.
None of these cases defaults to another project.

Generic text checks are disabled: credentials, tokens, page titles, and version
text are not locally checked for emptiness, whitespace, or control characters.
Issue-key format and project-ID type/positivity checks are also disabled.
Configured project IDs are converted to integers for Jira; conversion, lookup,
service, and HTTP errors propagate. Profile routing and commit-structure checks
remain in place. Issue identifiers are still escaped in URLs and JQL queries.

For a mixed release, issues (including epic children from other projects) are
routed before writes and grouped by Jira project. Each project gets its own
fix version with the release tag as its name. Existing issue versions are
preserved and already-versioned issues are skipped.
