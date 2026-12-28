# Data model

```mermaid
erDiagram
    USER ||--o{ DOCUMENT : owns
    DOCUMENT ||--o{ PROCESSING_JOB : has
    PROCESSING_JOB ||--o{ JOB_LOG : writes
    PROCESSING_JOB ||--o{ EXTRACTED_FIELD : produces
    USER ||--o{ AUDIT_EVENT : performs
    USER ||--o{ REPORT : generates
    USER ||--o{ SCHEDULED_TASK : owns
    SCHEDULED_TASK ||--o{ TASK_RUN : records
    USER { int id string username string role }
    DOCUMENT { uuid id string original_name string file string file_type int size_bytes string sha256 datetime uploaded_at }
    PROCESSING_JOB { int id string status int attempts text error_message datetime started_at datetime finished_at }
    JOB_LOG { int id string level string message datetime created_at }
    EXTRACTED_FIELD { int id string name text value text normalized_value decimal confidence string state string source }
    REPORT { uuid id string format string file string original_name int size_bytes string sha256 int record_count datetime generated_at }
    SCHEDULED_TASK { int id string name string task string report_format int interval_minutes bool enabled datetime next_run_at datetime last_run_at }
    TASK_RUN { int id string task string trigger string status int processed int failed string message string error datetime started_at datetime finished_at }
    AUDIT_EVENT { int id string action string entity_type string entity_id json changes datetime created_at }
```

Key constraints: `UNIQUE(owner, sha256)` on Document; size must be > 0; documents are PROTECTed from owner deletion. A report stores only metadata and a private storage reference; the file itself is never publicly addressable. A scheduled task runs as its owner, so it can only see that owner's documents. A task run keeps its history when the task is deleted (the link is set to null), and owners are PROTECTed from deletion.
