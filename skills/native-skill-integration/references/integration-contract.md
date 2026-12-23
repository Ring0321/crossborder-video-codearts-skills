# Existing application integration contract

This is a reusable abstraction of the integration work. Substitute the target project's implemented API, schema and authorizations.

| Boundary | Input | Observable result |
| --- | --- | --- |
| Website → analysis service | Session-derived owner, allowed operation, bounded multipart files | Owner-scoped job ID and state |
| Analysis → planning | Versioned brief, SKU, structured scenes, workflow, material hashes | Native independent draft; preserve prior records |
| Analysis → review | Versioned report, SKU, creative ID, exact video digest, issues | Accepted auxiliary note for matching target or explicit rejection |
| Result retrieval | Task ID and authorized owner | Complete ZIP and status, or a controlled error |
| Service interruption | Existing site operation while analysis is down | Original creation, drafts and approvals remain available |

## Representative acceptance cases

| Case | Setup | Expected |
| --- | --- | --- |
| Valid plan | Owned example images and current schema | The website restores fields and image references; original confirmation still applies |
| Wrong SKU | Report for another approved product | Rejected and original note remains |
| Wrong MP4 hash | Different test video | Rejected and original approval remains |
| Matching report | Exact video and applicable role | Auxiliary note appears; closing without submitting keeps old state |
| Unavailable service | Stop isolated analysis test process | Existing workflow can still load and complete authorized non-paid operations |
| Another owner | Other account queries a task ID | No report or private metadata returned |
| Old workflow | Native legacy template and direct creation | Existing schema, permissions and transitions continue |

Test using the target's documented API and in a controlled environment. Record the original state, actual responses and restored state.
