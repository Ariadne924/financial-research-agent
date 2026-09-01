---
status: accepted
---

# Standardize on CPython 3.11/3.12 and exact dependency locks

The project standardizes on CPython 3.11 or 3.12, an in-repository `.venv`, hashed exact runtime/development locks, and `dev.ps1` as the developer interface. This keeps PDF/data/Streamlit compatibility reproducible on Windows without depending on a global interpreter; supporting broader Python versions or unpinned installs was rejected because the competition demo values repeatability more than early access to new interpreter and package releases.

## Consequences

Dependency upgrades are deliberate: edit the `.in` files, regenerate both locks with `scripts/setup.ps1 -UpgradeLocks`, run the quality gate, and review the resulting behavior before replacing the accepted locks.
