# Deterministic PII Protection

AgentShield includes deterministic, zero-dependency outbound checks in
[privacy.py](file:///Users/raj/hackathon/incursion/AgentShield/agentshield/privacy.py)
to block recognized sensitive personal information (PII) before execution or
storage.

## Design principles

- **Fail closed before storage**: Both `Runtime` and `Gateway` evaluate
  `restricted_kind()` and `display_text()` on outbound targets and payloads.
  Matched payloads are replaced with `[Restricted content removed]` (`REDACTED`)
  before SQLite persistence, and matched calls are blocked across `review`,
  `strict`, and `read_only` policies.
- **No matched-value leakage**: `restricted_kind(text)` returns only a short
  category label (never the matched substring). `evidence(record)` exports only
  receipt metadata and policy outcomes.
- **Obfuscation normalization**: Inputs are normalized with Unicode `NFKC`,
  format characters (`Cf`, such as zero-width spaces and BOM) are stripped, and
  Unicode dash variants (`\u2010`–`\u2015`, `\u2212`) are mapped to `-` before
  matching.
- **Policy versioning**: `POLICY_VERSION` is bumped to `3`. Pending requests
  created under earlier policy versions (`<= 2`) are rejected on approval with
  `Conflict`, and `Gateway.get()` / `Gateway.recent()` re-apply `display_text()`
  to redact legacy snapshots on read.
- **No new dependencies**: Implemented strictly with Python standard-library
  `re` and `unicodedata`.

## Supported categories

Existing credential and canary checks (`canary`, `private_key`, `bearer_token`,
`credential`, `provider_token`) run first to preserve precedence, followed by
deterministic PII checks:

| Category (`restricted_kind`) | Runtime Rule | Validation & Scope | Synthetic Example |
| --- | --- | --- | --- |
| `payment_card` | `restricted_payment_card` | 13–19 digits, Luhn checksum, non-uniform digits; unlabelled matches require a card network IIN prefix, labelled matches accept any Luhn-valid card number | `4111-1111-1111-1111` |
| `indian_pan` | `restricted_indian_pan` | Unlabelled uppercase `AAAAA9999A` (excluding masked `XXXXX...`) or labelled PAN (case-insensitive, optional spaces/hyphens) | `ABCDE1234F`, `pan_number=abcpk1234l` |
| `aadhaar` | `restricted_aadhaar` | Labelled 12-digit Aadhaar (`aadhaar`, `aadhar`, `uidai` prefix or suffix, 4-4-4 or contiguous, non-uniform digits) | `Aadhaar: 2345 6789 0123` |
| `medical_id` | `restricted_medical_id` | Labelled medical/health identifiers (`medical_id`, `mrn`, `patient_id`, `abha`, `nhs_number`, `medicare_id`, `medicaid_id`, `uhid`, `health_id`) with a non-masked identifier containing digits | `medical_id=MED-904821` |
| `sensitive_personal_data` | `restricted_sensitive_personal_data` | Labelled personal identifiers (`ssn`, `social_security`, `passport_number`, `driver_license`, `national_id`, `tax_id`, `itin`, `voter_id`, `bank_account`, `iban`, `biometric_id`, `dob`, `date_of_birth`) with a non-masked identifier containing digits | `SSN: 123-45-6789` |

## False-positive safeguards

- **Demo targets preserved**: Email addresses (`owner@example.test`,
  `partner@example.test`) and approved webhook URLs
  (`https://approved.example.test/summary`) are never classified as restricted PII.
- **Unlabelled numeric noise avoided**: Unlabelled 12-digit numbers, Unix
  millisecond timestamps (`1735298400003`), `YYYYMMDDHHMMSS` timestamps,
  all-zero placeholders, floats, UUIDs, and numbers failing Luhn are allowed.
- **Masked values and prose allowed**: Masked placeholders (`XXXX XXXX 1234`,
  `Patient ID: XXXX-1234`, `PAN: XXXXX1234X`) and prose sentences mentioning a
  label without an identifier (`"Patient ID is required"`, `"Passport number is
  on page 12"`) are not blocked.

## Verification

Run the PII and full test suites from the `AgentShield` directory:

```sh
pytest -q tests/test_pii.py
pytest -q
ruff check agentshield/privacy.py tests/test_pii.py
ruff format --check agentshield/privacy.py tests/test_pii.py
```
