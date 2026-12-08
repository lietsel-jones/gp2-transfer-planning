# Hosting both apps for testers

Both apps on Streamlit Community Cloud, sharing one private Cloud Storage
bucket, so a tester can submit the site interest form (SIF), get a GP2 study
code and link, and open the transfer plan from it.

Allow about 20 minutes. You need a Google Cloud project you can create
buckets and service accounts in, and a GitHub repo Streamlit can read.

---

## 1. Create the bucket

Google Cloud console → **Cloud Storage → Buckets → Create**.

| Setting | Value |
|---|---|
| Name | e.g. `gp2-transfer-planning-test` (globally unique) |
| Location type | Region — one near you |
| Storage class | Standard |
| Access control | **Uniform** |
| Public access prevention | **On** (enforced) |
| Protection | Defaults; soft delete is fine |

Or from a terminal:

```bash
gcloud storage buckets create gs://gp2-transfer-planning-test \
  --location=europe-west1 --uniform-bucket-level-access \
  --public-access-prevention
```

The study code is the only thing that protects a record, so the bucket must
never be public and nothing should be able to list it apart from you.

## 2. Create a service account for the apps

**IAM & Admin → Service Accounts → Create**, e.g. `gp2-apps-test`. Grant it
**no project roles** in the wizard. Then give it access to this bucket only:

```bash
gcloud storage buckets add-iam-policy-binding gs://gp2-transfer-planning-test \
  --member=serviceAccount:gp2-apps-test@<PROJECT_ID>.iam.gserviceaccount.com \
  --role=roles/storage.objectAdmin
```

## 3. Create a key

Service account → **Keys → Add key → Create new key → JSON**. A `.json` file
downloads.

- Never commit it. Delete the local copy once it is in Streamlit's secrets.
- **If the console refuses** with an organisation policy error
  (`iam.disableServiceAccountKeyCreation`), your organisation blocks keys and
  Community Cloud cannot reach the bucket. Use Cloud Run instead (section 6).

## 4. Push the code

Streamlit deploys from GitHub. Commit and push the branch, including
`store.py` — both apps import it. Check `requirements.txt` has
`google-cloud-storage` on its own line.

## 5. Deploy the two apps on Community Cloud

At share.streamlit.io → **Create app**, twice, from the same repo and branch:

| App | Main file path |
|---|---|
| Transfer plan (deploy first, to get its URL) | `transfer_plan_stage2_app.py` |
| Site interest form | `sif_stage1_app.py` |

In each app's **Settings → Secrets**, paste the following. Copy the whole key
file between the `'''` marks, unchanged:

```toml
GP2_SIF_BUCKET = "gp2-transfer-planning-test"
GP2_GCP_SA_KEY = '''
{
  "type": "service_account",
  "project_id": "...",
  ...
}
'''
```

The SIF app also gets the transfer plan's URL, so its confirmation screen
shows testers a ready-made link:

```toml
GP2_STAGE2_URL = "https://<your-transfer-plan-app>.streamlit.app"
```

Keep the `'''` quotes. They pass the key through exactly as written, including
the `\n` sequences inside `private_key`. Community Cloud exposes top-level
secrets as environment variables, which is where `store.py` reads them.

**Restrict viewers.** Under each app's **Sharing** settings, make it private
and invite testers by email, or keep it public only for as long as testing
runs.

## 6. Alternative: Cloud Run

If keys are blocked, deploy each app to Cloud Run running as the
`gp2-apps-test` service account. Set `GP2_SIF_BUCKET` and `GP2_STAGE2_URL` as
environment variables and leave `GP2_GCP_SA_KEY` unset; the service's own
identity is used. Pin each service to a single instance (`--max-instances=1`),
because Streamlit keeps session state in memory.

## 7. Check it works

1. Open the SIF app and click **Load an example cohort** in the sidebar.
2. On **6. Review & submit**, click **Submit to GP2**. A code such as
   `GP2-7K3M-Q9TX` and a transfer plan link should appear. An error naming
   permissions or credentials means steps 2–3 or the secrets are wrong.
3. Open the link. The transfer plan app should load the example cohort.
4. Submit the plan, then confirm the bucket holds `submissions/<code>.json`
   and `plans/<code>.json`.

## What to tell testers

- Use the example cohort or made-up details. Do not enter real names or
  emails in the contact fields.
- Work in progress is not saved. Closing the tab before submitting loses it.
- Keep the study code. It is the only way back to a submission.

## Afterwards

Delete the test objects or the whole bucket, and delete the service-account
key under **Keys** so it stops working even if a copy survives.
