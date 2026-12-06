
## Appendix A. Evidence

The figures below are screenshots taken on 6 December 2026. Figures 1 and 2 support the test and pipeline results in section 2; Figures 3 to 5 show the deployed product at the public link.

![Test run on the full test suite (`python -m pytest -q tests`): 82 passed, 0 failed, 3 deprecation warnings, 44 seconds.](evidence/05_pytest_82_passed.png)

![GitHub Actions: the CI workflow on `main` and on the evaluation branch, all runs passing (latest shown: run 16 on `main`, 2 min 9 s).](evidence/01_ci_runs.png)

![Deployed product, public landing page at the live link: the evidence-grounded career record, with a tailored CV that shows one unsupported claim removed, a GitHub README diff waiting for approval, and a ranked job match.](evidence/02_landing_page.png)

![Deployed product, account login page (email and password accounts).](evidence/03_login.png)

![Deployed product, home screen of a new account after login: the four-step flow (import, review, create a CV, GitHub profile) with the next step highlighted. This account has no imported evidence yet.](evidence/04_home_dashboard.png)

![Deployed product, Review page after importing a real CV: the entries are grouped into tabs that follow the sections of the CV itself (Experience, Projects, Education, Honors) with a Skills tab built from the technologies on the entries.](evidence/06_review_sections.png){width=100%}
