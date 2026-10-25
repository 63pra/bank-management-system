# ER Diagram — `bank_db`

## Full entity-relationship diagram

```mermaid
erDiagram
    BRANCHES ||--o{ ACCOUNTS : "homes"
    BRANCHES ||--o{ EMPLOYEES : "employs"
    ACCOUNT_TYPES ||--o{ ACCOUNTS : "classifies"
    CUSTOMERS ||--o{ ACCOUNTS : "owns"
    CUSTOMERS ||--o{ BENEFICIARIES : "saves"
    ACCOUNTS ||--o{ TRANSACTIONS : "records"
    ACCOUNTS ||--o{ TRANSFERS : "sends"
    ACCOUNTS ||--o{ TRANSFERS : "receives"
    ACCOUNTS |o--o{ BENEFICIARIES : "linked_as_internal_payee"
    TRANSFERS ||--|| TRANSACTIONS : "out_leg"
    TRANSFERS ||--|| TRANSACTIONS : "in_leg"
    EMPLOYEES |o--o{ TRANSACTIONS : "performs"
    EMPLOYEES |o--o{ TRANSFERS : "initiates"

    BRANCHES {
        int branch_id PK
        varchar branch_code UK
        varchar branch_name
        char ifsc_code UK
        varchar address_line1
        varchar city
        varchar state
        char pincode
        varchar phone
        date opened_date
        boolean is_active
        timestamp created_at
        timestamp updated_at
    }

    ACCOUNT_TYPES {
        tinyint account_type_id PK
        varchar type_code UK
        varchar type_name
        decimal min_balance
        decimal interest_rate
        decimal daily_withdrawal_limit
        varchar description
        boolean is_active
        timestamp created_at
        timestamp updated_at
    }

    CUSTOMERS {
        int customer_id PK
        char customer_code UK
        varchar first_name
        varchar last_name
        date date_of_birth
        enum gender
        varchar email UK
        varchar phone UK
        varchar address_line1
        varchar address_line2
        varchar city
        varchar state
        char pincode
        enum kyc_status
        datetime kyc_verified_at
        enum status
        timestamp created_at
        timestamp updated_at
    }

    EMPLOYEES {
        int employee_id PK
        varchar employee_code UK
        int branch_id FK
        varchar full_name
        varchar email UK
        char password_hash
        enum role
        boolean is_active
        datetime last_login_at
        timestamp created_at
        timestamp updated_at
    }

    ACCOUNTS {
        int account_id PK
        char account_number UK
        int customer_id FK
        int branch_id FK
        tinyint account_type_id FK
        decimal balance
        enum status
        date opened_date
        date closed_date
        timestamp created_at
        timestamp updated_at
    }

    TRANSFERS {
        bigint transfer_id PK
        char transfer_ref UK
        int from_account_id FK
        int to_account_id FK
        decimal amount
        enum status
        varchar description
        int initiated_by_employee_id FK
        datetime initiated_at
        datetime completed_at
    }

    TRANSACTIONS {
        bigint transaction_id PK
        char reference_no UK
        int account_id FK
        enum txn_type
        decimal amount
        decimal balance_after
        int counterparty_account_id FK
        bigint transfer_id FK
        enum channel
        enum status
        varchar description
        int performed_by_employee_id FK
        datetime txn_date
    }

    BENEFICIARIES {
        int beneficiary_id PK
        int customer_id FK
        varchar beneficiary_name
        varchar beneficiary_account_number
        char beneficiary_ifsc
        varchar nickname
        int linked_account_id FK
        boolean is_active
        timestamp created_at
        timestamp updated_at
    }

    AUDIT_LOGS {
        bigint audit_id PK
        varchar table_name
        bigint record_id
        enum action
        json old_values
        json new_values
        varchar changed_by
        datetime changed_at
    }
```

`AUDIT_LOGS` is drawn unconnected on purpose — it has **no foreign keys**, so that an audit record
survives the deletion of whatever it describes. Wiring it up with FKs would defeat its purpose.

## Simplified core (the one to sketch on a whiteboard)

```mermaid
erDiagram
    CUSTOMERS ||--o{ ACCOUNTS : owns
    BRANCHES  ||--o{ ACCOUNTS : homes
    ACCOUNT_TYPES ||--o{ ACCOUNTS : classifies
    ACCOUNTS  ||--o{ TRANSACTIONS : records
    TRANSFERS ||--|{ TRANSACTIONS : "produces 2 legs"
    ACCOUNTS  ||--o{ TRANSFERS : "from / to"
    CUSTOMERS ||--o{ BENEFICIARIES : saves
```

## Cardinality notation

| Symbol | Meaning |
|---|---|
| `||--o{` | one to zero-or-many |
| `||--|{` | one to one-or-many |
| `|o--o{` | zero-or-one to zero-or-many (the FK is nullable) |
| `||--||` | exactly one to exactly one |

## Reading the diagram in one paragraph

A **customer** opens one or more **accounts**. Each account is homed at exactly one **branch** and
classified by exactly one **account type**, which supplies its minimum balance and interest rate.
Every rupee that moves creates a row in **transactions**, always attached to exactly one account. A
**transfer** between two accounts is a single parent row in `transfers` plus exactly two rows in
`transactions` — a `TRANSFER_OUT` on the source and a `TRANSFER_IN` on the destination — so
`accounts` has a many-to-many relationship with itself, resolved through `transfers`. Customers save
frequent payees as **beneficiaries**, which point at an internal account when the payee banks here
and hold a plain account number + IFSC when they do not. **Employees** belong to a branch and are
optionally stamped on the transactions and transfers they perform. **Audit logs** stand apart with
no foreign keys so the trail outlives the records.
