# System design

![Clinic Hours hosted architecture](architecture.png)

The original design above is complemented by this maintainable diagram of the implemented paths. Keep both design documentation and images outside the app image and UI.

```mermaid
flowchart TD
  Browser[Phone or computer] -->|HTTPS| Web[Streamlit]
  Google[Google OIDC] -->|Verified owner email| Web
  Local[Trusted computer] -->|Loopback only| Web
  Web --> Record[Microphone capture]
  Record --> Speech[Local Whisper and phrase parser]
  Web --> Form[Editable record]
  Speech --> Form
  Form -->|Confirm| Rules[Validation and decimal calculations]
  Rules --> Ledger[SQLAlchemy records and audit log]
  Ledger --> Analytics[Annual summaries and insights]
  Ledger --> Billing[Invoice service]
  Clock[Hourly closed-month check] --> Billing
  Billing -->|Reviewed draft| PDF[Versioned PDF]
  Ledger --> SQL[(PostgreSQL or local SQLite)]
  Billing --> SQL
  Web -->|Validated receipt| Objects[(Private S3 or local files)]
  PDF --> Objects
```

The server validates the owner before any database read. Hosted access needs a verified Google identity matching the single configured owner. There is no multi-user partitioning. Changing the owner transfers access to the same ledger.

## Data relationships

```mermaid
erDiagram
  PARTIES ||--o{ ENTRIES : "clinic shifts or employer pay"
  PARTIES ||--o{ INVOICES : "clinic and month"
  ENTRIES o|--|{ AUDIT : "retains changes by stable ID"
  PROFILE ||..o{ INVOICES : "billing snapshot"
  ENTRIES }o..o{ INVOICES : "shift IDs copied into revisions"
```

A party is a clinic or employer. Expenses have no party. Each record uses a typed payload, an indexed date, a version for concurrent edits and an optional unique employer-year key. The change log retains before and after values independently of the entry lifetime. Receipt objects are keyed by opaque UUID. The profile is a singleton. No binary data lives in SQL.

## Invoices

```mermaid
stateDiagram-v2
  [*] --> Draft : closed month with shifts
  Draft --> Draft : recalculate after edits
  Draft --> Issued : confirm and persist PDF
  Issued --> Paid : payment date
  Paid --> Issued : undo payment
  Issued --> Correction : changed work
  Paid --> Correction : changed work
  Correction --> Draft : next revision
```

Invoice items are immutable snapshots after issue. The worker checks all closed Toronto months on startup and hourly. The invoices view also catches up on demand. A unique database constraint protects each clinic, month and revision. The next run reconciles late entries. An issued month with every shift removed produces a zero-value correction. Previous PDF versions remain downloadable. Payment records describe whole invoices and do not allocate partial payments.

## Calculations

Worked time uses whole minutes. Each shift amount is rounded half up to cents before summing. Sales tax is configurable per clinic and calculated on the invoice subtotal. Clinic earnings use service dates and exclude collected tax. Employee summaries use pay dates with per-employer annual reconciliation. Expense allocations round each business portion to cents and exclude flagged items until reviewed.

[Hosted setup and operations](hosting.md)
