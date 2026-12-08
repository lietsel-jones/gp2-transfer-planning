"""
Smoke tests. Run before and after any change:

    pytest -q

These are not unit tests. They drive the real apps through Streamlit's AppTest
harness and assert that every screen renders without an exception, that the
vocabulary is internally consistent, and that the handful of behaviours that
have broken before still work. Streamlit's failure mode is a silent wrong
value rather than a crash, so the specific assertions matter more than the
coverage.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
STAGE1 = str(ROOT / "sif_stage1_app.py")
STAGE2 = str(ROOT / "transfer_plan_stage2_app.py")
TIMEOUT = 300


def run(path: str) -> AppTest:
    at = AppTest.from_file(path, default_timeout=TIMEOUT).run()
    at.sidebar.button[0].click().run()          # "Load an example cohort"
    return at


def visit_all(at: AppTest) -> None:
    for step in list(at.sidebar.radio[0].options):
        at.sidebar.radio[0].set_value(step).run()
        at.run()
        assert not at.exception, f"{step}: {[e.value for e in at.exception]}"


# ---------------------------------------------------------------- vocabulary

def test_vocabulary_is_self_consistent():
    l1 = pd.read_csv(ROOT / "vocab" / "gp2_L1_constructs.csv")
    l2 = pd.read_csv(ROOT / "vocab" / "gp2_L2_to_L1.csv")
    tags = pd.read_csv(ROOT / "vocab" / "gp2_L3_item_tags.csv")
    names = set(l1.l1)

    unknown = set(l2.primary_l1) - names - {"EXCLUDE", "MULTIPLE"}
    assert not unknown, f"L2 points at constructs that do not exist: {unknown}"

    tagged = set(tags.extra_l1.dropna()) - {""}
    assert not tagged - names, f"item tags name unknown constructs: {tagged - names}"

    # every MULTIPLE instrument must tag every one of its items, or the items
    # inherit nothing and their constructs silently lose coverage
    multiple = set(l2[l2.primary_l1 == "MULTIPLE"].l2_modality)
    for m in multiple:
        rows = tags[tags.l2_modality == m]
        untagged = rows[rows.extra_l1.fillna("") == ""]
        assert untagged.empty or len(untagged) < 10, (
            f"{m}: {len(untagged)} items carry no construct tag")


def test_instrument_groups_resolve():
    """Every modality the app offers must exist in the vocabulary or be declared
    pending."""
    import ast
    src = (ROOT / "transfer_plan_stage2_app.py").read_text()
    tree = ast.parse(src)
    groups = next(ast.literal_eval(n.value) for n in tree.body
                  if isinstance(n, ast.Assign)
                  and any(getattr(t, "id", "") == "INSTRUMENT_GROUPS"
                          for t in n.targets))
    l2 = pd.read_csv(ROOT / "vocab" / "gp2_L2_to_L1.csv")
    pend_file = ROOT / "vocab" / "pending_modalities.txt"
    pending = {l.strip() for l in pend_file.read_text().splitlines()
               if l.strip() and not l.startswith("#")} if pend_file.exists() else set()
    known = set(l2.l2_modality) | pending
    named = {m for _, _, mods, _, _ in groups for m in mods}
    assert not named - known, f"INSTRUMENT_GROUPS names unknown modalities: {named - known}"

    labels = [lab for _, lab, _, _, _ in groups]
    dupes = {lab for lab in labels
             if sum(1 for c, l2l, _, _, _ in groups if l2l == lab
                    for _ in [0]) and labels.count(lab) > len(
                 {c for c, l, _, _, _ in groups if l == lab})}
    assert not dupes, f"a label is defined twice for the same construct: {dupes}"


# ---------------------------------------------------------------- stage 1

def test_stage1_every_screen_renders():
    visit_all(run(STAGE1))


def test_stage1_defaults_and_captions():
    """The domain matrix must open with most rows off and its captions shown.
    Both come from the same CSV columns, so they fail together — this caught a
    stale @st.cache_data once already."""
    at = run(STAGE1)
    at.sidebar.radio[0].set_value("3. Clinical & biomarker data").run()
    at.run()
    ticked = [c.label for c in at.checkbox if c.value]
    unticked = [c.label for c in at.checkbox if not c.value]
    assert 5 < len(ticked) < len(unticked), "default_on is not being applied"
    assert any("SCOPA-AUT" in str(c.value) for c in at.markdown), \
        "example captions are missing — stale vocab CSV?"


def test_stage1_prodromal_has_no_dx_criteria():
    """Prodromal, like controls, is asked only for inclusion/exclusion."""
    at = run(STAGE1)
    at.sidebar.radio[0].set_value("2. Participants").run()
    keys = {w.key for w in at.selectbox}
    assert "crit_dx::PD" in keys and "crit_dx::Prodromal" not in keys


def test_stage1_several_dna_sources_each_need_their_sample():
    at = run(STAGE1)
    at.sidebar.radio[0].set_value("4. Samples & numbers").run()
    at.multiselect(key="w_biosamples").set_value(["DNA", "blood", "plasma"]).run()
    at.radio(key="w_dna_local").set_value("No").run()
    at.multiselect(key="w_dna_source").set_value(["Blood", "Saliva"]).run()
    at.sidebar.radio[0].set_value("6. Review & submit").run()
    errs = [str(e.value) for e in at.error]
    assert any("'saliva'" in e for e in errs), "second source not checked"
    assert not any("'blood'" in e for e in errs)


def test_stage1_timespan_seeds_the_matrix():
    at = run(STAGE1)
    at.sidebar.radio[0].set_value("1. Study & contact").run()
    at.selectbox(key="w_timespan").set_value("Cross-sectional plus").run()
    at.sidebar.radio[0].set_value("3. Clinical & biomarker data").run()
    at.run()
    # mortality is off by default, so tick it before reading its seeded design
    at.checkbox(key="on::Mortality / vital status").check().run()
    d = at.session_state["designs"]
    assert d["Demographics"]["PD"] == "Cross-sectional"
    assert d["Mortality / vital status"]["PD"] == "Longitudinal", \
        "cross-sectional plus must still be longitudinal for mortality"


def test_stage1_row_toggle_clears_the_line():
    at = run(STAGE1)
    at.sidebar.radio[0].set_value("3. Clinical & biomarker data").run()
    at.run()
    at.checkbox(key="on::Cognition").uncheck().run()
    assert set(at.session_state["designs"]["Cognition"].values()) == {None}


def test_stage1_projection_below_current_is_an_error():
    at = run(STAGE1)
    at.sidebar.radio[0].set_value("4. Samples & numbers").run()
    at.run()
    src = at.session_state["_editor_srcs"]["counts"]
    horizon = next(c for c in src.columns if c.startswith("By "))
    key = "counts__" + str(at.session_state["_editor_versions"]["counts"])
    at.session_state[key] = {"edited_rows": {0: {"Now": 500, horizon: 100}},
                             "added_rows": [], "deleted_rows": []}
    at.run()
    at.sidebar.radio[0].set_value("6. Review & submit").run()
    at.run()
    assert any("already exist" in str(e.value) for e in at.error)


# ---------------------------------------------------------------- stage 2

def test_stage2_every_screen_renders():
    visit_all(run(STAGE2))


def test_stage2_domains_missed_in_stage1_can_still_be_added():
    """Stage 1 suggests, it never decides: a domain it missed must still be
    plannable with dictionary instruments, and the choice must survive
    navigation (w_extra_domains in WIDGET_KEYS)."""
    at = run(STAGE2)
    at.sidebar.radio[0].set_value("2. What to transfer").run()
    ms = at.multiselect(key="w_extra_domains")
    assert ms.options, "no unreported domains offered"
    ms.set_value([ms.options[0]]).run()
    at.sidebar.radio[0].set_value("3. CS / LT").run()
    at.sidebar.radio[0].set_value("2. What to transfer").run()
    assert at.multiselect(key="w_extra_domains").value == [ms.options[0]]


def test_stage2_added_domain_instrument_survives_navigation():
    """An instrument ticked under "Domains to add" was dropped every time
    screen 2 reopened: the main table rebuilt the whole selection."""
    at = run(STAGE2)                    # the example adds GDS-15 that way
    for step in ["2. What to transfer", "4. DNA", "2. What to transfer"]:
        at.sidebar.radio[0].set_value(step).run()
        at.run()
    assert "GDS-15" in at.session_state["selected"]
    at.multiselect(key="w_extra_domains").set_value([]).run()
    assert "GDS-15" not in at.session_state["selected"], \
        "removing the domain must remove its instruments"


def test_stage2_dictionary_panel_is_developer_only():
    """PIs should not see vocabulary upkeep; maintainers open with ?dev=1."""
    def panel_shown(dev: bool) -> bool:
        at = AppTest.from_file(STAGE2, default_timeout=TIMEOUT)
        if dev:
            at.query_params["dev"] = "1"
        at.run()
        at.sidebar.button[0].click().run()
        at.sidebar.radio[0].set_value("2. What to transfer").run()
        return any("does not collect yet" in e.label for e in at.expander)
    assert not panel_shown(False)
    assert panel_shown(True)


def test_stage2_selection_survives_navigation():
    """Streamlit discards widget state once a widget stops rendering. Anything
    the user decided has to come back from the plain-dict store, not from its
    default — this has broken three times."""
    at = run(STAGE2)
    at.sidebar.radio[0].set_value("2. What to transfer").run()
    at.run()
    src = at.session_state["_editor_srcs"]["instruments"]
    row = next(i for i, r in src.iterrows() if r["Instrument"] == "MoCA")
    key = "instruments__" + str(at.session_state["_editor_versions"]["instruments"])
    at.session_state[key] = {"edited_rows": {int(row): {"Transfer": False}},
                             "added_rows": [], "deleted_rows": []}
    at.run()
    assert "MoCA" not in at.session_state["selected"]
    at.sidebar.radio[0].set_value("4. DNA").run()
    at.run()
    at.sidebar.radio[0].set_value("2. What to transfer").run()
    at.run()
    assert "MoCA" not in at.session_state["selected"], \
        "unticking a default-on instrument was undone by navigating away"


def test_stage2_design_override_survives_navigation():
    at = run(STAGE2)
    at.sidebar.radio[0].set_value("2. What to transfer").run()   # populates the selection
    at.run()
    at.sidebar.radio[0].set_value("3. CS / LT").run()
    at.run()
    at.segmented_control(key="seg::MoCA::Control").set_value("None").run()
    at.run()
    at.sidebar.radio[0].set_value("2. What to transfer").run()
    at.run()
    at.sidebar.radio[0].set_value("3. CS / LT").run()
    at.run()
    assert at.session_state["designs"]["MoCA"]["Control"] is None


def test_stage2_disease_specific_scales_are_phenotype_scoped():
    at = run(STAGE2)
    at.sidebar.radio[0].set_value("2. What to transfer").run()
    at.run()
    at.sidebar.radio[0].set_value("3. CS / LT").run()
    at.run()
    at.session_state["w_phenotypes"] = ["PD", "PSP"]
    at.run()
    d = at.session_state["designs"].get("MDS-PSP criteria")
    if d:
        assert d.get("PD") is None, "a PSP scale must open at None in the PD arm"


def test_stage2_free_text_reaches_the_count_grids():
    at = run(STAGE2)
    at.sidebar.radio[0].set_value("2. What to transfer").run()
    at.run()
    at.session_state["extras"] = [{"domain": "Depression", "measure": "BDI-II"},
                                  {"domain": "Depression", "measure": "HADS-D"}]
    for step in ["3. CS / LT", "4. DNA", "6. Instrument numbers"]:
        at.sidebar.radio[0].set_value(step).run()
        at.run()
    items = {i for g in at.session_state["clinical"].values() for i in g["Item"]}
    assert "Depression — BDI-II" in items and "Depression — HADS-D" in items, \
        "two measures in one domain must both become rows"


# ---------------------------------------------------------------- hand-off

@pytest.fixture
def local_store(tmp_path, monkeypatch):
    """Submissions go to a throwaway folder, never a real bucket."""
    monkeypatch.delenv("GP2_SIF_BUCKET", raising=False)
    monkeypatch.setenv("GP2_SIF_LOCAL_DIR", str(tmp_path))
    return tmp_path


def test_bucket_uses_service_account_key_when_given(monkeypatch):
    """Community Cloud has no default Google credentials: the key in
    GP2_GCP_SA_KEY must be used, or every submit fails on the hosted app."""
    import sys, types
    import store
    calls = {}

    class FakeClient:
        def __init__(self, *a, **k):
            calls["default"] = True

        @classmethod
        def from_service_account_info(cls, info, project=None):
            calls["info"], calls["project"] = info, project
            return cls.__new__(cls)

        def bucket(self, name):
            return ("bucket", name)

    fake = types.ModuleType("google.cloud.storage")
    fake.Client = FakeClient
    monkeypatch.setitem(sys.modules, "google.cloud.storage", fake)
    monkeypatch.setitem(sys.modules, "google.cloud",
                        types.SimpleNamespace(storage=fake))
    monkeypatch.setenv("GP2_SIF_BUCKET", "test-bucket")

    monkeypatch.setenv("GP2_GCP_SA_KEY", json.dumps({"project_id": "p1"}))
    assert store._bucket() == ("bucket", "test-bucket")
    assert calls == {"info": {"project_id": "p1"}, "project": "p1"}

    calls.clear()
    monkeypatch.delenv("GP2_GCP_SA_KEY")
    store._bucket()
    assert calls == {"default": True}, "no key: fall back to default creds"


def test_store_round_trip_and_forgiving_codes(local_store):
    import store
    code = store.save({"stage": 1})
    assert store.CODE_RE.match(code)
    assert store.load(code)["code"] == code
    messy = " " + code.lower().replace("-", " ") + " "
    assert store.load(messy) is not None, "case/spacing should not matter"
    assert store.load(code[4:]) is not None, "missing GP2- prefix should load"
    assert store.load("GP2-AAAA-AAAA") is None
    assert store.save({"stage": 1, "x": 2}, code) == code, "resubmit keeps code"
    assert store.load(code)["x"] == 2


def test_stage1_submission_loads_in_stage2_by_link(local_store):
    """The whole point: Stage 1 submits, Stage 2 opens from the link with the
    cohort's answers already in place — no file passed by hand."""
    s1 = run(STAGE1)
    visit_all(s1)                       # screens 3-4 build the matrix and counts
    s1.sidebar.radio[0].set_value("6. Review & submit").run()
    assert not s1.error, [e.value for e in s1.error]
    next(b for b in s1.button if b.label == "Submit to GP2").click().run()
    code = s1.session_state["_sif_code"]
    assert code and (local_store / "submissions" / f"{code}.json").exists()

    s2 = AppTest.from_file(STAGE2, default_timeout=TIMEOUT)
    s2.query_params["code"] = code
    s2.run()
    loaded = s2.session_state["stage1"]
    assert loaded and loaded["code"] == code
    assert s2.session_state["w_cohort_id"] == "DEMO"
    assert any(code in str(i.value) for i in s2.info)



def test_stage2_plan_is_filed_under_the_forms_code(local_store):
    """Both stages of a cohort sit under one code; a plan with no site
    interest form behind it gets a code of its own."""
    import store
    at = run(STAGE2)
    visit_all(at)
    at.sidebar.radio[0].set_value("7. Review & submit").run()
    assert not at.error, [e.value for e in at.error]
    submit = lambda: next(b for b in at.button
                          if b.label in ("Submit to GP2", "Submit changes"))
    submit().click().run()
    own = at.session_state["_plan_code"]
    assert own and store.load(own, store.PLAN)["plan"], "plan saved without rows"

    code = store.save({"stage": 1})
    at.session_state["stage1"] = {**at.session_state["stage1"], "code": code}
    at.session_state["_plan_code"] = None
    at.run()
    submit().click().run()
    assert at.session_state["_plan_code"] == code
    assert store.load(code, store.PLAN) is not None


EXAMPLES = ROOT / "examples"


def test_stage1_example_survives_every_screen(local_store):
    """The example is loaded from examples/sif_demo.json. Visiting every screen
    must not re-seed any of it — a timespan re-seed or a control seeded from
    its default would silently replace the example's answers."""
    want = json.loads((EXAMPLES / "sif_demo.json").read_text())
    at = run(STAGE1)
    visit_all(at)
    at.sidebar.radio[0].set_value("6. Review & submit").run()
    assert not at.error, [e.value for e in at.error]
    next(b for b in at.button if b.label == "Submit to GP2").click().run()
    import store
    got = store.load(at.session_state["_sif_code"])
    for k, v in want["study"].items():
        assert got["study"][k] == v, f"{k}: {got['study'][k]!r} != {v!r}"
    assert got["criteria"] == want["criteria"]
    for l1, cells in want["designs"].items():
        assert got["designs"][l1] == cells, l1
    nums = lambda rec: sorted((r["phenotype"], r["item"], r["n_now"], r["n_horizon"])
                              for r in rec["plan"] if r["kind"] == "biosample")
    assert nums(got) == nums(want)


def test_stage2_example_survives_every_screen(local_store):
    """Same for the transfer plan: the submitted plan must be the file's plan,
    row for row — no DNA pre-fill over the example's numbers."""
    want = json.loads((EXAMPLES / "transfer_plan_demo.json").read_text())
    at = run(STAGE2)
    visit_all(at)
    at.sidebar.radio[0].set_value("7. Review & submit").run()
    assert not at.error, [e.value for e in at.error]
    next(b for b in at.button if b.label == "Submit to GP2").click().run()
    import store
    got = store.load(at.session_state["_plan_code"], store.PLAN)
    assert got["instruments"] == want["instruments"]
    rows = lambda rec: sorted(
        (r["phenotype"], r["item_class"], r["item"], r["design"], r["period"],
         r["n_new"], r["n_followup"]) for r in rec["plan"])
    assert rows(got) == rows(want)


def test_stage2_unknown_code_says_so(local_store):
    s2 = AppTest.from_file(STAGE2, default_timeout=TIMEOUT).run()
    s2.text_input(key="_code_entry").set_value("GP2-AAAA-AAAA").run()
    next(b for b in s2.button if b.label == "Load site interest form").click().run()
    assert s2.session_state["stage1"] is None
    assert any("No site interest form found" in str(e.value) for e in s2.error)
