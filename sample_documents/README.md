# Sample Legal Documents

These three sample contracts are included for testing the AI analysis pipeline. Each was written to exercise a different risk profile so you can see the Risk Detection engine behave differently across documents.

| File | Contract Type | Expected Risk Level | What It Demonstrates |
|---|---|---|---|
| `01_mutual_nda_low_risk.txt` | Mutual NDA | Low (~10-25/100) | Well-drafted contract: clear terms, mutual obligations, defined dispute resolution (arbitration), reasonable liability limits, explicit survival/return-of-materials clauses. |
| `02_services_agreement_high_risk.txt` | Independent Contractor Agreement | High/Critical (~70-90/100) | Deliberately one-sided: uncapped indemnification, unlimited contractor liability vs. $100 cap on client liability, unilateral modification rights, no dispute resolution clause, vague compensation ("commercially reasonable time," "sole discretion"), 36-month unusually broad non-compete. |
| `03_commercial_lease_moderate_risk.txt` | Commercial Lease | Moderate (~35-50/100) | Mostly standard lease terms, but with some tenant-unfavorable provisions: no early termination for hardship, landlord sets renewal-term rent unilaterally, tight 10-day default cure window. |

## How to use them

1. Log in to the app (register an account first if needed).
2. Go to **Upload Document**.
3. Upload any of these `.txt` files.
4. Review the AI-generated risk score, clause extraction, and findings.
5. Try **Semantic Search** with queries like *"What is the indemnification clause?"* or *"Show renewal terms"* against these documents.

Feel free to add your own real (anonymized) contracts here too — just make sure any sensitive data is removed first, since this is a sample/test folder, not secure storage.
