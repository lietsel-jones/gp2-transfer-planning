# GP2 transfer plan apps

Two Streamlit prototypes that replace the GP2 Site Interest Form and turn its
answers into a concrete data/sample transfer plan.

| Stage | App | When it is filled | What it produces |
|---|---|---|---|
| 1 | `sif_stage1_app.py` | A cohort first expresses interest, before any agreement | What exists, at domain level, with rough numbers — enough to decide genotyping vs sequencing |
| 2 | `transfer_plan_stage2_app.py` | The DTA/MTA is being drawn up | Which GP2 data dictionary instruments, for which phenotypes, how many participants, by when |

Submitting Stage 1 saves it under a GP2 study code (e.g. `GP2-7K3M-Q9TX`).
Stage 2 loads it by that code — typed in, or from a link ending `?code=…` — and
pre-selects instruments. Submitting Stage 2 files the finished plan under the
same code. Neither app saves work in progress: closing the browser before
submitting loses it.

```bash
pip install -r requirements.txt
streamlit run sif_stage1_app.py           # or transfer_plan_stage2_app.py
```

Click **Load an example cohort** in the sidebar to see either app populated.

### Where submissions are saved

`store.py` reads two environment variables:

| Variable | Effect |
|---|---|
| `GP2_SIF_BUCKET` | Google Cloud Storage bucket. Site interest forms go to `submissions/<code>.json`, transfer plans to `plans/<code>.json`. Unset: the same layout in a local `local_store/` folder (git-ignored), so the apps run on a laptop without cloud credentials. |
| `GP2_GCP_SA_KEY` | A service-account key, as JSON text, for hosts with no Google credentials of their own (Streamlit Community Cloud). Unset: default credentials — Cloud Run's identity, or `gcloud auth application-default login` on a laptop. |
| `GP2_STAGE2_URL` | Where Stage 2 is deployed. Set it and Stage 1 shows the PI a ready-made Stage 2 link; unset, it shows only the code. |

Step-by-step bucket and hosting setup for a test deployment:
[`docs/hosting_for_testing.md`](docs/hosting_for_testing.md).

The code is the only key to a submission: it is random, never derived from the
study name, and nothing lists the bucket. Keep the bucket private.

---

## Files

| Path | What it is |
|---|---|
| `sif_stage1_app.py` | Stage 1. Six screens. |
| `transfer_plan_stage2_app.py` | Stage 2. Seven screens. Contains `INSTRUMENT_GROUPS`, the only hand-maintained mapping in the project. |
| `report.py` | PDF generation, shared by both apps. |
| `store.py` | Saves and loads both stages' submissions by GP2 study code — Cloud Storage bucket or local folder. |
| `examples/` | The example cohort both apps load from the sidebar: a site interest form and the transfer plan built from it, as downloaded from each app. Replace a file to change the example. |
| `check_vocab.py` | Compares the vocabulary against the GP2 Data Dictionary. Read-only. |
| `vocab/*.csv` | The vocabulary. Edit these rather than the code — [`vocab/README.md`](vocab/README.md) documents every column. |
| `tests/test_smoke.py` | `pytest -q`. Run before and after every change. |
| `docs/guide_stage1_site_interest_form.md`, `docs/guide_stage2_transfer_plan.md` | How-to guides for the people filling in each stage. Update them when screen names or button labels change. |
| `docs/DESIGN.md` | Why the model looks like this. Read once before changing anything structural. |
| `CLAUDE.md` | Context for Claude Code / Copilot, including the Streamlit traps. |
---

## Changing things

**Most changes are CSV edits, not code.** Adding a clinical domain, changing
which ones start ticked, rewording the examples a PI sees — all of that lives in
`vocab/gp2_L1_constructs.csv`. Adding a biosample is one line in
`vocab/gp2_biosamples.csv`. **[`vocab/README.md`](vocab/README.md) documents
every file and column, and is the first thing to read before editing them.**

**`INSTRUMENT_GROUPS` in `transfer_plan_stage2_app.py` is the exception.** It
maps what a cohort sees ("MDS-UPDRS") to the dictionary modalities that carry it
(`MDS-UPDRS Part I` … `Part IV`), and sets which options start ticked. It is in
the code because it encodes clinical judgement, not data. It is the one place to
edit for instrument-level changes.

**After any dictionary release, run the checker:**

```bash
python check_vocab.py                       # fetches the dictionary from GitHub
python check_vocab.py --dd local_copy.csv   # or use a local file
```

It reports new, removed, renamed and moved modalities and items, and exits
non-zero if something needs a human. It never edits the vocabulary — roughly a
third of the item tags are review decisions a diff cannot reproduce.

**Three rules worth knowing before you touch the screens:**

1. Never feed a widget's own output back in as its `value=`, `default=`, or as
   the frame handed to `st.data_editor`.
2. Anything the user decided must be re-seeded from the plain-dict store when a
   screen is revisited, never from its default.
3. Don't cache the vocabulary CSVs. They exist to be edited.

All three have caused real bugs. `CLAUDE.md` explains why.

---

## Where this is going

The prototype is not finished. The immediate work is tuning parameters —
which domains start ticked, which instruments are the default for each, the
wording a PI reads — against feedback from GP2 collaborators. Nothing
structural should be needed for that; it is mostly CSV editing and short
sessions with the people who will send the form out.

Once that settles, production needs:

- **Persistence.** Done for submissions: both stages are filed under a GP2
  study code in a Cloud Storage bucket (`store.py`). Work in progress is not
  saved. If that moves to Firestore, `store.py` is the only file to change.
- **Authentication.** Per-cohort tokenised links. Cohort PIs will not create
  accounts, and Stage 1 in particular is a first contact where friction costs
  submissions. The study code is that token for Stage 2; serving the apps to
  PIs also means letting them past Cloud Run's Google-account login.
- **Deployment.** Streamlit Community Cloud is fine for review. Cloud Run
  (`gp2-data-explorer`) is the production path; note that Streamlit keeps session
  state in memory, so it must run pinned to a single instance until the state
  lives in a database.

None of this is worth starting before the prototype is signed off.
