# Role and permission matrix

| Action | Uploader | Reviewer | Admin |
|---|---|---|---|
| Log in | yes | yes | yes |
| Upload document | yes | yes | yes |
| See / download own documents | yes | yes | yes |
| See / download other users' documents | no (404) | yes | yes |
| Correct extracted fields and complete a job | own documents | yes | yes |
| Generate a report (covers the documents the user can see) | yes | yes | yes |
| See / download reports | own reports | own reports | all reports |
| Create, pause, run and delete own scheduled tasks | yes | yes | yes |
| See scheduled tasks and run history | own | own | all |
| See the error report (failed documents the user can see) | own documents | all documents | all documents |
| Manage users (Django admin) | no | no | yes |

Anonymous users are redirected to login (pages) or get 401/403 (API). Each row is covered by tests in `tests/test_document_access.py`, `tests/test_accounts.py`, `tests/test_review.py` and `tests/test_report_access.py` and `tests/test_automation.py`. Other users get a 404 for a report that is not theirs.
