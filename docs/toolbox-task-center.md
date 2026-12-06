# Toolbox cloud-note actions, online answers, and task status

## Cloud-note folder and recycle actions

- The cloud-note directory view creates a folder inside the current directory. It rejects blank/oversized names and an existing same-name folder.
- A private note row has a per-note "Move to recycle bin" action. It names the selected note and asks for confirmation. The first version sends one note ID only; shared notes, folders, and bulk actions are excluded.
- The request uses the school Notes API `MoveToRecycleBin` endpoint with a one-element ID list, consistent with the packaged client contract. Whether a recycled item can be restored depends on the school's client/API behavior.

## New-assessment choice answers

Single-choice answers use radio inputs; multiple-choice answers use checkboxes. The page loads saved values and preserves existing non-choice answers. It refuses ambiguous option mappings rather than inventing a submission code. The final submit action still requires an explicit confirmation and writes to the platform's formal assessment record.

Automated tests use synthetic DTOs to cover option identifiers, groups, blank multiple-choice answers, preservation of handwritten answers, and the manual-submit payload. No real assessment is submitted by these tests.

## Local and cloud task status

Open the Toolbox through its local HTTP service and select the `本地任务中心` tab. While that view is active, it refreshes `GET /api/task-center` every 10 seconds. The service listens on `127.0.0.1`; the endpoint is read-only, accepts GET only, and returns task summaries rather than note contents or credentials.

The published server defaults to the repository's `pipeline/mix` directory. Before starting the server, set `MIX_PIPELINE_ROOT` if the mix pipeline is stored elsewhere.

The status view may display only an exception category such as `CloudError`. Check the launcher console and task log for the failing step. A Codex image row can show the image log ID. For recovery, enter the source task ID shown by launcher menu `R`.

To see a snapshot in the cloud-note app:

1. Create one private root folder named `任务中心`.
2. Start mix monitoring with cloud upload enabled. The first scan records the notes already in the folder.
3. Add a private note with any title directly to that folder. The next scan generates a timestamped status report and returns it to the same folder.
4. Each source note ID triggers one report. The monitor skips its own reports, and retries reuse the same result ID and cached local PDF.

## Regression commands

Run from the published repository root in PowerShell:

```powershell
node --test web-toolbox/test-cloudnote-actions.cjs web-toolbox/test-exam-submit-core.cjs web-toolbox/test-task-center-api.cjs
$env:PYTHONPATH = (Resolve-Path 'pipeline/tools/answer-pipeline/src').Path
pipeline/mix/.venv/Scripts/python.exe -m unittest discover -s pipeline/mix -p 'test_*.py'
```

Automated regression tests use mock APIs, temporary ledgers, and synthetic task logs; they do not recycle real notes, create real cloud requests, or submit an assessment. The local status page was smoke-tested against the local service. A separate live recycle-bin acceptance test used only temporary private notes created for testing: each was read back, moved to the recycle bin, and confirmed through the cloud note list. No test note was permanently deleted, and no assessment was submitted.
